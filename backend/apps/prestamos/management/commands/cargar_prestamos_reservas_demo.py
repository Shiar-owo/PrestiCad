"""Añade préstamos activos y reservas consistentes a la demo."""

from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.inventario import services as inventario_services
from apps.inventario.models import InstanciaMaterial, Material
from apps.prestamos.models import Devolucion, FotoChecklist, Prestamo
from apps.prestamos.services import _generar_reporte_de_dano
from apps.reservas import services as reservas_services
from apps.reservas.constants import DIAS_LABORABLES
from apps.reservas.models import DiaNoLaborable, Reserva
from apps.usuarios.models import TransaccionReputacion, Usuario
from apps.usuarios.services import (
    actualizar_reputacion,
    puntaje_reputacion_ajustado,
    tier_por_puntaje,
)


PRESTAMOS = (
    ("EQ-USB-001", "estandar"),
    ("EQ-ARD-001", "avanzado"),
    ("EQ-CAL-001", "estandar"),
    ("LIB-CC-001", "avanzado"),
    ("EQ-KEY-001", "estandar"),
    ("EQ-MOU-001", "estandar"),
    ("EQ-SPK-001", "avanzado"),
    ("OBJ-BAS-001", "estandar"),
)
RESERVAS_CONFIRMADAS = (
    ("OBJ-VOL-001", "estandar", 10),
    ("EQ-TRI-001", "avanzado", 12),
    ("LIB-CPP-001", "estandar", 14),
)
RESERVAS_EXCEPCIONALES = (
    ("EQ-LAP-001", "restringido", 10),
    ("EQ-PRO-001", "estandar", 12),
)
CHECKLIST = [{"elemento": "Estado general", "observacion": "Ejemplar entregado en buen estado."}]
PDF_DEMO = b"%PDF-1.4\n% Documento ficticio para escenario de demostracion.\n%%EOF\n"
HISTORIAL_PRESTAMOS = (
    ("OBJ-FUT-001", "estandar", 0, "sin_cambios"),
    ("OBJ-VOL-001", "avanzado", 1, "sin_cambios"),
    ("EQ-MOU-001", "estandar", 0, "dano_parcial"),
    ("EQ-SPK-001", "avanzado", 2, "dano_total"),
    ("EQ-USB-001", "estandar", 0, "sin_cambios"),
    ("EQ-KEY-001", "avanzado", 1, "dano_parcial"),
    ("OBJ-BAS-001", "estandar", 0, "sin_cambios"),
)
# (hora_entrega, min_entrega, duracion_min, ajuste_devolucion_min respecto a fecha_limite)
# Los ajustes mantienen coherencia exacta con a_tiempo y _dias_tardanza (gracia de 30 min).
PERFILES_TIEMPO_HISTORIAL = (
    (9, 14, 180, -27),
    (10, 22, 180, 226),
    (8, 42, 240, -38),
    (9, 15, 180, 1672),
    (11, 8, 150, -19),
    (9, 33, 180, 259),
    (13, 20, 180, -37),
)


