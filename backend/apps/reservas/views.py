import unicodedata

from django.core.paginator import Paginator
from django.db.models import Prefetch, Q, prefetch_related_objects
from django.http import FileResponse, HttpResponseRedirect
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.compartido.busqueda import expresion_texto_normalizado, normalizar_termino
from apps.compartido.pagination import PaginacionEstandar
from apps.inventario.models import Material
from apps.reservas.permissions import (
    EsAdministradorReservas,
    EsGestorDeAlmacen,
    EsGestorOAdministrador,
    EsGestorOPrestatarioTitularReserva,
    EsPrestatarioAutenticado,
)
from apps.reservas.constants import ESTADOS_ACTIVOS
from apps.reservas.models import Reserva
from apps.usuarios.models import TransaccionReputacion
from apps.reservas.serializers import (
    ColaMaterialSerializer,
    CrearDiaNoLaborableSerializer,
    CrearReservaExcepcionalSerializer,
    CrearReservaSerializer,
    DiaNoLaborableSerializer,
    FiltroHistorialReservasSerializer,
    MotivoAccionReservaSerializer,
    ReservaDetalleSerializer,
)
from apps.reservas.services import (
    ReservaError,
    aprobar_excepcion,
    cancelar_reserva,
    consultar_cola_general,
    consultar_cola_material,
    consultar_mis_reservas,
    consultar_reservas_confirmadas,
    crear_dia_no_laborable,
    eliminar_dia_no_laborable,
    listar_avisos_cancelacion_usuario,
    listar_dias_no_laborables,
    marcar_aviso_cancelacion_visto,
    obtener_reserva_confirmada_para_conversion,
    crear_reserva,
    crear_reserva_excepcional,
    obtener_documento_garantia_reserva,
    rechazar_reserva,
)


def _normalizar_busqueda_material(valor):
    texto = unicodedata.normalize("NFD", str(valor or ""))
    return "".join(caracter for caracter in texto if unicodedata.category(caracter) != "Mn").casefold().strip()


class CrearReservaView(APIView):
    """Registra una solicitud de reserva normal o en lista de espera: POST /api/reservas/."""

    permission_classes = [EsPrestatarioAutenticado]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def post(self, request):
        serializer = CrearReservaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            reserva = crear_reserva(
                usuario=request.usuario_autenticado,
                **serializer.validated_data,
            )
        except ReservaError as error:
            return Response(
                {error.campo: [error.mensaje]},
                status=error.status_code,
            )

        return Response(
            ReservaDetalleSerializer(reserva).data,
            status=status.HTTP_201_CREATED,
        )


class CrearReservaExcepcionalView(APIView):
    """Registra una solicitud de reserva excepcional con garantía: POST /api/reservas/excepcion/."""

    permission_classes = [EsPrestatarioAutenticado]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        serializer = CrearReservaExcepcionalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            reserva = crear_reserva_excepcional(
                usuario=request.usuario_autenticado,
                **serializer.validated_data,
            )
        except ReservaError as error:
            return Response(
                {error.campo: [error.mensaje]},
                status=error.status_code,
            )

        return Response(
            ReservaDetalleSerializer(reserva).data,
            status=status.HTTP_201_CREATED,
        )


class AprobarExcepcionReservaView(APIView):
    """Aprueba una solicitud excepcional en espera: POST/PUT /api/reservas/<uuid:id>/aprobar-excepcion/."""

    permission_classes = [EsGestorOAdministrador]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def _aprobar(self, request, id):
        try:
            reserva = aprobar_excepcion(
                reserva_id=id,
                realizado_por=request.usuario_autenticado,
            )
        except ReservaError as error:
            return Response(
                {error.campo: [error.mensaje]},
                status=error.status_code,
            )

        return Response(ReservaDetalleSerializer(reserva).data)

    def post(self, request, id):
        return self._aprobar(request, id)

    def put(self, request, id):
        return self._aprobar(request, id)


class DescargarDocumentoGarantiaReservaView(APIView):
    """Descarga protegida del PDF de garantía de una reserva excepcional: GET /api/reservas/<uuid:id>/garantia/<str:tipo>/."""

    permission_classes = [EsGestorOPrestatarioTitularReserva]

    def get(self, request, id, tipo):
        try:
            documento, nombre = obtener_documento_garantia_reserva(id, tipo)
        except ReservaError as error:
            return Response(
                {error.campo: [error.mensaje]},
                status=error.status_code,
            )

        try:
            url = documento.url
        except ValueError:
            url = None

        if url and url.startswith(("http://", "https://")):
            return HttpResponseRedirect(url)

        try:
            archivo = documento.open("rb")
        except (FileNotFoundError, OSError):
            return Response(
                {"detail": "El archivo del documento de garantía no existe."},
                status=status.HTTP_404_NOT_FOUND,
            )
        respuesta = FileResponse(archivo, content_type="application/pdf")
        respuesta["Content-Disposition"] = f'inline; filename="{nombre}"'
        return respuesta


