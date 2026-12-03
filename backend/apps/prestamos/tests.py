"""Pruebas de reglas y API para HU09 — registrar la entrega de un préstamo."""
import atexit
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
import json
import tempfile
import unittest
from datetime import time, timedelta
from io import BytesIO
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage, storages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from PIL import Image
from rest_framework.test import APIClient, APITestCase

from apps.inventario.models import InstanciaMaterial, Material
from apps.inventario.serializers import MaterialSerializer
from apps.inventario.services import registrar_material
from apps.prestamos.models import (
    Devolucion,
    FotoChecklist,
    Garantia,
    Prestamo,
    ruta_documento_garantia,
)
from apps.prestamos import storage as almacenamiento_prestamos
from apps.prestamos.constants import TAMANO_MAXIMO_FOTO_CHECKLIST_BYTES
from apps.prestamos.serializers import RegistrarPrestamoSerializer
from apps.prestamos.validators import (
    validar_foto_checklist,
    validar_pdf_garantia,
)
from apps.prestamos.services import (
    PrestamoError,
    consultar_historial_prestamos,
    consultar_prestamos_usuario,
    estimar_devolucion,
    registrar_devolucion,
    registrar_prestamo as registrar_prestamo_real,
)
from apps.usuarios.models import Rol
from apps.usuarios.services import registrar_usuario, usuario_tiene_prestamos_activos
from apps.usuarios.sesiones import (
    CLAVE_SESION_ULTIMA_ACTIVIDAD,
    CLAVE_SESION_USUARIO_ID,
)


CHECKLIST = [
    {"elemento": "Carcasa", "observacion": ""},
    {"elemento": "Cable", "observacion": ""},
]
_DIRECTORIO_FOTOS_TEST = tempfile.TemporaryDirectory()
atexit.register(_DIRECTORIO_FOTOS_TEST.cleanup)
_ALMACENAMIENTO_FOTOS_TEST = FileSystemStorage(location=_DIRECTORIO_FOTOS_TEST.name)


def crear_foto_checklist(
    nombre="elemento.png",
    formato="PNG",
    tipo="image/png",
    color="white",
):
    contenido = BytesIO()
    Image.new("RGB", (2, 2), color).save(contenido, format=formato)
    return SimpleUploadedFile(
        nombre,
        contenido.getvalue(),
        content_type=tipo,
    )


def registrar_prestamo(**datos):
    """Añade imágenes válidas a las altas directas usadas por los tests."""
    datos.setdefault(
        "fotos_checklist",
        [crear_foto_checklist() for _ in datos.get("checklist_inicial", [])],
    )
    ahora = timezone.localtime(timezone.now())
    contexto_hora = nullcontext()
    if ahora.time() < time(8, 0) or ahora.time() > time(18, 0):
        hora_entrega = ahora.replace(hour=10, minute=0, second=0, microsecond=0)
        if hora_entrega <= ahora:
            hora_entrega += timedelta(days=1)
        while hora_entrega.weekday() > 4:
            hora_entrega += timedelta(days=1)
        contexto_hora = patch(
            "apps.prestamos.services.timezone.now",
            return_value=hora_entrega,
        )
    with contexto_hora:
        with patch.object(
            FotoChecklist._meta.get_field("imagen"),
            "storage",
            _ALMACENAMIENTO_FOTOS_TEST,
        ):
            return registrar_prestamo_real(**datos)


def _proxima_entrega_en_horario():
    ahora = timezone.localtime(timezone.now())
    dias_hasta_lunes = (-ahora.weekday()) % 7
    lunes = (ahora + timedelta(days=dias_hasta_lunes)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    if lunes <= ahora:
        lunes += timedelta(days=7)
    return lunes


def crear_pdf(nombre):
    return SimpleUploadedFile(
        nombre,
        b"%PDF-1.7\ncontenido de prueba",
        content_type="application/pdf",
    )


class AlmacenamientoPresticadCloudinaryTestCase(SimpleTestCase):
    """El storage de producción separa PDFs raw de imágenes y conserva el prefijo."""

    @unittest.skipUnless(
        almacenamiento_prestamos.AlmacenamientoPresticadCloudinary is not None,
        "Cloudinary no está instalado en este entorno.",
    )
    def test_detecta_tipo_de_recurso_por_extension(self):
        storage = almacenamiento_prestamos.AlmacenamientoPresticadCloudinary()

        for nombre in ("reporte.pdf", "garantia.DOC", "archivo.docx", "nota.txt"):
            with self.subTest(nombre=nombre):
                self.assertEqual(storage._get_resource_type(nombre), "raw")

        for nombre in ("foto.jpg", "foto.jpeg", "foto.png", "foto.webp"):
            with self.subTest(nombre=nombre):
                self.assertEqual(storage._get_resource_type(nombre), "image")

    @unittest.skipUnless(
        almacenamiento_prestamos.AlmacenamientoPrivadoGarantiasCloudinary is not None,
        "Cloudinary no está instalado en este entorno.",
    )
    def test_url_privada_usa_prefijo_y_tipo_de_recurso(self):
        storage = almacenamiento_prestamos.AlmacenamientoPrivadoGarantiasCloudinary()
        with patch.object(storage, "_get_prefix", return_value="Presticad"):
            with patch.object(
                almacenamiento_prestamos,
                "cloudinary_url",
                return_value=("https://res.cloudinary.com/demo/raw/upload/Presticad/reporte.pdf", {}),
            ) as crear_url:
                url = storage.url("reporte.pdf")

        self.assertIn("Presticad/reporte.pdf", url)
        crear_url.assert_called_once_with(
            "Presticad/reporte.pdf",
            resource_type="raw",
            type="upload",
            secure=True,
        )


@contextmanager
def storage_garantias_temporal():
    with tempfile.TemporaryDirectory() as directorio:
        almacenamiento = FileSystemStorage(location=directorio)
        with (
            patch.object(Garantia._meta.get_field("documento_identidad"), "storage", almacenamiento),
            patch.object(
                Garantia._meta.get_field("compromiso_responsabilidad"),
                "storage",
                almacenamiento,
            ),
            patch.object(FotoChecklist._meta.get_field("imagen"), "storage", almacenamiento),
        ):
            yield directorio


class AlmacenamientoGarantiaTestCase(SimpleTestCase):
    def test_storage_privado_no_genera_url_publica(self):
        with self.assertRaisesRegex(ValueError, "endpoint protegido"):
            storages["garantias"].url("documentos/prueba.pdf")

    def test_los_campos_de_garantia_usan_el_storage_privado(self):
        for nombre in ("documento_identidad", "compromiso_responsabilidad"):
            campo = Garantia._meta.get_field(nombre)
            self.assertIs(campo.storage, storages["garantias"])

    def test_las_fotos_de_checklist_usan_el_storage_privado(self):
        campo = FotoChecklist._meta.get_field("imagen")
        self.assertIs(campo.storage, storages["garantias"])

    def test_valida_las_extensiones_y_mime_de_imagen_admitidos(self):
        formatos = (
            ("JPEG", "prueba.jpg", "image/jpeg"),
            ("PNG", "prueba.png", "image/png"),
            ("WEBP", "prueba.webp", "image/webp"),
        )
        for formato, nombre, tipo in formatos:
            with self.subTest(formato=formato):
                self.assertIsNone(
                    validar_foto_checklist(
                        crear_foto_checklist(nombre, formato=formato, tipo=tipo)
                    )
                )

    def test_rechaza_formato_y_tamano_de_foto_no_admitidos(self):
        gif = crear_foto_checklist("prueba.gif", formato="GIF", tipo="image/gif")
        with self.assertRaises(ValidationError):
            validar_foto_checklist(gif)

        foto_grande = SimpleUploadedFile(
            "grande.png",
            b"x" * (TAMANO_MAXIMO_FOTO_CHECKLIST_BYTES + 1),
            content_type="image/png",
        )
        with self.assertRaises(ValidationError):
            validar_foto_checklist(foto_grande)

    def test_la_ruta_de_garantia_no_usa_el_nombre_original(self):
        ruta = ruta_documento_garantia(None, "dni-original.pdf")

        self.assertTrue(ruta.startswith("garantias/"))
        self.assertTrue(ruta.endswith(".pdf"))
        self.assertNotIn("dni-original", ruta)

    def test_rechaza_extension_mime_y_contenido_que_no_corresponden_a_pdf(self):
        archivos_invalidos = (
            SimpleUploadedFile("dni.txt", b"%PDF-1.7", content_type="application/pdf"),
            SimpleUploadedFile("dni.pdf", b"%PDF-1.7", content_type="text/plain"),
            SimpleUploadedFile("dni.pdf", b"texto plano", content_type="application/pdf"),
        )
        for archivo in archivos_invalidos:
            with self.subTest(nombre=archivo.name, mime=archivo.content_type):
                with self.assertRaises(ValidationError):
                    validar_pdf_garantia(archivo)

    @override_settings(GARANTIA_TAMANO_MAXIMO_BYTES=5)
    def test_rechaza_pdf_que_supera_el_tamano_configurado(self):
        archivo = SimpleUploadedFile(
            "dni.pdf",
            b"%PDF-1",
            content_type="application/pdf",
        )

        with self.assertRaises(ValidationError):
            validar_pdf_garantia(archivo)

    def test_serializer_acepta_checklist_json_codificado_para_multipart(self):
        datos = {
            "dni_prestatario": "12345678",
            "material_id": "00000000-0000-0000-0000-000000000001",
            "tiempo_prestamo_dias": "3",
            "fecha_fin": (timezone.now() + timedelta(days=3)).isoformat(),
            "checklist_inicial": json.dumps(CHECKLIST),
            "foto_checklist_0": crear_foto_checklist(),
            "foto_checklist_1": crear_foto_checklist(),
        }

        serializer = RegistrarPrestamoSerializer(data=datos)

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["checklist_inicial"], CHECKLIST)
        self.assertEqual(len(serializer.validated_data["fotos_checklist"]), 2)

    def test_serializer_rechaza_total_de_archivos_mayor_a_4_mb(self):
        contenido = b"%PDF-" + b"x" * (2 * 1024 * 1024)
        datos = {
            "dni_prestatario": "12345678",
            "material_id": "00000000-0000-0000-0000-000000000001",
            "tiempo_prestamo_dias": "3",
            "fecha_fin": (timezone.now() + timedelta(days=3)).isoformat(),
            "checklist_inicial": json.dumps(CHECKLIST),
            "foto_checklist_0": crear_foto_checklist(),
            "foto_checklist_1": crear_foto_checklist(),
            "documento_identidad": SimpleUploadedFile(
                "dni.pdf", contenido, content_type="application/pdf"
            ),
            "compromiso_responsabilidad": SimpleUploadedFile(
                "compromiso.pdf", contenido, content_type="application/pdf"
            ),
        }

        serializer = RegistrarPrestamoSerializer(data=datos)

        self.assertFalse(serializer.is_valid())
        self.assertIn("4 MB", str(serializer.errors["archivos"]))

    def test_serializer_rechaza_condicion_en_el_checklist_inicial(self):
        datos = {
            "dni_prestatario": "12345678",
            "material_id": "00000000-0000-0000-0000-000000000001",
            "tiempo_prestamo_dias": "3",
            "checklist_inicial": json.dumps([
                {"elemento": "Equipo", "condicion": "Dato antiguo", "observacion": ""},
            ]),
            "foto_checklist_0": crear_foto_checklist(),
        }

        serializer = RegistrarPrestamoSerializer(data=datos)

        self.assertFalse(serializer.is_valid())
        self.assertIn("condicion", str(serializer.errors))


def crear_usuario(email, dni, rol="prestatario", **cambios):
    usuario = registrar_usuario(
        nombre="Ana",
        apellido="Torres",
        email=email,
        dni=dni,
        telefono="987654321",
        tipo="docente",
        facultad="Ingeniería",
        password="ClaveSegura123",
    )
    usuario.rol = Rol.objects.get(nombre=rol)
    for campo, valor in cambios.items():
        setattr(usuario, campo, valor)
    usuario.save()
    return usuario


def crear_material(**cambios):
    estado = cambios.pop("estado", None)
    datos = {
        "nombre": "Proyector",
        "codigo_material": "EQ-001",
        "tipo": "equipo",
        "stock": 1,
    }
    if "tiempo_maximo_prestamo" not in cambios and "tier_minimo_requerido" not in cambios:
        datos["tiempo_maximo_prestamo"] = 4320
    datos.update(cambios)
    datos.setdefault("precio", "450.00" if datos.get("es_alto_valor") else "50.01")
    material = registrar_material(**datos)
    if estado:
        material.estado = estado
        material.save(update_fields=["estado", "updated_at"])
    return material


class ModuloPrestamosTestCase(SimpleTestCase):
    def test_urls_del_modulo_estan_montadas(self):
        from config.urls import urlpatterns

        rutas = {str(ruta.pattern) for ruta in urlpatterns}
        self.assertIn("api/", rutas)


class RegistrarPrestamoServiceTestCase(TestCase):
    def setUp(self):
        self.gestor = crear_usuario("gestor@unsa.edu.pe", "10000001", rol="gestor")
        self.prestatario = crear_usuario("ana@unsa.edu.pe", "10000002")
        self.material = crear_material()

    def _registrar(self, **cambios):
        datos = {
            "dni_prestatario": self.prestatario.dni,
            "material_id": self.material.id,
            "tiempo_prestamo_dias": 3,
            "checklist_inicial": CHECKLIST,
            "registrado_por": self.gestor,
        }
        datos.update(cambios)
        return registrar_prestamo(**datos)

    def test_garantia_tiene_estado_pendiente_y_se_asocia_al_prestamo(self):
        prestamo = self._registrar()

        garantia = Garantia.objects.create(prestamo=prestamo)

        self.assertEqual(garantia.tipo, "documento_y_compromiso")
        self.assertEqual(garantia.estado, "pendiente")
        self.assertIsNone(garantia.fecha_registro)
        self.assertEqual(prestamo.garantia, garantia)

    def test_registra_prestamo_activo_con_fecha_limite_y_checklist(self):
        antes = timezone.localtime(timezone.now())
        if antes.hour < 8 or antes.hour > 18:
            antes = antes.replace(hour=10, minute=0, second=0, microsecond=0)

        prestamo = self._registrar()

        self.assertEqual(prestamo.estado, "activo")
        self.assertEqual(prestamo.usuario, self.prestatario)
        self.assertEqual(prestamo.registrado_por, self.gestor)
        self.assertEqual(prestamo.checklist_inicial, CHECKLIST)
        self.assertEqual(prestamo.fecha_limite - prestamo.fecha_entrega, timedelta(days=3))
        self.assertGreaterEqual(prestamo.fecha_entrega, antes)
        self.assertEqual(Material.objects.get(pk=self.material.pk).estado, "prestado")
        instancia = self.material.instancias.get()
        self.assertEqual(prestamo.instancia_id, instancia.id)
        self.assertEqual(instancia.estado, "prestado")

    def test_no_guarda_condicion_aunque_llegue_a_la_regla_interna(self):
        prestamo = self._registrar(
            checklist_inicial=[
                {"elemento": "Carcasa", "condicion": "Dato antiguo", "observacion": ""},
            ],
            fotos_checklist=[crear_foto_checklist()],
        )

        self.assertEqual(
            prestamo.checklist_inicial,
            [{"elemento": "Carcasa", "observacion": ""}],
        )

    def test_rechaza_duracion_superior_al_maximo_global(self):
        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(tiempo_prestamo_dias=16)

        self.assertEqual(contexto.exception.campo, "tiempo_prestamo_dias")
        self.assertIn("15 días", contexto.exception.mensaje)

        with self.assertRaises(PrestamoError) as contexto_minutos:
            self._registrar(tiempo_prestamo_minutos=21571, tiempo_prestamo_dias=None)

        self.assertEqual(contexto_minutos.exception.campo, "tiempo_prestamo_minutos")
        self.assertIn("14 días, 23 horas y 30 minutos", contexto_minutos.exception.mensaje)
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_limita_duracion_minima_1_hora_y_tier_avanzado_hasta_3_dias(self):
        gafas_vr = crear_material(
            codigo_material="EQ-VR-01",
            nombre="Gafas VR",
            tipo="equipo",
            tier_minimo_requerido="avanzado",
            tiempo_maximo_prestamo=4320,
            stock=2,
        )
        self.assertEqual(gafas_vr.tiempo_maximo_prestamo, 4320)
        avanzado = crear_usuario(
            "avanzado@unsa.edu.pe",
            "10000011",
            reputacion_puntaje=300,
            reputacion_tier="avanzado",
        )
        otro_avanzado = crear_usuario(
            "avanzado2@unsa.edu.pe",
            "10000012",
            reputacion_puntaje=300,
            reputacion_tier="avanzado",
        )

        with self.assertRaises(PrestamoError) as error_minimo:
            self._registrar(
                dni_prestatario=avanzado.dni,
                material_id=gafas_vr.id,
                tiempo_prestamo_minutos=59,
                tiempo_prestamo_dias=None,
            )
        self.assertEqual(error_minimo.exception.campo, "tiempo_prestamo_minutos")
        self.assertIn("1 h (60 min)", error_minimo.exception.mensaje)

        prestamo_minimo = self._registrar(
            dni_prestatario=avanzado.dni,
            material_id=gafas_vr.id,
            tiempo_prestamo_minutos=60,
            tiempo_prestamo_dias=None,
        )
        self.assertEqual(prestamo_minimo.tiempo_prestamo_minutos, 60)
        self.assertEqual(
            prestamo_minimo.fecha_limite - prestamo_minimo.fecha_entrega,
            timedelta(hours=1),
        )

        prestamo_vr_mas_de_8h = self._registrar(
            dni_prestatario=otro_avanzado.dni,
            material_id=gafas_vr.id,
            tiempo_prestamo_minutos=540,
            tiempo_prestamo_dias=None,
        )
        self.assertEqual(prestamo_vr_mas_de_8h.tiempo_prestamo_minutos, 540)
        self.assertEqual(
            prestamo_vr_mas_de_8h.fecha_limite - prestamo_vr_mas_de_8h.fecha_entrega,
            timedelta(minutes=540),
        )

    def test_rechaza_alta_sin_una_foto_por_elemento(self):
        with self.assertRaises(PrestamoError) as contexto:
            registrar_prestamo_real(
                dni_prestatario=self.prestatario.dni,
                material_id=self.material.id,
                tiempo_prestamo_dias=3,
                checklist_inicial=CHECKLIST,
                fotos_checklist=[crear_foto_checklist()],
                registrado_por=self.gestor,
            )

        self.assertEqual(contexto.exception.campo, "fotos_checklist")
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_registra_la_instancia_especifica_solicitada(self):
        material = crear_material(codigo_material="EQ-ESPECIFICO", stock=2)
        instancias = list(material.instancias.order_by("codigo_ejemplar"))

        prestamo = self._registrar(
            material_id=material.id,
            instancia_id=instancias[1].id,
        )

        self.assertEqual(prestamo.instancia_id, instancias[1].id)
        instancias[0].refresh_from_db()
        instancias[1].refresh_from_db()
        self.assertEqual(instancias[0].estado, "disponible")
        self.assertEqual(instancias[1].estado, "prestado")

    def test_rechaza_instancia_inexistente(self):
        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(instancia_id=uuid4())

        self.assertEqual(contexto.exception.status_code, 404)
        self.assertEqual(contexto.exception.campo, "instancia_id")
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_rechaza_instancia_de_otro_material(self):
        otro_material = crear_material(codigo_material="EQ-OTRO")

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(instancia_id=otro_material.instancias.get().id)

        self.assertEqual(contexto.exception.status_code, 400)
        self.assertEqual(contexto.exception.campo, "instancia_id")
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_rechaza_instancia_no_disponible(self):
        instancia = self.material.instancias.get()
        instancia.estado = "prestado"
        instancia.save(update_fields=["estado"])

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(instancia_id=instancia.id)

        self.assertEqual(contexto.exception.status_code, 409)
        self.assertEqual(contexto.exception.campo, "instancia_id")
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_rechaza_prestar_dos_veces_la_misma_instancia(self):
        instancia = self.material.instancias.get()
        self._registrar(instancia_id=instancia.id)
        otro_prestatario = crear_usuario("segundo-instancia@unsa.edu.pe", "10000005")

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(
                dni_prestatario=otro_prestatario.dni,
                instancia_id=instancia.id,
            )

        self.assertEqual(contexto.exception.status_code, 409)
        self.assertEqual(Prestamo.objects.count(), 1)

    def test_agota_y_restaura_disponibilidad_segun_stock_de_unidades(self):
        material = crear_material(
            nombre="Cables",
            codigo_material="OBJ-002",
            tipo="objeto",
            stock=2,
        )

        self._registrar(material_id=material.id)
        material.refresh_from_db()
        self.assertEqual(material.stock, 2)
        self.assertEqual(material.estado, "disponible")
        self.assertEqual(MaterialSerializer(material).data["unidades_disponibles"], 1)

        otro = crear_usuario("otro@unsa.edu.pe", "10000003")
        registrar_prestamo(
            dni_prestatario=otro.dni,
            material_id=material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )
        material.refresh_from_db()
        self.assertEqual(material.estado, "prestado")
        self.assertEqual(MaterialSerializer(material).data["unidades_disponibles"], 0)

    def test_rechaza_sin_unidades_y_no_crea_prestamo(self):
        self._registrar()
        segundo = crear_usuario("segundo@unsa.edu.pe", "10000004")

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(dni_prestatario=segundo.dni)

        self.assertEqual(contexto.exception.status_code, 409)
        self.assertEqual(Prestamo.objects.count(), 1)

    def test_rechaza_tier_insuficiente_sin_cambiar_inventario(self):
        material = crear_material(
            codigo_material="EQ-002",
            tier_minimo_requerido="avanzado",
        )

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(material_id=material.id)

        self.assertIn("Tier", contexto.exception.mensaje)
        self.assertEqual(Prestamo.objects.count(), 0)
        material.refresh_from_db()
        self.assertEqual(material.estado, "disponible")

    def test_excepcion_directa_permite_material_superior_con_garantia(self):
        restringido = crear_usuario(
            "restringido-excepcion@unsa.edu.pe",
            "10000031",
            reputacion_puntaje=-100,
            reputacion_tier="restringido",
        )
        material = crear_material(
            codigo_material="EQ-EXC-01",
            tier_minimo_requerido="avanzado",
        )

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(
                dni_prestatario=restringido.dni,
                material_id=material.id,
                tiempo_prestamo_minutos=60,
                tiempo_prestamo_dias=None,
                es_excepcion=True,
            )
        self.assertEqual(contexto.exception.campo, "documento_identidad")

        with storage_garantias_temporal():
            prestamo = self._registrar(
                dni_prestatario=restringido.dni,
                material_id=material.id,
                tiempo_prestamo_minutos=60,
                tiempo_prestamo_dias=None,
                es_excepcion=True,
                documento_identidad=crear_pdf("dni-excepcion.pdf"),
                compromiso_responsabilidad=crear_pdf("compromiso-excepcion.pdf"),
            )

            self.assertTrue(prestamo.es_excepcion)
            self.assertTrue(prestamo.requiere_garantia)
            self.assertTrue(prestamo.garantia_completa)

    def test_excepcion_directa_permite_usuario_estandar_con_material_avanzado(self):
        estandar = crear_usuario(
            "estandar-excepcion@unsa.edu.pe",
            "10000033",
            reputacion_puntaje=50,
            reputacion_tier="estandar",
        )
        material = crear_material(
            codigo_material="EQ-EXC-04",
            tier_minimo_requerido="avanzado",
        )

        with storage_garantias_temporal():
            prestamo = self._registrar(
                dni_prestatario=estandar.dni,
                material_id=material.id,
                tiempo_prestamo_minutos=60,
                tiempo_prestamo_dias=None,
                es_excepcion=True,
                documento_identidad=crear_pdf("dni-estandar.pdf"),
                compromiso_responsabilidad=crear_pdf("compromiso-estandar.pdf"),
            )

        self.assertTrue(prestamo.es_excepcion)
        self.assertTrue(prestamo.garantia_completa)

    def test_excepcion_directa_rechaza_usuario_avanzado(self):
        avanzado = crear_usuario(
            "avanzado-excepcion@unsa.edu.pe",
            "10000034",
            reputacion_puntaje=300,
            reputacion_tier="avanzado",
        )
        material = crear_material(
            codigo_material="EQ-EXC-02",
            tier_minimo_requerido="avanzado",
        )

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(
                dni_prestatario=avanzado.dni,
                material_id=material.id,
                tiempo_prestamo_minutos=60,
                tiempo_prestamo_dias=None,
                es_excepcion=True,
            )

        self.assertEqual(contexto.exception.campo, "es_excepcion")
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_excepcion_directa_rechaza_material_accesible_para_restringido(self):
        restringido = crear_usuario(
            "restringido-accesible@unsa.edu.pe",
            "10000032",
            reputacion_puntaje=-100,
            reputacion_tier="restringido",
        )
        material = crear_material(
            codigo_material="EQ-EXC-03",
            tier_minimo_requerido="restringido",
        )

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(
                dni_prestatario=restringido.dni,
                material_id=material.id,
                es_excepcion=True,
            )

        self.assertEqual(contexto.exception.campo, "es_excepcion")
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_rechaza_usuario_suspendido(self):
        self.prestatario.estado = "suspendido"
        self.prestatario.save(update_fields=["estado"])

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar()

        self.assertIn("habilitado", contexto.exception.mensaje)
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_exige_ambos_pdf_para_material_de_alto_valor(self):
        self.prestatario.reputacion_tier = "avanzado"
        self.prestatario.save(update_fields=["reputacion_tier"])
        material = crear_material(codigo_material="EQ-003", es_alto_valor=True)

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(material_id=material.id)
        self.assertEqual(contexto.exception.campo, "documento_identidad")
        self.assertEqual(Prestamo.objects.count(), 0)

        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(
                material_id=material.id,
                documento_identidad=crear_pdf("dni-original.pdf"),
            )
        self.assertEqual(contexto.exception.campo, "compromiso_responsabilidad")
        self.assertEqual(Prestamo.objects.count(), 0)

        with storage_garantias_temporal():
            prestamo = self._registrar(
                material_id=material.id,
                documento_identidad=crear_pdf("dni-original.pdf"),
                compromiso_responsabilidad=crear_pdf("carta-original.pdf"),
            )
            garantia = prestamo.garantia

            self.assertEqual(garantia.estado, "registrada")
            self.assertIsNotNone(garantia.fecha_registro)
            self.assertTrue(prestamo.garantia_completa)
            self.assertNotIn("original", garantia.documento_identidad.name)
            self.assertNotIn("original", garantia.compromiso_responsabilidad.name)

    def test_rechaza_archivos_de_garantia_para_material_que_no_los_requiere(self):
        with self.assertRaises(PrestamoError) as contexto:
            self._registrar(documento_identidad=crear_pdf("dni.pdf"))

        self.assertEqual(contexto.exception.campo, "documento_identidad")
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_si_falla_el_registro_de_garantia_no_quedan_archivos_ni_prestamo(self):
        self.prestatario.reputacion_tier = "avanzado"
        self.prestatario.save(update_fields=["reputacion_tier"])
        material = crear_material(codigo_material="EQ-004", es_alto_valor=True)
        guardar_garantia = Garantia.save

        def guardar_y_fallar(garantia, *args, **kwargs):
            guardar_garantia(garantia, *args, **kwargs)
            raise RuntimeError("Fallo simulado al guardar la garantía")

        with storage_garantias_temporal() as directorio:
            with patch.object(Garantia, "save", guardar_y_fallar):
                with self.assertRaises(RuntimeError):
                    self._registrar(
                        material_id=material.id,
                        documento_identidad=crear_pdf("dni.pdf"),
                        compromiso_responsabilidad=crear_pdf("carta.pdf"),
                    )

            self.assertEqual(Prestamo.objects.count(), 0)
            self.assertEqual(Garantia.objects.count(), 0)
            self.assertEqual(list(Path(directorio).rglob("*.pdf")), [])

    def test_rechaza_material_en_mantenimiento_o_reservado(self):
        for estado in ("en_mantenimiento", "reservado"):
            with self.subTest(estado=estado):
                material = crear_material(
                    nombre=f"Material {estado}",
                    codigo_material=f"EQ-{estado}",
                    estado=estado,
                )
                with self.assertRaises(PrestamoError) as contexto:
                    self._registrar(material_id=material.id)
                self.assertEqual(contexto.exception.status_code, 409)

    def test_rechaza_duracion_o_checklist_invalidos(self):
        with self.assertRaises(PrestamoError):
            self._registrar(tiempo_prestamo_dias=0)
        with self.assertRaises(PrestamoError):
            self._registrar(checklist_inicial=[])
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_expone_contrato_de_prestamos_activos_para_usuarios(self):
        self.assertFalse(usuario_tiene_prestamos_activos(self.prestatario.id))
        prestamo = self._registrar()
        self.assertTrue(usuario_tiene_prestamos_activos(self.prestatario.id))

        prestamo.estado = "devuelto"
        prestamo.save(update_fields=["estado"])

        self.assertFalse(usuario_tiene_prestamos_activos(self.prestatario.id))