class Command(BaseCommand):
    help = "Carga préstamos activos e históricos y reservas demo en distintos estados."

    @transaction.atomic
    def handle(self, *args, **options):
        if not (settings.DEBUG or settings.CREAR_USUARIOS_PRUEBA):
            raise CommandError(
                "La carga demo solo está habilitada en DEBUG o con "
                "CREAR_USUARIOS_PRUEBA=true."
            )

        gestor = Usuario.objects.filter(email="gestor@presticad.test").first()
        if gestor is None:
            raise CommandError("Carga primero los usuarios de la demo; falta el gestor.")

        creados_prestamos = self._cargar_prestamos(gestor)
        creadas_confirmadas = self._cargar_reservas_confirmadas()
        creadas_en_espera = self._cargar_excepciones_en_espera()
        creados_historial, creadas_reservas_historial = self._cargar_historial(gestor)
        self.stdout.write(self.style.SUCCESS(
            "Escenarios listos: "
            f"{creados_prestamos} préstamos activos, {creados_historial} préstamos devueltos, "
            f"{creadas_confirmadas} reservas confirmadas y "
            f"{creadas_en_espera} solicitudes excepcionales en espera, "
            f"{creadas_reservas_historial} reservas históricas creadas."
        ))

    def _prestatario(self, tier, omitidos=()):
        return (
            Usuario.objects.select_related("rol")
            .filter(rol__nombre="prestatario", tipo="alumno", reputacion_tier=tier, estado="activo")
            .exclude(pk__in=omitidos)
            .order_by("email")
            .first()
        )

    @staticmethod
    def _asegurar_penalizacion_reserva_demo(reserva):
        if reserva.estado != "cancelada_por_vencimiento":
            return
        existe = TransaccionReputacion.objects.filter(
            usuario_id=reserva.usuario_id,
            reserva_id=str(reserva.pk),
            tipo="sancion_reserva_vencida",
            puntos_delta__lt=0,
        ).exists()
        if existe:
            return
        puntos = abs(getattr(settings, "RESERVA_PENALIZACION_PUNTOS", 20))
        if puntos == 0:
            return
        actualizar_reputacion(
            reserva.usuario,
            -puntos,
            tipo="sancion_reserva_vencida",
            puntos_solicitados=-puntos,
            reserva_id=str(reserva.pk),
            descripcion=(
                f"Sanción por reserva expirada #{reserva.pk} "
                f"({reserva.material.nombre})"
            ),
            fecha=reserva.updated_at,
        )

    @staticmethod
    def _asegurar_reporte_dano_demo(prestamo):
        devolucion = Devolucion.objects.filter(prestamo=prestamo).first()
        if not devolucion or (devolucion.resultado or {}).get("dano") == "sin_cambios":
            return
        if devolucion.reporte:
            try:
                if devolucion.reporte.size > len(PDF_DEMO):
                    return
            except OSError:
                pass
            devolucion.reporte.delete(save=False)
        _generar_reporte_de_dano(devolucion)

    def _cargar_prestamos(self, gestor):
        creados = 0
        prestatarios_usados = set()
        ahora = timezone.now()
        for indice, (codigo, tier) in enumerate(PRESTAMOS, start=1):
            material = Material.objects.filter(codigo_material=codigo).first()
            if material is None:
                raise CommandError(f"Falta el artículo demo {codigo}; carga primero el inventario.")
            usuario = self._prestatario(tier, prestatarios_usados)
            if usuario is None:
                raise CommandError(f"No hay un alumno demo disponible con reputación {tier}.")
            prestatarios_usados.add(usuario.pk)
            prestamo_existente = Prestamo.objects.filter(
                usuario=usuario, material=material, estado__in=("activo", "vencido")
            ).first()
            if prestamo_existente:
                continue
            if material.precio > 200:
                raise CommandError(f"El préstamo demo {codigo} requiere garantía; selecciona un artículo económico.")
            instancia = InstanciaMaterial.objects.filter(
                material=material, estado="disponible"
            ).order_by("codigo_ejemplar").first()
            if instancia is None:
                raise CommandError(f"No hay ejemplares disponibles de {codigo} para el préstamo.")

            inventario_services.marcar_instancia_prestada(material.pk, instancia_id=instancia.pk)
            instancia.refresh_from_db()
            entrega = ahora - timedelta(minutes=15 * indice)
            prestamo = Prestamo.objects.create(
                usuario=usuario,
                material=material,
                instancia=instancia,
                registrado_por=gestor,
                fecha_entrega=entrega,
                fecha_limite=entrega + timedelta(days=3),
                tiempo_prestamo_minutos=4320,
                tiempo_prestamo_dias=3,
                estado="activo",
                checklist_inicial=CHECKLIST,
                material_snapshot=self._snapshot_material(material),
                instancia_snapshot=self._snapshot_instancia(instancia),
            )
            imagen = self._foto_checklist(material)
            FotoChecklist.objects.create(
                prestamo=prestamo,
                fase="inicial",
                indice=0,
                elemento=CHECKLIST[0]["elemento"],
                imagen=imagen,
            )
            creados += 1
        return creados

    def _cargar_reservas_confirmadas(self):
        creadas = 0
        usuarios_usados = set()
        dia_reserva = self._proximo_dia_laborable()
        for codigo, tier, hora in RESERVAS_CONFIRMADAS:
            material = Material.objects.filter(codigo_material=codigo).first()
            if material is None:
                raise CommandError(f"Falta el artículo demo {codigo}; carga primero el inventario.")
            usuario = self._prestatario(tier, usuarios_usados)
            if usuario is None:
                raise CommandError(f"No hay un alumno demo disponible con reputación {tier}.")
            usuarios_usados.add(usuario.pk)
            justificacion = f"[DEMO] Reserva académica de {material.nombre}."
            if Reserva.objects.filter(usuario=usuario, material=material, justificacion=justificacion).exists():
                continue
            inicio = timezone.make_aware(datetime.combine(dia_reserva, time(hora, 0)))
            fin = inicio + timedelta(hours=1)
            try:
                reservas_services.crear_reserva(
                    usuario=usuario,
                    material_id=material.pk,
                    justificacion=justificacion,
                    fecha_inicio=inicio,
                    fecha_fin=fin,
                )
            except reservas_services.ReservaError as error:
                raise CommandError(f"No se pudo crear la reserva confirmada de {codigo}: {error}") from error
            creadas += 1
        return creadas

    def _cargar_excepciones_en_espera(self):
        creadas = 0
        usuarios_usados = set()
        dia_reserva = self._proximo_dia_laborable()
        for codigo, tier, hora in RESERVAS_EXCEPCIONALES:
            material = Material.objects.filter(codigo_material=codigo).first()
            if material is None:
                raise CommandError(f"Falta el artículo demo {codigo}; carga primero el inventario.")
            usuario = self._prestatario(tier, usuarios_usados)
            if usuario is None:
                raise CommandError(f"No hay un alumno demo disponible con reputación {tier}.")
            usuarios_usados.add(usuario.pk)
            justificacion = f"[DEMO] Solicitud excepcional académica de {material.nombre}."
            if Reserva.objects.filter(usuario=usuario, material=material, justificacion=justificacion).exists():
                continue
            inicio = timezone.make_aware(datetime.combine(dia_reserva, time(hora, 0)))
            pdf_dni = SimpleUploadedFile("documento_demo.pdf", PDF_DEMO, content_type="application/pdf")
            pdf_compromiso = SimpleUploadedFile("compromiso_demo.pdf", PDF_DEMO, content_type="application/pdf")
            try:
                reservas_services.crear_reserva_excepcional(
                    usuario=usuario,
                    material_id=material.pk,
                    justificacion=justificacion,
                    documento_identidad=pdf_dni,
                    compromiso_responsabilidad=pdf_compromiso,
                    fecha_inicio=inicio,
                    fecha_fin=inicio + timedelta(hours=1),
                )
            except reservas_services.ReservaError as error:
                raise CommandError(f"No se pudo crear la excepción en espera de {codigo}: {error}") from error
            creadas += 1
        return creadas

    def _cargar_historial(self, gestor):
        creados_prestamos = 0
        creadas_reservas = 0
        usuarios_usados = set()
        prestamos_historial = []
        dias = self._dias_laborables_pasados(len(HISTORIAL_PRESTAMOS))

        for indice, (codigo, tier, dias_tardanza, dano) in enumerate(HISTORIAL_PRESTAMOS):
            material = Material.objects.filter(codigo_material=codigo).first()
            if material is None:
                raise CommandError(f"Falta el artículo demo {codigo}; carga primero el inventario.")
            usuario = self._prestatario(tier, usuarios_usados)
            if usuario is None:
                raise CommandError(f"No hay un alumno demo disponible con reputación {tier}.")
            usuarios_usados.add(usuario.pk)
            justificacion = f"[DEMO-HISTORIAL] Préstamo devuelto de {material.codigo_material}."
            entrega, fecha_limite, duracion_min, fecha_devolucion = self._tiempos_historial_demo(
                dias[indice], indice
            )
            existente = Prestamo.objects.filter(
                usuario=usuario,
                material=material,
                estado="devuelto",
                checklist_inicial__0__observacion=justificacion,
            ).first()
            if existente:
                self._sincronizar_fechas_historial_demo(
                    existente, entrega, fecha_limite, duracion_min, fecha_devolucion
                )
                self._asegurar_reporte_dano_demo(existente)
                prestamos_historial.append((existente, material, usuario))
                continue

            instancia = InstanciaMaterial.objects.filter(
                material=material, estado="disponible"
            ).order_by("codigo_ejemplar").first()
            if instancia is None:
                raise CommandError(f"El artículo {codigo} no tiene ejemplares disponibles para el historial.")
            etiqueta_dano = {
                "sin_cambios": ("sin_cambios", "Sin daños observados."),
                "dano_parcial": ("dano_parcial", "Se registra daño parcial para revisión."),
                "dano_total": ("dano_total", "Se registra daño total para revisión."),
            }[dano]
            checklist = [{"elemento": "Estado general", "observacion": "Inspección de entrega de demo."}]
            snapshot_instancia = self._snapshot_instancia(instancia)
            snapshot_instancia["estado"] = "prestado"
            prestamo = Prestamo.objects.create(
                usuario=usuario,
                material=material,
                instancia=instancia,
                registrado_por=gestor,
                fecha_entrega=entrega,
                fecha_limite=fecha_limite,
                tiempo_prestamo_minutos=duracion_min,
                tiempo_prestamo_dias=1,
                estado="devuelto",
                checklist_inicial=[{**checklist[0], "observacion": justificacion}],
                material_snapshot=self._snapshot_material(material),
                instancia_snapshot=snapshot_instancia,
            )
            resultado = self._resultado_historial(
                usuario, material, dias_tardanza=dias_tardanza, dano=dano
            )
            checklist_final = [{
                "elemento": "Estado general",
                "estado": etiqueta_dano[0],
                "observacion": etiqueta_dano[1],
            }]
            Devolucion.objects.create(
                prestamo=prestamo,
                realizado_por=gestor,
                fecha_devolucion=fecha_devolucion,
                checklist_devolucion=checklist_final,
                resultado=resultado,
            )
            for fase in ("inicial", "final"):
                FotoChecklist.objects.create(
                    prestamo=prestamo,
                    fase=fase,
                    indice=0,
                    elemento="Estado general",
                    imagen=self._foto_checklist(material),
                )
            self._asegurar_reporte_dano_demo(prestamo)
            prestamos_historial.append((prestamo, material, usuario))
            creados_prestamos += 1
            if dano != "sin_cambios":
                instancia.estado = "en_mantenimiento"
                instancia.save(update_fields=("estado", "updated_at"))
                inventario_services._sincronizar_estado_material_desde_instancias(material)
                material.save(update_fields=("estado", "updated_at"))

        # Dos reservas convertidas enlazan a préstamos históricos ya devueltos.
        for prestamo, material, usuario in prestamos_historial[:2]:
            justificacion_convertida = f"[DEMO-HISTORIAL] Reserva convertida {material.codigo_material}."
            if Reserva.objects.filter(justificacion=justificacion_convertida).exists():
                continue
            inicio = prestamo.fecha_entrega
            Reserva.objects.create(
                usuario=usuario,
                material=material,
                instancia=prestamo.instancia,
                prestamo=prestamo,
                justificacion=justificacion_convertida,
                fecha_inicio=inicio,
                fecha_fin=prestamo.fecha_limite,
                estado="convertida_en_prestamo",
                fecha_solicitud=inicio - timedelta(days=1),
                fecha_confirmacion=inicio - timedelta(days=1),
                fecha_limite_recojo=inicio + timedelta(minutes=30),
                fecha_recojo=inicio,
            )
            creadas_reservas += 1

        reservas_pasadas = (
            ("EQ-USB-001", "cancelada", "estandar", "Cancelada por el prestatario."),
            ("EQ-KEY-001", "expirada", "avanzado", "Solicitud en espera vencida."),
            ("EQ-SPK-001", "rechazada", "estandar", "Documentación académica insuficiente."),
            ("EQ-ARD-001", "cancelada_por_vencimiento", "avanzado", "El ejemplar no fue recogido dentro del plazo."),
        )
        for indice, (codigo, estado, tier, motivo) in enumerate(reservas_pasadas, start=1):
            material_pasado = Material.objects.filter(codigo_material=codigo).first()
            usuario_pasado = self._prestatario(tier, usuarios_usados)
            if material_pasado is None or usuario_pasado is None:
                raise CommandError(f"No se pudo resolver el registro histórico de {codigo}.")
            usuarios_usados.add(usuario_pasado.pk)
            justificacion = f"[DEMO-HISTORIAL] {estado} {codigo}."
            reserva_existente = Reserva.objects.filter(justificacion=justificacion).first()
            if reserva_existente:
                self._asegurar_penalizacion_reserva_demo(reserva_existente)
                continue
            fecha = dias[-indice]
            inicio = timezone.make_aware(datetime.combine(fecha, time(13, 0)))
            reserva_historial = Reserva.objects.create(
                usuario=usuario_pasado,
                material=material_pasado,
                justificacion=justificacion,
                fecha_inicio=inicio,
                fecha_fin=inicio + timedelta(hours=1),
                estado=estado,
                motivo_rechazo=motivo if estado == "rechazada" else "",
                fecha_solicitud=inicio - timedelta(days=4),
                fecha_limite_espera=inicio - timedelta(days=1) if estado in ("expirada", "rechazada") else None,
                fecha_confirmacion=inicio - timedelta(days=1) if estado in ("cancelada", "cancelada_por_vencimiento") else None,
                fecha_limite_recojo=inicio - timedelta(days=1) if estado in ("cancelada", "cancelada_por_vencimiento") else None,
                motivo_cancelacion=(motivo if estado in ("cancelada", "cancelada_por_vencimiento") else ""),
            )
            self._asegurar_penalizacion_reserva_demo(reserva_historial)
            creadas_reservas += 1

        return creados_prestamos, creadas_reservas

    @staticmethod
    def _tiempos_historial_demo(dia_base, indice):
        hora, minuto, duracion_min, ajuste_devolucion_min = PERFILES_TIEMPO_HISTORIAL[
            indice % len(PERFILES_TIEMPO_HISTORIAL)
        ]
        dia = dia_base
        # Si la devolución cae al día siguiente (ej. 2 días de tardanza) y el día base es viernes,
        # desplazamos al jueves para que entrega y devolución caigan en días laborables (L-V).
        if ajuste_devolucion_min >= 1440 and dia.weekday() == 4:
            dia = dia - timedelta(days=1)
        entrega = timezone.make_aware(datetime.combine(dia, time(hora, minuto)))
        fecha_limite = entrega + timedelta(minutes=duracion_min)
        fecha_devolucion = fecha_limite + timedelta(minutes=ajuste_devolucion_min)
        return entrega, fecha_limite, duracion_min, fecha_devolucion

    @staticmethod
    def _sincronizar_fechas_historial_demo(
        prestamo, entrega, fecha_limite, duracion_min, fecha_devolucion
    ):
        campos_prestamo = []
        if prestamo.fecha_entrega != entrega:
            prestamo.fecha_entrega = entrega
            campos_prestamo.append("fecha_entrega")
        if prestamo.fecha_limite != fecha_limite:
            prestamo.fecha_limite = fecha_limite
            campos_prestamo.append("fecha_limite")
        if prestamo.tiempo_prestamo_minutos != duracion_min:
            prestamo.tiempo_prestamo_minutos = duracion_min
            campos_prestamo.append("tiempo_prestamo_minutos")
        if campos_prestamo:
            prestamo.save(update_fields=campos_prestamo)

        devolucion = Devolucion.objects.filter(prestamo=prestamo).first()
        if devolucion and devolucion.fecha_devolucion != fecha_devolucion:
            devolucion.fecha_devolucion = fecha_devolucion
            devolucion.save(update_fields=("fecha_devolucion",))

        reserva = Reserva.objects.filter(prestamo=prestamo).first()
        if reserva and (reserva.fecha_inicio != entrega or reserva.fecha_fin != fecha_limite):
            reserva.fecha_inicio = entrega
            reserva.fecha_fin = fecha_limite
            reserva.fecha_limite_recojo = entrega + timedelta(minutes=30)
            reserva.fecha_recojo = entrega
            reserva.save(
                update_fields=(
                    "fecha_inicio",
                    "fecha_fin",
                    "fecha_limite_recojo",
                    "fecha_recojo",
                    "updated_at",
                )
            )

    @staticmethod
    def _proximo_dia_laborable():
        fecha = timezone.localdate() + timedelta(days=1)
        no_laborables = set(DiaNoLaborable.objects.values_list("fecha", flat=True))
        while fecha.weekday() not in DIAS_LABORABLES or fecha in no_laborables:
            fecha += timedelta(days=1)
        return fecha

    @staticmethod
    def _dias_laborables_pasados(cantidad):
        fecha = timezone.localdate() - timedelta(days=1)
        no_laborables = set(DiaNoLaborable.objects.values_list("fecha", flat=True))
        resultado = []
        while len(resultado) < cantidad:
            if fecha.weekday() in DIAS_LABORABLES and fecha not in no_laborables:
                resultado.append(fecha)
            fecha -= timedelta(days=1)
        return list(reversed(resultado))

    @staticmethod
    def _resultado_historial(usuario, material, *, dias_tardanza, dano):
        bonificacion_base = material.bonificacion_tiempo
        bonificacion = bonificacion_base if dias_tardanza == 0 else 0
        deduccion_tardanza = material.deduccion_tardanza * dias_tardanza
        if dano == "dano_parcial":
            deduccion_dano = material.deduccion_dano_parcial
            cobro = material.costo_reparacion
        elif dano == "dano_total":
            deduccion_dano = material.deduccion_dano_total
            cobro = material.costo_reposicion
        else:
            deduccion_dano = 0
            cobro = None
        puntos_delta = bonificacion - deduccion_tardanza - deduccion_dano
        reputacion_despues = puntaje_reputacion_ajustado(
            usuario.reputacion_puntaje + puntos_delta
        )
        return {
            "a_tiempo": dias_tardanza == 0,
            "en_tiempo_gracia": False,
            "dias_tardanza": dias_tardanza,
            "bonificacion_base": bonificacion_base,
            "bonificacion": bonificacion,
            "tope_semanal_alcanzado": False,
            "deduccion_tardanza": deduccion_tardanza,
            "dano": dano,
            "hay_dano": dano != "sin_cambios",
            "deduccion_dano_base": deduccion_dano,
            "deduccion_dano": deduccion_dano,
            "cobro_economico": str(cobro) if cobro is not None else None,
            "puntos_delta": puntos_delta,
            "reputacion_antes": usuario.reputacion_puntaje,
            "tier_antes": usuario.reputacion_tier,
            "reputacion_despues": reputacion_despues,
            "tier_despues": tier_por_puntaje(reputacion_despues),
        }

    @staticmethod
    def _snapshot_material(material):
        campos = (
            "nombre", "descripcion", "codigo_material", "tipo", "marca", "modelo",
            "numero_serie", "color", "es_alto_valor", "tier_minimo_requerido",
            "tiempo_maximo_prestamo", "bonificacion_tiempo", "deduccion_tardanza",
            "deduccion_dano_parcial", "deduccion_dano_total",
        )
        snapshot = {campo: getattr(material, campo) for campo in campos}
        snapshot["precio"] = str(material.precio)
        snapshot["costo_reparacion"] = str(material.costo_reparacion) if material.costo_reparacion else None
        snapshot["costo_reposicion"] = str(material.costo_reposicion) if material.costo_reposicion else None
        return snapshot

    @staticmethod
    def _snapshot_instancia(instancia):
        return {
            "codigo_ejemplar": instancia.codigo_ejemplar,
            "numero_serie": instancia.numero_serie,
            "estado": instancia.estado,
            "color": instancia.color,
            "observaciones": instancia.observaciones,
            "ubicacion": instancia.ubicacion,
            "foto": instancia.foto.name if instancia.foto else None,
        }

    @staticmethod
    def _foto_checklist(material):
        if not material.foto:
            raise CommandError(f"El artículo {material.codigo_material} no tiene foto para el checklist.")
        with material.foto.open("rb") as foto:
            contenido = foto.read()
        return SimpleUploadedFile("evidencia_demo.jpg", contenido, content_type="image/jpeg")
