from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

from apps.compartido.serializers import RechazarCamposNoPermitidosMixin
from apps.inventario.models import InstanciaMaterial, Material
from apps.prestamos.constants import TAMANO_MAXIMO_SOLICITUD_BYTES
from apps.prestamos.validators import validar_pdf_garantia
from apps.reservas.constants import (
    DIAS_LABORABLES,
    HORA_RESERVA_MAXIMO_FIN,
    HORA_RESERVA_MINIMO_INICIO,
    MINUTO_RESERVA_MAXIMO_FIN,
    HORARIO_ATENCION_FIN,
    HORARIO_ATENCION_INICIO,
    MENSAJES_ERROR_RESERVA,
    MINIMO_MINUTOS_RESERVA,
    ESTADOS_RESERVA,
)
from apps.reservas.models import Reserva
from apps.reservas.services import calcular_minutos_habiles, calcular_posicion_en_cola


class CrearReservaSerializer(serializers.Serializer):
    """Valida los campos de entrada para crear una solicitud de reserva normal (HU06)."""

    material_id = serializers.UUIDField(
        error_messages={
            "required": "Selecciona un material para reservar.",
            "null": "Selecciona un material para reservar.",
            "invalid": "El identificador del material no es válido.",
        }
    )
    instancia_id = serializers.UUIDField(
        required=False,
        error_messages={
            "invalid": "El identificador de la instancia no es válido.",
        }
    )
    fecha_inicio = serializers.DateTimeField(
        required=True,
        error_messages={
            "invalid": "La fecha y hora de inicio de la reserva no es válida.",
        }
    )
    fecha_fin = serializers.DateTimeField(
        required=True,
        error_messages={
            "invalid": "La fecha y hora de fin de la reserva no es válida.",
        }
    )
    justificacion = serializers.CharField(
        allow_blank=False,
        trim_whitespace=True,
        error_messages={
            "required": MENSAJES_ERROR_RESERVA["justificacion_obligatoria"],
            "null": MENSAJES_ERROR_RESERVA["justificacion_obligatoria"],
            "blank": MENSAJES_ERROR_RESERVA["justificacion_obligatoria"],
        },
    )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        fecha_inicio = attrs.get("fecha_inicio")
        fecha_fin = attrs.get("fecha_fin")
        if fecha_inicio is not None and fecha_fin is not None:
            if fecha_inicio <= timezone.now():
                raise serializers.ValidationError(
                    {"fecha_inicio": "La fecha de inicio debe ser posterior al momento actual."}
                )
            if fecha_fin <= fecha_inicio:
                raise serializers.ValidationError({
                    "fecha_fin": "La fecha y hora de fin debe ser posterior a la de inicio.",
                })
            for etiqueta, valor in (("fecha_inicio", fecha_inicio), ("fecha_fin", fecha_fin)):
                if valor.weekday() not in DIAS_LABORABLES:
                    raise serializers.ValidationError({
                        etiqueta: "La reserva solo puede realizarse de lunes a viernes (días laborables).",
                    })
                minutos_dia = valor.hour * 60 + valor.minute
                if not (
                    HORA_RESERVA_MINIMO_INICIO * 60
                    <= minutos_dia
                    <= HORA_RESERVA_MAXIMO_FIN * 60 + MINUTO_RESERVA_MAXIMO_FIN
                ):
                    raise serializers.ValidationError({
                        etiqueta: (
                            f"La reserva debe estar dentro del horario de atención "
                            f"({HORA_RESERVA_MINIMO_INICIO:02d}:00 a "
                            f"{HORA_RESERVA_MAXIMO_FIN:02d}:{MINUTO_RESERVA_MAXIMO_FIN:02d})."
                        ),
                    })
            minutos_rango = calcular_minutos_habiles(fecha_inicio, fecha_fin)
            if minutos_rango < MINIMO_MINUTOS_RESERVA:
                raise serializers.ValidationError({
                    "fecha_fin": "La reserva debe tener una duración mínima de 1 hora (60 minutos).",
                })
        return attrs


