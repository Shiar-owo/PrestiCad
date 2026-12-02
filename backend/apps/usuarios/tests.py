"""Tests del módulo usuarios."""
from datetime import timedelta
from io import BytesIO
from PIL import Image

from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.sessions.middleware import SessionMiddleware
from django.http import HttpResponse
from django.test import RequestFactory
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.usuarios.models import Credencial, Rol, TransaccionReputacion, Usuario
from apps.usuarios.middleware import (
    ExpiracionSesionInactividadMiddleware,
    SesionAutenticadaMiddleware,
)
from apps.usuarios.serializers import ActualizarPerfilSerializer, PerfilUsuarioSerializer
from apps.usuarios.services import (
    UsuariosError,
    actualizar_perfil,
    actualizar_reputacion,
    autenticar_usuario,
    calcular_bonificacion_con_tope_semanal,
    calcular_puntos_ganados_semana_actual,
    obtener_inicio_semana_operativa,
    obtener_perfil,
    puntaje_reputacion_ajustado,
    registrar_usuario,
    tier_por_puntaje,
)
from apps.usuarios.sesiones import CLAVE_SESION_USUARIO_ID, CLAVE_SESION_ULTIMA_ACTIVIDAD


class ReputacionServiceTestCase(SimpleTestCase):
    """Reglas puras de puntaje y asignación de Tier (HU12)."""

    def test_tier_por_puntaje_respeta_limites_de_cada_tier(self):
        casos = (
            (-350, "restringido"),
            (-51, "restringido"),
            (-50, "estandar"),
            (200, "estandar"),
            (201, "avanzado"),
            (350, "avanzado"),
        )

        for puntaje, tier_esperado in casos:
            with self.subTest(puntaje=puntaje):
                self.assertEqual(tier_por_puntaje(puntaje), tier_esperado)

    def test_puntaje_reputacion_se_recorta_a_los_limites_inclusivos(self):
        casos = (
            (-351, -350),
            (-350, -350),
            (350, 350),
            (351, 350),
        )

        for puntaje, esperado in casos:
            with self.subTest(puntaje=puntaje):
                self.assertEqual(puntaje_reputacion_ajustado(puntaje), esperado)


class ActualizarReputacionTestCase(TestCase):
    """El ajuste persiste el puntaje acotado y recalcula el Tier."""

    def setUp(self):
        self.usuario = Usuario.objects.create(
            nombre="Ana",
            apellido="García",
            email="ana.reputacion@unsa.edu.pe",
            dni="12345679",
            tipo="alumno",
            facultad="Ciencias de la Computación",
        )

    def test_aplicar_delta_persiste_puntaje_y_tier_recalculado(self):
        self.usuario.reputacion_puntaje = 195
        self.usuario.reputacion_tier = "estandar"
        self.usuario.save(update_fields=["reputacion_puntaje", "reputacion_tier"])

        puntaje = actualizar_reputacion(self.usuario, 10)
        self.usuario.refresh_from_db()

        self.assertEqual(puntaje, 205)
        self.assertEqual(self.usuario.reputacion_puntaje, 205)
        self.assertEqual(self.usuario.reputacion_tier, "avanzado")

    def test_delta_no_permite_superar_trescientos_cincuenta_y_recalcula_tier(self):
        self.usuario.reputacion_puntaje = 340
        self.usuario.reputacion_tier = "avanzado"
        self.usuario.save(update_fields=["reputacion_puntaje", "reputacion_tier"])

        puntaje = actualizar_reputacion(self.usuario, 25)
        self.usuario.refresh_from_db()

        self.assertEqual(puntaje, 350)
        self.assertEqual(self.usuario.reputacion_puntaje, 350)
        self.assertEqual(self.usuario.reputacion_tier, "avanzado")


class TopeSemanalReputacionTestCase(TestCase):
    """Reglas de negocio del tope semanal de puntos ganados (lunes a viernes)."""

    def setUp(self):
        self.usuario_restringido = Usuario.objects.create(
            nombre="Carlos",
            apellido="Restringido",
            email="carlos.rest@unsa.edu.pe",
            dni="11112222",
            tipo="alumno",
            facultad="Ingeniería",
            reputacion_puntaje=-100,
            reputacion_tier="restringido",
        )
        self.usuario_estandar = Usuario.objects.create(
            nombre="Elena",
            apellido="Estandar",
            email="elena.est@unsa.edu.pe",
            dni="22223333",
            tipo="alumno",
            facultad="Ingeniería",
            reputacion_puntaje=50,
            reputacion_tier="estandar",
        )
        self.usuario_avanzado = Usuario.objects.create(
            nombre="Marcos",
            apellido="Avanzado",
            email="marcos.av@unsa.edu.pe",
            dni="33334444",
            tipo="alumno",
            facultad="Ingeniería",
            reputacion_puntaje=300,
            reputacion_tier="avanzado",
        )

    def test_inicio_semana_operativa_es_lunes_a_las_cero_horas(self):
        # Miércoles 18 de Noviembre de 2026 a las 14:30
        miercoles = timezone.make_aware(timezone.datetime(2026, 11, 18, 14, 30))
        inicio = obtener_inicio_semana_operativa(miercoles)
        inicio_local = timezone.localtime(inicio)
        self.assertEqual(inicio_local.weekday(), 0)  # Lunes
        self.assertEqual(inicio_local.day, 16)
        self.assertEqual(inicio_local.hour, 0)
        self.assertEqual(inicio_local.minute, 0)

    def test_puntos_ganados_semana_solo_cuenta_positivos_desde_el_lunes(self):
        ahora = timezone.now()
        lunes_actual = obtener_inicio_semana_operativa(ahora)

        # Transacción de la semana anterior (+20) -> no debe contar
        TransaccionReputacion.objects.create(
            usuario=self.usuario_estandar,
            fecha=lunes_actual - timedelta(days=2),
            tipo="bonificacion_devolucion",
            puntos_delta=20,
            puntos_solicitados=20,
        )
        # Transacción de esta semana (+15) -> debe contar
        TransaccionReputacion.objects.create(
            usuario=self.usuario_estandar,
            fecha=lunes_actual + timedelta(hours=5),
            tipo="bonificacion_devolucion",
            puntos_delta=15,
            puntos_solicitados=15,
        )
        # Deducción de esta semana (-10) -> no debe restar del acumulador de ganados
        TransaccionReputacion.objects.create(
            usuario=self.usuario_estandar,
            fecha=lunes_actual + timedelta(hours=10),
            tipo="sancion_tardanza",
            puntos_delta=-10,
            puntos_solicitados=-10,
        )
        # Otra bonificación de esta semana (+15) -> debe contar
        TransaccionReputacion.objects.create(
            usuario=self.usuario_estandar,
            fecha=lunes_actual + timedelta(hours=20),
            tipo="bonificacion_devolucion",
            puntos_delta=15,
            puntos_solicitados=15,
        )

        total_ganados = calcular_puntos_ganados_semana_actual(self.usuario_estandar, ahora=ahora)
        self.assertEqual(total_ganados, 30)

    def test_tope_restringido_maximo_treinta_con_soft_clamp(self):
        # Tier Restringido tiene tope de 30 pts
        # Primera devolución: bonificación de 20 pts -> se otorgan 20 completos
        bonif1, tope1, _, _ = calcular_bonificacion_con_tope_semanal(self.usuario_restringido, 20)
        self.assertEqual(bonif1, 20)
        self.assertFalse(tope1)

        # Registramos la transacción de 20 pts
        actualizar_reputacion(self.usuario_restringido, 20, tipo="bonificacion_devolucion")

        # Segunda devolución: bonificación de 20 pts -> solo deben otorgarse 10 pts (tope 30)
        bonif2, tope2, _, _ = calcular_bonificacion_con_tope_semanal(self.usuario_restringido, 20)
        self.assertEqual(bonif2, 10)
        self.assertTrue(tope2)

        # Registramos los 10 pts
        actualizar_reputacion(
            self.usuario_restringido,
            10,
            tipo="bonificacion_devolucion",
            puntos_solicitados=20,
            tope_aplicado=True,
        )

        # Tercera devolución: bonificación de 20 pts -> debe ser 0 (tope ya alcanzado)
        bonif3, tope3, _, _ = calcular_bonificacion_con_tope_semanal(self.usuario_restringido, 20)
        self.assertEqual(bonif3, 0)
        self.assertTrue(tope3)

    def test_tope_estandar_maximo_sesenta_y_avanzado_ochenta(self):
        # Tier Estándar: tope 60
        bonif, tope, _, tope_max = calcular_bonificacion_con_tope_semanal(self.usuario_estandar, 70)
        self.assertEqual(bonif, 60)
        self.assertTrue(tope)
        self.assertEqual(tope_max, 60)

        # Tier Avanzado: tope 80
        bonif_av, tope_av, _, tope_max_av = calcular_bonificacion_con_tope_semanal(self.usuario_avanzado, 100)
        self.assertEqual(bonif_av, 80)
        self.assertTrue(tope_av)
        self.assertEqual(tope_max_av, 80)

    def test_actualizar_reputacion_persiste_transaccion_auditable(self):
        self.assertEqual(self.usuario_estandar.transacciones_reputacion.count(), 0)

        actualizar_reputacion(
            self.usuario_estandar,
            15,
            tipo="bonificacion_devolucion",
            puntos_solicitados=15,
            prestamo_id=123,
            descripcion="Devolución puntual",
        )

        self.assertEqual(self.usuario_estandar.transacciones_reputacion.count(), 1)
        tx = self.usuario_estandar.transacciones_reputacion.first()
        self.assertEqual(tx.tipo, "bonificacion_devolucion")
        self.assertEqual(tx.puntos_delta, 15)
        self.assertEqual(tx.prestamo_id, 123)
        self.assertEqual(tx.descripcion, "Devolución puntual")