class RegistrarPrestamoConcurrenciaTestCase(TransactionTestCase):
    """Comprueba que dos transacciones no entreguen una misma instancia."""

    def setUp(self):
        Rol.objects.get_or_create(nombre="gestor")
        Rol.objects.get_or_create(nombre="prestatario")

    def test_dos_registros_concurrentes_no_comparten_instancia(self):
        gestor = crear_usuario("gestor-concurrencia@unsa.edu.pe", "10000020", rol="gestor")
        prestatarios = [
            crear_usuario("concurrencia1@unsa.edu.pe", "10000021"),
            crear_usuario("concurrencia2@unsa.edu.pe", "10000022"),
        ]
        material = crear_material(codigo_material="EQ-CONCURRENCIA")
        instancia_id = material.instancias.get().id
        barrera = Barrier(2)
        ahora_laborable = timezone.localtime(timezone.now()).replace(
            hour=10, minute=0, second=0, microsecond=0
        )

        def registrar(dni):
            close_old_connections()
            try:
                barrera.wait(timeout=10)
                prestamo = registrar_prestamo_real(
                    dni_prestatario=dni,
                    material_id=material.id,
                    instancia_id=instancia_id,
                    tiempo_prestamo_dias=3,
                    checklist_inicial=CHECKLIST,
                    fotos_checklist=[crear_foto_checklist() for _ in CHECKLIST],
                    registrado_por=gestor,
                )
                return ("registrado", prestamo.id)
            except PrestamoError as error:
                return ("rechazado", error.status_code)
            finally:
                close_old_connections()

        with (
            patch(
                "apps.prestamos.services.timezone.now",
                return_value=ahora_laborable,
            ),
            patch.object(
                FotoChecklist._meta.get_field("imagen"),
                "storage",
                _ALMACENAMIENTO_FOTOS_TEST,
            ),
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                resultados = list(
                    executor.map(registrar, [usuario.dni for usuario in prestatarios])
                )

        self.assertEqual(sum(resultado[0] == "registrado" for resultado in resultados), 1)
        self.assertEqual(resultados.count(("rechazado", 409)), 1)
        self.assertEqual(Prestamo.objects.count(), 1)
        self.assertEqual(material.instancias.filter(estado="prestado").count(), 1)

    def test_dos_registros_concurrentes_mismo_usuario_mismo_material_solo_permiten_uno(self):
        gestor = crear_usuario("gestor-conc-mat@unsa.edu.pe", "10000023", rol="gestor")
        prestatario = crear_usuario("conc-mismo-mat@unsa.edu.pe", "10000024")
        material = crear_material(codigo_material="EQ-CONC-MAT", stock=2)
        instancias_ids = list(
            material.instancias.order_by("codigo_ejemplar").values_list("id", flat=True)
        )
        barrera = Barrier(2)
        ahora_laborable = _proxima_entrega_en_horario()

        def registrar(instancia_id):
            close_old_connections()
            try:
                barrera.wait(timeout=10)
                prestamo = registrar_prestamo_real(
                    dni_prestatario=prestatario.dni,
                    material_id=material.id,
                    instancia_id=instancia_id,
                    tiempo_prestamo_dias=1,
                    checklist_inicial=CHECKLIST,
                    fotos_checklist=[crear_foto_checklist() for _ in CHECKLIST],
                    registrado_por=gestor,
                )
                return ("registrado", prestamo.id)
            except PrestamoError as error:
                return ("rechazado", error.status_code, error.campo)
            finally:
                close_old_connections()

        with (
            patch(
                "apps.prestamos.services.timezone.now",
                return_value=ahora_laborable,
            ),
            patch.object(
                FotoChecklist._meta.get_field("imagen"),
                "storage",
                _ALMACENAMIENTO_FOTOS_TEST,
            ),
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                resultados = list(executor.map(registrar, instancias_ids))

        self.assertEqual(sum(resultado[0] == "registrado" for resultado in resultados), 1)
        self.assertEqual(resultados.count(("rechazado", 409, "material_id")), 1)
        self.assertEqual(Prestamo.objects.count(), 1)
        self.assertEqual(material.instancias.filter(estado="prestado").count(), 1)
        self.assertEqual(material.instancias.filter(estado="disponible").count(), 1)


class ConsultarPrestamosServiceTestCase(TestCase):
    def setUp(self):
        self.gestor = crear_usuario("gestor-consulta@unsa.edu.pe", "10000101", rol="gestor")
        self.prestatario = crear_usuario("consulta@unsa.edu.pe", "10000102")
        self.otro_prestatario = crear_usuario("otro-consulta@unsa.edu.pe", "10000103")

    def _registrar(self, prestatario, codigo):
        material = crear_material(codigo_material=codigo)
        return registrar_prestamo(
            dni_prestatario=prestatario.dni,
            material_id=material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )

    def test_lista_vacia_y_aisla_por_usuario(self):
        self.assertEqual(list(consultar_prestamos_usuario(self.prestatario.id)), [])
        propio = self._registrar(self.prestatario, "CONS-001")
        self._registrar(self.otro_prestatario, "CONS-002")

        resultado = list(consultar_prestamos_usuario(self.prestatario.id))

        self.assertEqual([prestamo.id for prestamo in resultado], [propio.id])

    def test_deriva_vencido_sin_mutar_estado_y_ordena_vencidos_primero(self):
        ahora = timezone.now()
        vencido_antiguo = self._registrar(self.prestatario, "CONS-011")
        vencido_reciente = self._registrar(self.prestatario, "CONS-012")
        activo = self._registrar(self.prestatario, "CONS-013")
        vencido_antiguo.fecha_entrega = ahora - timedelta(days=30)
        vencido_antiguo.fecha_limite = ahora - timedelta(days=23)
        vencido_antiguo.save(update_fields=["fecha_entrega", "fecha_limite"])
        vencido_reciente.fecha_entrega = ahora - timedelta(days=10)
        vencido_reciente.fecha_limite = ahora - timedelta(days=3)
        vencido_reciente.save(update_fields=["fecha_entrega", "fecha_limite"])
        activo.fecha_entrega = ahora - timedelta(days=1)
        activo.fecha_limite = ahora + timedelta(days=6)
        activo.save(update_fields=["fecha_entrega", "fecha_limite"])

        resultado = list(consultar_prestamos_usuario(self.prestatario.id, ahora=ahora))

        self.assertEqual(
            [prestamo.id for prestamo in resultado],
            [vencido_antiguo.id, vencido_reciente.id, activo.id],
        )
        self.assertEqual(
            [prestamo.estado_consulta for prestamo in resultado],
            ["vencido", "vencido", "activo"],
        )
        vencido_antiguo.refresh_from_db()
        self.assertEqual(vencido_antiguo.estado, "activo")


class HistorialPrestamosServiceTestCase(TestCase):
    def setUp(self):
        self.gestor = crear_usuario("gestor-historial@unsa.edu.pe", "10000201", rol="gestor")
        self.prestatario = crear_usuario("historial@unsa.edu.pe", "10000202")
        self.otro_prestatario = crear_usuario("otro-historial@unsa.edu.pe", "10000203")

    def _registrar(self, prestatario, codigo):
        material = crear_material(codigo_material=codigo)
        return registrar_prestamo(
            dni_prestatario=prestatario.dni,
            material_id=material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )

    def test_lista_vacia_y_consulta_prestamos_de_todos_los_usuarios(self):
        self.assertEqual(list(consultar_historial_prestamos()), [])
        primero = self._registrar(self.prestatario, "HIST-001")
        segundo = self._registrar(self.otro_prestatario, "HIST-002")

        resultado = list(consultar_historial_prestamos())

        self.assertCountEqual(
            [(prestamo.id, prestamo.usuario_id) for prestamo in resultado],
            [(primero.id, self.prestatario.id), (segundo.id, self.otro_prestatario.id)],
        )

    def test_deriva_vencido_y_ordena_sin_mutar_estado_persistido(self):
        ahora = timezone.now()
        vencido_antiguo = self._registrar(self.prestatario, "HIST-011")
        vencido_reciente = self._registrar(self.otro_prestatario, "HIST-012")
        activo = self._registrar(self.prestatario, "HIST-013")
        devuelto = self._registrar(self.otro_prestatario, "HIST-014")
        vencido_antiguo.fecha_entrega = ahora - timedelta(days=30)
        vencido_antiguo.fecha_limite = ahora - timedelta(days=23)
        vencido_antiguo.save(update_fields=["fecha_entrega", "fecha_limite"])
        vencido_reciente.fecha_entrega = ahora - timedelta(days=10)
        vencido_reciente.fecha_limite = ahora - timedelta(days=3)
        vencido_reciente.save(update_fields=["fecha_entrega", "fecha_limite"])
        activo.fecha_entrega = ahora - timedelta(days=1)
        activo.fecha_limite = ahora + timedelta(days=6)
        activo.save(update_fields=["fecha_entrega", "fecha_limite"])
        devuelto.estado = "devuelto"
        devuelto.fecha_entrega = ahora - timedelta(days=5)
        devuelto.save(update_fields=["estado", "fecha_entrega"])

        resultado = list(consultar_historial_prestamos(ahora=ahora))

        self.assertEqual(
            [prestamo.id for prestamo in resultado],
            [vencido_antiguo.id, vencido_reciente.id, activo.id, devuelto.id],
        )
        self.assertEqual(
            [prestamo.estado_consulta for prestamo in resultado],
            ["vencido", "vencido", "activo", "devuelto"],
        )
        vencido_antiguo.refresh_from_db()
        self.assertEqual(vencido_antiguo.estado, "activo")


class MisPrestamosAPITestCase(APITestCase):
    URL = "/api/prestamos/mis-prestamos/"
    CAMPOS_PUBLICOS = {
        "id",
        "material_id",
        "material_nombre",
        "material_codigo",
        "codigo_ejemplar",
        "fecha_entrega",
        "fecha_limite",
        "fecha_devolucion",
        "tiempo_prestamo_minutos",
        "tiempo_prestamo_dias",
        "estado",
        "es_excepcion",
        "balance_puntos",
    }

    def setUp(self):
        self.prestatario = crear_usuario("mis-prestamos@unsa.edu.pe", "20000101")
        self.otro_prestatario = crear_usuario("otro-mis-prestamos@unsa.edu.pe", "20000102")
        self.gestor = crear_usuario("gestor-mis-prestamos@unsa.edu.pe", "20000103", rol="gestor")
        self.administrador = crear_usuario(
            "admin-mis-prestamos@unsa.edu.pe",
            "20000104",
            rol="administrador",
        )
        self.registrado_por = self.gestor

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def _crear_prestamo(self, usuario, codigo):
        material = crear_material(codigo_material=codigo)
        return registrar_prestamo(
            dni_prestatario=usuario.dni,
            material_id=material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.registrado_por,
        )

    def test_get_sin_sesion_responde_403(self):
        respuesta = self.client.get(self.URL)

        self.assertEqual(respuesta.status_code, 403)

    def test_get_solo_permite_rol_prestatario(self):
        for usuario in (self.gestor, self.administrador):
            with self.subTest(rol=usuario.rol.nombre):
                self._iniciar_sesion(usuario)
                respuesta = self.client.get(self.URL)
                self.assertEqual(respuesta.status_code, 403)

    def test_get_devuelve_solo_prestamos_propios_y_campos_publicos(self):
        self._crear_prestamo(self.prestatario, "MIS-001")
        self._crear_prestamo(self.otro_prestatario, "MIS-002")
        self._iniciar_sesion(self.prestatario)

        respuesta = self.client.get(self.URL)

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(len(datos), 1)
        self.assertEqual(set(datos[0]), self.CAMPOS_PUBLICOS)
        self.assertEqual(datos[0]["material_codigo"], "MIS-001")
        self.assertEqual(datos[0]["codigo_ejemplar"], "MIS-001-01")
        self.assertEqual(datos[0]["estado"], "activo")

    def test_get_sin_prestamos_devuelve_lista_vacia(self):
        self._iniciar_sesion(self.prestatario)

        respuesta = self.client.get(self.URL)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), [])

    def test_get_expone_vencido_derivado_sin_mutar_estado(self):
        prestamo = self._crear_prestamo(self.prestatario, "MIS-003")
        prestamo.fecha_limite = timezone.now() - timedelta(days=1)
        prestamo.save(update_fields=["fecha_limite"])
        self._iniciar_sesion(self.prestatario)

        respuesta = self.client.get(self.URL)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()[0]["estado"], "vencido")
        prestamo.refresh_from_db()
        self.assertEqual(prestamo.estado, "activo")