class CrearReservaExcepcionalSerializer(CrearReservaSerializer):
    """Valida los campos y documentos PDF obligatorios para una reserva excepcional (HU06, HU13)."""

    documento_identidad = serializers.FileField(
        required=True,
        allow_empty_file=False,
        validators=[validar_pdf_garantia],
        error_messages={
            "required": "El documento de identidad en PDF es obligatorio para reservas excepcionales.",
            "null": "El documento de identidad en PDF es obligatorio para reservas excepcionales.",
            "empty": "El documento de identidad en PDF no puede estar vacío.",
        },
    )
    compromiso_responsabilidad = serializers.FileField(
        required=True,
        allow_empty_file=False,
        validators=[validar_pdf_garantia],
        error_messages={
            "required": "El compromiso de responsabilidad en PDF es obligatorio para reservas excepcionales.",
            "null": "El compromiso de responsabilidad en PDF es obligatorio para reservas excepcionales.",
            "empty": "El compromiso de responsabilidad en PDF no puede estar vacío.",
        },
    )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        archivos = [
            attrs.get("documento_identidad"),
            attrs.get("compromiso_responsabilidad"),
        ]
        total = sum(getattr(archivo, "size", 0) for archivo in archivos if archivo)
        if total > TAMANO_MAXIMO_SOLICITUD_BYTES:
            raise serializers.ValidationError(
                {
                    "archivos": [
                        "El total de archivos de la solicitud no debe superar 4 MB."
                    ]
                }
            )
        return attrs


class MotivoAccionReservaSerializer(serializers.Serializer):
    """Valida el motivo para cancelar o rechazar una reserva (opcional en cancelación de prestatario)."""

    motivo = serializers.CharField(
        required=False,
        default="Cancelada por el usuario prestatario.",
        allow_blank=True,
        trim_whitespace=True,
    )


class FiltroHistorialReservasSerializer(serializers.Serializer):
    estado = serializers.ChoiceField(
        choices=[("todos", "Todos"), *ESTADOS_RESERVA],
        required=False,
        default="todos",
    )
    dni = serializers.CharField(required=False, allow_blank=True, max_length=20)
    nombre = serializers.CharField(required=False, allow_blank=True, max_length=150)
    material = serializers.CharField(required=False, allow_blank=True, max_length=150)
    recojo_desde = serializers.DateField(required=False)
    recojo_hasta = serializers.DateField(required=False)

    def validate(self, attrs):
        desde = attrs.get("recojo_desde")
        hasta = attrs.get("recojo_hasta")
        if desde and hasta and desde > hasta:
            raise serializers.ValidationError(
                {"recojo_desde": "La fecha inicial no puede ser posterior a la final."}
            )
        return attrs


class UsuarioResumenReservaSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    dni = serializers.CharField(read_only=True)
    nombre = serializers.CharField(read_only=True)
    apellido = serializers.CharField(read_only=True)
    nombre_completo = serializers.SerializerMethodField()
    email = serializers.EmailField(read_only=True)
    reputacion_puntaje = serializers.IntegerField(read_only=True)
    reputacion_tier = serializers.CharField(read_only=True)

    def get_nombre_completo(self, obj):
        return f"{obj.nombre} {obj.apellido}".strip()


class MaterialResumenReservaSerializer(serializers.ModelSerializer):
    unidades_disponibles = serializers.SerializerMethodField()
    resumen_estados = serializers.ReadOnlyField()
    foto = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Material
        fields = [
            "id",
            "nombre",
            "codigo_material",
            "tipo",
            "estado",
            "stock",
            "tier_minimo_requerido",
            "tiempo_maximo_prestamo",
            "es_alto_valor",
            "unidades_disponibles",
            "resumen_estados",
            "foto",
        ]

    def get_unidades_disponibles(self, obj):
        resumen = obj.resumen_estados
        return resumen.get("disponible", 0)

    def get_foto(self, obj):
        if obj.foto:
            url = obj.foto.url
            if url.startswith(("http://", "https://")):
                return url
            base = getattr(settings, "MEDIA_URL_PUBLICA", "").rstrip("/")
            return f"{base}{url}" if base else url
        return None


class InstanciaResumenReservaSerializer(serializers.ModelSerializer):
    foto = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = InstanciaMaterial
        fields = [
            "id",
            "codigo_ejemplar",
            "numero_serie",
            "estado",
            "color",
            "ubicacion",
            "observaciones",
            "foto",
        ]

    def get_foto(self, obj):
        if obj.foto:
            url = obj.foto.url
            if url.startswith(("http://", "https://")):
                return url
            base = getattr(settings, "MEDIA_URL_PUBLICA", "").rstrip("/")
            return f"{base}{url}" if base else url
        return None