class ModuloUsuariosTestCase(SimpleTestCase):
    def test_config_del_modulo(self):
        """La app `usuarios` existe y su config es la esperada."""
        from django.apps import apps

        from apps.usuarios.apps import UsuariosConfig

        conf = apps.get_app_config("usuarios")
        self.assertIsInstance(conf, UsuariosConfig)

    def test_urls_montadas_en_api(self):
        """Las urls del modulo estan incluidas bajo /api/usuarios/."""
        from config.urls import urlpatterns

        rutas = {str(p.pattern) for p in urlpatterns}
        self.assertIn("api/usuarios/", rutas)


class RegistroUsuarioAPITestCase(APITestCase):
    """Tests del endpoint POST /api/usuarios (T01.05)."""

    URL = "/api/usuarios/"

    def _post(self, **extra):
        datos = dict(
            nombre="Juan",
            apellido="Pérez",
            email="juan.perez@unsa.edu.pe",
            dni="76543210",
            telefono="987654321",
            tipo="alumno",
            facultad="Ingeniería de Producción y Servicios",
            departamento_carrera="Ingeniería de Sistemas",
            password="ClaveSegura123",
        )
        datos.update(extra)
        return self.client.post(self.URL, datos, format="json")

    def test_registro_exitoso_devuelve_201(self):
        respuesta = self._post()

        self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED)
        cuerpo = respuesta.json()
        self.assertEqual(cuerpo["email"], "juan.perez@unsa.edu.pe")
        self.assertEqual(cuerpo["facultad"], "Ingeniería de Producción y Servicios")
        self.assertEqual(cuerpo["departamento_carrera"], "Ingeniería de Sistemas")
        self.assertEqual(cuerpo["tipo"], "alumno")
        self.assertEqual(cuerpo["estado"], "activo")
        self.assertEqual(cuerpo["reputacion_puntaje"], 0)
        self.assertNotIn("password", cuerpo)

        credencial = Credencial.objects.get()
        self.assertNotEqual(credencial.password_hash, "ClaveSegura123")

    def test_email_duplicado_devuelve_409(self):
        self._post()

        respuesta = self._post(email="JUAN.PEREZ@unsa.edu.pe", dni="12345678")

        self.assertEqual(respuesta.status_code, status.HTTP_409_CONFLICT)
        cuerpo = respuesta.json()
        self.assertIn("email", cuerpo)
        self.assertEqual(cuerpo["email"], ["El email ya está registrado."])
        self.assertEqual(Usuario.objects.count(), 1)

    def test_dni_duplicado_devuelve_409(self):
        self._post()

        respuesta = self._post(dni="76543210", email="otro@unsa.edu.pe")

        self.assertEqual(respuesta.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("dni", respuesta.json())
        self.assertEqual(Usuario.objects.count(), 1)

    def test_datos_invalidos_devuelven_400(self):
        respuesta = self._post(password="123", dni="abc", tipo="invalido")

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        cuerpo = respuesta.json()
        self.assertIn("password", cuerpo)
        self.assertIn("dni", cuerpo)
        self.assertIn("tipo", cuerpo)
        self.assertEqual(Usuario.objects.count(), 0)

    def test_facultad_obligatoria_devuelve_400(self):
        respuesta = self._post(facultad="")

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("facultad", respuesta.json())
        self.assertEqual(Usuario.objects.count(), 0)

    def test_reputacion_no_es_sobrescribible_por_http(self):
        """Enviar reputación en el POST produce 400: no es parte del contrato."""
        respuesta = self._post(reputacion_puntaje=500, reputacion_tier="avanzado")

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("reputacion_puntaje", respuesta.json())
        self.assertEqual(Usuario.objects.count(), 0)

    def test_telefono_obligatorio_sin_campo_devuelve_400(self):
        datos = dict(
            nombre="Juan",
            apellido="Pérez",
            email="juan.perez@unsa.edu.pe",
            dni="76543210",
            tipo="alumno",
            facultad="Ingeniería de Producción y Servicios",
            password="ClaveSegura123",
        )
        respuesta = self.client.post(self.URL, datos, format="json")
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("telefono", respuesta.json())

    def test_telefono_vacio_devuelve_400(self):
        respuesta = self._post(telefono="")
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("telefono", respuesta.json())

    def test_telefono_invalido_formato_devuelve_400(self):
        respuesta = self._post(telefono="no-es-un-numero")
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("telefono", respuesta.json())

    def test_telefono_invalido_prefijo_incoherente_devuelve_400(self):
        # 123456789 no es un prefijo de celular válido en Perú
        respuesta = self._post(telefono="123456789")
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("telefono", respuesta.json())

    def test_telefono_invalido_longitud_devuelve_400(self):
        # 8 dígitos en celular peruano es incompleto
        respuesta = self._post(telefono="98765432")
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("telefono", respuesta.json())

    def test_telefono_valido_peruano_se_guarda_en_e164(self):
        respuesta = self._post(telefono="987654321")
        self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(respuesta.json()["telefono"], "+51987654321")
        usuario = Usuario.objects.get(email="juan.perez@unsa.edu.pe")
        self.assertEqual(usuario.telefono, "+51987654321")

    def test_telefono_valido_internacional_se_guarda_en_e164(self):
        # Número móvil válido de Chile (+56 9 9123 4567)
        respuesta = self._post(
            email="chileno@unsa.edu.pe",
            dni="71234567",
            telefono="+56991234567",
        )
        self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(respuesta.json()["telefono"], "+56991234567")
        usuario = Usuario.objects.get(email="chileno@unsa.edu.pe")
        self.assertEqual(usuario.telefono, "+56991234567")


class ReputacionInicialTestCase(TestCase):
    """Tests del Tier inicial Neutral (T01.04).

    Al registrar un usuario la reputación inicia en Neutral: 0 puntos y
    Tier Estándar. El servicio no recibe ni permite sobrescribir estos
    valores, por lo que quedarán siempre en sus valores por defecto.
    """

    def _registrar(self, **extra):
        datos = dict(
            nombre="María",
            apellido="López",
            email="maria.lopez@unsa.edu.pe",
            dni="87654321",
            telefono="987654321",
            tipo="docente",
            facultad="Ingeniería de Producción y Servicios",
            password="ClaveSegura123",
        )
        datos.update(extra)
        return registrar_usuario(**datos)

    def test_reputacion_inicia_en_neutral_al_registrar(self):
        """Puntaje 0 y tier Estándar (Neutral) al crear el usuario."""
        usuario = self._registrar()

        self.assertEqual(usuario.reputacion_puntaje, 0)
        self.assertEqual(usuario.reputacion_tier, "estandar")

    def test_el_servicio_no_expone_campos_de_reputacion(self):
        """`registrar_usuario` no acepta parámetros de reputación.

        La reputación no se puede sobrescribir al registrar: el contrato del
        servicio no los recibe (el rechazo por HTTP se cubre en T01.05).
        """
        import inspect

        firmados = inspect.signature(registrar_usuario).parameters
        self.assertNotIn("reputacion_puntaje", firmados)
        self.assertNotIn("reputacion_tier", firmados)


class RegistrarUsuarioServiceTestCase(TestCase):
    """Tests del servicio `registrar_usuario` (T01.03)."""

    def _registrar(self, email="juan.perez@unsa.edu.pe", dni="76543210", **extra):
        datos = dict(
            nombre="Juan",
            apellido="Pérez",
            email=email,
            dni=dni,
            telefono="987654321",
            tipo="alumno",
            facultad="Ingeniería de Producción y Servicios",
            departamento_carrera="Ingeniería de Sistemas",
            password="ClaveSegura123",
        )
        datos.update(extra)
        return registrar_usuario(**datos)

    def test_registro_exitoso_crea_usuario_y_credencial(self):
        usuario = self._registrar()

        self.assertIsNotNone(usuario.pk)
        self.assertEqual(Usuario.objects.count(), 1)

        credencial = Credencial.objects.get(usuario=usuario)
        self.assertEqual(credencial.email, "juan.perez@unsa.edu.pe")
        self.assertEqual(usuario.estado, "activo")
        self.assertEqual(usuario.tipo, "alumno")
        self.assertEqual(usuario.facultad, "Ingeniería de Producción y Servicios")
        self.assertEqual(usuario.departamento_carrera, "Ingeniería de Sistemas")

    def test_password_se_almacena_hasheada(self):
        self._registrar(password="ClaveSegura123")

        credencial = Credencial.objects.get()
        self.assertNotEqual(credencial.password_hash, "ClaveSegura123")
        self.assertTrue(credencial.password_hash.startswith(("pbkdf2_", "bcrypt", "scrypt_")))
        self.assertTrue(credencial.password_hash.startswith("pbkdf2_"))

    def test_email_normalizado_a_minusculas_y_sin_espacios(self):
        usuario = self._registrar(email="  Juan.Perez@UNSA.EDU.PE  ")

        self.assertEqual(usuario.email, "juan.perez@unsa.edu.pe")
        self.assertEqual(Credencial.objects.get().email, "juan.perez@unsa.edu.pe")

    def test_email_duplicado_eleva_error(self):
        self._registrar(email="juan.perez@unsa.edu.pe")

        with self.assertRaises(UsuariosError) as ctx:
            self._registrar(email="JUAN.PEREZ@unsa.edu.pe", dni="12345678")

        self.assertEqual(ctx.exception.campo, "email")
        self.assertEqual(Usuario.objects.count(), 1)

    def test_dni_duplicado_eleva_error(self):
        self._registrar(dni="76543210")

        with self.assertRaises(UsuariosError) as ctx:
            self._registrar(dni="76543210", email="otro@unsa.edu.pe")

        self.assertEqual(ctx.exception.campo, "dni")
        self.assertEqual(ctx.exception.mensaje, "El DNI ya está registrado.")
        self.assertEqual(Usuario.objects.count(), 1)

    def test_registro_duplicado_no_deja_restos(self):
        """La creación es transaccional: no quedan usuarios ni credenciales."""
        self._registrar(email="juan.perez@unsa.edu.pe")
        with self.assertRaises(UsuariosError):
            self._registrar(email="juan.perez@unsa.edu.pe", dni="12345678")

        self.assertEqual(Usuario.objects.count(), 1)
        self.assertEqual(Credencial.objects.count(), 1)


class AuthEndpointsAPITestCase(APITestCase):
    def setUp(self):
        self.usuario = registrar_usuario(
            nombre="Luis",
            apellido="Ramos",
            email="luis.ramos@unsa.edu.pe",
            dni="11223344",
            telefono="999888777",
            tipo="alumno",
            facultad="Ingeniería de Producción y Servicios",
            departamento_carrera="Ingeniería de Sistemas",
            password="ClaveSegura123",
        )
        self.login_url = "/api/auth/login/"
        self.logout_url = "/api/auth/logout/"

    def test_login_exitoso_crea_sesion_y_devuelve_usuario(self):
        respuesta = self.client.post(
            self.login_url,
            {"email": "LUIS.RAMOS@UNSA.EDU.PE", "password": "ClaveSegura123"},
            format="json",
        )

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        cuerpo = respuesta.json()
        self.assertEqual(cuerpo["mensaje"], "Sesión iniciada correctamente.")
        self.assertEqual(cuerpo["usuario"]["email"], "luis.ramos@unsa.edu.pe")
        self.assertEqual(cuerpo["usuario"]["rol"], "prestatario")

        session = self.client.session
        self.assertEqual(session[CLAVE_SESION_USUARIO_ID], self.usuario.id)
        self.assertIn(CLAVE_SESION_ULTIMA_ACTIVIDAD, session)

    def test_login_con_credenciales_invalidas_devuelve_401(self):
        respuesta = self.client.post(
            self.login_url,
            {"email": "luis.ramos@unsa.edu.pe", "password": "incorrecta"},
            format="json",
        )

        self.assertEqual(respuesta.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(respuesta.json()["detail"], "Email o contraseña incorrectos")

    def test_logout_cierra_la_sesion(self):
        self.client.post(
            self.login_url,
            {"email": "luis.ramos@unsa.edu.pe", "password": "ClaveSegura123"},
            format="json",
        )

        respuesta = self.client.post(self.logout_url, format="json")

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        self.assertEqual(respuesta.json()["mensaje"], "Sesión cerrada correctamente.")

        session = self.client.session
        self.assertNotIn(CLAVE_SESION_USUARIO_ID, session)
        self.assertNotIn(CLAVE_SESION_ULTIMA_ACTIVIDAD, session)

    def test_login_con_cuenta_bloqueada_devuelve_423(self):
        credencial = Credencial.objects.get(usuario=self.usuario)
        credencial.failed_attempts = 5
        credencial.locked_until = timezone.now() + timezone.timedelta(minutes=15)
        credencial.save(update_fields=["failed_attempts", "locked_until"])

        respuesta = self.client.post(
            self.login_url,
            {"email": "luis.ramos@unsa.edu.pe", "password": "ClaveSegura123"},
            format="json",
        )

        self.assertEqual(respuesta.status_code, status.HTTP_423_LOCKED)
        self.assertEqual(respuesta.json()["detail"], "La cuenta está bloqueada temporalmente.")

    def test_login_con_datos_invalidos_devuelve_400(self):
        respuesta = self.client.post(
            self.login_url,
            {"email": "correo-no-valido", "password": "123"},
            format="json",
        )

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        errores = respuesta.json()
        self.assertIn("email", errores)
        self.assertIn("password", errores)


class CambioRolUsuarioAPITestCase(APITestCase):
    """La API impide cambiar el rol propio y permite gestionar otros usuarios."""

    URL = "/api/usuarios/{}/rol/"

    def setUp(self):
        self.administrador = registrar_usuario(
            nombre="Ada",
            apellido="Admin",
            email="ada.admin@unsa.edu.pe",
            dni="70000001",
            telefono="987000001",
            tipo="administrativo",
            facultad="Administración",
            password="ClaveSegura123",
        )
        self.administrador.rol = Rol.objects.get_or_create(nombre="administrador")[0]
        self.administrador.save(update_fields=["rol"])

        self.otro_usuario = registrar_usuario(
            nombre="Luis",
            apellido="Usuario",
            email="luis.usuario@unsa.edu.pe",
            dni="70000002",
            telefono="987000002",
            tipo="alumno",
            facultad="Ingeniería",
            password="ClaveSegura123",
        )
        Rol.objects.get_or_create(nombre="gestor")

        respuesta = self.client.post(
            "/api/auth/login/",
            {"email": "ada.admin@unsa.edu.pe", "password": "ClaveSegura123"},
            format="json",
        )
        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)

    def test_no_permite_cambiar_el_rol_propio(self):
        respuesta = self.client.put(
            self.URL.format(self.administrador.pk),
            {"rol": "gestor"},
            format="json",
        )
        self.administrador.refresh_from_db()

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(respuesta.json()["detail"], "No puedes cambiar tu propio rol.")
        self.assertEqual(self.administrador.rol.nombre, "administrador")

    def test_permite_cambiar_el_rol_de_otro_usuario(self):
        respuesta = self.client.put(
            self.URL.format(self.otro_usuario.pk),
            {"rol": "gestor"},
            format="json",
        )
        self.otro_usuario.refresh_from_db()

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        self.assertEqual(respuesta.json()["rol"], "gestor")
        self.assertEqual(self.otro_usuario.rol.nombre, "gestor")


class CambioEstadoUsuarioAPITestCase(APITestCase):
    """Permite al administrador desactivar y reactivar usuarios (PRTCAD-218)."""

    URL = "/api/usuarios/{}/estado/"

    def setUp(self):
        self.administrador = registrar_usuario(
            nombre="Ada",
            apellido="Admin",
            email="ada.estado@unsa.edu.pe",
            dni="71000001",
            telefono="987000003",
            tipo="administrativo",
            facultad="Administración",
            password="ClaveSegura123",
        )
        self.administrador.rol = Rol.objects.get_or_create(nombre="administrador")[0]
        self.administrador.save(update_fields=["rol"])

        self.usuario_objetivo = registrar_usuario(
            nombre="Mario",
            apellido="Paredes",
            email="mario.estado@unsa.edu.pe",
            dni="71000002",
            telefono="987000004",
            tipo="alumno",
            facultad="Ingeniería",
            password="ClaveSegura123",
        )

        respuesta = self.client.post(
            "/api/auth/login/",
            {"email": "ada.estado@unsa.edu.pe", "password": "ClaveSegura123"},
            format="json",
        )
        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)

    def test_no_permite_desactivar_la_propia_cuenta(self):
        respuesta = self.client.patch(
            self.URL.format(self.administrador.pk),
            {"estado": "inactivo"},
            format="json",
        )
        self.administrador.refresh_from_db()

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(respuesta.json()["detail"], "No puedes cambiar el estado de tu propia cuenta.")
        self.assertEqual(self.administrador.estado, "activo")

    def test_admin_desactiva_y_reactiva_otro_usuario_y_bloquea_su_login(self):
        desactivar = self.client.patch(
            self.URL.format(self.usuario_objetivo.pk),
            {"estado": "inactivo"},
            format="json",
        )
        self.usuario_objetivo.refresh_from_db()

        self.assertEqual(desactivar.status_code, status.HTTP_200_OK)
        self.assertEqual(desactivar.json()["estado"], "inactivo")
        self.assertEqual(self.usuario_objetivo.estado, "inactivo")

        cliente_usuario = self.client_class()
        login_bloqueado = cliente_usuario.post(
            "/api/auth/login/",
            {"email": "mario.estado@unsa.edu.pe", "password": "ClaveSegura123"},
            format="json",
        )
        self.assertEqual(login_bloqueado.status_code, status.HTTP_401_UNAUTHORIZED)

        reactivar = self.client.patch(
            self.URL.format(self.usuario_objetivo.pk),
            {"estado": "activo"},
            format="json",
        )
        self.usuario_objetivo.refresh_from_db()

        self.assertEqual(reactivar.status_code, status.HTTP_200_OK)
        self.assertEqual(self.usuario_objetivo.estado, "activo")

        login_ok = cliente_usuario.post(
            "/api/auth/login/",
            {"email": "mario.estado@unsa.edu.pe", "password": "ClaveSegura123"},
            format="json",
        )
        self.assertEqual(login_ok.status_code, status.HTTP_200_OK)

    def test_rechaza_estado_invalido_y_bloquea_a_no_administradores(self):
        invalido = self.client.patch(
            self.URL.format(self.usuario_objetivo.pk),
            {"estado": "eliminado"},
            format="json",
        )
        self.assertEqual(invalido.status_code, status.HTTP_400_BAD_REQUEST)

        cliente_prestatario = self.client_class()
        cliente_prestatario.post(
            "/api/auth/login/",
            {"email": "mario.estado@unsa.edu.pe", "password": "ClaveSegura123"},
            format="json",
        )
        prohibido = cliente_prestatario.patch(
            self.URL.format(self.administrador.pk),
            {"estado": "inactivo"},
            format="json",
        )
        self.assertEqual(prohibido.status_code, status.HTTP_403_FORBIDDEN)


