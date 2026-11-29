"""Carga solo los usuarios de la clase para la demo de PrestiCad."""

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.usuarios.demo_clase import (
    ALUMNOS,
    CORREOS_FIJOS,
    DOCENTES,
    clave_persona,
    correo_base,
    nombre_visible,
)
from apps.usuarios.models import Credencial, Rol, Usuario


CLAVE_DEMO = "PresticadDemo2026!"
FACULTAD = "Escuela Profesional de Ciencia de la Computación"
UNIVERSIDAD_Y_ESCUELA = (
    "Universidad Nacional de San Agustín de Arequipa - "
    "Escuela Profesional de Ciencia de la Computación"
)
CARRERA = "Ciencia de la Computación"

USUARIOS_ADMINISTRATIVOS = (
    {
        "email": "administrador@presticad.test",
        "nombre": "Prueba",
        "apellido": "Administrador",
        "dni": "70000002",
        "tipo": "administrativo",
        "rol": "administrador",
        "puntaje": 0,
        "tier": "estandar",
    },
    {
        "email": "gestor@presticad.test",
        "nombre": "Prueba",
        "apellido": "Gestor",
        "dni": "70000003",
        "tipo": "administrativo",
        "rol": "gestor",
        "puntaje": 0,
        "tier": "estandar",
    },
)