class ReservaDetalleSerializer(serializers.ModelSerializer):
    usuario = UsuarioResumenReservaSerializer(read_only=True)
    material = MaterialResumenReservaSerializer(read_only=True)
    instancia = InstanciaResumenReservaSerializer(read_only=True)
    prestamo_id = serializers.IntegerField(read_only=True)
    posicion_cola = serializers.SerializerMethodField()
    garantia = serializers.SerializerMethodField()
    penalizacion_reserva = serializers.SerializerMethodField()
    fecha_creacion = serializers.DateTimeField(source="fecha_solicitud", read_only=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.context.get("incluir_penalizacion_reserva", False):
            self.fields.pop("penalizacion_reserva", None)

    class Meta:
        model = Reserva
        fields = [
            "id",
            "usuario",
            "material",
            "instancia",
            "prestamo_id",
            "justificacion",
            "estado",
            "es_excepcion",
            "excepcion_aprobada",
            "motivo_rechazo",
            "motivo_cancelacion",
            "aviso_cancelacion_pendiente",
            "fecha_solicitud",
            "fecha_creacion",
            "fecha_inicio",
            "fecha_fin",
            "fecha_limite_espera",
            "fecha_confirmacion",
            "fecha_limite_recojo",
            "fecha_recojo",
            "posicion_cola",
            "garantia",
            "penalizacion_reserva",
            "created_at",
            "updated_at",
        ]

    def get_posicion_cola(self, obj):
        if hasattr(obj, "posicion_cola"):
            return obj.posicion_cola
        return calcular_posicion_en_cola(obj)

    def get_garantia(self, obj):
        garantia = getattr(obj, "garantia", None)
        if garantia is None:
            return None
        doc_disp = bool(garantia.documento_identidad)
        comp_disp = bool(garantia.compromiso_responsabilidad)
        return {
            "id": garantia.id,
            "estado": garantia.estado,
            "tiene_documento_identidad": doc_disp,
            "tiene_compromiso_responsabilidad": comp_disp,
            "documento_identidad_disponible": doc_disp,
            "compromiso_responsabilidad_disponible": comp_disp,
            "garantia_completa": bool(
                garantia.estado == "registrada"
                and doc_disp
                and comp_disp
            ),
            "fecha_registro": garantia.fecha_registro,
        }

    def get_penalizacion_reserva(self, obj):
        if not self.context.get("incluir_penalizacion_reserva", False):
            return None
        movimientos = [
            movimiento
            for movimiento in getattr(
                obj.usuario, "penalizaciones_reserva_historial", []
            )
            if movimiento.reserva_id == str(obj.pk)
        ]
        if not movimientos:
            return None
        puntos_perdidos = sum(abs(movimiento.puntos_delta) for movimiento in movimientos)
        ultimo_movimiento = max(movimientos, key=lambda movimiento: (movimiento.fecha, movimiento.pk))
        return {
            "puntos_perdidos": puntos_perdidos,
            "fecha": ultimo_movimiento.fecha,
            "motivo": ultimo_movimiento.descripcion,
        }


class ColaMaterialSerializer(serializers.Serializer):
    material = MaterialResumenReservaSerializer(read_only=True, required=False, allow_null=True)
    en_espera = ReservaDetalleSerializer(many=True, read_only=True)
    en_espera_normales = ReservaDetalleSerializer(many=True, read_only=True)
    en_espera_excepciones = ReservaDetalleSerializer(many=True, read_only=True)
    reservas_confirmadas = ReservaDetalleSerializer(many=True, read_only=True)
    instancias_disponibles = InstanciaResumenReservaSerializer(many=True, read_only=True)


class CrearDiaNoLaborableSerializer(RechazarCamposNoPermitidosMixin, serializers.Serializer):
    """Valida el registro administrativo de un día no laborable/feriado."""

    fecha = serializers.DateField(
        error_messages={
            "required": "La fecha es obligatoria.",
            "invalid": "Ingresa una fecha válida en formato AAAA-MM-DD.",
        }
    )
    motivo = serializers.CharField(
        max_length=200,
        error_messages={
            "required": "El motivo es obligatorio.",
            "blank": "El motivo es obligatorio.",
        },
    )

    def validate_motivo(self, value):
        limpio = value.strip()
        if not limpio:
            raise serializers.ValidationError("El motivo es obligatorio.")
        return limpio


class DiaNoLaborableSerializer(serializers.Serializer):
    """Representación JSON de un día inhabilitado por administración."""

    id = serializers.IntegerField(read_only=True)
    fecha = serializers.DateField(read_only=True)
    motivo = serializers.CharField(read_only=True)
    creado_por_nombre = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)

    def get_creado_por_nombre(self, obj):
        usuario = getattr(obj, "creado_por", None)
        if usuario is None:
            return ""
        return f"{usuario.nombre} {usuario.apellido}".strip()
