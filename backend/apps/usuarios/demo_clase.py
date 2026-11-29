"""Padrón de la clase para cargar el escenario de demostración."""

import re
import unicodedata


ALUMNOS = (
    ("Jesus Alberto", "Alfaro Buiza"),
    ("Marco Antonio", "Armendariz Paredes"),
    ("Albert Gussepe", "Blanco Cana"),
    ("Karina Paola", "Calcina Chuquipalla"),
    ("Diego", "Canqui Ecos"),
    ("Anderson Samuel", "Carpio Chura"),
    ("Moises Robert", "Ccaso Idme"),
    ("Elyud Edgar", "Chayña Calcina"),
    ("Luis Antonio", "Chipana Chura"),
    ("Aldair Daniel", "Condori Ataucuri"),
    ("Emilio Alejandro", "Condori Pallardel"),
    ("Stephano Gian Pierre", "Delgado Chavez"),
    ("Mauricio Alejandro", "Farfan Huayta"),
    ("Fernando Antonio", "Gama Llicahua"),
    ("Carlos Enrique", "Gutierrez Castilla"),
    ("Johan Diego", "Huamani Sabina"),
    ("Estrella de Jesús Emilia Fabiana", "Huarsaya Márquez"),
    ("Lizzy Arlette", "Huayhua Perez"),
    ("Roid Niro", "Huaylla Guzman"),
    ("Daysi", "Jara Arisaca"),
    ("Hellen Grace", "Juan de Dios Delgado"),
    ("Natalie Marleny", "Lazo Paxi"),
    ("Fernando Enrique", "Llosa Manchego"),
    ("Mariana Valery", "Luis Jimenez"),
    ("Diego de Alessandro", "Mamani Salazar"),
    ("Luis Fernando", "Morales Tacca"),
    ("Neill Elverth", "Olazabal Chavez"),
    ("Alvaro Johan", "Panibra Choctaya"),
    ("Javier Alonzo", "Peñalva Humire"),
    ("Jesus Gustavo", "Perez Villasante"),
    ("Juan Carlos", "Postigo Cabana"),
    ("Claudia Roxana", "Quisocala Cruz"),
    ("Sharmely Yesenia", "Quispe Chavez"),
    ("David Augusto", "Quispe Lloccallasi"),
    ("Angelo Josue", "Quispe Suarez"),
    ("Job Lorenzo", "Quispe Torrez"),
    ("Luis Enrique", "Ramos Chambi"),
    ("Rodrigo Abraham", "Ramos Mamani"),
    ("Omar Joaquin", "Rivera Olivera"),
    ("Edu Andre", "Sucari Ccansaya"),
    ("Cristhian Luis", "Taipe Huanca"),
    ("Lizeth Angelica", "Tito Vilca"),
    ("Jhair Alejandro", "Torres Chavez"),
    ("Micaela Belen", "Uribe Zuñiga"),
    ("Ronald Reynaldo", "Valdez Agüero"),
    ("Diego Mauricio", "Villanueva Flores"),
    ("Marving Alonzo", "Zamata Huaracha"),
    ("Eduardo Josue", "Zela Quispe"),
)

DOCENTES = (
    ("Yessenia Deysi", "Yari Ramos", "yyarira@unsa.edu.pe"),
    ("Gina Lucia", "Muñoz Salas", "gmunozs@unsa.edu.pe"),
    ("Edgar", "Sarmiento Calisaya", "esarmientoca@unsa.edu.pe"),
    ("Marcela", "Quispe Cruz", "mquispecr@unsa.edu.pe"),
    ("Juan Carlos", "Gutierrez Caceres", "jgutierrezca@unsa.edu.pe"),
)

CORREOS_FIJOS = {
    ("eduandre", "sucariccansaya"): "esucari@unsa.edu.pe",
}
DOMINIO_INSTITUCIONAL = "unsa.edu.pe"


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto.casefold())
    texto = "".join(caracter for caracter in texto if not unicodedata.combining(caracter))
    return re.sub(r"[^a-z0-9]+", "", texto)


def clave_persona(nombre, apellido):
    return normalizar(nombre), normalizar(apellido)


def nombre_visible(texto):
    particulas = {"de", "del", "la", "las", "los", "y"}
    return " ".join(
        palabra.lower() if indice and palabra.casefold() in particulas else palabra.capitalize()
        for indice, palabra in enumerate(texto.split())
    )


def correo_base(nombre, apellido):
    nombres = re.sub(r"[^a-z0-9]+", " ", _sin_acentos(nombre.casefold())).split()
    apellidos = re.sub(r"[^a-z0-9]+", " ", _sin_acentos(apellido.casefold())).split()
    paterno = apellidos[0] if apellidos else ""
    materno = apellidos[-1][:2] if len(apellidos) > 1 else ""
    inicial = nombres[0][0] if nombres else ""
    return f"{inicial}{paterno}{materno}@{DOMINIO_INSTITUCIONAL}"


def _sin_acentos(texto):
    return "".join(
        caracter
        for caracter in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(caracter)
    )