class AutenticacionServiceTestCase(TestCase):
    """Pruebas del servicio base de autenticación de HU03."""

    def setUp(self):
        self.usuario = registrar_usuario(
            nombre="Luis",
            apellido="Ramos",
            email="luis.ramos@unsa.edu.pe",
            dni="11223344",
            telefono="999888777",
            tipo="alumno",
            facultad="Ingeniería de Producción y Servicios",
            departamento_carrera="Ingeniería de Sistemas",
            password="ClaveSegura123",
        )

    def test_autenticar_usuario_exitoso_reinicia_intentos(self):
        credencial = Credencial.objects.get(usuario=self.usuario)
        credencial.failed_attempts = 3
        credencial.locked_until = None
        credencial.save(update_fields=["failed_attempts", "locked_until"])

        usuario = autenticar_usuario(email="  LUIS.RAMOS@UNSA.EDU.PE ", password="ClaveSegura123")
        credencial.refresh_from_db()

        self.assertEqual(usuario.pk, self.usuario.pk)
        self.assertEqual(credencial.failed_attempts, 0)
        self.assertIsNone(credencial.locked_until)

    def test_autenticar_usuario_con_password_incorrecta_incrementa_intentos(self):
        with self.assertRaises(UsuariosError) as ctx:
            autenticar_usuario(email="luis.ramos@unsa.edu.pe", password="clave-incorrecta")

        credencial = Credencial.objects.get(usuario=self.usuario)

        self.assertEqual(ctx.exception.campo, "password")
        self.assertEqual(credencial.failed_attempts, 1)
        self.assertIsNone(credencial.locked_until)

    def test_autenticar_usuario_bloquea_al_quinto_intento_fallido(self):
        for _ in range(4):
            with self.assertRaises(UsuariosError):
                autenticar_usuario(email="luis.ramos@unsa.edu.pe", password="12345678")

        credencial = Credencial.objects.get(usuario=self.usuario)
        self.assertEqual(credencial.failed_attempts, 4)
        self.assertIsNone(credencial.locked_until)

        with self.assertRaises(UsuariosError) as ctx:
            autenticar_usuario(email="luis.ramos@unsa.edu.pe", password="12345678")

        credencial.refresh_from_db()
        self.assertEqual(ctx.exception.mensaje, "El email o la contraseña son incorrectos.")
        self.assertEqual(credencial.failed_attempts, 5)
        self.assertIsNotNone(credencial.locked_until)
        self.assertGreater(credencial.locked_until, timezone.now())

    def test_autenticar_usuario_rechaza_cuenta_bloqueada(self):
        credencial = Credencial.objects.get(usuario=self.usuario)
        credencial.failed_attempts = 5
        credencial.locked_until = timezone.now() + timezone.timedelta(minutes=10)
        credencial.save(update_fields=["failed_attempts", "locked_until"])

        with self.assertRaises(UsuariosError) as ctx:
            autenticar_usuario(email="luis.ramos@unsa.edu.pe", password="ClaveSegura123")

        credencial.refresh_from_db()
        self.assertEqual(ctx.exception.mensaje, "La cuenta está bloqueada temporalmente.")
        self.assertEqual(credencial.failed_attempts, 5)

    def test_autenticar_usuario_reanuda_si_el_bloqueo_vencio(self):
        credencial = Credencial.objects.get(usuario=self.usuario)
        credencial.failed_attempts = 5
        credencial.locked_until = timezone.now() - timezone.timedelta(minutes=1)
        credencial.save(update_fields=["failed_attempts", "locked_until"])

        usuario = autenticar_usuario(email="luis.ramos@unsa.edu.pe", password="ClaveSegura123")
        credencial.refresh_from_db()

        self.assertEqual(usuario.pk, self.usuario.pk)
        self.assertEqual(credencial.failed_attempts, 0)
        self.assertIsNone(credencial.locked_until)