class MisReservasView(APIView):
    """Lista las reservas y solicitudes en espera del prestatario autenticado: GET /api/reservas/mis-reservas/."""

    permission_classes = [EsPrestatarioAutenticado]

    def get(self, request):
        reservas = consultar_mis_reservas(request.usuario_autenticado.id)
        reservas_activas = reservas.filter(estado__in=ESTADOS_ACTIVOS).count()
        nombre = request.query_params.get("nombre", "").strip()
        filtro = request.query_params.get("filtro", "").strip()
        if nombre:
            reservas = reservas.annotate(
                material_nombre_normalizado=expresion_texto_normalizado("material__nombre"),
            )
            for termino in nombre.split():
                reservas = reservas.filter(
                    material_nombre_normalizado__contains=normalizar_termino(termino)
                )
        if filtro == "activas":
            reservas = reservas.filter(estado__in=ESTADOS_ACTIVOS)
        elif filtro == "en_espera":
            reservas = reservas.filter(estado="en_espera")
        elif filtro == "reservada":
            reservas = reservas.filter(estado="reservada")
        elif filtro == "cerradas":
            reservas = reservas.exclude(estado__in=ESTADOS_ACTIVOS)

        usa_paginacion = any(
            parametro in request.query_params
            for parametro in ("page", "page_size", "nombre", "filtro")
        )
        if not usa_paginacion:
            return Response(ReservaDetalleSerializer(reservas, many=True).data)

        paginador = PaginacionEstandar()
        pagina = paginador.paginate_queryset(reservas, request, view=self)
        datos = ReservaDetalleSerializer(pagina, many=True).data
        respuesta = paginador.get_paginated_response(datos)
        respuesta.data["reservas_activas"] = reservas_activas
        return respuesta


class HistorialReservasView(APIView):
    """Historial completo de reservas para gestión de almacén."""

    permission_classes = [EsGestorOAdministrador]

    def get(self, request):
        filtro = FiltroHistorialReservasSerializer(data=request.query_params)
        filtro.is_valid(raise_exception=True)
        datos = filtro.validated_data

        reservas = Reserva.objects.select_related(
            "usuario", "usuario__rol", "material", "instancia", "prestamo"
        ).order_by("-fecha_solicitud", "-created_at")

        estado = datos.get("estado", "todos")
        if estado != "todos":
            reservas = reservas.filter(estado=estado)
        dni = datos.get("dni", "").strip()
        if dni:
            reservas = reservas.filter(usuario__dni__icontains=dni)
        nombre = datos.get("nombre", "").strip()
        if nombre:
            reservas = reservas.annotate(
                usuario_nombre_normalizado=expresion_texto_normalizado("usuario__nombre"),
                usuario_apellido_normalizado=expresion_texto_normalizado("usuario__apellido"),
            )
            for termino in nombre.split():
                termino_norm = normalizar_termino(termino)
                reservas = reservas.filter(
                    Q(usuario_nombre_normalizado__contains=termino_norm)
                    | Q(usuario_apellido_normalizado__contains=termino_norm)
                )
        material = datos.get("material", "").strip()
        if material:
            termino_material = _normalizar_busqueda_material(material)
            material_ids = [
                material_id
                for material_id, nombre_material, codigo_material in Material.objects.values_list(
                    "id", "nombre", "codigo_material"
                )
                if termino_material in _normalizar_busqueda_material(nombre_material)
                or termino_material in _normalizar_busqueda_material(codigo_material)
            ]
            reservas = reservas.filter(material_id__in=material_ids)
        if datos.get("recojo_desde"):
            reservas = reservas.filter(fecha_inicio__date__gte=datos["recojo_desde"])
        if datos.get("recojo_hasta"):
            reservas = reservas.filter(fecha_inicio__date__lte=datos["recojo_hasta"])

        paginador = PaginacionEstandar()
        pagina = paginador.paginate_queryset(reservas, request, view=self)
        if pagina:
            ids_reserva = [str(reserva.pk) for reserva in pagina]
            prefetch_related_objects(
                pagina,
                Prefetch(
                    "usuario__transacciones_reputacion",
                    queryset=TransaccionReputacion.objects.filter(
                        tipo="sancion_reserva_vencida",
                        puntos_delta__lt=0,
                        reserva_id__in=ids_reserva,
                    ),
                    to_attr="penalizaciones_reserva_historial",
                ),
            )
        return paginador.get_paginated_response(
            ReservaDetalleSerializer(
                pagina,
                many=True,
                context={"incluir_penalizacion_reserva": True},
            ).data
        )


