"""Añade préstamos activos y reservas consistentes a la demo."""

from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.inventario import services as inventario_services
from apps.inventario.models import InstanciaMaterial, Material
from apps.prestamos.models import FotoChecklist, Prestamo
from apps.reservas import services as reservas_services
from apps.reservas.constants import DIAS_LABORABLES
from apps.reservas.models import DiaNoLaborable, Reserva
from apps.usuarios.models import Usuario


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


class Command(BaseCommand):
    help = "Carga ocho préstamos, tres reservas confirmadas y dos excepciones en espera."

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
        self.stdout.write(self.style.SUCCESS(
            "Escenarios listos: "
            f"{creados_prestamos} préstamos activos, "
            f"{creadas_confirmadas} reservas confirmadas y "
            f"{creadas_en_espera} solicitudes excepcionales en espera creados."
        ))

    def _prestatario(self, tier, omitidos=()):
        return (
            Usuario.objects.select_related("rol")
            .filter(rol__nombre="prestatario", tipo="alumno", reputacion_tier=tier, estado="activo")
            .exclude(pk__in=omitidos)
            .order_by("email")
            .first()
        )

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

    @staticmethod
    def _proximo_dia_laborable():
        fecha = timezone.localdate() + timedelta(days=1)
        no_laborables = set(DiaNoLaborable.objects.values_list("fecha", flat=True))
        while fecha.weekday() not in DIAS_LABORABLES or fecha in no_laborables:
            fecha += timedelta(days=1)
        return fecha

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