class HistorialPrestamosAPITestCase(APITestCase):
    URL = "/api/prestamos/historial/"
    URL_DETALLE = "/api/prestamos/{prestamo_id}/historial/"
    CAMPOS_HISTORIAL = {
        "id",
        "prestatario_nombre",
        "entregado_por",
        "recibido_por",
        "material_id",
        "material_nombre",
        "material_codigo",
        "codigo_ejemplar",
        "fecha_entrega",
        "fecha_limite",
        "fecha_devolucion",
        "tiempo_prestamo_minutos",
        "tiempo_prestamo_dias",
        "estado",
        "es_excepcion",
        "balance_puntos",
        "material_snapshot",
        "instancia_snapshot",
    }

    def setUp(self):
        self.gestor = crear_usuario("gestor-historial-api@unsa.edu.pe", "20000201", rol="gestor")
        self.administrador = crear_usuario(
            "admin-historial-api@unsa.edu.pe", "20000202", rol="administrador"
        )
        self.prestatario = crear_usuario("prestatario-historial-api@unsa.edu.pe", "20000203")
        self.otro_prestatario = crear_usuario("otro-historial-api@unsa.edu.pe", "20000204")

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def _crear_prestamo(self, usuario, codigo):
        material = crear_material(codigo_material=codigo)
        return registrar_prestamo(
            dni_prestatario=usuario.dni,
            material_id=material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )

    def test_get_sin_sesion_responde_403(self):
        respuesta = self.client.get(self.URL)

        self.assertEqual(respuesta.status_code, 403)

    def test_get_solo_permite_administrador_y_gestor(self):
        for usuario in (self.gestor, self.administrador):
            with self.subTest(rol=usuario.rol.nombre):
                self._iniciar_sesion(usuario)
                respuesta = self.client.get(self.URL)
                self.assertEqual(respuesta.status_code, 200)

        for usuario in (self.prestatario, self.otro_prestatario):
            with self.subTest(rol=usuario.rol.nombre):
                self._iniciar_sesion(usuario)
                respuesta = self.client.get(self.URL)
                self.assertEqual(respuesta.status_code, 403)

    def test_get_lista_global_paginada_y_sin_datos_privados(self):
        self._crear_prestamo(self.prestatario, "HIST-API-001")
        self._crear_prestamo(self.otro_prestatario, "HIST-API-002")
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(self.URL, {"page_size": 1})

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["count"], 2)
        self.assertIsNotNone(datos["next"])
        self.assertEqual(len(datos["results"]), 1)
        prestamo = datos["results"][0]
        self.assertEqual(set(prestamo), self.CAMPOS_HISTORIAL)
        self.assertTrue(prestamo["codigo_ejemplar"])
        self.assertIn(prestamo["prestatario_nombre"], {
            f"{self.prestatario.nombre} {self.prestatario.apellido}",
            f"{self.otro_prestatario.nombre} {self.otro_prestatario.apellido}",
        })
        self.assertNotIn("dni", prestamo)
        self.assertNotIn("email", prestamo)
        self.assertNotIn("checklist_inicial", prestamo)

        segunda_pagina = self.client.get(self.URL, {"page_size": 1, "page": 2})
        self.assertEqual(segunda_pagina.status_code, 200)
        self.assertNotEqual(
            prestamo["id"],
            segunda_pagina.json()["results"][0]["id"],
        )

    def test_get_filtra_estado_visible_y_rechaza_estado_invalido(self):
        vencido = self._crear_prestamo(self.prestatario, "HIST-API-011")
        self._crear_prestamo(self.otro_prestatario, "HIST-API-012")
        vencido.fecha_limite = timezone.now() - timedelta(days=1)
        vencido.save(update_fields=["fecha_limite"])
        self._iniciar_sesion(self.administrador)

        respuesta = self.client.get(self.URL, {"estado": "vencido"})

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["count"], 1)
        self.assertEqual(respuesta.json()["results"][0]["estado"], "vencido")
        vencido.refresh_from_db()
        self.assertEqual(vencido.estado, "activo")

        devolubles = self.client.get(self.URL, {"estado": "devoluble"})
        self.assertEqual(devolubles.status_code, 200)
        self.assertEqual(devolubles.json()["count"], 2)
        self.assertEqual(
            [item["estado"] for item in devolubles.json()["results"]],
            ["vencido", "activo"],
        )

        invalida = self.client.get(self.URL, {"estado": "inexistente"})
        self.assertEqual(invalida.status_code, 400)

    def test_get_filtra_por_dni_completo_y_combina_con_estado(self):
        prestamo_buscado = self._crear_prestamo(self.prestatario, "HIST-DNI-001")
        self._crear_prestamo(self.prestatario, "HIST-DNI-002")
        self._crear_prestamo(self.otro_prestatario, "HIST-DNI-003")
        prestamo_buscado.estado = "devuelto"
        prestamo_buscado.save(update_fields=["estado"])
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(self.URL, {"dni": self.prestatario.dni})

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["count"], 2)
        self.assertTrue(all(
            prestamo["prestatario_nombre"]
            == f"{self.prestatario.nombre} {self.prestatario.apellido}"
            for prestamo in datos["results"]
        ))

        filtrado = self.client.get(
            self.URL,
            {"dni": self.prestatario.dni, "estado": "devuelto"},
        )
        self.assertEqual(filtrado.status_code, 200)
        self.assertEqual(filtrado.json()["count"], 1)
        self.assertEqual(filtrado.json()["results"][0]["id"], prestamo_buscado.id)

    def test_get_rechaza_dni_incompleto_o_no_numerico(self):
        self._iniciar_sesion(self.gestor)

        for dni in ("123", "abcdefgh", "123456789"):
            with self.subTest(dni=dni):
                respuesta = self.client.get(self.URL, {"dni": dni})
                self.assertEqual(respuesta.status_code, 400)
                self.assertIn("dni", respuesta.json())

    def test_detalle_expone_ficha_individual_checklist_y_estado_visible(self):
        material = crear_material(
            codigo_material="HIST-DETALLE-001",
            marca="Marca de prueba",
            modelo="Modelo de prueba",
            descripcion="Ficha técnica del préstamo",
        )
        instancia = material.instancias.first()
        instancia.numero_serie = "SERIE-DETALLE"
        instancia.color = "Azul"
        instancia.observaciones = "Sin accesorios adicionales"
        instancia.ubicacion = "Estante A"
        instancia.save(
            update_fields=[
                "numero_serie",
                "color",
                "observaciones",
                "ubicacion",
            ]
        )
        prestamo = registrar_prestamo(
            dni_prestatario=self.prestatario.dni,
            material_id=material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )
        self._iniciar_sesion(self.prestatario)

        respuesta = self.client.get(self.URL_DETALLE.format(prestamo_id=prestamo.id))

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["prestatario_dni"], self.prestatario.dni)
        self.assertEqual(datos["material"]["marca"], "Marca de prueba")
        self.assertEqual(datos["material"]["modelo"], "Modelo de prueba")
        self.assertEqual(datos["material"]["descripcion"], "Ficha técnica del préstamo")
        self.assertEqual(datos["material"]["estado"], prestamo.material.estado)
        self.assertNotIn("estado_fisico", datos["material"])
        self.assertEqual(datos["instancia"]["codigo_ejemplar"], instancia.codigo_ejemplar)
        self.assertEqual(datos["instancia"]["numero_serie"], "SERIE-DETALLE")
        self.assertEqual(datos["instancia"]["observaciones"], "Sin accesorios adicionales")
        self.assertNotIn("estado_fisico", datos["instancia"])
        self.assertEqual(datos["instancia"]["color"], "Azul")
        self.assertEqual(datos["instancia"]["ubicacion"], "Estante A")
        self.assertEqual(datos["instancia"]["observaciones"], "Sin accesorios adicionales")
        self.assertEqual(
            [
                {"elemento": "Carcasa", "observacion": "", "foto_url": datos["checklist_inicial"][0]["foto_url"]},
                {"elemento": "Cable", "observacion": "", "foto_url": datos["checklist_inicial"][1]["foto_url"]},
            ],
            datos["checklist_inicial"],
        )
        self.assertTrue(all(item["foto_url"] for item in datos["checklist_inicial"]))
        self.assertTrue(all("condicion" not in item for item in datos["checklist_inicial"]))
        self.assertEqual(FotoChecklist.objects.filter(prestamo_id=datos["id"]).count(), 2)
        self.assertEqual(datos["estado"], "activo")
        self.assertIsNone(datos["fecha_devolucion"])

    def test_detalle_expone_fecha_de_devolucion_del_prestamo_devuelto(self):
        prestamo = self._crear_prestamo(self.prestatario, "HIST-DETALLE-FECHA")
        devolucion = registrar_devolucion(
            prestamo_id=prestamo.id,
            checklist_devolucion=[
                {"elemento": "Carcasa", "estado": "sin_cambios", "observacion": ""},
                {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
            ],
            realizado_por=self.gestor,
        )
        self._iniciar_sesion(self.prestatario)

        respuesta = self.client.get(self.URL_DETALLE.format(prestamo_id=prestamo.id))

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["estado"], "devuelto")
        self.assertEqual(
            parse_datetime(datos["fecha_devolucion"]),
            devolucion.fecha_devolucion,
        )

    def test_detalle_historial_mantiene_datos_inmutables_tras_modificar_instancia_posteriormente(self):
        prestamo = self._crear_prestamo(self.prestatario, "HIST-INMUTABLE-001")
        instancia = prestamo.instancia
        obs_originales = instancia.observaciones

        # Modificar las observaciones y el color de la instancia en inventario después del préstamo
        instancia.observaciones = "NUEVAS OBSERVACIONES DE INVENTARIO POST-PRESTAMO"
        instancia.color = "Dorado Nuevo"
        instancia.save(update_fields=["observaciones", "color"])

        self._iniciar_sesion(self.gestor)
        respuesta = self.client.get(self.URL_DETALLE.format(prestamo_id=prestamo.id))

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        # El detalle histórico debe mantener las observaciones y datos del momento del préstamo (snapshot)
        self.assertEqual(datos["instancia"]["observaciones"], obs_originales)
        self.assertNotEqual(datos["instancia"]["observaciones"], "NUEVAS OBSERVACIONES DE INVENTARIO POST-PRESTAMO")

    def test_detalle_permite_gestion_y_rechaza_a_otro_prestatario(self):
        prestamo = self._crear_prestamo(self.prestatario, "HIST-DETALLE-002")
        url = self.URL_DETALLE.format(prestamo_id=prestamo.id)

        for usuario in (self.gestor, self.administrador):
            with self.subTest(rol=usuario.rol.nombre):
                self._iniciar_sesion(usuario)
                self.assertEqual(self.client.get(url).status_code, 200)

        self._iniciar_sesion(self.otro_prestatario)
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 403)

    def test_detalle_inexistente_responde_404_a_gestion(self):
        self._iniciar_sesion(self.administrador)

        respuesta = self.client.get(self.URL_DETALLE.format(prestamo_id=999999))

        self.assertEqual(respuesta.status_code, 404)

    def test_historial_y_detalle_exponen_entregado_por_y_recibido_por(self):
        prestamo = self._crear_prestamo(self.prestatario, "HIST-ACTORES-001")
        self._iniciar_sesion(self.gestor)

        detalle_activo = self.client.get(self.URL_DETALLE.format(prestamo_id=prestamo.id))
        self.assertEqual(detalle_activo.status_code, 200)
        datos_activo = detalle_activo.json()
        self.assertEqual(
            datos_activo["entregado_por"],
            {
                "nombre": f"{self.gestor.nombre} {self.gestor.apellido}".strip(),
                "dni": self.gestor.dni,
                "rol": "gestor",
                "rol_display": "Gestor de Almacén",
            },
        )
        self.assertIsNone(datos_activo["recibido_por"])

        registrar_devolucion(
            prestamo_id=prestamo.id,
            checklist_devolucion=[
                {"elemento": "Carcasa", "estado": "sin_cambios", "observacion": ""},
                {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
            ],
            realizado_por=self.administrador,
        )

        detalle_devuelto = self.client.get(self.URL_DETALLE.format(prestamo_id=prestamo.id))
        self.assertEqual(detalle_devuelto.status_code, 200)
        datos_devuelto = detalle_devuelto.json()
        self.assertEqual(
            datos_devuelto["recibido_por"],
            {
                "nombre": f"{self.administrador.nombre} {self.administrador.apellido}".strip(),
                "dni": self.administrador.dni,
                "rol": "administrador",
                "rol_display": "Administrador",
            },
        )

        listado = self.client.get(self.URL)
        self.assertEqual(listado.status_code, 200)
        fila = next(item for item in listado.json()["results"] if item["id"] == prestamo.id)
        self.assertEqual(fila["entregado_por"]["dni"], self.gestor.dni)
        self.assertEqual(fila["recibido_por"]["dni"], self.administrador.dni)

    def test_historial_filtra_por_nombre_y_apellido_de_prestatario(self):
        self.prestatario.nombre = "Valeria"
        self.prestatario.apellido = "Caceres"
        self.prestatario.save(update_fields=["nombre", "apellido"])
        self.otro_prestatario.nombre = "Diego"
        self.otro_prestatario.apellido = "Paredes"
        self.otro_prestatario.save(update_fields=["nombre", "apellido"])

        prestamo_valeria = self._crear_prestamo(self.prestatario, "HIST-NOMBRE-001")
        self._crear_prestamo(self.otro_prestatario, "HIST-NOMBRE-002")
        self._iniciar_sesion(self.gestor)

        for consulta in ("valeria", "caceres", "valeria caceres", "CACERES val"):
            with self.subTest(consulta=consulta):
                respuesta = self.client.get(self.URL, {"nombre": consulta})
                self.assertEqual(respuesta.status_code, 200)
                ids = [item["id"] for item in respuesta.json()["results"]]
                self.assertEqual(ids, [prestamo_valeria.id])

        sin_coincidencia = self.client.get(self.URL, {"nombre": "Inexistente"})
        self.assertEqual(sin_coincidencia.status_code, 200)
        self.assertEqual(sin_coincidencia.json()["count"], 0)


class HistorialMaterialAPITestCase(APITestCase):
    URL = "/api/materiales/{material_id}/historial/"

    def setUp(self):
        self.gestor = crear_usuario("gestor-material-hist@unsa.edu.pe", "25000001", rol="gestor")
        self.administrador = crear_usuario(
            "admin-material-hist@unsa.edu.pe", "25000002", rol="administrador"
        )
        self.prestatario = crear_usuario("prestatario-material-hist@unsa.edu.pe", "25000003")

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def _crear_prestamo(self, material, fecha_entrega, instancia=None):
        return Prestamo.objects.create(
            usuario=self.prestatario,
            material=material,
            instancia=instancia or material.instancias.first(),
            registrado_por=self.gestor,
            fecha_entrega=fecha_entrega,
            fecha_limite=fecha_entrega + timedelta(days=3),
        )

    def _devolver(self, prestamo, fecha_devolucion, hay_dano=False):
        prestamo.estado = "devuelto"
        prestamo.save(update_fields=["estado"])
        return Devolucion.objects.create(
            prestamo=prestamo,
            realizado_por=self.gestor,
            fecha_devolucion=fecha_devolucion,
            resultado={"hay_dano": hay_dano},
        )

    def test_historial_filtra_material_y_periodo_y_calcula_resumen(self):
        material = crear_material(codigo_material="MATERIAL-HIST-001")
        otro_material = crear_material(codigo_material="MATERIAL-HIST-002")
        otra_instancia = InstanciaMaterial.objects.create(
            material=material,
            codigo_ejemplar="MATERIAL-HIST-001-2",
        )
        hoy = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
        entrega_a_tiempo = hoy - timedelta(days=10)
        entrega_tardia_danada = hoy - timedelta(days=7)
        entrega_pendiente = hoy - timedelta(days=5)

        prestamo_a_tiempo = self._crear_prestamo(material, entrega_a_tiempo)
        self._devolver(prestamo_a_tiempo, prestamo_a_tiempo.fecha_limite)

        prestamo_danado = self._crear_prestamo(material, entrega_tardia_danada)
        self._devolver(
            prestamo_danado,
            prestamo_danado.fecha_limite + timedelta(days=1),
            hay_dano=True,
        )

        prestamo_pendiente = self._crear_prestamo(material, entrega_pendiente)
        prestamo_otra_instancia = self._crear_prestamo(
            material,
            entrega_a_tiempo,
            instancia=otra_instancia,
        )
        self._crear_prestamo(material, hoy - timedelta(days=15))
        self._crear_prestamo(otro_material, entrega_a_tiempo)
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(
            self.URL.format(material_id=material.id),
            {
                "instancia_id": material.instancias.first().id,
                "desde": entrega_a_tiempo.date().isoformat(),
                "hasta": entrega_pendiente.date().isoformat(),
            },
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["count"], 3)
        self.assertEqual(
            {prestamo["id"] for prestamo in datos["results"]},
            {prestamo_a_tiempo.id, prestamo_danado.id, prestamo_pendiente.id},
        )
        self.assertNotIn(
            prestamo_otra_instancia.id,
            {prestamo["id"] for prestamo in datos["results"]},
        )
        resultados = {prestamo["id"]: prestamo for prestamo in datos["results"]}
        self.assertEqual(resultados[prestamo_a_tiempo.id]["resultado"], "a_tiempo")
        self.assertEqual(resultados[prestamo_danado.id]["resultado"], "danado")
        self.assertEqual(resultados[prestamo_pendiente.id]["resultado"], "pendiente")
        self.assertEqual(
            resultados[prestamo_a_tiempo.id]["prestatario"],
            f"{self.prestatario.nombre} {self.prestatario.apellido}",
        )
        self.assertEqual(datos["resumen"], {
            "total_prestamos": 3,
            "total_devoluciones": 2,
            "porcentaje_a_tiempo": 50.0,
            "porcentaje_tardias": 50.0,
        })

        historial_general = self.client.get(
            self.URL.format(material_id=material.id),
            {
                "desde": entrega_a_tiempo.date().isoformat(),
                "hasta": entrega_pendiente.date().isoformat(),
            },
        )
        self.assertEqual(historial_general.status_code, 200)
        datos_generales = historial_general.json()
        self.assertEqual(datos_generales["count"], 4)
        self.assertEqual(datos_generales["results"][0]["id"], prestamo_pendiente.id)
        self.assertIn(
            prestamo_otra_instancia.id,
            {prestamo["id"] for prestamo in datos_generales["results"]},
        )
        self.assertIn("codigo_ejemplar", datos_generales["results"][0])

    def test_historial_vacio_devuelve_estadisticas_en_cero(self):
        material = crear_material(codigo_material="MATERIAL-HIST-VACIO")
        self._iniciar_sesion(self.administrador)

        respuesta = self.client.get(
            self.URL.format(material_id=material.id),
            {"instancia_id": material.instancias.first().id},
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["count"], 0)
        self.assertEqual(datos["results"], [])
        self.assertEqual(datos["resumen"], {
            "total_prestamos": 0,
            "total_devoluciones": 0,
            "porcentaje_a_tiempo": 0,
            "porcentaje_tardias": 0,
        })

    def test_requiere_sesion_de_gestor_o_administrador(self):
        material = crear_material(codigo_material="MATERIAL-HIST-PERMISO")
        url = self.URL.format(material_id=material.id)
        parametros = {"instancia_id": material.instancias.first().id}

        self.assertEqual(self.client.get(url, parametros).status_code, 403)

        self._iniciar_sesion(self.prestatario)
        self.assertEqual(self.client.get(url, parametros).status_code, 403)

        self._iniciar_sesion(self.administrador)
        self.assertEqual(self.client.get(url, parametros).status_code, 200)

    def test_fechas_invalidas_y_material_inexistente_responden_error(self):
        material = crear_material(codigo_material="MATERIAL-HIST-VALIDACION")
        self._iniciar_sesion(self.gestor)
        url = self.URL.format(material_id=material.id)
        parametros = {"instancia_id": material.instancias.first().id}

        fechas_invertidas = self.client.get(
            url,
            {
                **parametros,
                "desde": (timezone.localdate() + timedelta(days=1)).isoformat(),
                "hasta": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(fechas_invertidas.status_code, 400)
        self.assertIn("desde", fechas_invertidas.json())

        fecha_invalida = self.client.get(
            url,
            {**parametros, "desde": "no-es-fecha"},
        )
        self.assertEqual(fecha_invalida.status_code, 400)

        historial_general = self.client.get(url)
        self.assertEqual(historial_general.status_code, 200)
        self.assertIn("resumen", historial_general.json())

        inexistente = self.client.get(
            self.URL.format(material_id=uuid4()),
            {"instancia_id": uuid4()},
        )
        self.assertEqual(inexistente.status_code, 404)

        otro_material = crear_material(codigo_material="MATERIAL-HIST-OTRO")
        instancia_de_otro_material = otro_material.instancias.first()
        ajena = self.client.get(
            url,
            {"instancia_id": instancia_de_otro_material.id},
        )
        self.assertEqual(ajena.status_code, 404)


class BuscarPrestatariosAPITestCase(APITestCase):
    URL = "/api/prestamos/prestatarios/"

    def setUp(self):
        self.gestor = crear_usuario("gestor-busqueda@unsa.edu.pe", "22000001", rol="gestor")
        self.administrador = crear_usuario(
            "admin-busqueda@unsa.edu.pe", "22000002", rol="administrador"
        )
        self.prestatario = crear_usuario("prestatario-busqueda@unsa.edu.pe", "12345678")

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def test_get_sugiere_por_prefijo_solo_prestatarios_activos_y_expone_datos_minimos(self):
        inactivo = crear_usuario(
            "inactivo-busqueda@unsa.edu.pe",
            "12349999",
            estado="inactivo",
        )
        otro_rol = crear_usuario(
            "gestor-prefijo-busqueda@unsa.edu.pe",
            "12340000",
            rol="gestor",
        )
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(self.URL, {"dni": "123"})

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(len(datos), 1)
        self.assertEqual(datos[0], {
            "dni": self.prestatario.dni,
            "nombre_completo": f"{self.prestatario.nombre} {self.prestatario.apellido}",
        })
        self.assertNotEqual(self.prestatario.id, inactivo.id)
        self.assertNotEqual(self.prestatario.id, otro_rol.id)

    def test_get_requiere_gestor_o_administrador(self):
        prestatario = crear_usuario("otro-prestatario-busqueda@unsa.edu.pe", "22000003")

        for usuario in (self.gestor, self.administrador):
            with self.subTest(rol=usuario.rol.nombre):
                self._iniciar_sesion(usuario)
                respuesta = self.client.get(self.URL, {"dni": "123"})
                self.assertEqual(respuesta.status_code, 200)

        self._iniciar_sesion(prestatario)
        respuesta = self.client.get(self.URL, {"dni": "123"})
        self.assertEqual(respuesta.status_code, 403)

    def test_get_valida_prefijo_y_devuelve_lista_vacia_si_no_hay_coincidencias(self):
        self._iniciar_sesion(self.gestor)

        for dni in ("12", "abcdefgh", "123456789"):
            with self.subTest(dni=dni):
                respuesta = self.client.get(self.URL, {"dni": dni})
                self.assertEqual(respuesta.status_code, 400)
                self.assertIn("dni", respuesta.json())

        sin_coincidencias = self.client.get(self.URL, {"dni": "999"})
        self.assertEqual(sin_coincidencias.status_code, 200)
        self.assertEqual(sin_coincidencias.json(), [])

    def test_get_limita_sugerencias_a_diez_ordenadas_por_dni(self):
        prestatarios = [
            crear_usuario(
                f"prestatario-limite-{indice}@unsa.edu.pe",
                f"98765{indice:03d}",
            )
            for indice in range(11)
        ]
        self._iniciar_sesion(self.administrador)

        respuesta = self.client.get(self.URL, {"dni": "987"})

        self.assertEqual(respuesta.status_code, 200)
        resultados = respuesta.json()
        self.assertEqual(len(resultados), 10)
        self.assertEqual(
            [resultado["dni"] for resultado in resultados],
            sorted(prestatario.dni for prestatario in prestatarios)[:10],
        )


class RegistrarPrestamoAPITestCase(APITestCase):
    URL = "/api/prestamos/"

    def setUp(self):
        ahora_base = timezone.localtime(timezone.now())
        lunes = ahora_base - timedelta(days=ahora_base.weekday())
        fecha_fija = lunes.replace(hour=10, minute=0, second=0, microsecond=0)
        parche_hora_laboral = patch(
            "apps.prestamos.services.timezone.now",
            return_value=fecha_fija,
        )
        parche_hora_laboral.start()
        self.addCleanup(parche_hora_laboral.stop)
        self.gestor = crear_usuario("gestor-api@unsa.edu.pe", "20000001", rol="gestor")
        self.prestatario = crear_usuario("prestatario-api@unsa.edu.pe", "20000002")
        self.material = crear_material(codigo_material="API-001")

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def _calcular_fecha_fin_valida(self, dias=2):
        inicio = timezone.localtime(timezone.now()).replace(hour=10, minute=0, second=0, microsecond=0)
        fecha = inicio + timedelta(minutes=dias * 1440 - 30)
        while fecha.weekday() not in (0, 1, 2, 3, 4):
            fecha -= timedelta(days=1)
        return fecha.isoformat()

    def _payload(self, **cambios):
        if "fecha_fin" in cambios:
            fecha_fin = cambios["fecha_fin"]
        elif "tiempo_prestamo_minutos" in cambios and isinstance(cambios["tiempo_prestamo_minutos"], (int, float)):
            fecha_fin = self._calcular_fecha_fin_valida(dias=1)
        elif "tiempo_prestamo_dias" in cambios and isinstance(cambios["tiempo_prestamo_dias"], (int, float)) and cambios["tiempo_prestamo_dias"] > 0:
            fecha_fin = self._calcular_fecha_fin_valida(dias=int(cambios["tiempo_prestamo_dias"]))
        else:
            fecha_fin = self._calcular_fecha_fin_valida(dias=3)
        datos = {
            "dni_prestatario": self.prestatario.dni,
            "material_id": str(self.material.id),
            "tiempo_prestamo_dias": 3,
            "fecha_fin": fecha_fin,
            "checklist_inicial": CHECKLIST,
        }
        datos.update(cambios)
        return datos

    def _payload_multipart(self, **cambios):
        datos = self._payload(**cambios)
        checklist = datos["checklist_inicial"]
        if isinstance(checklist, str):
            checklist = json.loads(checklist)
        datos["checklist_inicial"] = json.dumps(checklist)
        for indice in range(len(checklist)):
            datos[f"foto_checklist_{indice}"] = crear_foto_checklist()
        return datos

    def test_post_sin_sesion_responde_403(self):
        respuesta = self.client.post(self.URL, self._payload(), format="json")

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_como_prestatario_responde_403(self):
        self._iniciar_sesion(self.prestatario)

        respuesta = self.client.post(self.URL, self._payload(), format="json")

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_como_gestor_devuelve_201_y_datos_de_entrega(self):
        self._iniciar_sesion(self.gestor)
        instancia = self.material.instancias.get()

        with storage_garantias_temporal():
            respuesta = self.client.post(
                self.URL,
                self._payload_multipart(instancia_id=str(instancia.id)),
                format="multipart",
            )
            self.assertEqual(respuesta.status_code, 201, respuesta.content)
            datos = respuesta.json()
            self.assertEqual(datos["usuario_id"], self.prestatario.id)
            self.assertEqual(datos["usuario_nombre"], "Ana Torres")
            self.assertEqual(datos["estado"], "activo")
            self.assertEqual(datos["tiempo_prestamo_dias"], 3)
            self.assertEqual(datos["checklist_inicial"], CHECKLIST)
            self.assertEqual(datos["instancia_id"], str(instancia.id))
            self.assertEqual(datos["codigo_ejemplar"], instancia.codigo_ejemplar)
            self.assertFalse(datos["requiere_garantia"])
            self.assertEqual(Prestamo.objects.count(), 1)
            self.assertEqual(FotoChecklist.objects.filter(prestamo_id=datos["id"]).count(), 2)

            detalle = self.client.get(f"/api/prestamos/{datos['id']}/")
            self.assertEqual(detalle.status_code, 200, detalle.content)
            item = detalle.json()["checklist_inicial"][0]
            self.assertNotIn("condicion", item)
            self.assertTrue(item["foto_url"])
            foto = self.client.get(item["foto_url"])
            self.assertEqual(foto.status_code, 200)
            self.assertEqual(foto["Content-Type"], "image/png")

    def test_post_falla_si_falta_foto_de_un_elemento(self):
        self._iniciar_sesion(self.gestor)
        datos = self._payload_multipart()
        datos.pop("foto_checklist_1")

        respuesta = self.client.post(self.URL, datos, format="multipart")

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("1", respuesta.json()["fotos_checklist"])
        self.assertEqual(Prestamo.objects.count(), 0)
        self.assertEqual(FotoChecklist.objects.count(), 0)

    def test_post_falla_si_foto_no_es_una_imagen_real(self):
        self._iniciar_sesion(self.gestor)
        datos = self._payload_multipart()
        datos["foto_checklist_1"] = SimpleUploadedFile(
            "foto.png",
            b"Esto no es una imagen",
            content_type="image/png",
        )

        respuesta = self.client.post(self.URL, datos, format="multipart")

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("fotos_checklist", respuesta.json())
        self.assertEqual(Prestamo.objects.count(), 0)
        self.assertEqual(FotoChecklist.objects.count(), 0)

    def test_post_rechaza_duracion_menor_a_1_hora_o_mayor_al_maximo_del_material(self):
        self._iniciar_sesion(self.gestor)

        menor_minimo = self.client.post(
            self.URL,
            self._payload_multipart(tiempo_prestamo_minutos=59),
            format="multipart",
        )
        self.assertEqual(menor_minimo.status_code, 400)
        self.assertIn("tiempo_prestamo_minutos", menor_minimo.json())
        self.assertIn("1 h (60 min)", str(menor_minimo.json()["tiempo_prestamo_minutos"]))

        fuera_material = self.client.post(
            self.URL,
            self._payload_multipart(tiempo_prestamo_minutos=5000),
            format="multipart",
        )
        self.assertEqual(fuera_material.status_code, 400)
        self.assertIn("tiempo_prestamo_minutos", fuera_material.json())
        self.assertIn("3 días", str(fuera_material.json()["tiempo_prestamo_minutos"]))
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_permite_mas_de_8_horas_para_material_avanzado(self):
        avanzado = crear_usuario(
            "avanzado-api@unsa.edu.pe",
            "20000035",
            reputacion_puntaje=300,
            reputacion_tier="avanzado",
        )
        material = crear_material(
            codigo_material="API-AVANZADO-01",
            tier_minimo_requerido="avanzado",
            tiempo_maximo_prestamo=4320,
        )
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.post(
            self.URL,
            self._payload_multipart(
                dni_prestatario=avanzado.dni,
                material_id=str(material.id),
                instancia_id=str(material.instancias.get().id),
                tiempo_prestamo_minutos=481,
            ),
            format="multipart",
        )

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertEqual(respuesta.json()["tiempo_prestamo_minutos"], 481)
        self.assertEqual(Prestamo.objects.count(), 1)

    def test_post_rechaza_fecha_fin_en_sabado_o_domingo(self):
        self._iniciar_sesion(self.gestor)
        sabado = timezone.localtime(timezone.now()).replace(hour=14, minute=0, second=0, microsecond=0) + timedelta(days=1)
        while sabado.weekday() != 5:
            sabado += timedelta(days=1)

        respuesta = self.client.post(
            self.URL,
            self._payload_multipart(fecha_fin=sabado.isoformat()),
            format="multipart",
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("fecha_fin", respuesta.json())
        self.assertIn("laborable", str(respuesta.json()["fecha_fin"]))

    def test_post_rechaza_fecha_fin_fuera_de_horario_atencion(self):
        self._iniciar_sesion(self.gestor)
        lunes = timezone.localtime(timezone.now()).replace(hour=18, minute=30, second=0, microsecond=0) + timedelta(days=1)
        while lunes.weekday() != 0:
            lunes += timedelta(days=1)

        respuesta = self.client.post(
            self.URL,
            self._payload_multipart(fecha_fin=lunes.isoformat()),
            format="multipart",
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("fecha_fin", respuesta.json())
        self.assertIn("horario de devolución", str(respuesta.json()["fecha_fin"]))

    def test_post_multipart_registra_garantia_y_parsea_checklist_json(self):
        self._iniciar_sesion(self.gestor)
        self.prestatario.reputacion_tier = "avanzado"
        self.prestatario.save(update_fields=["reputacion_tier"])
        material = crear_material(
            codigo_material="API-ALTO-VALOR",
            es_alto_valor=True,
        )
        instancia = material.instancias.get()
        datos = self._payload(
            material_id=str(material.id),
            instancia_id=str(instancia.id),
            checklist_inicial=CHECKLIST,
            documento_identidad=crear_pdf("dni-original.pdf"),
            compromiso_responsabilidad=crear_pdf("carta-original.pdf"),
        )
        datos["checklist_inicial"] = json.dumps(datos["checklist_inicial"])
        datos.update({
            f"foto_checklist_{indice}": crear_foto_checklist()
            for indice in range(len(CHECKLIST))
        })

        with storage_garantias_temporal():
            respuesta = self.client.post(self.URL, datos, format="multipart")

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        datos_respuesta = respuesta.json()
        self.assertEqual(datos_respuesta["checklist_inicial"], CHECKLIST)
        self.assertTrue(datos_respuesta["garantia_completa"])
        self.assertTrue(datos_respuesta["garantia_documento_identidad_cargado"])
        self.assertTrue(datos_respuesta["garantia_compromiso_responsabilidad_cargado"])
        self.assertNotIn("documento_identidad", datos_respuesta)
        self.assertEqual(Prestamo.objects.count(), 1)

    def test_post_sin_pdf_rechaza_material_de_alto_valor(self):
        self._iniciar_sesion(self.gestor)
        self.prestatario.reputacion_tier = "avanzado"
        self.prestatario.save(update_fields=["reputacion_tier"])
        material = crear_material(
            codigo_material="API-ALTO-SIN-PDF",
            es_alto_valor=True,
        )

        respuesta = self.client.post(
            self.URL,
            self._payload_multipart(material_id=str(material.id)),
            format="multipart",
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("documento_identidad", respuesta.json())
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_omite_instancia_y_guarda_la_seleccion_automatica(self):
        self._iniciar_sesion(self.gestor)

        with storage_garantias_temporal():
            respuesta = self.client.post(
                self.URL,
                self._payload_multipart(),
                format="multipart",
            )

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        instancia = self.material.instancias.get()
        self.assertEqual(respuesta.json()["instancia_id"], str(instancia.id))
        self.assertEqual(instancia.estado, "prestado")

    def test_listado_inventario_devuelve_unidades_libres_actualizadas(self):
        material = crear_material(
            nombre="Cables HDMI",
            codigo_material="API-002",
            tipo="objeto",
            stock=2,
        )
        registrar_prestamo(
            dni_prestatario=self.prestatario.dni,
            material_id=material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )

        respuesta = self.client.get("/api/materiales/")

        self.assertEqual(respuesta.status_code, 200)
        cables = next(item for item in respuesta.json() if item["id"] == str(material.id))
        self.assertEqual(cables["stock"], 2)
        self.assertEqual(cables["unidades_disponibles"], 1)
        self.assertEqual(cables["estado"], "disponible")

    def test_post_como_administrador_devuelve_201(self):
        administrador = crear_usuario(
            "admin-api@unsa.edu.pe",
            "20000003",
            rol="administrador",
        )
        self._iniciar_sesion(administrador)
        instancia = self.material.instancias.get()

        with storage_garantias_temporal():
            respuesta = self.client.post(
                self.URL,
                self._payload_multipart(instancia_id=str(instancia.id)),
                format="multipart",
            )

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertEqual(Prestamo.objects.count(), 1)
        self.assertEqual(Prestamo.objects.get().registrado_por, administrador)

    def test_post_datos_invalidos_responde_400(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.post(
            self.URL,
            self._payload(tiempo_prestamo_dias=0, checklist_inicial=[]),
            format="json",
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("tiempo_prestamo_dias", respuesta.json())
        self.assertIn("checklist_inicial", respuesta.json())
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_rechaza_campos_no_autorizados(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.post(
            self.URL,
            self._payload_multipart(usuario_id=999, estado="devuelto"),
            format="multipart",
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("usuario_id", respuesta.json())
        self.assertIn("estado", respuesta.json())
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_rechaza_los_booleanos_obsoletos_de_garantia(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.post(
            self.URL,
            self._payload_multipart(garantia_documento_identidad_recibido=True),
            format="multipart",
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("garantia_documento_identidad_recibido", respuesta.json())
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_dni_inexistente_responde_404(self):
        self._iniciar_sesion(self.gestor)

        with storage_garantias_temporal():
            respuesta = self.client.post(
                self.URL,
                self._payload_multipart(dni_prestatario="29999999"),
                format="multipart",
            )

        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_requiere_token_csrf_con_sesion(self):
        gestor = self.gestor
        cliente = APIClient(enforce_csrf_checks=True)
        sesion = cliente.session
        sesion[CLAVE_SESION_USUARIO_ID] = gestor.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

        respuesta = cliente.post(self.URL, self._payload(), format="json")

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_excepcion_registra_flag_y_garantia_obligatoria(self):
        restringido = crear_usuario(
            "restringido-api@unsa.edu.pe",
            "20000031",
            reputacion_puntaje=-100,
            reputacion_tier="restringido",
        )
        material = crear_material(
            codigo_material="API-EXC-01",
            tier_minimo_requerido="avanzado",
        )
        self._iniciar_sesion(self.gestor)
        datos = self._payload_multipart(
            dni_prestatario=restringido.dni,
            material_id=str(material.id),
            instancia_id=str(material.instancias.get().id),
            tiempo_prestamo_minutos=60,
            documento_identidad=crear_pdf("dni-excepcion.pdf"),
            compromiso_responsabilidad=crear_pdf("compromiso-excepcion.pdf"),
        )

        with storage_garantias_temporal():
            respuesta = self.client.post(
                "/api/prestamos/excepcion/",
                datos,
                format="multipart",
            )

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertTrue(respuesta.json()["es_excepcion"])
        self.assertTrue(respuesta.json()["requiere_garantia"])
        self.assertTrue(respuesta.json()["garantia_completa"])
        self.assertTrue(Prestamo.objects.get().es_excepcion)

    def test_post_excepcion_como_prestatario_responde_403(self):
        self._iniciar_sesion(self.prestatario)

        respuesta = self.client.post(
            "/api/prestamos/excepcion/",
            self._payload(),
            format="json",
        )

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Prestamo.objects.count(), 0)

    def _crear_reserva_confirmada_hoy(self, hora_inicio=9, hora_fin=17):
        """Crea una reserva en estado 'reservada' cuya fecha_inicio es hoy."""
        from datetime import datetime, time as dtime
        from apps.reservas.models import Reserva

        hoy = timezone.localtime(timezone.now()).date()
        tz = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime.combine(hoy, dtime(hora_inicio, 0)), tz)
        fin = timezone.make_aware(datetime.combine(hoy, dtime(hora_fin, 0)), tz)
        instancia = self.material.instancias.get()
        reserva = Reserva.objects.create(
            usuario=self.prestatario,
            material=self.material,
            instancia=instancia,
            fecha_inicio=inicio,
            fecha_fin=fin,
            estado="reservada",
            fecha_confirmacion=timezone.now() - timedelta(hours=1),
            fecha_limite_recojo=max(fin, timezone.now() + timedelta(minutes=30)),
            justificacion="Test conversión mismo día",
        )
        instancia.estado = "reservado"
        instancia.save(update_fields=["estado", "updated_at"])
        return reserva

    def _crear_reserva_confirmada_manana(self):
        """Crea una reserva en estado 'reservada' cuya fecha_inicio es mañana."""
        from datetime import datetime, time as dtime
        from apps.reservas.models import Reserva

        manana = timezone.localtime(timezone.now()).date() + timedelta(days=1)
        # Ajustar al primer día laborable si mañana es fin de semana
        while manana.weekday() >= 5:
            manana += timedelta(days=1)
        tz = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime.combine(manana, dtime(9, 0)), tz)
        fin = timezone.make_aware(datetime.combine(manana, dtime(17, 0)), tz)
        instancia = self.material.instancias.get()
        reserva = Reserva.objects.create(
            usuario=self.prestatario,
            material=self.material,
            instancia=instancia,
            fecha_inicio=inicio,
            fecha_fin=fin,
            estado="reservada",
            fecha_confirmacion=timezone.now(),
            fecha_limite_recojo=fin,
            justificacion="Test conversión día futuro",
        )
        instancia.estado = "reservado"
        instancia.save(update_fields=["estado", "updated_at"])
        return reserva

    def _crear_reserva_confirmada_ayer(self):
        """
        Crea una reserva en estado 'reservada' cuya fecha_inicio fue ayer
        pero cuyo fecha_limite_recojo sigue vigente (dentro de las próximas horas).
        Esto permite probar la validación del mismo día: ahora > fecha_inicio (pasa),
        pero hoy != ayer.date() → debe fallar con 409.
        """
        from datetime import datetime, time as dtime
        from apps.reservas.models import Reserva

        ayer = timezone.localtime(timezone.now()).date() - timedelta(days=1)
        # Ajustar al primer día laborable si ayer fue fin de semana
        while ayer.weekday() >= 5:
            ayer -= timedelta(days=1)
        tz = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime.combine(ayer, dtime(9, 0)), tz)
        fin = timezone.make_aware(datetime.combine(ayer, dtime(17, 0)), tz)
        instancia = self.material.instancias.get()
        reserva = Reserva.objects.create(
            usuario=self.prestatario,
            material=self.material,
            instancia=instancia,
            fecha_inicio=inicio,
            fecha_fin=fin,
            estado="reservada",
            fecha_confirmacion=inicio - timedelta(hours=2),
            # fecha_limite_recojo: dentro de 1 hora, así la reserva sigue "vigente"
            fecha_limite_recojo=timezone.now() + timedelta(hours=1),
            justificacion="Test conversión día diferente",
        )
        instancia.estado = "reservado"
        instancia.save(update_fields=["estado", "updated_at"])
        return reserva

    def test_post_conversion_rechaza_si_fecha_inicio_es_dia_diferente(self):
        """
        No se puede convertir una reserva cuyo fecha_inicio fue en un día diferente a hoy (409).
        La reserva sigue vigente (fecha_limite_recojo en el futuro) pero el día de inicio
        ya pasó y no es el día de hoy.
        """
        self._iniciar_sesion(self.gestor)
        reserva = self._crear_reserva_confirmada_ayer()
        instancia = self.material.instancias.get()

        datos = self._payload_multipart(
            reserva_id=str(reserva.id),
            instancia_id=str(instancia.id),
            material_id=str(self.material.id),
            tiempo_prestamo_minutos=4290,
        )

        respuesta = self.client.post(self.URL, datos, format="multipart")

        self.assertEqual(respuesta.status_code, 409, respuesta.content)
        self.assertIn("reserva_id", respuesta.json())
        self.assertIn("día de inicio reservado", str(respuesta.json()["reserva_id"]))
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_post_conversion_acepta_si_fecha_inicio_es_hoy(self):
        """La conversión es válida cuando fecha_inicio.date() == hoy."""
        self._iniciar_sesion(self.gestor)
        reserva = self._crear_reserva_confirmada_hoy(hora_inicio=9, hora_fin=17)
        instancia = self.material.instancias.get()

        datos = self._payload_multipart(
            reserva_id=str(reserva.id),
            instancia_id=str(instancia.id),
            material_id=str(self.material.id),
            tiempo_prestamo_minutos=4290,
        )

        with storage_garantias_temporal():
            respuesta = self.client.post(self.URL, datos, format="multipart")

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertEqual(Prestamo.objects.count(), 1)
        self.assertEqual(str(respuesta.json()["reserva_id"]), str(reserva.id))

    def test_post_conversion_rechaza_si_hoy_aun_no_llega_hora_de_inicio(self):
        """Una fecha que coincide no basta: la hora reservada también debe haber llegado."""
        from datetime import datetime, time as dtime
        from apps.reservas.models import Reserva

        self._iniciar_sesion(self.gestor)
        hoy = timezone.localtime(timezone.now()).date()
        tz = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime.combine(hoy, dtime(15, 0)), tz)
        fin = timezone.make_aware(datetime.combine(hoy, dtime(17, 0)), tz)
        instancia = self.material.instancias.get()
        reserva = Reserva.objects.create(
            usuario=self.prestatario,
            material=self.material,
            instancia=instancia,
            fecha_inicio=inicio,
            fecha_fin=fin,
            estado="reservada",
            fecha_confirmacion=timezone.now(),
            fecha_limite_recojo=fin,
            justificacion="Test antes de la hora reservada",
        )
        instancia.estado = "reservado"
        instancia.save(update_fields=["estado", "updated_at"])
        with patch("apps.prestamos.services.timezone.now", return_value=inicio - timedelta(minutes=1)):
            with self.assertRaises(PrestamoError) as error:
                registrar_prestamo(
                    dni_prestatario=self.prestatario.dni,
                    material_id=self.material.id,
                    instancia_id=instancia.id,
                    reserva_id=reserva.id,
                    tiempo_prestamo_minutos=120,
                    checklist_inicial=CHECKLIST,
                    registrado_por=self.gestor,
                )

        self.assertEqual(error.exception.status_code, 409)
        self.assertIn("antes de la fecha de inicio", error.exception.mensaje)
        self.assertEqual(Prestamo.objects.count(), 0)

    def test_conversion_reserva_una_hora_con_recojo_tardio_dentro_de_tolerancia(self):
        """Una reserva de 1 hora recogida con 15 minutos de retraso se convierte exitosamente."""
        from datetime import datetime, time as dtime
        from apps.reservas.models import Reserva

        self._iniciar_sesion(self.gestor)
        hoy = timezone.localtime(timezone.now()).date()
        tz = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime.combine(hoy, dtime(10, 0)), tz)
        fin = timezone.make_aware(datetime.combine(hoy, dtime(11, 0)), tz)
        instancia = self.material.instancias.get()
        reserva = Reserva.objects.create(
            usuario=self.prestatario,
            material=self.material,
            instancia=instancia,
            fecha_inicio=inicio,
            fecha_fin=fin,
            estado="reservada",
            fecha_confirmacion=timezone.now(),
            fecha_limite_recojo=inicio + timedelta(minutes=30),
            justificacion="Reserva exacta de 1 hora",
        )
        instancia.estado = "reservado"
        instancia.save(update_fields=["estado", "updated_at"])

        # Llega a las 10:15 (quedan 45 minutos para devolver a las 11:00)
        llegada = inicio + timedelta(minutes=15)
        with patch("apps.prestamos.services.timezone.now", return_value=llegada):
            prestamo = registrar_prestamo(
                dni_prestatario=self.prestatario.dni,
                material_id=self.material.id,
                instancia_id=instancia.id,
                reserva_id=reserva.id,
                tiempo_prestamo_minutos=60,
                checklist_inicial=CHECKLIST,
                registrado_por=self.gestor,
            )

        self.assertEqual(prestamo.tiempo_prestamo_minutos, 45)
        self.assertEqual(prestamo.fecha_limite, fin)
        self.assertEqual(prestamo.estado, "activo")
        prestamo.full_clean()
        reserva.refresh_from_db()
        self.assertEqual(reserva.estado, "convertida_en_prestamo")


class DescargarGarantiaAPITestCase(APITestCase):
    URL = "/api/prestamos/{prestamo_id}/garantia/{tipo}/"

    def setUp(self):
        self.gestor = crear_usuario("gestor-garantia@unsa.edu.pe", "20000301", rol="gestor")
        self.administrador = crear_usuario(
            "admin-garantia@unsa.edu.pe",
            "20000302",
            rol="administrador",
        )
        self.prestatario = crear_usuario(
            "prestatario-garantia@unsa.edu.pe",
            "20000303",
            reputacion_tier="avanzado",
        )
        self.material = crear_material(
            codigo_material="GARANTIA-API-001",
            es_alto_valor=True,
        )

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def _registrar_prestamo_con_garantia(self):
        return registrar_prestamo(
            dni_prestatario=self.prestatario.dni,
            material_id=self.material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
            documento_identidad=crear_pdf("dni-original.pdf"),
            compromiso_responsabilidad=crear_pdf("carta-original.pdf"),
        )

    def test_titular_gestor_y_administrador_visualizan_pdf_sin_publicarlo_en_media(self):
        with storage_garantias_temporal():
            prestamo = self._registrar_prestamo_con_garantia()
            garantia = prestamo.garantia
            url = self.URL.format(
                prestamo_id=prestamo.id,
                tipo="documento-identidad",
            )

            for usuario in (self.prestatario, self.gestor, self.administrador):
                with self.subTest(rol=usuario.rol.nombre):
                    self._iniciar_sesion(usuario)
                    respuesta = self.client.get(url)

                    # En desarrollo (FileSystemStorage con URL privada) la vista
                    # sirve el PDF directamente: 200 con Content-Type application/pdf.
                    self.assertEqual(respuesta.status_code, 200)
                    self.assertEqual(respuesta["Content-Type"], "application/pdf")
                    self.assertNotIn("dni-original", respuesta.get("Content-Disposition", ""))

            respuesta_publica = self.client.get(
                f"/media/{garantia.documento_identidad.name}"
            )
            self.assertEqual(respuesta_publica.status_code, 404)

    def test_descarga_sin_sesion_o_a_nombre_de_otro_prestatario_es_denegada(self):
        with storage_garantias_temporal():
            prestamo = self._registrar_prestamo_con_garantia()
            url = self.URL.format(
                prestamo_id=prestamo.id,
                tipo="documento-identidad",
            )

            sin_sesion = self.client.get(url)
            self.assertEqual(sin_sesion.status_code, 403)

            otro_prestatario = crear_usuario(
                "otro-prestatario-garantia@unsa.edu.pe",
                "20000304",
            )
            self._iniciar_sesion(otro_prestatario)
            como_otro_prestatario = self.client.get(url)
            self.assertEqual(como_otro_prestatario.status_code, 403)

    def test_gestor_y_administrador_pueden_reemplazar_documentos_de_garantia_pero_prestatario_no(self):
        with storage_garantias_temporal():
            prestamo = self._registrar_prestamo_con_garantia()
            url = self.URL.format(
                prestamo_id=prestamo.id,
                tipo="documento-identidad",
            )

            self._iniciar_sesion(self.prestatario)
            respuesta_prestatario = self.client.patch(
                url,
                {"archivo": crear_pdf("reemplazo.pdf")},
                format="multipart",
            )
            self.assertEqual(respuesta_prestatario.status_code, 403)

            self._iniciar_sesion(self.administrador)
            respuesta_admin = self.client.patch(
                url,
                {"archivo": crear_pdf("reemplazo-admin.pdf")},
                format="multipart",
            )
            self.assertEqual(respuesta_admin.status_code, 200)

            prestamo.garantia.refresh_from_db()
            self.assertTrue(prestamo.garantia.documento_identidad.name)

    def test_gestor_reemplaza_documento_pdf(self):
        with storage_garantias_temporal():
            prestamo = self._registrar_prestamo_con_garantia()
            garantia = prestamo.garantia
            nombre_anterior = garantia.documento_identidad.name
            url = self.URL.format(
                prestamo_id=prestamo.id,
                tipo="documento-identidad",
            )
            self._iniciar_sesion(self.gestor)

            respuesta = self.client.patch(
                url,
                {"archivo": crear_pdf("reemplazo.pdf")},
                format="multipart",
            )

            self.assertEqual(respuesta.status_code, 200, respuesta.content)
            self.assertTrue(respuesta.json()["documento_identidad_disponible"])
            garantia.refresh_from_db()
            self.assertNotEqual(garantia.documento_identidad.name, nombre_anterior)
            garantia.documento_identidad.open("rb")
            self.assertEqual(
                garantia.documento_identidad.read(),
                b"%PDF-1.7\ncontenido de prueba",
            )
            garantia.documento_identidad.close()

    def test_gestor_no_elimina_el_ultimo_documento_pdf_de_garantia(self):
        with storage_garantias_temporal():
            prestamo = self._registrar_prestamo_con_garantia()
            self._iniciar_sesion(self.gestor)
            url_documento = self.URL.format(
                prestamo_id=prestamo.id,
                tipo="documento-identidad",
            )
            eliminar = self.client.patch(
                url_documento,
                {"eliminar": "true"},
                format="multipart",
            )

            self.assertEqual(eliminar.status_code, 200, eliminar.content)
            self.assertFalse(eliminar.json()["documento_identidad_disponible"])
            prestamo.garantia.refresh_from_db()
            self.assertEqual(prestamo.garantia.estado, "pendiente")
            self.assertTrue(prestamo.garantia.compromiso_responsabilidad)

            url_compromiso = self.URL.format(
                prestamo_id=prestamo.id,
                tipo="compromiso",
            )
            eliminar_ultimo = self.client.patch(
                url_compromiso,
                {"eliminar": "true"},
                format="multipart",
            )

            self.assertEqual(eliminar_ultimo.status_code, 400)
            self.assertIn("compromiso_responsabilidad", eliminar_ultimo.json())
            prestamo.garantia.refresh_from_db()
            self.assertTrue(prestamo.garantia.compromiso_responsabilidad)

    def test_reemplazo_rechaza_pdf_invalido_y_payload_ambiguo(self):
        with storage_garantias_temporal():
            prestamo = self._registrar_prestamo_con_garantia()
            nombre_anterior = prestamo.garantia.documento_identidad.name
            url = self.URL.format(
                prestamo_id=prestamo.id,
                tipo="documento-identidad",
            )
            self._iniciar_sesion(self.gestor)

            archivo_invalido = SimpleUploadedFile(
                "invalido.gif",
                b"no es pdf",
                content_type="image/gif",
            )
            invalido = self.client.patch(
                url,
                {"archivo": archivo_invalido},
                format="multipart",
            )
            self.assertEqual(invalido.status_code, 400)

            sin_accion = self.client.patch(
                url,
                {"eliminar": "false"},
                format="multipart",
            )
            self.assertEqual(sin_accion.status_code, 400)

            ambas_acciones = self.client.patch(
                url,
                {"archivo": crear_pdf("reemplazo.pdf"), "eliminar": "true"},
                format="multipart",
            )
            self.assertEqual(ambas_acciones.status_code, 400)

            prestamo.garantia.refresh_from_db()
            self.assertEqual(prestamo.garantia.documento_identidad.name, nombre_anterior)

    def test_no_permite_modificar_ni_eliminar_datos_o_garantia_de_prestamo_finalizado(self):
        with storage_garantias_temporal():
            prestamo = self._registrar_prestamo_con_garantia()
            registrar_devolucion(
                prestamo_id=prestamo.id,
                checklist_devolucion=[
                    {"elemento": "Carcasa", "estado": "sin_cambios", "observacion": ""},
                    {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
                ],
                realizado_por=self.gestor,
            )
            url_garantia = self.URL.format(
                prestamo_id=prestamo.id,
                tipo="documento-identidad",
            )
            self._iniciar_sesion(self.administrador)

            reemplazo = self.client.patch(
                url_garantia,
                {"archivo": crear_pdf("nuevo.pdf")},
                format="multipart",
            )
            self.assertEqual(reemplazo.status_code, 409)

            eliminacion = self.client.patch(
                url_garantia,
                {"eliminar": "true"},
                format="multipart",
            )
            self.assertEqual(eliminacion.status_code, 409)

            # Los endpoints de préstamo e historial no admiten DELETE/PUT/PATCH
            self.assertEqual(self.client.delete(f"/api/prestamos/{prestamo.id}/").status_code, 405)
            self.assertEqual(self.client.put(f"/api/prestamos/{prestamo.id}/", {}, format="json").status_code, 405)
            self.assertEqual(self.client.delete(f"/api/prestamos/{prestamo.id}/historial/").status_code, 405)

            prestamo.garantia.refresh_from_db()
            self.assertTrue(prestamo.garantia.documento_identidad)
            self.assertTrue(prestamo.garantia.compromiso_responsabilidad)

    def test_descarga_informa_prestamo_o_documento_inexistente(self):
        self._iniciar_sesion(self.gestor)
        inexistente = self.client.get(
            self.URL.format(prestamo_id=999999, tipo="documento-identidad")
        )
        self.assertEqual(inexistente.status_code, 404)

        material_sin_garantia = crear_material(codigo_material="GARANTIA-SIN-ARCHIVO")
        prestamo = registrar_prestamo(
            dni_prestatario=self.prestatario.dni,
            material_id=material_sin_garantia.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )
        sin_documento = self.client.get(
            self.URL.format(prestamo_id=prestamo.id, tipo="compromiso")
        )
        self.assertEqual(sin_documento.status_code, 404)


class DescargarFotoChecklistAPITestCase(APITestCase):
    """DescargarFotoChecklistView: acceso autorizado y servicio de imágenes locales."""

    URL = "/api/prestamos/{prestamo_id}/checklist/{fase}/{indice}/foto/"

    def setUp(self):
        self.gestor = crear_usuario("gestor-foto@unsa.edu.pe", "20001001", rol="gestor")
        self.administrador = crear_usuario(
            "admin-foto@unsa.edu.pe", "20001002", rol="administrador"
        )
        self.prestatario = crear_usuario("presta-foto@unsa.edu.pe", "20001003")
        self.material = crear_material(codigo_material="FOTO-CHECK-001")

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def _registrar_prestamo_con_fotos(self):
        with patch.object(
            FotoChecklist._meta.get_field("imagen"),
            "storage",
            _ALMACENAMIENTO_FOTOS_TEST,
        ):
            return registrar_prestamo(
                dni_prestatario=self.prestatario.dni,
                material_id=self.material.id,
                tiempo_prestamo_dias=3,
                checklist_inicial=CHECKLIST,
                registrado_por=self.gestor,
                fotos_checklist=[crear_foto_checklist(), crear_foto_checklist()],
            )

    def test_gestor_y_administrador_y_titular_obtienen_la_foto(self):
        prestamo = self._registrar_prestamo_con_fotos()
        url = self.URL.format(prestamo_id=prestamo.id, fase="inicial", indice=0)

        for usuario in (self.prestatario, self.gestor, self.administrador):
            with self.subTest(rol=usuario.rol.nombre):
                self._iniciar_sesion(usuario)
                with patch.object(
                    FotoChecklist._meta.get_field("imagen"),
                    "storage",
                    _ALMACENAMIENTO_FOTOS_TEST,
                ):
                    respuesta = self.client.get(url)

                # En desarrollo el storage local no genera URL absoluta:
                # la vista sirve el archivo directamente (200 FileResponse).
                self.assertEqual(respuesta.status_code, 200)
                self.assertIn("image/", respuesta["Content-Type"])

    def test_sin_sesion_responde_403(self):
        prestamo = self._registrar_prestamo_con_fotos()
        url = self.URL.format(prestamo_id=prestamo.id, fase="inicial", indice=0)

        respuesta = self.client.get(url)

        self.assertEqual(respuesta.status_code, 403)

    def test_otro_prestatario_responde_403(self):
        prestamo = self._registrar_prestamo_con_fotos()
        url = self.URL.format(prestamo_id=prestamo.id, fase="inicial", indice=0)
        otro = crear_usuario("otro-foto@unsa.edu.pe", "20001004")
        self._iniciar_sesion(otro)

        respuesta = self.client.get(url)

        self.assertEqual(respuesta.status_code, 403)

    def test_foto_inexistente_responde_404(self):
        self._iniciar_sesion(self.gestor)
        url = self.URL.format(prestamo_id=99999, fase="inicial", indice=0)

        respuesta = self.client.get(url)

        self.assertEqual(respuesta.status_code, 404)


class DevolucionBaseTestCase(TestCase):
    """Escenario compartido HU11: préstamo vigente con checklist de entrega."""

    def setUp(self):
        self.gestor = crear_usuario("gestor-dev@unsa.edu.pe", "10000021", rol="gestor")
        self.prestatario = crear_usuario("ana-dev@unsa.edu.pe", "10000022")
        self.material = crear_material(
            nombre="Proyector Dev",
            codigo_material="EQ-101",
            costo_reparacion="40.00",
            costo_reposicion="200.00",
        )
        self.prestamo = registrar_prestamo(
            dni_prestatario=self.prestatario.dni,
            material_id=self.material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )
        self.checklist_ok = [
            {"elemento": "Carcasa", "estado": "sin_cambios", "observacion": ""},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

    def _devolver(self, fecha_devolucion=None, checklist=None, fotos_checklist=None):
        checklist = self.checklist_ok if checklist is None else checklist
        if fotos_checklist is None:
            fotos_checklist = [
                crear_foto_checklist()
                if item.get("estado") in ("dano_parcial", "dano_total")
                else None
                for item in checklist
            ]
        with patch.object(
            FotoChecklist._meta.get_field("imagen"),
            "storage",
            _ALMACENAMIENTO_FOTOS_TEST,
        ):
            return registrar_devolucion(
                prestamo_id=self.prestamo.id,
                checklist_devolucion=checklist,
                fotos_checklist=fotos_checklist,
                realizado_por=self.gestor,
                fecha_devolucion=fecha_devolucion,
            )

    def _marcar_prestatario(self, puntaje, tier):
        self.prestatario.reputacion_puntaje = puntaje
        self.prestatario.reputacion_tier = tier
        self.prestatario.save(
            update_fields=["reputacion_puntaje", "reputacion_tier", "updated_at"],
        )


class EstimarDevolucionServiceTestCase(DevolucionBaseTestCase):
    def test_estimar_devuelve_resultado_sin_persistir_nada(self):
        resultado = estimar_devolucion(
            prestamo_id=self.prestamo.id,
            checklist_devolucion=self.checklist_ok,
            fecha_devolucion=self.prestamo.fecha_limite,
        )

        self.assertTrue(resultado["a_tiempo"])
        self.assertEqual(resultado["bonificacion"], 15)
        self.assertEqual(resultado["dano"], "sin_cambios")
        self.assertEqual(resultado["puntos_delta"], 15)
        self.assertEqual(resultado["reputacion_despues"], 15)
        self.assertEqual(Devolucion.objects.count(), 0)
        self.prestamo.refresh_from_db()
        self.assertEqual(self.prestamo.estado, "activo")
        self.prestatario.refresh_from_db()
        self.assertEqual(self.prestatario.reputacion_puntaje, 0)

    def test_estimar_coincide_con_lo_que_luego_registra(self):
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_parcial", "observacion": "Rasguño"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]
        estimado = estimar_devolucion(
            prestamo_id=self.prestamo.id,
            checklist_devolucion=checklist,
            fecha_devolucion=self.prestamo.fecha_limite,
        )

        devolucion = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite,
            checklist=checklist,
        )

        self.assertEqual(devolucion.resultado, estimado)

    def test_estimar_rechaza_checklist_invalido(self):
        with self.assertRaises(PrestamoError) as contexto:
            estimar_devolucion(prestamo_id=self.prestamo.id, checklist_devolucion=[])

        self.assertEqual(contexto.exception.status_code, 400)

    def test_estimar_rechaza_prestamo_inexistente(self):
        with self.assertRaises(PrestamoError) as contexto:
            estimar_devolucion(
                prestamo_id=99999,
                checklist_devolucion=self.checklist_ok,
            )

        self.assertEqual(contexto.exception.status_code, 404)

    def test_estimar_rechaza_prestamo_ya_devuelto(self):
        self._devolver()

        with self.assertRaises(PrestamoError) as contexto:
            estimar_devolucion(
                prestamo_id=self.prestamo.id,
                checklist_devolucion=self.checklist_ok,
            )

        self.assertEqual(contexto.exception.status_code, 409)


class RegistrarDevolucionServiceTestCase(DevolucionBaseTestCase):
    def test_dano_parcial_y_total_requieren_foto(self):
        for estado in ("dano_parcial", "dano_total"):
            with self.subTest(estado=estado):
                checklist = [
                    {"elemento": "Carcasa", "estado": estado, "observacion": "Daño visible"},
                    {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
                ]

                with self.assertRaises(PrestamoError) as contexto:
                    self._devolver(checklist=checklist, fotos_checklist=[None, None])

                self.assertEqual(contexto.exception.campo, "fotos_checklist")
                self.assertIn("Carcasa", contexto.exception.mensaje)
                self.assertEqual(Devolucion.objects.count(), 0)
                self.assertFalse(
                    FotoChecklist.objects.filter(prestamo=self.prestamo, fase="final").exists()
                )

    def test_dano_parcial_y_total_requieren_observacion(self):
        for estado in ("dano_parcial", "dano_total"):
            with self.subTest(estado=estado):
                checklist = [
                    {"elemento": "Carcasa", "estado": estado, "observacion": "  "},
                    {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
                ]

                with self.assertRaises(PrestamoError) as contexto:
                    self._devolver(checklist=checklist)

                self.assertEqual(contexto.exception.campo, "checklist")
                self.assertIn("Carcasa", contexto.exception.mensaje)
                self.assertIn("observación", contexto.exception.mensaje)
                self.assertEqual(Devolucion.objects.count(), 0)

    def test_fotos_son_opcionales_si_no_hay_dano(self):
        devolucion = self._devolver(
            checklist=self.checklist_ok,
            fotos_checklist=[None, None],
        )

        self.assertFalse(devolucion.resultado["hay_dano"])
        self.assertFalse(
            FotoChecklist.objects.filter(prestamo=self.prestamo, fase="final").exists()
        )

    def test_checklist_debe_conservar_cantidad_elementos_y_orden_inicial(self):
        casos = {
            "elemento omitido": self.checklist_ok[:1],
            "elemento agregado": self.checklist_ok + [
                {"elemento": "Adaptador", "estado": "sin_cambios", "observacion": ""}
            ],
            "elementos reordenados": list(reversed(self.checklist_ok)),
        }
        for descripcion, checklist in casos.items():
            with self.subTest(caso=descripcion):
                with self.assertRaises(PrestamoError) as contexto:
                    self._devolver(checklist=checklist)

                self.assertEqual(contexto.exception.campo, "checklist")
                self.assertIn("checklist inicial", contexto.exception.mensaje)
                self.assertEqual(Devolucion.objects.count(), 0)

    def test_guarda_foto_final_con_el_indice_del_elemento(self):
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_parcial", "observacion": "Rasguño"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        self._devolver(checklist=checklist)

        foto_final = FotoChecklist.objects.get(
            prestamo=self.prestamo,
            fase="final",
            indice=0,
        )
        self.assertEqual(foto_final.elemento, "Carcasa")
        self.assertTrue(foto_final.imagen)

    def test_devolucion_a_tiempo_aplica_bonificacion_y_actualiza_estados(self):
        antes = timezone.now()

        devolucion = self._devolver(fecha_devolucion=self.prestamo.fecha_limite)

        self.assertEqual(devolucion.prestamo, self.prestamo)
        self.assertEqual(devolucion.realizado_por, self.gestor)
        self.assertEqual(devolucion.resultado["bonificacion"], 15)
        self.assertEqual(devolucion.resultado["puntos_delta"], 15)
        self.assertEqual(devolucion.resultado["reputacion_antes"], 0)
        self.assertEqual(devolucion.resultado["reputacion_despues"], 15)
        self.assertFalse(devolucion.resultado["hay_dano"])
        self.assertGreaterEqual(devolucion.fecha_devolucion, antes)

        self.prestamo.refresh_from_db()
        self.assertEqual(self.prestamo.estado, "devuelto")
        self.prestatario.refresh_from_db()
        self.assertEqual(self.prestatario.reputacion_puntaje, 15)
        self.material.refresh_from_db()
        self.assertEqual(self.material.estado, "disponible")

    def test_devuelve_la_instancia_asociada_al_prestamo(self):
        material = crear_material(codigo_material="EQ-DEVOLUCION-EXACTA", stock=2)
        instancias = list(material.instancias.order_by("codigo_ejemplar"))
        segundo_prestatario = crear_usuario("segundo-dev-exacto@unsa.edu.pe", "10000027")
        primero = registrar_prestamo(
            dni_prestatario=self.prestatario.dni,
            material_id=material.id,
            instancia_id=instancias[0].id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )
        segundo = registrar_prestamo(
            dni_prestatario=segundo_prestatario.dni,
            material_id=material.id,
            instancia_id=instancias[1].id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )

        registrar_devolucion(
            prestamo_id=segundo.id,
            checklist_devolucion=self.checklist_ok,
            realizado_por=self.gestor,
        )

        instancias[0].refresh_from_db()
        instancias[1].refresh_from_db()
        self.assertEqual(primero.instancia_id, instancias[0].id)
        self.assertEqual(instancias[0].estado, "prestado")
        self.assertEqual(instancias[1].estado, "disponible")

    def test_prestamo_historico_sin_instancia_usa_fallback(self):
        self.prestamo.instancia = None
        self.prestamo.save(update_fields=["instancia"])

        self._devolver()

        instancia = self.material.instancias.get()
        self.assertEqual(instancia.estado, "disponible")

    def test_tardanza_descuenta_proporcional_sin_bonificacion(self):
        devolucion = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite + timedelta(days=1, hours=1),
        )

        resultado = devolucion.resultado
        self.assertFalse(resultado["a_tiempo"])
        self.assertFalse(resultado["en_tiempo_gracia"])
        self.assertEqual(resultado["dias_tardanza"], 2)
        self.assertEqual(resultado["bonificacion"], 0)
        self.assertEqual(resultado["deduccion_tardanza"], 20)
        self.assertEqual(resultado["puntos_delta"], -20)
        self.assertEqual(resultado["reputacion_despues"], -20)

    def test_tiempo_gracia_30_minutos_no_aplica_sancion_por_tardanza(self):
        devolucion_en_gracia = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite + timedelta(minutes=30),
        )

        resultado = devolucion_en_gracia.resultado
        self.assertFalse(resultado["a_tiempo"])
        self.assertTrue(resultado["en_tiempo_gracia"])
        self.assertEqual(resultado["dias_tardanza"], 0)
        self.assertEqual(resultado["bonificacion"], 0)
        self.assertEqual(resultado["deduccion_tardanza"], 0)
        self.assertEqual(resultado["puntos_delta"], 0)

    def test_pasado_el_tiempo_de_gracia_aplica_sancion_por_tardanza(self):
        devolucion_fuera_gracia = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite + timedelta(minutes=31),
        )

        resultado = devolucion_fuera_gracia.resultado
        self.assertFalse(resultado["a_tiempo"])
        self.assertFalse(resultado["en_tiempo_gracia"])
        self.assertEqual(resultado["dias_tardanza"], 1)
        self.assertEqual(resultado["bonificacion"], 0)
        self.assertEqual(resultado["deduccion_tardanza"], 10)
        self.assertEqual(resultado["puntos_delta"], -10)

    def test_dano_parcial_guarda_el_contrato_actual_del_checklist(self):
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_parcial", "observacion": "Rasguño"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        devolucion = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite,
            checklist=checklist,
        )

        resultado = devolucion.resultado
        self.assertEqual(resultado["dano"], "dano_parcial")
        self.assertEqual(resultado["deduccion_dano"], 30)
        self.assertEqual(resultado["cobro_economico"], "40.00")
        self.assertEqual(resultado["puntos_delta"], -15)
        self.assertEqual(
            set(devolucion.checklist_devolucion[0]),
            {"elemento", "estado", "observacion"},
        )

    def test_excepcion_duplica_solo_la_deduccion_por_dano(self):
        self.prestamo.es_excepcion = True
        self.prestamo.save(update_fields=["es_excepcion"])
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_parcial", "observacion": "Rasguño"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        devolucion = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite,
            checklist=checklist,
        )

        resultado = devolucion.resultado
        self.assertEqual(resultado["deduccion_dano_base"], 30)
        self.assertEqual(resultado["deduccion_dano"], 60)
        self.assertEqual(resultado["cobro_economico"], "40.00")
        self.assertEqual(resultado["puntos_delta"], -45)

    def test_dano_total_aplica_deduccion_y_cobro_de_reposicion(self):
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_total", "observacion": "Roto"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        devolucion = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite,
            checklist=checklist,
        )

        resultado = devolucion.resultado
        self.assertEqual(resultado["dano"], "dano_total")
        self.assertEqual(resultado["deduccion_dano"], 60)
        self.assertEqual(resultado["cobro_economico"], "200.00")
        self.assertEqual(resultado["puntos_delta"], -45)

    def test_cobro_nulo_cuando_el_material_no_tiene_costo_parametrizado(self):
        self.material.costo_reparacion = None
        self.material.costo_reposicion = None
        self.material.save(update_fields=["costo_reparacion", "costo_reposicion"])
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_parcial", "observacion": "Leve"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        devolucion = self._devolver(fecha_devolucion=self.prestamo.fecha_limite, checklist=checklist)

        self.assertEqual(devolucion.resultado["dano"], "dano_parcial")
        self.assertIsNone(devolucion.resultado["cobro_economico"])

    def test_el_peor_dano_prevalece_entre_elementos(self):
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_parcial", "observacion": "Rasguño"},
            {"elemento": "Cable", "estado": "dano_total", "observacion": "Roto"},
        ]

        devolucion = self._devolver(checklist=checklist)

        self.assertEqual(devolucion.resultado["dano"], "dano_total")
        self.assertEqual(devolucion.resultado["deduccion_dano"], 60)

    def test_puntaje_se_encoge_en_el_limite_inferior(self):
        self._marcar_prestatario(-330, "restringido")
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_total", "observacion": "Roto"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        devolucion = self._devolver(checklist=checklist)

        self.assertEqual(devolucion.resultado["reputacion_despues"], -350)
        self.prestatario.refresh_from_db()
        self.assertEqual(self.prestatario.reputacion_puntaje, -350)

    def test_puntaje_se_encoge_en_el_limite_superior(self):
        self._marcar_prestatario(348, "avanzado")

        devolucion = self._devolver(fecha_devolucion=self.prestamo.fecha_limite)

        self.assertEqual(devolucion.resultado["reputacion_despues"], 350)

    def test_recalcula_el_tier_al_atravesar_un_rango(self):
        self._marcar_prestatario(210, "avanzado")
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_total", "observacion": "Roto"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        devolucion = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite,
            checklist=checklist,
        )

        self.assertEqual(devolucion.resultado["tier_antes"], "avanzado")
        self.assertEqual(devolucion.resultado["tier_despues"], "estandar")
        self.prestatario.refresh_from_db()
        self.assertEqual(self.prestatario.reputacion_tier, "estandar")

    def test_doble_devolucion_se_rechaza_y_no_duplica_registro(self):
        self._devolver()

        with self.assertRaises(PrestamoError) as contexto:
            self._devolver()

        self.assertEqual(contexto.exception.status_code, 409)
        self.assertEqual(Devolucion.objects.count(), 1)

    def test_rechaza_prestamo_reservado(self):
        self.prestamo.estado = "reservado"
        self.prestamo.save(update_fields=["estado"])

        with self.assertRaises(PrestamoError) as contexto:
            self._devolver()

        self.assertEqual(contexto.exception.status_code, 409)
        self.assertEqual(Devolucion.objects.count(), 0)

    def test_no_libera_la_unidad_si_quedan_prestamos_activos(self):
        material = crear_material(
            nombre="Laptops",
            codigo_material="EQ-102",
            stock=2,
        )
        segundo = crear_usuario("segundo-dev@unsa.edu.pe", "10000023")
        primero = registrar_prestamo(
            dni_prestatario=self.prestatario.dni,
            material_id=material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )
        registrar_prestamo(
            dni_prestatario=segundo.dni,
            material_id=material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )

        registrar_devolucion(
            prestamo_id=primero.id,
            checklist_devolucion=self.checklist_ok,
            realizado_por=self.gestor,
        )

        material.refresh_from_db()
        self.assertEqual(material.estado, "prestado")

    def test_rechaza_checklist_con_estado_no_valido(self):
        checklist = [{"elemento": "Carcasa", "estado": "regular", "observacion": ""}]

        with self.assertRaises(PrestamoError) as contexto:
            self._devolver(checklist=checklist)

        self.assertEqual(contexto.exception.status_code, 400)
        self.assertEqual(Devolucion.objects.count(), 0)

    def test_rechaza_checklist_vacio(self):
        with self.assertRaises(PrestamoError) as contexto:
            self._devolver(checklist=[])

        self.assertEqual(contexto.exception.status_code, 400)

    def test_rechaza_prestamo_inexistente(self):
        with self.assertRaises(PrestamoError) as contexto:
            registrar_devolucion(
                prestamo_id=99999,
                checklist_devolucion=self.checklist_ok,
                realizado_por=self.gestor,
            )

        self.assertEqual(contexto.exception.status_code, 404)


class ReporteDevolucionTestCase(DevolucionBaseTestCase):
    """RN10: la devolución con daño siempre deja un PDF persistido."""

    def _contenido_reporte(self, devolucion):
        with devolucion.reporte.open("rb") as archivo:
            return archivo.read()

    def test_dano_parcial_genera_reporte_pdf_persistido(self):
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_parcial", "observacion": "Rasguño"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        devolucion = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite,
            checklist=checklist,
            fotos_checklist=[crear_foto_checklist(color="red"), None],
        )

        self.assertTrue(devolucion.reporte)
        self.assertTrue(devolucion.reporte.name.startswith("devoluciones/"))
        contenido = self._contenido_reporte(devolucion)
        self.assertEqual(contenido[:4], b"%PDF")
        self.assertGreater(len(contenido), 1000)
        self.assertEqual(contenido.count(b"/Subtype /Image"), 2)
        self.assertTrue(
            FotoChecklist.objects.filter(
                prestamo=self.prestamo,
                fase="inicial",
                indice=0,
            ).exists()
        )
        self.assertTrue(
            FotoChecklist.objects.filter(
                prestamo=self.prestamo,
                fase="final",
                indice=0,
            ).exists()
        )

    def test_reporte_no_falla_si_el_prestamo_historico_no_tiene_fotos_iniciales(self):
        FotoChecklist.objects.filter(prestamo=self.prestamo, fase="inicial").delete()
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_parcial", "observacion": "Rasguño"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        devolucion = self._devolver(checklist=checklist)

        contenido = self._contenido_reporte(devolucion)
        self.assertEqual(contenido[:4], b"%PDF")
        self.assertGreaterEqual(contenido.count(b"/Subtype /Image"), 1)
        self.assertEqual(
            FotoChecklist.objects.filter(prestamo=self.prestamo, fase="final").count(),
            1,
        )

    def test_dano_total_genera_reporte_pdf_persistido(self):
        checklist = [
            {"elemento": "Carcasa", "estado": "dano_total", "observacion": "Roto"},
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]

        devolucion = self._devolver(
            fecha_devolucion=self.prestamo.fecha_limite,
            checklist=checklist,
        )

        self.assertTrue(devolucion.reporte)
        with devolucion.reporte.open("rb") as archivo:
            self.assertEqual(archivo.read(4), b"%PDF")

    def test_sin_dano_no_genera_reporte(self):
        devolucion = self._devolver(fecha_devolucion=self.prestamo.fecha_limite)

        self.assertFalse(devolucion.reporte)
        self.assertEqual(Devolucion.objects.count(), 1)