class ColaMaterialView(APIView):
    """Devuelve la cola de espera, reservas confirmadas y ejemplares libres (del material o general): GET /api/reservas/cola/ o /api/reservas/cola/<uuid:material_id>/."""

    permission_classes = [EsGestorOAdministrador]

    @staticmethod
    def _filtrar_por_prestatario(queryset, request):
        dni = request.query_params.get("dni", "").strip()
        nombre = request.query_params.get("nombre", "").strip()
        if dni:
            queryset = queryset.filter(usuario__dni__icontains=dni)
        if nombre:
            queryset = queryset.annotate(
                usuario_nombre_normalizado=expresion_texto_normalizado("usuario__nombre"),
                usuario_apellido_normalizado=expresion_texto_normalizado("usuario__apellido"),
            )
            for termino in nombre.split():
                termino_norm = normalizar_termino(termino)
                queryset = queryset.filter(
                    Q(usuario_nombre_normalizado__contains=termino_norm)
                    | Q(usuario_apellido_normalizado__contains=termino_norm)
                )
        return queryset

    @staticmethod
    def _paginar(queryset, request, parametro_pagina):
        try:
            tamano = int(request.query_params.get("page_size", 12))
        except (TypeError, ValueError):
            tamano = 12
        tamano = min(max(tamano, 1), 100)
        paginador = Paginator(queryset, tamano)
        pagina = paginador.get_page(request.query_params.get(parametro_pagina, 1))
        return list(pagina.object_list), {
            "count": paginador.count,
            "page": pagina.number,
            "pages": paginador.num_pages,
            "page_size": tamano,
        }

    def get(self, request, material_id=None):
        paginada = any(
            parametro in request.query_params
            for parametro in ("page_excepciones", "page_confirmadas")
        )
        try:
            if material_id:
                cola = consultar_cola_material(
                    material_id,
                    paginar=paginada,
                    incluir_cola_normal=not paginada,
                )
            else:
                cola = consultar_cola_general(
                    paginar=paginada,
                    incluir_cola_normal=not paginada,
                )
        except ReservaError as error:
            return Response(
                {error.campo: [error.mensaje]},
                status=error.status_code,
            )

        metadatos = {}
        if paginada:
            cola["en_espera_excepciones"] = self._filtrar_por_prestatario(
                cola["en_espera_excepciones"], request
            )
            cola["reservas_confirmadas"] = self._filtrar_por_prestatario(
                cola["reservas_confirmadas"], request
            )
            cola["en_espera_excepciones"], metadatos["excepciones"] = self._paginar(
                cola["en_espera_excepciones"], request, "page_excepciones"
            )
            cola["reservas_confirmadas"], metadatos["confirmadas"] = self._paginar(
                cola["reservas_confirmadas"], request, "page_confirmadas"
            )
            for reserva in cola["en_espera_excepciones"]:
                reserva.posicion_cola = None
            cola["en_espera"] = []
            cola["en_espera_normales"] = []

        respuesta = ColaMaterialSerializer(cola).data
        if paginada:
            respuesta["paginacion"] = metadatos
        return Response(respuesta)


class ReservasConfirmadasView(APIView):
    """Lista las reservas confirmadas vigentes para convertirlas en préstamo: GET /api/reservas/confirmadas/?dni=..."""

    permission_classes = [EsGestorOAdministrador]

    def get(self, request):
        dni = request.query_params.get("dni", "")
        reservas = consultar_reservas_confirmadas(dni=dni)
        return Response(ReservaDetalleSerializer(reservas, many=True).data)