class PerfilUsuarioServiceTestCase(TestCase):
    """Pruebas de perfil que no dependen del flujo de autenticación."""

    def setUp(self):
        self.usuario = Usuario.objects.create(
            nombre="Ana",
            apellido="García",
            email="ana.garcia@unsa.edu.pe",
            dni="12345678",
            telefono="987654321",
            tipo="alumno",
            facultad="Ciencias de la Computación",
            reputacion_puntaje=225,
            reputacion_tier="avanzado",
        )

    def test_obtener_perfil_devuelve_datos_disponibles_del_usuario(self):
        datos = obtener_perfil(self.usuario)

        self.assertEqual(
            datos,
            {
                "nombre": "Ana",
                "apellido": "García",
                "email": "ana.garcia@unsa.edu.pe",
                "email_secundario": "",
                "dni": "12345678",
                "telefono": "987654321",
                "telefono_secundario": "",
                "telefono_terciario": "",
                "tipo": "alumno",
                "facultad": "Ciencias de la Computación",
                "departamento_carrera": "",
                "reputacion_puntaje": 225,
                "reputacion_tier": "avanzado",
                "foto_perfil": None,
                "reputacion_puntos_ganados_semana": 0,
                "reputacion_tope_semanal": 80,
                "prestamos_activos": 0,
                "maximo_prestamos_activos": 5,
                "tiene_prestamos_vencidos": False,
            },
        )

    def test_actualizar_perfil_modifica_contactos_y_mantiene_nombre_inmutable(self):
        actualizar_perfil(
            self.usuario,
            telefono=" 912345678 ",
            telefono_secundario=" 987111222 ",
            email_secundario="recuperacion@gmail.com",
        )
        self.usuario.refresh_from_db()

        self.assertEqual(self.usuario.nombre, "Ana")
        self.assertEqual(self.usuario.telefono, "+51912345678")
        self.assertEqual(self.usuario.telefono_secundario, "+51987111222")
        self.assertEqual(self.usuario.email_secundario, "recuperacion@gmail.com")
        self.assertEqual(self.usuario.apellido, "García")
        self.assertEqual(self.usuario.email, "ana.garcia@unsa.edu.pe")
        self.assertEqual(self.usuario.dni, "12345678")
        self.assertEqual(self.usuario.tipo, "alumno")
        self.assertEqual(self.usuario.reputacion_puntaje, 225)
        self.assertEqual(self.usuario.reputacion_tier, "avanzado")

    def test_actualizar_perfil_sin_telefono_conserva_el_actual(self):
        actualizar_perfil(self.usuario, email_secundario="secundario@gmail.com")
        self.usuario.refresh_from_db()

        self.assertEqual(self.usuario.nombre, "Ana")
        self.assertEqual(self.usuario.telefono, "987654321")
        self.assertEqual(self.usuario.email_secundario, "secundario@gmail.com")

    def test_serializer_de_perfil_expone_solo_datos_del_perfil(self):
        serializer = PerfilUsuarioSerializer(instance=obtener_perfil(self.usuario))

        self.assertEqual(serializer.data["nombre"], "Ana")
        self.assertEqual(serializer.data["reputacion_puntaje"], 225)
        self.assertEqual(serializer.data["reputacion_tier"], "avanzado")
        self.assertNotIn("id", serializer.data)
        self.assertNotIn("password", serializer.data)
        self.assertIn("prestamos_activos", serializer.data)
        self.assertIn("maximo_prestamos_activos", serializer.data)
        self.assertIn("tiene_prestamos_vencidos", serializer.data)

    def test_serializer_de_actualizacion_acepta_contactos_validos(self):
        serializer = ActualizarPerfilSerializer(
            data={
                "telefono": "912345678",
                "telefono_secundario": "987111222",
                "email_secundario": "recupera@gmail.com",
            },
            context={"usuario": self.usuario},
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data,
            {
                "telefono": "+51912345678",
                "telefono_secundario": "+51987111222",
                "email_secundario": "recupera@gmail.com",
            },
        )

    def test_serializer_de_actualizacion_rechaza_nombre_como_campo_no_permitido(self):
        serializer = ActualizarPerfilSerializer(
            data={"nombre": "Ana María", "telefono": "912345678"},
            context={"usuario": self.usuario},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("nombre", serializer.errors)

    def test_serializer_de_actualizacion_rechaza_campos_no_editables(self):
        serializer = ActualizarPerfilSerializer(
            data={"email": "otra@unsa.edu.pe", "dni": "87654321"},
            context={"usuario": self.usuario},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("email", serializer.errors)
        self.assertIn("dni", serializer.errors)

    def test_serializer_de_actualizacion_rechaza_telefonos_duplicados(self):
        serializer = ActualizarPerfilSerializer(
            data={"telefono": "912345678", "telefono_secundario": "912345678"},
            context={"usuario": self.usuario},
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("telefono", serializer.errors)

    def test_serializer_de_actualizacion_parcial_rechaza_telefono_duplicado_con_existente(self):
        serializer = ActualizarPerfilSerializer(
            data={"telefono_secundario": self.usuario.telefono},
            context={"usuario": self.usuario},
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("telefono", serializer.errors)

    def test_serializer_rechaza_email_secundario_igual_al_principal(self):
        serializer = ActualizarPerfilSerializer(
            data={"email_secundario": self.usuario.email},
            context={"usuario": self.usuario},
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("email_secundario", serializer.errors)


class PerfilUsuarioAPITestCase(APITestCase):
    """Prueba los endpoints del perfil con la sesión real de HU03."""

    URL = "/api/usuarios/perfil/"

    def setUp(self):
        self.usuario = registrar_usuario(
            nombre="Ana",
            apellido="García",
            email="ana.garcia@unsa.edu.pe",
            dni="12345678",
            telefono="987654321",
            tipo="alumno",
            facultad="Ciencias de la Computación",
            password="ClaveSegura123",
        )
        self.client = APIClient(enforce_csrf_checks=True)

    def _iniciar_sesion(self):
        return self.client.post(
            "/api/auth/login/",
            {"email": "ana.garcia@unsa.edu.pe", "password": "ClaveSegura123"},
            format="json",
        )

    def _obtener_token_csrf(self):
        self.client.get(self.URL)
        return self.client.cookies["csrftoken"].value

    def test_get_sin_sesion_devuelve_401(self):
        respuesta = self.client.get(self.URL)

        self.assertEqual(respuesta.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_get_autenticado_devuelve_perfil_y_cookie_csrf(self):
        login = self._iniciar_sesion()
        respuesta = self.client.get(self.URL)

        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        self.assertEqual(respuesta.json()["email"], self.usuario.email)
        self.assertEqual(respuesta.json()["nombre"], "Ana")
        self.assertIn("csrftoken", self.client.cookies)

    def test_put_sin_token_csrf_devuelve_403(self):
        self._iniciar_sesion()
        self._obtener_token_csrf()

        respuesta = self.client.put(
            self.URL,
            {"telefono": "912345678"},
            format="json",
        )

        self.assertEqual(respuesta.status_code, status.HTTP_403_FORBIDDEN)

    def test_put_autenticado_actualiza_contactos_y_rechaza_nombre(self):
        self._iniciar_sesion()
        token_csrf = self._obtener_token_csrf()

        respuesta = self.client.put(
            self.URL,
            {
                "telefono": "912345678",
                "telefono_secundario": "987111222",
                "email_secundario": "recupera.contacto@gmail.com",
            },
            format="json",
            HTTP_X_CSRFTOKEN=token_csrf,
        )
        self.usuario.refresh_from_db()

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        self.assertEqual(respuesta.json()["nombre"], "Ana")
        self.assertEqual(respuesta.json()["telefono"], "+51912345678")
        self.assertEqual(respuesta.json()["telefono_secundario"], "+51987111222")
        self.assertEqual(respuesta.json()["email_secundario"], "recupera.contacto@gmail.com")
        self.assertEqual(self.usuario.nombre, "Ana")
        self.assertEqual(self.usuario.apellido, "García")
        self.assertEqual(self.usuario.email, "ana.garcia@unsa.edu.pe")
        self.assertEqual(self.usuario.dni, "12345678")

    def test_put_rechaza_campos_protegidos_incluyendo_nombre(self):
        self._iniciar_sesion()
        token_csrf = self._obtener_token_csrf()

        respuesta = self.client.put(
            self.URL,
            {"nombre": "Ana María", "email": "otra@unsa.edu.pe"},
            format="json",
            HTTP_X_CSRFTOKEN=token_csrf,
        )
        self.usuario.refresh_from_db()

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("nombre", respuesta.json())
        self.assertIn("email", respuesta.json())
        self.assertEqual(self.usuario.nombre, "Ana")
        self.assertEqual(self.usuario.email, "ana.garcia@unsa.edu.pe")

    def test_put_sin_sesion_devuelve_401_con_token_csrf_valido(self):
        token_csrf = self._obtener_token_csrf()

        respuesta = self.client.put(
            self.URL,
            {"telefono": "912345678"},
            format="json",
            HTTP_X_CSRFTOKEN=token_csrf,
        )

        self.assertEqual(respuesta.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_put_autenticado_permite_actualizar_foto_perfil(self):
        self._iniciar_sesion()
        token_csrf = self._obtener_token_csrf()

        buffer = BytesIO()
        Image.new("RGB", (20, 20), (50, 100, 150)).save(buffer, format="JPEG")
        foto = SimpleUploadedFile("perfil.jpg", buffer.getvalue(), content_type="image/jpeg")

        respuesta = self.client.put(
            self.URL,
            {"foto_perfil": foto},
            format="multipart",
            HTTP_X_CSRFTOKEN=token_csrf,
        )
        self.usuario.refresh_from_db()

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        self.assertTrue(bool(self.usuario.foto_perfil))
        self.assertIn("perfil", self.usuario.foto_perfil.name)
        self.assertTrue(respuesta.data["foto_perfil"].startswith("http"))
        self.assertIn("perfil", respuesta.data["foto_perfil"])

        # Permite eliminar la foto de perfil mediante eliminar_foto_perfil=True
        respuesta_eliminar = self.client.put(
            self.URL,
            {"eliminar_foto_perfil": True},
            format="json",
            HTTP_X_CSRFTOKEN=token_csrf,
        )
        self.usuario.refresh_from_db()
        self.assertEqual(respuesta_eliminar.status_code, status.HTTP_200_OK)
        self.assertFalse(bool(self.usuario.foto_perfil))
        self.assertIsNone(respuesta_eliminar.data["foto_perfil"])


class ExpiracionSesionInactividadMiddlewareTestCase(TestCase):
    """Pruebas del middleware de expiración por inactividad (T03.03)."""

    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = ExpiracionSesionInactividadMiddleware(lambda request: HttpResponse("ok"))

    def _crear_request_con_sesion(self):
        request = self.factory.get("/")
        SessionMiddleware(lambda request: None).process_request(request)
        request.session.save()
        request.session[CLAVE_SESION_USUARIO_ID] = 1
        return request

    def test_actualiza_ultima_actividad_si_la_sesion_sigue_activa(self):
        request = self._crear_request_con_sesion()
        request.session[CLAVE_SESION_ULTIMA_ACTIVIDAD] = (
            timezone.now() - timedelta(minutes=5)
        ).isoformat()

        self.middleware(request)

        self.assertIn(CLAVE_SESION_USUARIO_ID, request.session)
        self.assertIn(CLAVE_SESION_ULTIMA_ACTIVIDAD, request.session)
        ultima_actividad = timezone.datetime.fromisoformat(
            request.session[CLAVE_SESION_ULTIMA_ACTIVIDAD]
        )
        if timezone.is_naive(ultima_actividad):
            ultima_actividad = timezone.make_aware(
                ultima_actividad,
                timezone.get_current_timezone(),
            )
        self.assertLess((timezone.now() - ultima_actividad).total_seconds(), 5)

    def test_expira_la_sesion_si_supera_el_limite_de_inactividad(self):
        request = self._crear_request_con_sesion()
        request.session[CLAVE_SESION_ULTIMA_ACTIVIDAD] = (
            timezone.now() - timedelta(minutes=31)
        ).isoformat()

        self.middleware(request)

        self.assertIsNone(request.session.session_key)
        self.assertNotIn(CLAVE_SESION_USUARIO_ID, request.session)
        self.assertNotIn(CLAVE_SESION_ULTIMA_ACTIVIDAD, request.session)


class SesionAutenticadaMiddlewareTestCase(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = SesionAutenticadaMiddleware(lambda request: HttpResponse("ok"))
        self.usuario = registrar_usuario(
            nombre="Luis",
            apellido="Ramos",
            email="luis.ramos@unsa.edu.pe",
            dni="11223344",
            telefono="999888777",
            tipo="alumno",
            facultad="Ingeniería de Producción y Servicios",
            departamento_carrera="Ingeniería de Sistemas",
            password="ClaveSegura123",
        )

    def _crear_request(self, usuario_id=None):
        request = self.factory.get("/")
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        if usuario_id is not None:
            request.session[CLAVE_SESION_USUARIO_ID] = usuario_id
        return request

    def test_asigna_usuario_autenticado_si_la_sesion_es_valida(self):
        request = self._crear_request(usuario_id=self.usuario.id)
        self.middleware(request)

        self.assertIsNotNone(request.usuario_autenticado)
        self.assertEqual(request.usuario_autenticado.id, self.usuario.id)

    def test_usuario_autenticado_es_none_si_no_hay_sesion(self):
        request = self._crear_request()
        self.middleware(request)

        self.assertIsNone(request.usuario_autenticado)

    def test_usuario_autenticado_es_none_si_usuario_no_existe(self):
        request = self._crear_request(usuario_id=99999)
        self.middleware(request)

        self.assertIsNone(request.usuario_autenticado)

    def test_invalida_sesion_si_el_usuario_fue_desactivado(self):
        self.usuario.estado = "inactivo"
        self.usuario.save(update_fields=["estado"])
        request = self._crear_request(usuario_id=self.usuario.id)

        self.middleware(request)

        self.assertIsNone(request.usuario_autenticado)
        self.assertNotIn(CLAVE_SESION_USUARIO_ID, request.session)


class ListaUsuariosAdminResumenTestCase(APITestCase):
    """Comprueba que GET /api/usuarios/ incluye cupos y morosidad anotados."""

    def setUp(self):
        Rol.objects.get_or_create(nombre="prestatario")
        Rol.objects.get_or_create(nombre="administrador")
        self.admin = registrar_usuario(
            nombre="Admin",
            apellido="Lista",
            email="admin.lista@unsa.edu.pe",
            dni="61000001",
            telefono="987654301",
            tipo="administrativo",
            facultad="Ingeniería",
            departamento_carrera="Sistemas",
            password="ClaveSegura123",
        )
        self.admin.rol = Rol.objects.get(nombre="administrador")
        self.admin.save(update_fields=["rol"])

        self.prestatario_moroso = registrar_usuario(
            nombre="Carlos",
            apellido="Moroso",
            email="carlos.moroso@unsa.edu.pe",
            dni="61000002",
            telefono="987654302",
            tipo="alumno",
            facultad="Ingeniería",
            departamento_carrera="Sistemas",
            password="ClaveSegura123",
        )
        self.prestatario_al_dia = registrar_usuario(
            nombre="Elena",
            apellido="Puntual",
            email="elena.puntual@unsa.edu.pe",
            dni="61000003",
            telefono="987654303",
            tipo="alumno",
            facultad="Ingeniería",
            departamento_carrera="Sistemas",
            password="ClaveSegura123",
        )

    def test_lista_usuarios_expone_prestamos_activos_y_morosidad_por_rol(self):
        from apps.inventario.services import registrar_material
        from apps.prestamos.models import Prestamo

        material = registrar_material(
            precio="50.01",
            nombre="Multímetro Lista",
            codigo_material="USR-LISTA-01",
            tipo="equipo",
            stock=1,
        )
        Prestamo.objects.create(
            usuario=self.prestatario_moroso,
            material=material,
            instancia=material.instancias.get(),
            registrado_por=self.admin,
            fecha_entrega=timezone.now() - timedelta(days=2),
            fecha_limite=timezone.now() - timedelta(hours=3),
            tiempo_prestamo_minutos=1440,
            tiempo_prestamo_dias=1,
            estado="activo",
            checklist_inicial=[{"elemento": "Equipo", "observacion": ""}],
        )

        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = self.admin.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

        respuesta = self.client.get("/api/usuarios/")
        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        por_dni = {item["dni"]: item for item in respuesta.json()["results"]}

        self.assertEqual(por_dni["61000002"]["prestamos_activos"], 1)
        self.assertEqual(por_dni["61000002"]["maximo_prestamos_activos"], 3)
        self.assertTrue(por_dni["61000002"]["tiene_prestamos_vencidos"])

        self.assertEqual(por_dni["61000003"]["prestamos_activos"], 0)
        self.assertFalse(por_dni["61000003"]["tiene_prestamos_vencidos"])

        self.assertIsNone(por_dni["61000001"]["prestamos_activos"])
        self.assertIsNone(por_dni["61000001"]["tiene_prestamos_vencidos"])


class ListaUsuariosAdminFiltrosTestCase(APITestCase):
    """Comprueba los filtros por rol, reputación, tipo y búsqueda en GET /api/usuarios/."""

    def setUp(self):
        Rol.objects.get_or_create(nombre="prestatario")
        Rol.objects.get_or_create(nombre="gestor")
        Rol.objects.get_or_create(nombre="administrador")

        self.admin = registrar_usuario(
            nombre="Admin",
            apellido="Filtros",
            email="admin.filtros@unsa.edu.pe",
            dni="62000001",
            telefono="987654401",
            tipo="administrativo",
            facultad="Ingeniería",
            departamento_carrera="Sistemas",
            password="ClaveSegura123",
        )
        self.admin.rol = Rol.objects.get(nombre="administrador")
        self.admin.save(update_fields=["rol"])

        self.gestor = registrar_usuario(
            nombre="Lucia",
            apellido="Gestora",
            email="lucia.gestora@unsa.edu.pe",
            dni="62000002",
            telefono="987654402",
            tipo="administrativo",
            facultad="Ingeniería",
            departamento_carrera="Laboratorio",
            password="ClaveSegura123",
        )
        self.gestor.rol = Rol.objects.get(nombre="gestor")
        self.gestor.save(update_fields=["rol"])

        self.alumno_avanzado = registrar_usuario(
            nombre="Marco",
            apellido="Avanzado",
            email="marco.avanzado@unsa.edu.pe",
            dni="62000003",
            telefono="987654403",
            tipo="alumno",
            facultad="Ingeniería",
            departamento_carrera="Sistemas",
            password="ClaveSegura123",
        )
        self.alumno_avanzado.reputacion_tier = "avanzado"
        self.alumno_avanzado.save(update_fields=["reputacion_tier"])

        self.docente_restringido = registrar_usuario(
            nombre="Sofia",
            apellido="Docente",
            email="sofia.docente@unsa.edu.pe",
            dni="62000004",
            telefono="987654404",
            tipo="docente",
            facultad="Ingeniería",
            departamento_carrera="Electrónica",
            password="ClaveSegura123",
        )
        self.docente_restringido.reputacion_tier = "restringido"
        self.docente_restringido.save(update_fields=["reputacion_tier"])

        self.alumno_estandar = registrar_usuario(
            nombre="Diego",
            apellido="Estandar",
            email="diego.estandar@unsa.edu.pe",
            dni="62000005",
            telefono="987654405",
            tipo="alumno",
            facultad="Ingeniería",
            departamento_carrera="Sistemas",
            password="ClaveSegura123",
        )

        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = self.admin.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def test_filtra_por_rol(self):
        respuesta = self.client.get("/api/usuarios/?rol=gestor")
        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        dnis = [item["dni"] for item in respuesta.json()["results"]]
        self.assertEqual(dnis, ["62000002"])

    def test_filtra_por_reputacion_tier_solo_prestatarios(self):
        respuesta = self.client.get("/api/usuarios/?reputacion_tier=estandar")
        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        dnis = [item["dni"] for item in respuesta.json()["results"]]
        # Admin y gestor tienen reputacion_tier='estandar' por defecto, pero no deben aparecer
        self.assertEqual(dnis, ["62000005"])

        respuesta_avanzado = self.client.get("/api/usuarios/?reputacion_tier=avanzado")
        self.assertEqual(
            [item["dni"] for item in respuesta_avanzado.json()["results"]],
            ["62000003"],
        )

    def test_filtra_por_tipo(self):
        respuesta = self.client.get("/api/usuarios/?tipo=docente")
        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        dnis = [item["dni"] for item in respuesta.json()["results"]]
        self.assertEqual(dnis, ["62000004"])

    def test_combina_filtros_con_busqueda_q(self):
        respuesta = self.client.get("/api/usuarios/?rol=prestatario&tipo=alumno&reputacion_tier=avanzado&q=marco")
        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        dnis = [item["dni"] for item in respuesta.json()["results"]]
        self.assertEqual(dnis, ["62000003"])


class RegistroDominioTestCase(APITestCase):
    """Restricción de dominio @unsa.edu.pe en registro público y excepción para admin."""

    URL = "/api/usuarios/"

    def setUp(self):
        Rol.objects.get_or_create(nombre="prestatario")
        self.admin = registrar_usuario(
            nombre="Admin",
            apellido="Principal",
            email="admin.dom@unsa.edu.pe",
            dni="63000001",
            telefono="987000101",
            tipo="administrativo",
            facultad="Sistemas",
            password="ClaveSegura123",
        )
        self.admin.rol = Rol.objects.get_or_create(nombre="administrador")[0]
        self.admin.save(update_fields=["rol"])

        self.gestor = registrar_usuario(
            nombre="Gestor",
            apellido="Almacen",
            email="gestor.dom@unsa.edu.pe",
            dni="63000002",
            telefono="987000102",
            tipo="administrativo",
            facultad="Sistemas",
            password="ClaveSegura123",
        )
        self.gestor.rol = Rol.objects.get_or_create(nombre="gestor")[0]
        self.gestor.save(update_fields=["rol"])

    def _iniciar_sesion(self, usuario):
        sesion = self.client.session
        sesion[CLAVE_SESION_USUARIO_ID] = usuario.id
        sesion[CLAVE_SESION_ULTIMA_ACTIVIDAD] = timezone.now().isoformat()
        sesion.save()

    def _datos(self, email, dni="63000099"):
        return {
            "nombre": "Ana",
            "apellido": "Torres",
            "email": email,
            "dni": dni,
            "telefono": "987000199",
            "tipo": "alumno",
            "facultad": "FISI",
            "password": "ClaveSegura123",
        }

    def test_registro_publico_dominio_valido_devuelve_201(self):
        respuesta = self.client.post(self.URL, self._datos("ana.torres@unsa.edu.pe", "63000010"), format="json")
        self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED)

    def test_registro_publico_dominio_invalido_devuelve_400(self):
        respuesta = self.client.post(self.URL, self._datos("ana.torres@gmail.com", "63000011"), format="json")
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", respuesta.json())

    def test_gestor_no_puede_registrar_dominio_externo(self):
        self._iniciar_sesion(self.gestor)
        respuesta = self.client.post(self.URL, self._datos("gestor.creado@gmail.com", "63000012"), format="json")
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", respuesta.json())

    def test_admin_puede_registrar_dominio_externo(self):
        self._iniciar_sesion(self.admin)
        respuesta = self.client.post(self.URL, self._datos("externo@gmail.com", "63000013"), format="json")
        self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(respuesta.json()["email"], "externo@gmail.com")

    def test_admin_puede_elegir_rol_gestor_admin_o_prestatario(self):
        self._iniciar_sesion(self.admin)
        for indice, rol_esperado in enumerate(["gestor", "administrador", "prestatario"], start=1):
            datos = self._datos(f"nuevo.{rol_esperado}@unsa.edu.pe", f"6300002{indice}")
            datos["rol"] = rol_esperado
            respuesta = self.client.post(self.URL, datos, format="json")
            self.assertEqual(respuesta.status_code, status.HTTP_201_CREATED)
            usuario_creado = Usuario.objects.select_related("rol").get(pk=respuesta.json()["id"])
            self.assertEqual(usuario_creado.rol.nombre, rol_esperado)

    def test_registro_publico_no_puede_asignar_rol(self):
        datos = self._datos("escalamiento@unsa.edu.pe", "63000030")
        datos["rol"] = "administrador"
        respuesta = self.client.post(self.URL, datos, format="json")
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("rol", respuesta.json())

    def test_gestor_no_puede_asignar_rol_al_registrar(self):
        self._iniciar_sesion(self.gestor)
        datos = self._datos("gestor.rol@unsa.edu.pe", "63000031")
        datos["rol"] = "administrador"
        respuesta = self.client.post(self.URL, datos, format="json")
        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("rol", respuesta.json())