class DevolucionAPITestCase(DevolucionBaseTestCase):
    """Endpoints HU11: detalle, estimación, registro y descarga del reporte."""

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.administrador = crear_usuario(
            "admin-dev@unsa.edu.pe", "10000024", rol="administrador"
        )
        self.url = f"/api/prestamos/{self.prestamo.id}/devolucion/"
        self.url_detalle = f"/api/prestamos/{self.prestamo.id}/"

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def _payload(self, **cambios):
        datos = {
            "checklist": [
                {
                    "elemento": "Carcasa",
                    "estado": "dano_parcial",
                    "observacion": "Rasguño",
                },
                {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
            ]
        }
        datos.update(cambios)
        return datos

    def _payload_multipart(self, **cambios):
        datos = self._payload(**cambios)
        checklist = datos.pop("checklist")
        datos["checklist"] = json.dumps(checklist)
        for indice, elemento in enumerate(checklist):
            if elemento["estado"] in ("dano_parcial", "dano_total"):
                datos[f"foto_checklist_{indice}"] = crear_foto_checklist()
        return datos

    def _post_multipart(self, url=None, **cambios):
        with patch.object(
            FotoChecklist._meta.get_field("imagen"),
            "storage",
            _ALMACENAMIENTO_FOTOS_TEST,
        ):
            return self.client.post(
                url or self.url,
                self._payload_multipart(**cambios),
                format="multipart",
            )

    def test_get_detalle_sin_sesion_responde_403(self):
        respuesta = self.client.get(self.url_detalle)

        self.assertEqual(respuesta.status_code, 403)

    def test_get_detalle_como_gestor_devuelve_checklist_y_parametros(self):
        FotoChecklist.objects.filter(prestamo=self.prestamo).delete()
        self.prestamo.checklist_inicial = [
            {"elemento": "Carcasa", "observacion": ""},
            {"elemento": "Cable", "observacion": ""},
        ]
        self.prestamo.save(update_fields=["checklist_inicial"])
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(self.url_detalle)

        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        datos = respuesta.json()
        self.assertEqual(datos["id"], self.prestamo.id)
        self.assertEqual(datos["estado"], "activo")
        self.assertEqual(datos["checklist_inicial"][0]["elemento"], "Carcasa")
        self.assertEqual(datos["checklist_inicial"][0]["foto_url"], "")
        self.assertNotIn("condicion", datos["checklist_inicial"][0])
        self.assertEqual(datos["prestatario_dni"], self.prestatario.dni)
        self.assertEqual(datos["bonificacion_tiempo"], 15)
        self.assertEqual(datos["deduccion_dano_total"], 60)
        self.assertEqual(datos["costo_reposicion"], "200.00")

    def test_get_detalle_inexistente_responde_404(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get("/api/prestamos/99999/")

        self.assertEqual(respuesta.status_code, 404)

    def test_estimar_como_gestor_devuelve_resultado_sin_persistir(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.post(
            f"{self.url}estimar/",
            self._payload(),
            format="json",
        )

        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        datos = respuesta.json()
        self.assertEqual(datos["prestamo_id"], self.prestamo.id)
        self.assertEqual(datos["dano"], "dano_parcial")
        self.assertEqual(datos["hay_dano"], True)
        self.assertEqual(datos["cobro_economico"], "40.00")
        self.assertNotIn("devolucion_id", datos)
        self.assertEqual(Devolucion.objects.count(), 0)

    def test_estimar_con_body_invalido_responde_400(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.post(f"{self.url}estimar/", {}, format="json")

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(Devolucion.objects.count(), 0)

    def test_post_devolucion_sin_sesion_responde_403(self):
        respuesta = self._post_multipart()

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Devolucion.objects.count(), 0)

    def test_post_devolucion_como_prestatario_responde_403(self):
        self._iniciar_sesion(self.prestatario)

        respuesta = self._post_multipart()

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Devolucion.objects.count(), 0)

    def test_post_devolucion_como_administrador_devuelve_201(self):
        self._iniciar_sesion(self.administrador)

        respuesta = self._post_multipart()

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertEqual(Devolucion.objects.count(), 1)
        self.assertEqual(Devolucion.objects.get().realizado_por, self.administrador)

    def test_post_devolucion_con_dano_devuelve_201_con_reporte(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self._post_multipart()

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        datos = respuesta.json()
        self.assertEqual(datos["prestamo_id"], self.prestamo.id)
        self.assertIsNotNone(datos["devolucion_id"])
        self.assertEqual(datos["hay_dano"], True)
        self.assertIn("devoluciones/", datos["reporte_url"])
        self.assertEqual(Devolucion.objects.count(), 1)
        self.prestamo.refresh_from_db()
        self.assertEqual(self.prestamo.estado, "devuelto")

    def test_post_devolucion_con_dano_sin_foto_responde_400_y_no_persiste(self):
        self._iniciar_sesion(self.gestor)
        checklist = self._payload()["checklist"]
        payload = {
            "checklist": json.dumps(checklist),
            "foto_checklist_1": crear_foto_checklist(),
        }

        with patch.object(
            FotoChecklist._meta.get_field("imagen"),
            "storage",
            _ALMACENAMIENTO_FOTOS_TEST,
        ):
            respuesta = self.client.post(self.url, payload, format="multipart")

        self.assertEqual(respuesta.status_code, 400, respuesta.content)
        self.assertIn("Carcasa", str(respuesta.json()))
        self.assertEqual(Devolucion.objects.count(), 0)
        self.assertFalse(
            FotoChecklist.objects.filter(prestamo=self.prestamo, fase="final").exists()
        )
        self.prestamo.refresh_from_db()
        self.assertEqual(self.prestamo.estado, "activo")

    def test_post_devolucion_con_foto_invalida_responde_400_y_no_persiste(self):
        self._iniciar_sesion(self.gestor)
        checklist = self._payload()["checklist"]
        payload = {
            "checklist": json.dumps(checklist),
            "foto_checklist_0": SimpleUploadedFile(
                "invalida.png",
                b"no es una imagen",
                content_type="image/png",
            ),
        }

        with patch.object(
            FotoChecklist._meta.get_field("imagen"),
            "storage",
            _ALMACENAMIENTO_FOTOS_TEST,
        ):
            respuesta = self.client.post(self.url, payload, format="multipart")

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(Devolucion.objects.count(), 0)
        self.assertFalse(
            FotoChecklist.objects.filter(prestamo=self.prestamo, fase="final").exists()
        )
        self.prestamo.refresh_from_db()
        self.assertEqual(self.prestamo.estado, "activo")

    def test_post_devolucion_sin_dano_devuelve_201_sin_reporte(self):
        self._iniciar_sesion(self.gestor)
        payload = {
            "checklist": [
                {"elemento": "Carcasa", "estado": "sin_cambios", "observacion": ""},
                {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
            ]
        }

        respuesta = self.client.post(self.url, payload, format="json")

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        datos = respuesta.json()
        self.assertEqual(datos["hay_dano"], False)
        self.assertEqual(datos["reporte_url"], "")

    def test_post_segunda_devolucion_responde_409(self):
        self._iniciar_sesion(self.gestor)
        self._post_multipart()

        respuesta = self._post_multipart()

        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(Devolucion.objects.count(), 1)

    def test_get_reporte_devuelve_pdf_para_descarga(self):
        self._iniciar_sesion(self.gestor)
        creacion = self._post_multipart()
        devolucion_id = creacion.json()["devolucion_id"]

        respuesta = self.client.get(f"/api/prestamos/devoluciones/{devolucion_id}/reporte/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertIn(
            f'reporte-dano-prestamo-{self.prestamo.id}.pdf',
            respuesta["Content-Disposition"],
        )
        contenido = b"".join(respuesta.streaming_content)
        self.assertEqual(contenido[:4], b"%PDF")

    def test_get_reporte_de_devolucion_sin_dano_responde_404(self):
        self._iniciar_sesion(self.gestor)
        creacion = self.client.post(
            self.url,
            {
                "checklist": [
                    {"elemento": "Carcasa", "estado": "sin_cambios", "observacion": ""},
                    {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
                ]
            },
            format="json",
        )
        devolucion_id = creacion.json()["devolucion_id"]

        respuesta = self.client.get(f"/api/prestamos/devoluciones/{devolucion_id}/reporte/")

        self.assertEqual(respuesta.status_code, 404)

    def test_get_reporte_inexistente_responde_404(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get("/api/prestamos/devoluciones/99999/reporte/")

        self.assertEqual(respuesta.status_code, 404)

    def test_get_reporte_como_administrador_responde_200(self):
        self._iniciar_sesion(self.gestor)
        creacion = self._post_multipart()
        devolucion_id = creacion.json()["devolucion_id"]
        self._iniciar_sesion(self.administrador)

        respuesta = self.client.get(f"/api/prestamos/devoluciones/{devolucion_id}/reporte/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")


class ReportesDevolucionAPITestCase(DevolucionBaseTestCase):
    """Listado paginado de reportes de daños para su consulta (RN10, T11.14)."""

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.administrador = crear_usuario(
            "admin-reportes@unsa.edu.pe", "10000025", rol="administrador"
        )
        self.otro_gestor = crear_usuario(
            "gestor-reportes@unsa.edu.pe", "10000026", rol="gestor"
        )
        self.url = "/api/prestamos/devoluciones/reportes/"
        self.checklist_dano = [
            {
                "elemento": "Carcasa",
                "estado": "dano_parcial",
                "observacion": "Rasguño",
            },
            {"elemento": "Cable", "estado": "sin_cambios", "observacion": ""},
        ]
        self.devolucion = self._devolver(checklist=self.checklist_dano)

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def _devolver_otro_prestamo(self):
        otro_material = crear_material(codigo_material="EQ-REPORTES-OTRO")
        prestamo = registrar_prestamo(
            dni_prestatario=self.prestatario.dni,
            material_id=otro_material.id,
            tiempo_prestamo_dias=3,
            checklist_inicial=CHECKLIST,
            registrado_por=self.gestor,
        )
        return registrar_devolucion(
            prestamo_id=prestamo.id,
            checklist_devolucion=self.checklist_ok,
            realizado_por=self.gestor,
        )

    def test_listado_sin_sesion_responde_403(self):
        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 403)

    def test_listado_como_prestatario_responde_403(self):
        self._iniciar_sesion(self.prestatario)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 403)

    def test_listado_como_gestor_devuelve_formato_paginado(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(f"{self.url}?page=1&page_size=10")

        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        datos = respuesta.json()
        self.assertEqual(datos["count"], 1)
        self.assertIsNone(datos["next"])
        self.assertIsNone(datos["previous"])
        fila = datos["results"][0]
        self.assertEqual(fila["devolucion_id"], self.devolucion.id)
        self.assertEqual(fila["prestamo_id"], self.prestamo.id)
        self.assertEqual(fila["material_codigo"], self.material.codigo_material)
        self.assertEqual(fila["codigo_ejemplar"], self.prestamo.instancia.codigo_ejemplar)
        self.assertEqual(fila["prestatario_nombre"], "Ana Torres")
        self.assertEqual(fila["gestor_nombre"], "Ana Torres")
        self.assertEqual(fila["dano"], "dano_parcial")
        self.assertEqual(fila["deduccion_dano"], 30)
        self.assertEqual(fila["cobro_economico"], "40.00")
        self.assertIn("reporte_url", fila)
        self.assertTrue(fila["reporte_url"].endswith(".pdf"))

    def test_listado_como_administrador_devuelve_200(self):
        self._iniciar_sesion(self.administrador)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(respuesta.json()["count"], 1)

    def test_listado_excluye_devoluciones_sin_reporte(self):
        self._devolver_otro_prestamo()
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(self.url)

        datos = respuesta.json()
        self.assertEqual(datos["count"], 1)
        self.assertEqual(datos["results"][0]["prestamo_id"], self.prestamo.id)

    def test_filtro_por_dano(self):
        self._iniciar_sesion(self.gestor)

        parcial = self.client.get(f"{self.url}?dano=dano_parcial")
        total = self.client.get(f"{self.url}?dano=dano_total")

        self.assertEqual(parcial.json()["count"], 1)
        self.assertEqual(total.json()["count"], 0)

    def test_filtro_por_rango_de_fechas(self):
        self._iniciar_sesion(self.gestor)
        hoy = timezone.localdate().isoformat()
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()

        desde_hoy = self.client.get(f"{self.url}?fecha_desde={hoy}")
        desde_manana = self.client.get(f"{self.url}?fecha_desde={manana}")
        hasta_hoy = self.client.get(f"{self.url}?fecha_hasta={hoy}")

        self.assertEqual(desde_hoy.json()["count"], 1)
        self.assertEqual(desde_manana.json()["count"], 0)
        self.assertEqual(hasta_hoy.json()["count"], 1)

    def test_filtro_por_gestor(self):
        self._iniciar_sesion(self.gestor)

        propio = self.client.get(f"{self.url}?gestor_id={self.gestor.id}")
        ajeno = self.client.get(f"{self.url}?gestor_id={self.otro_gestor.id}")

        self.assertEqual(propio.json()["count"], 1)
        self.assertEqual(ajeno.json()["count"], 0)

    def test_dano_invalido_responde_400(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(f"{self.url}?dano=algo_invalido")

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("dano", respuesta.json())

    def test_fecha_invalida_responde_400(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(f"{self.url}?fecha_desde=ayer")

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("fecha_desde", respuesta.json())

    def test_rango_de_fechas_invertido_responde_400(self):
        self._iniciar_sesion(self.gestor)
        hoy = timezone.localdate().isoformat()
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()

        respuesta = self.client.get(
            f"{self.url}?fecha_desde={manana}&fecha_hasta={hoy}"
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("fecha_desde", respuesta.json())

    def test_gestor_id_no_entero_responde_400(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(f"{self.url}?gestor_id=abc")

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("gestor_id", respuesta.json())

    def test_parametro_desconocido_responde_400(self):
        self._iniciar_sesion(self.gestor)

        respuesta = self.client.get(f"{self.url}?ordenar=fecha")

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("ordenar", respuesta.json())


class LimitesPrestamosActivosTestCase(TestCase):
    """Reglas de negocio: límite de préstamos concurrentes por Tier (2, 3, 5), morosidad y tope de reputación."""

    def setUp(self):
        self.gestor = crear_usuario("gestor_limites@unsa.edu.pe", "10000001", rol="gestor")
        self.prestatario_restringido = crear_usuario(
            "restringido_lim@unsa.edu.pe",
            "10000002",
            reputacion_tier="restringido",
            reputacion_puntaje=-100,
        )
        self.prestatario_estandar = crear_usuario(
            "estandar_lim@unsa.edu.pe",
            "10000003",
            reputacion_tier="estandar",
            reputacion_puntaje=50,
        )
        self.prestatario_avanzado = crear_usuario(
            "avanzado_lim@unsa.edu.pe",
            "10000004",
            reputacion_tier="avanzado",
            reputacion_puntaje=300,
        )
        self.registrado_por = self.gestor

    def _entregar(self, usuario, material, es_excepcion=False):
        return registrar_prestamo(
            dni_prestatario=usuario.dni,
            material_id=material.id,
            tiempo_prestamo_dias=1,
            checklist_inicial=[{"elemento": "Item", "observacion": ""}],
            registrado_por=self.registrado_por,
            es_excepcion=es_excepcion,
            compromiso_responsabilidad=SimpleUploadedFile("c.pdf", b"%PDF-1.4", content_type="application/pdf") if es_excepcion else None,
            documento_identidad=SimpleUploadedFile("d.pdf", b"%PDF-1.4", content_type="application/pdf") if es_excepcion else None,
        )

    def test_restringido_permite_maximo_dos_prestamos_activos(self):
        m1 = crear_material(codigo_material="REST-01", tier_minimo_requerido="restringido")
        m2 = crear_material(codigo_material="REST-02", tier_minimo_requerido="restringido")
        m3 = crear_material(codigo_material="REST-03", tier_minimo_requerido="restringido")

        self._entregar(self.prestatario_restringido, m1)
        self._entregar(self.prestatario_restringido, m2)

        # El 3er préstamo debe ser rechazado
        with self.assertRaises(PrestamoError) as ctx:
            self._entregar(self.prestatario_restringido, m3)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("límite máximo de préstamos activos", ctx.exception.mensaje)

    def test_estandar_permite_maximo_tres_prestamos_activos(self):
        materiales = [
            crear_material(codigo_material=f"EST-{i:02d}", tier_minimo_requerido="estandar")
            for i in range(1, 5)
        ]
        self._entregar(self.prestatario_estandar, materiales[0])
        self._entregar(self.prestatario_estandar, materiales[1])
        self._entregar(self.prestatario_estandar, materiales[2])

        # El 4to préstamo debe ser rechazado
        with self.assertRaises(PrestamoError) as ctx:
            self._entregar(self.prestatario_estandar, materiales[3])
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("límite máximo de préstamos activos", ctx.exception.mensaje)

    def test_avanzado_permite_maximo_cinco_prestamos_activos(self):
        materiales = [
            crear_material(codigo_material=f"AV-{i:02d}", tier_minimo_requerido="avanzado")
            for i in range(1, 7)
        ]
        for i in range(5):
            self._entregar(self.prestatario_avanzado, materiales[i])

        # El 6to préstamo debe ser rechazado
        with self.assertRaises(PrestamoError) as ctx:
            self._entregar(self.prestatario_avanzado, materiales[5])
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("límite máximo de préstamos activos", ctx.exception.mensaje)

    def test_prestamo_por_excepcion_ocupa_cupo_activo(self):
        # Usuario restringido con 1 préstamo normal
        m_normal = crear_material(codigo_material="EXC-01", tier_minimo_requerido="restringido")
        self._entregar(self.prestatario_restringido, m_normal)

        # Préstamo excepcional de material avanzado
        m_avanzado1 = crear_material(codigo_material="EXC-02", tier_minimo_requerido="avanzado")
        self._entregar(self.prestatario_restringido, m_avanzado1, es_excepcion=True)

        # Ahora tiene 2 préstamos activos (alcanzó el límite de Restringido). El siguiente debe fallar:
        m_avanzado2 = crear_material(codigo_material="EXC-03", tier_minimo_requerido="avanzado")
        with self.assertRaises(PrestamoError) as ctx:
            self._entregar(self.prestatario_restringido, m_avanzado2, es_excepcion=True)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("límite máximo de préstamos activos", ctx.exception.mensaje)

    def test_usuario_con_prestamo_vencido_queda_bloqueado_para_nuevas_entregas(self):
        m1 = crear_material(codigo_material="VENC-01", tier_minimo_requerido="estandar")
        p1 = self._entregar(self.prestatario_estandar, m1)

        # Marcamos p1 como vencido (solo tiene 1 activo de un máx de 3)
        p1.fecha_limite = timezone.now() - timedelta(hours=2)
        p1.estado = "vencido"
        p1.save(update_fields=["fecha_limite", "estado"])

        m2 = crear_material(codigo_material="VENC-02", tier_minimo_requerido="estandar")
        with self.assertRaises(PrestamoError) as ctx:
            self._entregar(self.prestatario_estandar, m2)

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("préstamo vencido pendiente de devolución", ctx.exception.mensaje)

    def test_devolucion_aplica_tope_semanal_de_reputacion(self):
        m = crear_material(codigo_material="TOPE-01", tier_minimo_requerido="estandar")
        m.bonificacion_tiempo = 20
        m.save(update_fields=["bonificacion_tiempo"])

        # Prestatario estándar tiene tope de 60 pts
        # Simulemos que ya ganó 50 pts esta semana
        from apps.usuarios.models import TransaccionReputacion
        with patch(
            "apps.prestamos.services.timezone.now",
            return_value=_proxima_entrega_en_horario(),
        ):
            TransaccionReputacion.objects.create(
                usuario=self.prestatario_estandar,
                fecha=timezone.now(),
                tipo="bonificacion_devolucion",
                puntos_delta=50,
                puntos_solicitados=50,
            )

            p = self._entregar(self.prestatario_estandar, m)
            puntaje_antes = self.prestatario_estandar.reputacion_puntaje

            dev = registrar_devolucion(
                prestamo_id=p.id,
                checklist_devolucion=[{"elemento": "Item", "estado": "sin_cambios", "observacion": ""}],
                realizado_por=self.gestor,
                fecha_devolucion=p.fecha_limite - timedelta(hours=1),
            )

        # La bonificación base era 20, pero solo le quedaban 10 para llegar a 60
        self.assertEqual(dev.resultado["bonificacion_base"], 20)
        self.assertEqual(dev.resultado["bonificacion"], 10)
        self.assertTrue(dev.resultado["tope_semanal_alcanzado"])

        self.prestatario_estandar.refresh_from_db()
        self.assertEqual(self.prestatario_estandar.reputacion_puntaje, puntaje_antes + 10)

    def test_devolucion_a_tiempo_con_dano_registra_tipo_sancion_y_no_bonificacion(self):
        from apps.usuarios.models import TransaccionReputacion

        material = crear_material(
            codigo_material="AUD-DANO-01",
            tier_minimo_requerido="estandar",
            bonificacion_tiempo=10,
            deduccion_dano_parcial=30,
        )
        prestamo = self._entregar(self.prestatario_estandar, material)

        with (
            patch.object(
                FotoChecklist._meta.get_field("imagen"),
                "storage",
                _ALMACENAMIENTO_FOTOS_TEST,
            ),
            patch.object(
                Devolucion._meta.get_field("reporte"),
                "storage",
                _ALMACENAMIENTO_FOTOS_TEST,
            ),
        ):
            registrar_devolucion(
                prestamo_id=prestamo.id,
                checklist_devolucion=[{"elemento": "Item", "estado": "dano_parcial", "observacion": "Roto"}],
                fotos_checklist=[crear_foto_checklist()],
                realizado_por=self.gestor,
                fecha_devolucion=prestamo.fecha_limite - timedelta(minutes=30),
            )

        tx = TransaccionReputacion.objects.filter(prestamo_id=prestamo.id).get()
        self.assertEqual(tx.tipo, "sancion_dano_parcial")
        self.assertEqual(tx.puntos_delta, -20)

    def test_devolucion_en_tiempo_de_gracia_sin_dano_no_registra_sancion_tardanza(self):
        from apps.usuarios.models import TransaccionReputacion

        material = crear_material(codigo_material="AUD-GRACIA-01", tier_minimo_requerido="estandar")
        prestamo = self._entregar(self.prestatario_estandar, material)

        dev = registrar_devolucion(
            prestamo_id=prestamo.id,
            checklist_devolucion=[{"elemento": "Item", "estado": "sin_cambios", "observacion": ""}],
            realizado_por=self.gestor,
            fecha_devolucion=prestamo.fecha_limite + timedelta(minutes=15),
        )

        self.assertTrue(dev.resultado["en_tiempo_gracia"])
        self.assertEqual(dev.resultado["puntos_delta"], 0)
        self.assertFalse(TransaccionReputacion.objects.filter(prestamo_id=prestamo.id).exists())

    def test_conversion_reserva_con_garantia_permite_reemplazar_un_solo_pdf(self):
        from apps.reservas.models import Reserva

        material = crear_material(
            codigo_material="AUD-GAR-01",
            tier_minimo_requerido="avanzado",
            es_alto_valor=True,
        )
        instancia = material.instancias.get()
        ahora = _proxima_entrega_en_horario()
        reserva = Reserva.objects.create(
            usuario=self.prestatario_avanzado,
            material=material,
            instancia=instancia,
            fecha_inicio=ahora,
            fecha_fin=ahora + timedelta(hours=2),
            estado="reservada",
            fecha_confirmacion=ahora,
            fecha_limite_recojo=ahora + timedelta(minutes=30),
            justificacion="Reserva con garantía completa",
        )
        instancia.estado = "reservado"
        instancia.save(update_fields=["estado", "updated_at"])

        with storage_garantias_temporal():
            garantia_original = Garantia.objects.create(
                reserva=reserva,
                estado="registrada",
                documento_identidad=crear_pdf("dni_original.pdf"),
                compromiso_responsabilidad=crear_pdf("compromiso_original.pdf"),
                fecha_registro=ahora,
            )
            doc_original = garantia_original.documento_identidad.name
            comp_original = garantia_original.compromiso_responsabilidad.name
            with patch("apps.prestamos.services.timezone.now", return_value=ahora + timedelta(minutes=5)):
                prestamo = registrar_prestamo(
                    dni_prestatario=self.prestatario_avanzado.dni,
                    material_id=material.id,
                    instancia_id=instancia.id,
                    reserva_id=reserva.id,
                    tiempo_prestamo_minutos=120,
                    checklist_inicial=CHECKLIST,
                    registrado_por=self.gestor,
                    documento_identidad=crear_pdf("dni_reemplazo.pdf"),
                )
            prestamo.garantia.refresh_from_db()
            self.assertNotEqual(prestamo.garantia.documento_identidad.name, doc_original)
            self.assertEqual(prestamo.garantia.compromiso_responsabilidad.name, comp_original)

    def test_busqueda_prestatarios_e_historial_ignora_tildes(self):
        from apps.prestamos.services import buscar_prestatarios_por_dni

        usuario_tilde = crear_usuario(
            "josue.rodriguez@unsa.edu.pe",
            "88990011",
            nombre="Josué",
            apellido="Rodríguez",
        )
        material = crear_material(codigo_material="AUD-TILDE-01", tier_minimo_requerido="estandar")
        self._entregar(usuario_tilde, material)

        encontrados = list(buscar_prestatarios_por_dni("josue rodriguez"))
        self.assertEqual([u.dni for u in encontrados], ["88990011"])

        historial = list(consultar_historial_prestamos(nombre="josue rodriguez"))
        self.assertEqual(len(historial), 1)
        self.assertEqual(historial[0].usuario_id, usuario_tilde.id)

    def test_rechaza_segundo_prestamo_simultaneo_del_mismo_material_con_stock_disponible(self):
        material = crear_material(
            codigo_material="MAT-DUP-01",
            tier_minimo_requerido="estandar",
            stock=2,
        )
        instancias = list(material.instancias.order_by("codigo_ejemplar"))

        prestamo = self._entregar(self.prestatario_estandar, material)
        self.assertEqual(prestamo.instancia_id, instancias[0].id)

        with self.assertRaises(PrestamoError) as ctx:
            registrar_prestamo(
                dni_prestatario=self.prestatario_estandar.dni,
                material_id=material.id,
                instancia_id=instancias[1].id,
                tiempo_prestamo_dias=1,
                checklist_inicial=[{"elemento": "Item", "observacion": ""}],
                registrado_por=self.gestor,
            )

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.campo, "material_id")
        self.assertIn("ya tiene un ejemplar en préstamo de este material", ctx.exception.mensaje)
        instancias[1].refresh_from_db()
        self.assertEqual(instancias[1].estado, "disponible")

    def test_rechaza_prestamo_excepcional_duplicado_del_mismo_material(self):
        material = crear_material(
            codigo_material="MAT-DUP-EXC",
            tier_minimo_requerido="avanzado",
            stock=2,
        )

        self._entregar(self.prestatario_restringido, material, es_excepcion=True)

        with self.assertRaises(PrestamoError) as ctx:
            self._entregar(self.prestatario_restringido, material, es_excepcion=True)

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.campo, "material_id")
        self.assertIn("ya tiene un ejemplar en préstamo de este material", ctx.exception.mensaje)

    def test_permite_otro_material_en_paralelo_y_mismo_material_tras_devolucion(self):
        m1 = crear_material(codigo_material="MAT-DUP-02", tier_minimo_requerido="estandar", stock=2)
        m2 = crear_material(codigo_material="MAT-DUP-03", tier_minimo_requerido="estandar", stock=1)

        p1 = self._entregar(self.prestatario_estandar, m1)
        p2 = self._entregar(self.prestatario_estandar, m2)
        self.assertEqual(p2.material_id, m2.id)

        registrar_devolucion(
            prestamo_id=p1.id,
            checklist_devolucion=[{"elemento": "Item", "estado": "sin_cambios", "observacion": ""}],
            realizado_por=self.gestor,
        )

        p3 = self._entregar(self.prestatario_estandar, m1)
        self.assertEqual(p3.material_id, m1.id)
        self.assertEqual(p3.estado, "activo")

    def test_rechaza_conversion_reserva_si_prestatario_aun_tiene_ejemplar_del_mismo_material(self):
        from apps.reservas.models import Reserva

        material = crear_material(
            codigo_material="MAT-DUP-RES",
            tier_minimo_requerido="avanzado",
            stock=2,
        )
        instancias = list(material.instancias.order_by("codigo_ejemplar"))
        ahora = _proxima_entrega_en_horario()

        with patch("apps.prestamos.services.timezone.now", return_value=ahora):
            registrar_prestamo(
                dni_prestatario=self.prestatario_avanzado.dni,
                material_id=material.id,
                instancia_id=instancias[0].id,
                tiempo_prestamo_minutos=120,
                checklist_inicial=CHECKLIST,
                registrado_por=self.gestor,
            )

            reserva = Reserva.objects.create(
                usuario=self.prestatario_avanzado,
                material=material,
                instancia=instancias[1],
                fecha_inicio=ahora,
                fecha_fin=ahora + timedelta(hours=2),
                estado="reservada",
                fecha_confirmacion=ahora,
                fecha_limite_recojo=ahora + timedelta(minutes=30),
                justificacion="Segunda unidad del mismo material",
            )
            instancias[1].estado = "reservado"
            instancias[1].save(update_fields=["estado", "updated_at"])

            with self.assertRaises(PrestamoError) as ctx:
                registrar_prestamo(
                    dni_prestatario=self.prestatario_avanzado.dni,
                    material_id=material.id,
                    instancia_id=instancias[1].id,
                    reserva_id=reserva.id,
                    tiempo_prestamo_minutos=120,
                    checklist_inicial=CHECKLIST,
                    registrado_por=self.gestor,
                )

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.campo, "material_id")
        reserva.refresh_from_db()
        self.assertEqual(reserva.estado, "reservada")

    def test_endpoint_elegibilidad_expone_materiales_prestados_y_api_bloquea_duplicado(self):
        ahora = _proxima_entrega_en_horario()
        material = crear_material(
            codigo_material="MAT-DUP-API",
            tier_minimo_requerido="estandar",
            stock=2,
        )
        instancias = list(material.instancias.order_by("codigo_ejemplar"))

        with (
            patch("apps.prestamos.services.timezone.now", return_value=ahora),
            patch.object(
                FotoChecklist._meta.get_field("imagen"),
                "storage",
                _ALMACENAMIENTO_FOTOS_TEST,
            ),
        ):
            cliente = APIClient()
            sesion = cliente.session
            sesion[CLAVE_SESION_USUARIO_ID] = self.gestor.id
            sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = ahora.isoformat()
            sesion.save()

            resp_antes = cliente.get(
                f"/api/usuarios/elegibilidad-prestamo/?dni={self.prestatario_estandar.dni}"
            )
            self.assertEqual(resp_antes.status_code, 200)
            self.assertEqual(resp_antes.json()["materiales_prestados_ids"], [])

            prestamo = self._entregar(self.prestatario_estandar, material)

            resp_activo = cliente.get(
                f"/api/usuarios/elegibilidad-prestamo/?dni={self.prestatario_estandar.dni}"
            )
            self.assertEqual(resp_activo.status_code, 200)
            self.assertEqual(resp_activo.json()["materiales_prestados_ids"], [str(material.id)])

            resp_dup = cliente.post(
                "/api/prestamos/",
                data={
                    "dni_prestatario": self.prestatario_estandar.dni,
                    "material_id": str(material.id),
                    "instancia_id": str(instancias[1].id),
                    "tiempo_prestamo_minutos": 120,
                    "fecha_fin": (ahora + timedelta(hours=2)).isoformat(),
                    "checklist_inicial": json.dumps([{"elemento": "Carcasa", "observacion": ""}]),
                    "foto_checklist_0": crear_foto_checklist(),
                },
                format="multipart",
            )
            self.assertEqual(resp_dup.status_code, 409, resp_dup.content)
            self.assertIn("material_id", resp_dup.json())

            registrar_devolucion(
                prestamo_id=prestamo.id,
                checklist_devolucion=[{"elemento": "Item", "estado": "sin_cambios", "observacion": ""}],
                realizado_por=self.gestor,
                fecha_devolucion=ahora + timedelta(hours=1),
            )

            resp_despues = cliente.get(
                f"/api/usuarios/elegibilidad-prestamo/?dni={self.prestatario_estandar.dni}"
            )
            self.assertEqual(resp_despues.status_code, 200)
            self.assertEqual(resp_despues.json()["materiales_prestados_ids"], [])


class JustificacionTardanzaYBalancePuntosTestCase(TestCase):
    """Pruebas de PRTCAD-254 (justificación/exoneración de retraso) y PRTCAD-255 (balance de puntos)."""

    def setUp(self):
        self.gestor = crear_usuario("gestor_prtcad254@unsa.edu.pe", "51000001", rol="gestor")
        self.prestatario = crear_usuario(
            "prest_prtcad254@unsa.edu.pe",
            "51000002",
            reputacion_tier="estandar",
            reputacion_puntaje=50,
        )
        self.material = crear_material(
            codigo_material="MAT-254-01",
            tier_minimo_requerido="estandar",
            bonificacion_tiempo=15,
            deduccion_tardanza=10,
            deduccion_dano_parcial=30,
            deduccion_dano_total=60,
        )

    def _cliente_autenticado(self, usuario, ahora=None):
        cliente = APIClient()
        sesion = cliente.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = (ahora or timezone.now()).isoformat()
        sesion.save()
        return cliente

    def _crear_prestamo(self, material=None):
        mat = material or self.material
        return registrar_prestamo(
            dni_prestatario=self.prestatario.dni,
            material_id=mat.id,
            tiempo_prestamo_dias=1,
            checklist_inicial=[{"elemento": "Equipo", "observacion": ""}],
            registrado_por=self.gestor,
        )

    def test_devolucion_tardia_acepta_justificacion_opcional_sin_exonerar(self):
        prestamo = self._crear_prestamo()
        fecha_tardia = prestamo.fecha_limite + timedelta(days=1, hours=2)

        devolucion = registrar_devolucion(
            prestamo_id=prestamo.id,
            checklist_devolucion=[{"elemento": "Equipo", "estado": "sin_cambios", "observacion": ""}],
            realizado_por=self.gestor,
            fecha_devolucion=fecha_tardia,
            justificacion_tardanza="Retraso por tráfico en transporte público.",
            tardanza_justificada=False,
        )

        self.assertEqual(devolucion.justificacion_tardanza, "Retraso por tráfico en transporte público.")
        self.assertFalse(devolucion.tardanza_justificada)
        self.assertEqual(devolucion.resultado["dias_tardanza"], 2)
        self.assertEqual(devolucion.resultado["deduccion_tardanza"], 20)
        self.assertEqual(devolucion.resultado["puntos_delta"], -20)
        self.prestatario.refresh_from_db()
        self.assertEqual(self.prestatario.reputacion_puntaje, 30)

    def test_devolucion_tardia_con_exoneracion_anula_deduccion_sin_bonificacion(self):
        from apps.usuarios.models import TransaccionReputacion

        prestamo = self._crear_prestamo()
        fecha_tardia = prestamo.fecha_limite + timedelta(days=1, hours=2)

        devolucion = registrar_devolucion(
            prestamo_id=prestamo.id,
            checklist_devolucion=[{"elemento": "Equipo", "estado": "sin_cambios", "observacion": ""}],
            realizado_por=self.gestor,
            fecha_devolucion=fecha_tardia,
            justificacion_tardanza="Descanso médico acreditado en secretaría.",
            tardanza_justificada=True,
        )

        self.assertTrue(devolucion.tardanza_justificada)
        self.assertEqual(devolucion.justificacion_tardanza, "Descanso médico acreditado en secretaría.")
        self.assertEqual(devolucion.resultado["dias_tardanza"], 2)
        self.assertEqual(devolucion.resultado["deduccion_tardanza_base"], 20)
        self.assertEqual(devolucion.resultado["deduccion_tardanza"], 0)
        self.assertEqual(devolucion.resultado["bonificacion"], 0)
        self.assertEqual(devolucion.resultado["puntos_delta"], 0)
        self.prestatario.refresh_from_db()
        self.assertEqual(self.prestatario.reputacion_puntaje, 50)
        self.assertFalse(TransaccionReputacion.objects.filter(prestamo_id=prestamo.id).exists())

    def test_devolucion_tardia_exonerada_exige_motivo(self):
        prestamo = self._crear_prestamo()
        fecha_tardia = prestamo.fecha_limite + timedelta(hours=3)

        with self.assertRaises(PrestamoError) as ctx:
            registrar_devolucion(
                prestamo_id=prestamo.id,
                checklist_devolucion=[{"elemento": "Equipo", "estado": "sin_cambios", "observacion": ""}],
                realizado_por=self.gestor,
                fecha_devolucion=fecha_tardia,
                justificacion_tardanza="   ",
                tardanza_justificada=True,
            )

        self.assertEqual(ctx.exception.campo, "justificacion_tardanza")
        self.assertIn("motivo del retraso", ctx.exception.mensaje)

    def test_devolucion_tardia_exonerada_con_dano_aplica_solo_dano_y_genera_pdf(self):
        prestamo = self._crear_prestamo()
        fecha_tardia = prestamo.fecha_limite + timedelta(hours=4)

        with (
            patch.object(FotoChecklist._meta.get_field("imagen"), "storage", _ALMACENAMIENTO_FOTOS_TEST),
            patch.object(Devolucion._meta.get_field("reporte"), "storage", _ALMACENAMIENTO_FOTOS_TEST),
        ):
            devolucion = registrar_devolucion(
                prestamo_id=prestamo.id,
                checklist_devolucion=[
                    {"elemento": "Equipo", "estado": "dano_parcial", "observacion": "Carcasa rayada"}
                ],
                fotos_checklist=[crear_foto_checklist()],
                realizado_por=self.gestor,
                fecha_devolucion=fecha_tardia,
                justificacion_tardanza="Cierre de campus por emergencia.",
                tardanza_justificada=True,
            )

        self.assertEqual(devolucion.resultado["deduccion_tardanza"], 0)
        self.assertEqual(devolucion.resultado["deduccion_dano"], 30)
        self.assertEqual(devolucion.resultado["puntos_delta"], -30)
        self.assertTrue(bool(devolucion.reporte))

    def test_api_estimar_y_registrar_exoneracion_y_balance_puntos_en_tarjetas(self):
        ahora = _proxima_entrega_en_horario()
        material_2 = crear_material(
            codigo_material="MAT-255-02",
            tier_minimo_requerido="estandar",
            bonificacion_tiempo=15,
            deduccion_tardanza=10,
        )

        with patch("apps.prestamos.services.timezone.now", return_value=ahora):
            prestamo_a_tiempo = self._crear_prestamo(self.material)
            prestamo_tardio = self._crear_prestamo(material_2)

            cliente_prest = self._cliente_autenticado(self.prestatario, ahora)
            cliente_gestor = self._cliente_autenticado(self.gestor, ahora)

            # Activos: balance_puntos debe ser None
            mis_activos = cliente_prest.get("/api/prestamos/mis-prestamos/").json()
            self.assertTrue(all(item["balance_puntos"] is None for item in mis_activos))

            # Devolver el primero a tiempo (+15 pts)
            registrar_devolucion(
                prestamo_id=prestamo_a_tiempo.id,
                checklist_devolucion=[{"elemento": "Equipo", "estado": "sin_cambios", "observacion": ""}],
                realizado_por=self.gestor,
                fecha_devolucion=ahora + timedelta(hours=2),
            )

        # Estimar el segundo con 1 día de tardanza y exoneración vía API
        fecha_tardia = prestamo_tardio.fecha_limite + timedelta(hours=3)
        with patch("apps.prestamos.services.timezone.now", return_value=fecha_tardia):
            cliente_gestor = self._cliente_autenticado(self.gestor, fecha_tardia)
            est = cliente_gestor.post(
                f"/api/prestamos/{prestamo_tardio.id}/devolucion/estimar/",
                data={
                    "checklist": [{"elemento": "Equipo", "estado": "sin_cambios", "observacion": ""}],
                    "justificacion_tardanza": "Autorizado por docente",
                    "tardanza_justificada": True,
                },
                format="json",
            )
            self.assertEqual(est.status_code, 200, est.content)
            self.assertEqual(est.json()["deduccion_tardanza"], 0)
            self.assertEqual(est.json()["deduccion_tardanza_base"], 10)
            self.assertTrue(est.json()["tardanza_justificada"])
            self.assertEqual(est.json()["puntos_delta"], 0)

            reg = cliente_gestor.post(
                f"/api/prestamos/{prestamo_tardio.id}/devolucion/",
                data={
                    "checklist": json.dumps(
                        [{"elemento": "Equipo", "estado": "sin_cambios", "observacion": ""}]
                    ),
                    "justificacion_tardanza": "Autorizado por docente",
                    "tardanza_justificada": "true",
                },
                format="multipart",
            )
            self.assertEqual(reg.status_code, 201, reg.content)
            self.assertEqual(reg.json()["puntos_delta"], 0)
            self.assertTrue(reg.json()["tardanza_justificada"])

            # Verificar balance_puntos en Mis Préstamos, Historial y Detalle (PRTCAD-255)
            cliente_prest = self._cliente_autenticado(self.prestatario, fecha_tardia)
            mis_lista = cliente_prest.get("/api/prestamos/mis-prestamos/").json()
            por_id = {item["id"]: item for item in mis_lista}
            self.assertEqual(por_id[prestamo_a_tiempo.id]["balance_puntos"], 15)
            self.assertEqual(por_id[prestamo_tardio.id]["balance_puntos"], 0)

            hist_lista = cliente_gestor.get("/api/prestamos/historial/").json()["results"]
            hist_por_id = {item["id"]: item for item in hist_lista}
            self.assertEqual(hist_por_id[prestamo_a_tiempo.id]["balance_puntos"], 15)
            self.assertEqual(hist_por_id[prestamo_tardio.id]["balance_puntos"], 0)

            detalle = cliente_gestor.get(f"/api/prestamos/{prestamo_tardio.id}/historial/").json()
            self.assertEqual(detalle["balance_puntos"], 0)
            self.assertTrue(detalle["tardanza_justificada"])
            self.assertEqual(detalle["justificacion_tardanza"], "Autorizado por docente")
            self.assertEqual(detalle["resultado_devolucion"]["deduccion_tardanza"], 0)


class PrestamoDirectoReservaFuturaTestCase(TestCase):
    """Pruebas de préstamo directo sobre ejemplares con reservas futuras y su devolución."""

    def setUp(self):
        self.gestor = crear_usuario("gestor_rf@unsa.edu.pe", "52000001", rol="gestor")
        self.prestatario_reserva = crear_usuario(
            "prest_rf_res@unsa.edu.pe",
            "52000002",
            reputacion_tier="estandar",
            reputacion_puntaje=50,
        )
        self.prestatario_directo = crear_usuario(
            "prest_rf_dir@unsa.edu.pe",
            "52000003",
            reputacion_tier="estandar",
            reputacion_puntaje=50,
        )
        self.material = crear_material(
            codigo_material="MAT-RF-01",
            tier_minimo_requerido="estandar",
            tiempo_maximo_prestamo=1440 * 3,
        )
        self.instancia = self.material.instancias.first()

    def _crear_reserva_futura(self, inicio, fin):
        from apps.reservas.models import Reserva

        self.instancia.estado = "reservado"
        self.instancia.save(update_fields=["estado"])
        self.material.estado = "reservado"
        self.material.save(update_fields=["estado"])
        return Reserva.objects.create(
            usuario=self.prestatario_reserva,
            material=self.material,
            instancia=self.instancia,
            estado="reservada",
            fecha_inicio=inicio,
            fecha_fin=fin,
            justificacion="Práctica futura",
        )

    def test_prestamo_directo_sin_choque_con_reserva_futura_y_devolucion_sin_dano_conserva_reservado(self):
        ahora = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
        # Asegurar día laborable (lunes-viernes)
        while ahora.weekday() >= 5:
            ahora += timedelta(days=1)
        reserva = self._crear_reserva_futura(
            ahora + timedelta(days=1),
            ahora + timedelta(days=1, hours=2),
        )

        with patch("apps.prestamos.services.timezone.now", return_value=ahora):
            prestamo = registrar_prestamo(
                dni_prestatario=self.prestatario_directo.dni,
                material_id=self.material.id,
                instancia_id=self.instancia.id,
                tiempo_prestamo_minutos=120,
                checklist_inicial=[{"elemento": "Equipo", "observacion": ""}],
                registrado_por=self.gestor,
            )

        self.instancia.refresh_from_db()
        self.assertEqual(self.instancia.estado, "prestado")

        registrar_devolucion(
            prestamo_id=prestamo.id,
            checklist_devolucion=[{"elemento": "Equipo", "estado": "sin_cambios", "observacion": ""}],
            realizado_por=self.gestor,
            fecha_devolucion=ahora + timedelta(hours=1),
        )
        self.instancia.refresh_from_db()
        reserva.refresh_from_db()
        self.assertEqual(self.instancia.estado, "reservado")
        self.assertEqual(reserva.estado, "reservada")

    def test_prestamo_directo_con_choque_en_minutos_calendario_es_rechazado(self):
        ahora = timezone.localtime(timezone.now()).replace(hour=15, minute=0, second=0, microsecond=0)
        while ahora.weekday() >= 4:  # lunes-jueves para que mañana sea laborable
            ahora += timedelta(days=1)
        self._crear_reserva_futura(
            ahora + timedelta(hours=18),  # 09:00 del día siguiente
            ahora + timedelta(hours=20),
        )

        with patch("apps.prestamos.services.timezone.now", return_value=ahora):
            with self.assertRaises(PrestamoError) as ctx:
                registrar_prestamo(
                    dni_prestatario=self.prestatario_directo.dni,
                    material_id=self.material.id,
                    instancia_id=self.instancia.id,
                    tiempo_prestamo_minutos=180,
                    fecha_fin=ahora + timedelta(hours=20),  # 11:00 del día siguiente
                    checklist_inicial=[{"elemento": "Equipo", "observacion": ""}],
                    registrado_por=self.gestor,
                )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.campo, "tiempo_prestamo")

    def test_devolucion_con_dano_pasa_a_mantenimiento_y_cancela_reservas_futuras(self):
        import io
        from PIL import Image

        ahora = timezone.localtime(timezone.now()).replace(hour=10, minute=0, second=0, microsecond=0)
        while ahora.weekday() >= 5:
            ahora += timedelta(days=1)
        reserva = self._crear_reserva_futura(
            ahora + timedelta(days=2),
            ahora + timedelta(days=2, hours=2),
        )

        buf = io.BytesIO()
        Image.new("RGB", (4, 4), color=(200, 30, 30)).save(buf, format="PNG")
        img_bytes = buf.getvalue()

        with patch("apps.prestamos.services.timezone.now", return_value=ahora):
            prestamo = registrar_prestamo(
                dni_prestatario=self.prestatario_directo.dni,
                material_id=self.material.id,
                instancia_id=self.instancia.id,
                tiempo_prestamo_minutos=120,
                checklist_inicial=[{"elemento": "Equipo", "observacion": ""}],
                fotos_checklist=[SimpleUploadedFile("inicial.png", img_bytes, content_type="image/png")],
                registrado_por=self.gestor,
            )

        foto_dano = SimpleUploadedFile("dano.png", img_bytes, content_type="image/png")
        with patch.object(
            FotoChecklist._meta.get_field("imagen"),
            "storage",
            _ALMACENAMIENTO_FOTOS_TEST,
        ):
            registrar_devolucion(
                prestamo_id=prestamo.id,
                checklist_devolucion=[{"elemento": "Equipo", "estado": "dano_parcial", "observacion": "Fisura"}],
                fotos_checklist=[foto_dano],
                realizado_por=self.gestor,
                fecha_devolucion=ahora + timedelta(hours=1),
            )

        self.instancia.refresh_from_db()
        reserva.refresh_from_db()
        self.assertEqual(self.instancia.estado, "en_mantenimiento")
        self.assertEqual(reserva.estado, "cancelada")
        self.assertTrue(reserva.aviso_cancelacion_pendiente)
        self.assertIn("mantenimiento", reserva.motivo_cancelacion.lower())


