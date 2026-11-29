"""Carga los artículos fotografiados para la demo del inventario."""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction

from apps.inventario.models import Material
from apps.inventario.services import InventarioError, registrar_material


CARPETA_IMAGENES = Path(__file__).resolve().parents[2] / "demo_media"

# Código, nombre, tipo, descripción, precio referencial, marca, modelo, foto, unidades.
ARTICULOS = (
    ("LIB-COD-001", "Computer Organization and Design", "libro", "Texto de organización y diseño de computadores; la portada corresponde a la edición de Patterson y Hennessy.", 180, "Morgan Kaufmann", "Patterson y Hennessy", "Computer_Organization_and_Design_Patterson_Hennessy.jpg", 2),
    ("EQ-USB-001", "Adaptador USB-C multipuerto", "equipo", "Adaptador compacto USB-C multipuerto para conectar periféricos y ampliar las conexiones de un equipo portátil.", 80, "Genérico", "USB-C multipuerto", "adaptador_multipuerto.jpg", 3),
    ("EQ-ARD-001", "Placa Arduino Uno", "equipo", "Placa de desarrollo Arduino Uno para prácticas de electrónica, programación y prototipado.", 75, "Arduino", "Uno", "arduino.jpg", 5),
    ("EQ-CAL-001", "Calculadora científica Casio", "equipo", "Calculadora científica de mano con pantalla y teclado de funciones para operaciones matemáticas y científicas.", 90, "Casio", "Científica", "calculadora_cientifica.jpg", 4),
    ("LIB-CPP-001", "The C++ Programming Language", "libro", "Libro de programación en C++; la imagen muestra una edición titulada C++ Programming Language.", 120, "Addison-Wesley", "C++ Programming Language", "c_programming_language.jpeg", 2),
    ("EQ-CAM-001", "Cámara Canon EOS", "equipo", "Cámara digital Canon tipo réflex con lente intercambiable, adecuada para prácticas de fotografía y captura de imagen.", 1900, "Canon", "EOS", "camara_canon.jpg", 2),
    ("LIB-CC-001", "Clean Code", "libro", "Libro de Robert C. Martin sobre legibilidad, mantenimiento y buenas prácticas de programación.", 120, "Prentice Hall", "Clean Code", "clean_code.jpg", 3),
    ("EQ-VR-001", "Visor de realidad virtual", "equipo", "Visor de realidad virtual con controles manuales para experiencias y aplicaciones inmersivas.", 1600, "Meta", "Quest", "gafas_vr.jpg", 2),
    ("LIB-ALG-001", "Introduction to Algorithms", "libro", "Texto universitario de algoritmos, conocido como CLRS, sobre diseño y análisis de algoritmos.", 250, "MIT Press", "CLRS", "introduction_algoritms.jpg", 2),
    ("EQ-LAP-001", "Laptop Lenovo", "equipo", "Computadora portátil Lenovo para programación, navegación y actividades académicas.", 2800, "Lenovo", "V15", "laptop.jpg", 3),
    ("OBJ-PING-001", "Mesa de ping pong", "objeto", "Mesa plegable de tenis de mesa con red y paletas visibles en la imagen.", 850, "Genérico", "Mesa plegable", "mesa_ping_pong.jpg", 1),
    ("EQ-MOU-001", "Mouse alámbrico", "equipo", "Mouse óptico con cable USB para uso con computadoras de escritorio o portátiles.", 35, "Genérico", "Óptico USB", "mouse_alambrico.jpg", 5),
    ("LIB-OSC-001", "Operating System Concepts", "libro", "Libro de conceptos de sistemas operativos; la portada muestra la edición de Silberschatz, Galvin y Gagne.", 200, "Wiley", "Silberschatz, Galvin y Gagne", "operating_system_concepts.jpg", 2),
    ("EQ-SPK-001", "Parlante portátil JBL", "equipo", "Parlante Bluetooth portátil JBL de formato compacto.", 110, "JBL", "Portátil", "parlante_portatil_jbl.jpg", 2),
    ("OBJ-BAS-001", "Balón de básquet", "objeto", "Balón naranja de básquet con diseño y canales negros; la imagen muestra marca Molten.", 100, "Molten", "Básquet", "pelota_basquet.jpg", 3),
    ("OBJ-FUT-001", "Balón de fútbol", "objeto", "Balón de fútbol blanco con paneles de colores y diseño Adidas.", 130, "Adidas", "Fútbol", "pelota_futbol.jpg", 3),
    ("OBJ-VOL-001", "Balón de vóley", "objeto", "Balón de voleibol con paneles azules, amarillos y blancos.", 90, "Genérico", "Vóley", "pelota_voley.jpg", 3),
    ("EQ-PRO-001", "Proyector multimedia", "equipo", "Proyector compacto para presentaciones y proyección de contenido en aula.", 1500, "Genérico", "Multimedia", "proyector.jpg", 2),
    ("EQ-RPI-001", "Placa Raspberry Pi", "equipo", "Computadora de placa reducida Raspberry Pi para proyectos de programación y electrónica.", 450, "Raspberry Pi", "Placa SBC", "raspberry.jpg", 4),
    ("EQ-TAB-001", "Tablet Samsung Galaxy Tab A9+", "equipo", "Tableta Samsung Galaxy Tab A9+ con pantalla táctil para lectura, consulta y aplicaciones académicas.", 900, "Samsung", "Galaxy Tab A9+", "tablet_samsung.jpg", 2),
    ("EQ-KEY-001", "Teclado alámbrico", "equipo", "Teclado USB de tamaño compacto con distribución estándar de teclas.", 60, "Genérico", "USB", "teclado_alambrico.jpg", 4),
    ("EQ-TRI-001", "Trípode para cámara", "equipo", "Trípode fotográfico de tres patas con cabezal para sostener y orientar una cámara.", 100, "Genérico", "Fotográfico", "tripode.jpg", 2),
)


class Command(BaseCommand):
    help = "Carga de forma idempotente los artículos e imágenes de la demo."

    @transaction.atomic
    def handle(self, *args, **options):
        if not (settings.DEBUG or settings.CREAR_USUARIOS_PRUEBA):
            raise CommandError(
                "La carga demo solo está habilitada en DEBUG o con "
                "CREAR_USUARIOS_PRUEBA=true."
            )

        creados = 0
        existentes = 0
        for codigo, nombre, tipo, descripcion, precio, marca, modelo, archivo, stock in ARTICULOS:
            if Material.objects.filter(codigo_material=codigo).exists():
                existentes += 1
                continue
            ruta_imagen = CARPETA_IMAGENES / archivo
            if not ruta_imagen.is_file():
                raise CommandError(f"No se encontró la imagen para {nombre}: {ruta_imagen}")
            try:
                foto = SimpleUploadedFile(
                    archivo,
                    ruta_imagen.read_bytes(),
                    content_type="image/jpeg",
                )
                registrar_material(
                    nombre=nombre,
                    codigo_material=codigo,
                    tipo=tipo,
                    descripcion=descripcion,
                    precio=precio,
                    marca=marca,
                    modelo=modelo,
                    foto=foto,
                    stock=stock,
                )
            except InventarioError as error:
                raise CommandError(f"No se pudo cargar {nombre}: {error}") from error
            creados += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Inventario demo listo: {creados} artículos creados, "
                f"{existentes} ya existían; {sum(a[-1] for a in ARTICULOS)} ejemplares previstos."
            )
        )