class ReservaConfirmadaConversionView(APIView):
    """Obtiene una reserva vigente para precargar y convertir en préstamo."""

    permission_classes = [EsGestorOAdministrador]

    def get(self, request, id):
        reserva = obtener_reserva_confirmada_para_conversion(id)
        if reserva is None:
            return Response(
                {"detail": "La reserva ya no está vigente o no tiene un ejemplar asignado para entregar."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(ReservaDetalleSerializer(reserva).data)


class CancelarReservaView(APIView):
    """Cancela una reserva activa (el gestor o el titular): POST /api/reservas/<uuid:id>/cancelar/."""

    permission_classes = [EsGestorOPrestatarioTitularReserva]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def post(self, request, id):
        serializer = MotivoAccionReservaSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)

        try:
            motivo = serializer.validated_data.get("motivo") or "Cancelada por el prestatario."
            reserva = cancelar_reserva(
                reserva_id=id,
                motivo=motivo,
                realizado_por=request.usuario_autenticado,
            )
        except ReservaError as error:
            return Response(
                {error.campo: [error.mensaje]},
                status=error.status_code,
            )

        return Response(ReservaDetalleSerializer(reserva).data)


class RechazarReservaView(APIView):
    """Rechaza una solicitud en espera indicando el motivo: POST /api/reservas/<uuid:id>/rechazar/."""

    permission_classes = [EsGestorOAdministrador]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def post(self, request, id):
        serializer = MotivoAccionReservaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            reserva = rechazar_reserva(
                reserva_id=id,
                motivo=serializer.validated_data["motivo"],
                realizado_por=request.usuario_autenticado,
            )
        except ReservaError as error:
            return Response(
                {error.campo: [error.mensaje]},
                status=error.status_code,
            )

        return Response(ReservaDetalleSerializer(reserva).data)


class DisponibilidadMaterialView(APIView):
    """Consulta la disponibilidad de un material en un rango de fechas para el calendario: GET /api/materiales/<id>/disponibilidad/."""

    permission_classes = []

    def get(self, request, material_id):
        from apps.inventario.models import Material
        from apps.reservas.disponibilidad import consultar_disponibilidad_calendario

        desde = request.query_params.get("desde")
        hasta = request.query_params.get("hasta")
        usuario = getattr(request, "usuario_autenticado", None)
        rol = getattr(getattr(usuario, "rol", None), "nombre", None)
        incluir_prestatario = rol in ("gestor", "administrador")
        try:
            datos = consultar_disponibilidad_calendario(
                material_id,
                desde=desde,
                hasta=hasta,
                incluir_prestatario=incluir_prestatario,
            )
            return Response(datos, status=status.HTTP_200_OK)
        except Material.DoesNotExist:
            return Response(
                {"detail": "No existe el material indicado."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValueError as error:
            return Response(
                {"detail": f"Formato de fecha inválido: {error}"},
                status=status.HTTP_400_BAD_REQUEST,
            )


class DiasNoLaborablesListCreateView(APIView):
    """Consulta abierta y registro administrativo de días no laborables: /api/dias-no-laborables/."""

    parser_classes = [JSONParser, FormParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [EsAdministradorReservas()]
        return []

    def get(self, request):
        from datetime import datetime

        desde_str = request.query_params.get("desde")
        hasta_str = request.query_params.get("hasta")
        try:
            desde = datetime.strptime(desde_str, "%Y-%m-%d").date() if desde_str else None
            hasta = datetime.strptime(hasta_str, "%Y-%m-%d").date() if hasta_str else None
        except ValueError as error:
            return Response(
                {"detail": f"Formato de fecha inválido: {error}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        dias = listar_dias_no_laborables(desde=desde, hasta=hasta)
        return Response(DiaNoLaborableSerializer(dias, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CrearDiaNoLaborableSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            registro, reservas_canceladas, detalle_canceladas = crear_dia_no_laborable(
                fecha=serializer.validated_data["fecha"],
                motivo=serializer.validated_data["motivo"],
                creado_por=request.usuario_autenticado,
            )
        except ReservaError as error:
            return Response({error.campo: [error.mensaje]}, status=error.status_code)

        datos = dict(DiaNoLaborableSerializer(registro).data)
        datos["reservas_afectadas"] = reservas_canceladas
        datos["reservas_canceladas"] = reservas_canceladas
        datos["detalle_reservas_canceladas"] = detalle_canceladas
        return Response(datos, status=status.HTTP_201_CREATED)


class AvisosCancelacionUsuarioView(APIView):
    """Lista los avisos pendientes de reservas canceladas por días no laborables del prestatario."""

    permission_classes = [EsPrestatarioAutenticado]

    def get(self, request):
        avisos = listar_avisos_cancelacion_usuario(request.usuario_autenticado.id)
        return Response(
            ReservaDetalleSerializer(avisos, many=True).data,
            status=status.HTTP_200_OK,
        )


class MarcarAvisoCancelacionVistoView(APIView):
    """Marca como visto el aviso de cancelación automática de una reserva propia."""

    permission_classes = [EsPrestatarioAutenticado]

    def post(self, request, id):
        try:
            marcar_aviso_cancelacion_visto(
                reserva_id=id,
                usuario_id=request.usuario_autenticado.id,
            )
        except ReservaError as error:
            return Response({error.campo: [error.mensaje]}, status=error.status_code)
        return Response({"ok": True}, status=status.HTTP_200_OK)


class DiaNoLaborableDetailView(APIView):
    """Rehabilita un día no laborable: DELETE /api/dias-no-laborables/<int:dia_id>/."""

    permission_classes = [EsAdministradorReservas]

    def delete(self, request, dia_id):
        try:
            eliminar_dia_no_laborable(dia_id)
        except ReservaError as error:
            return Response({error.campo: [error.mensaje]}, status=error.status_code)
        return Response(status=status.HTTP_204_NO_CONTENT)