class Command(BaseCommand):
    help = "Carga los 48 alumnos, cinco docentes y dos administrativos de la demo."

    @transaction.atomic
    def handle(self, *args, **options):
        if not (settings.DEBUG or settings.CREAR_USUARIOS_PRUEBA):
            raise CommandError(
                "La carga demo solo está habilitada en DEBUG o con "
                "CREAR_USUARIOS_PRUEBA=true."
            )

        if len(ALUMNOS) != 48 or len(DOCENTES) != 5:
            raise CommandError("El padrón debe contener 48 alumnos y cinco docentes.")

        password = settings.CONTRASENA_USUARIOS_PRUEBA or CLAVE_DEMO
        usuarios = self._cargar_usuarios(password)
        self.stdout.write(
            self.style.SUCCESS(
                f"Usuarios listos: {len(usuarios['alumnos'])} alumnos, "
                f"{len(usuarios['docentes'])} docentes y 2 administrativos."
            )
        )

    def _cargar_usuarios(self, password):
        roles_base = (
            ("prestatario", "Rol por defecto: puede solicitar préstamos."),
            ("gestor", "Administra el inventario y las reservas."),
            ("administrador", "Gestiona usuarios, roles y configuración del sistema."),
        )
        for nombre, descripcion in roles_base:
            Rol.objects.get_or_create(nombre=nombre, defaults={"descripcion": descripcion})
        roles = {rol.nombre: rol for rol in Rol.objects.all()}

        personas = [
            {**datos, "tipo": "administrativo"}
            for datos in USUARIOS_ADMINISTRATIVOS
        ]
        personas.extend(
            {
                "nombre": nombre,
                "apellido": apellido,
                "email": CORREOS_FIJOS.get(clave_persona(nombre, apellido)),
                "dni": str(99000000 + indice),
                "tipo": "alumno",
                "rol": "prestatario",
                "puntaje": 0,
                "tier": "estandar",
            }
            for indice, (nombre, apellido) in enumerate(ALUMNOS, start=1)
        )
        personas.extend(
            {
                "nombre": nombre,
                "apellido": apellido,
                "email": email,
                "dni": str(99000048 + indice),
                "tipo": "docente",
                "rol": "prestatario",
                "puntaje": 0,
                "tier": "estandar",
            }
            for indice, (nombre, apellido, email) in enumerate(DOCENTES, start=1)
        )

        reservados = {
            datos["email"].casefold()
            for datos in personas
            if datos.get("email")
        }
        correos_usados = set()
        usuarios = {"alumnos": [], "docentes": []}
        for indice, datos in enumerate(personas, start=1):
            nombre = nombre_visible(datos["nombre"])
            apellido = nombre_visible(datos["apellido"])
            email, usuario_existente = self._resolver_correo(
                datos, nombre, apellido, reservados, correos_usados
            )
            if (
                usuario_existente
                and usuario_existente.rol.nombre in ("administrador", "gestor")
                and datos["tipo"] != "administrativo"
            ):
                raise CommandError(f"El correo {email} ya pertenece a un perfil administrativo.")

            correo_existente = usuario_existente.email if usuario_existente else email
            dni_preferido = datos.get("dni", str(99000000 + indice))
            dni = (
                usuario_existente.dni
                if usuario_existente
                else self._dni_demo_disponible(dni_preferido)
            )
            facultad = FACULTAD if datos["tipo"] == "administrativo" else UNIVERSIDAD_Y_ESCUELA
            usuario, _ = Usuario.objects.update_or_create(
                email=correo_existente,
                defaults={
                    "nombre": nombre,
                    "apellido": apellido,
                    "dni": dni,
                    "telefono": "",
                    "tipo": datos["tipo"],
                    "facultad": facultad,
                    "departamento_carrera": CARRERA,
                    "rol": roles[datos["rol"]],
                    "estado": "activo",
                    "reputacion_puntaje": datos["puntaje"],
                    "reputacion_tier": datos["tier"],
                },
            )

            credencial = Credencial.objects.filter(usuario=usuario).first()
            credencial_con_correo = Credencial.objects.filter(email__iexact=usuario.email).first()
            if credencial_con_correo and credencial_con_correo.usuario_id != usuario.pk:
                raise CommandError(f"La credencial {usuario.email} está asociada a otra cuenta.")
            if credencial:
                credencial.email = usuario.email
                credencial.password_hash = make_password(password)
                credencial.failed_attempts = 0
                credencial.locked_until = None
                credencial.save(
                    update_fields=("email", "password_hash", "failed_attempts", "locked_until")
                )
            else:
                Credencial.objects.create(
                    usuario=usuario,
                    email=usuario.email,
                    password_hash=make_password(password),
                )

            if datos["tipo"] == "alumno":
                usuarios["alumnos"].append(usuario)
            elif datos["tipo"] == "docente":
                usuarios["docentes"].append(usuario)
            else:
                usuarios[usuario.email] = usuario

        if len(usuarios["alumnos"]) != 48 or len(usuarios["docentes"]) != 5:
            raise CommandError("La carga no produjo las cantidades esperadas.")
        return usuarios

    def _resolver_correo(self, datos, nombre, apellido, reservados, correos_usados):
        email_fijo = datos.get("email")
        candidatos = [email_fijo] if email_fijo else [correo_base(nombre, apellido)]
        if not email_fijo:
            base = correo_base(nombre, apellido)
            local = base.split("@", 1)[0]
            candidatos.extend(f"{local}{numero}@unsa.edu.pe" for numero in range(2, 100))

        for candidato in candidatos:
            candidato = candidato.lower()
            if candidato.casefold() in correos_usados:
                continue
            if not email_fijo and candidato.casefold() in reservados:
                continue
            existente = Usuario.objects.filter(email__iexact=candidato).first()
            if existente is None:
                credencial = Credencial.objects.filter(email__iexact=candidato).first()
                if credencial is None:
                    correos_usados.add(candidato.casefold())
                    return candidato, None
                continue
            if clave_persona(existente.nombre, existente.apellido) == clave_persona(nombre, apellido):
                correos_usados.add(existente.email.casefold())
                return existente.email, existente
            if email_fijo:
                raise CommandError(f"El correo institucional {candidato} ya pertenece a otra persona.")
        raise CommandError(f"No se pudo generar un correo único para {nombre} {apellido}.")

    @staticmethod
    def _dni_demo_disponible(dni_preferido):
        if not Usuario.objects.filter(dni=dni_preferido).exists():
            return dni_preferido
        for candidato in range(70000010, 80000000):
            dni = str(candidato)
            if not Usuario.objects.filter(dni=dni).exists():
                return dni
        raise CommandError("No se encontró un DNI libre para crear las cuentas demo.")
