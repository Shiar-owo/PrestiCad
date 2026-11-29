# constants.py — Enums/choices del dominio de inventario (tipo, estado)

from decimal import Decimal

from apps.compartido.constants import (
    DEFAULT_DURACION_MINUTOS,
    MAXIMO_DURACION_DIAS,
    MAXIMO_DURACION_MINUTOS,
)

TIPOS_MATERIAL = [
    ("equipo", "Equipo"),
    ("libro", "Libro"),
    ("objeto", "Objeto"),
]

UMBRAL_PRECIO_ALTO_VALOR = 400
UMBRAL_PRECIO_TIER_RESTRINGIDO = Decimal("100.00")

ESTADOS_MATERIAL = [
    ("disponible", "Disponible"),
    ("en_mantenimiento", "En Mantenimiento"),
    ("reservado", "Reservado"),
    ("prestado", "Prestado"),
]

ESTADOS_INSTANCIA = [
    ("disponible", "Disponible"),
    ("reservado", "Reservado"),
    ("prestado", "Prestado"),
    ("en_mantenimiento", "En Mantenimiento"),
    ("de_baja", "De Baja"),
]

# Estados permitidos al registrar ejemplares nuevos. Préstamo y reserva se
# asignan desde sus flujos operativos, no durante el alta del inventario.
ESTADOS_INICIALES_INSTANCIA = [
    ("disponible", "Disponible"),
    ("en_mantenimiento", "En mantenimiento"),
]

# Mapeo de Tiers de materiales accesibles según el Tier de reputación del usuario (RN03, HU05)
TIERS_ACCESIBLES = {
    "restringido": ("restringido",),
    "estandar": ("restringido", "estandar"),
    "avanzado": ("restringido", "estandar", "avanzado"),
}

# HU04: límite común para las filas de lote y registro por detalle.
MAXIMO_EJEMPLARES_REGISTRO = 50

MODOS_REGISTRO_MATERIAL = [
    ("unico", "Único"),
    ("lote", "Lote"),
    ("detalle", "Detalle"),
]

# Rango permitido para el parámetro configurable de tiempo máximo de préstamo
# de un material (en minutos): mínimo 1 hora y máximo 15 días.
MINIMO_TIEMPO_MAXIMO_PRESTAMO_MINUTOS = 60
MAXIMO_TIEMPO_MAXIMO_PRESTAMO_MINUTOS = MAXIMO_DURACION_MINUTOS
MAXIMO_TIEMPO_MAXIMO_PRESTAMO_DIAS = MAXIMO_DURACION_DIAS

# Tiempo máximo de préstamo por defecto (en minutos): 3 días (4320 min) sin importar el Tier.
TIEMPO_MAXIMO_DEFAULT_POR_TIER = {
    "avanzado": DEFAULT_DURACION_MINUTOS,
    "estandar": DEFAULT_DURACION_MINUTOS,
    "restringido": DEFAULT_DURACION_MINUTOS,
}

DEFAULT_TIEMPO_MAXIMO_PRESTAMO_MINUTOS = DEFAULT_DURACION_MINUTOS

CAMPOS_PUNTOS_REPUTACION = (
    "bonificacion_tiempo",
    "deduccion_tardanza",
    "deduccion_dano_parcial",
    "deduccion_dano_total",
)

# Rangos de precio (en S/) para sugerir parámetros de reputación (PRTCAD-233).
# Estos rangos son independientes del umbral de Alto valor y Tier Avanzado.
RANGOS_PRECIO_PUNTOS_REPUTACION = (
    {
        "codigo": "economico",
        "etiqueta": "Económico",
        "precio_minimo": Decimal("0.00"),
        "precio_maximo": Decimal("50.00"),
        "bonificacion_tiempo": 10,
        "deduccion_tardanza": 5,
        "deduccion_dano_parcial": 15,
        "deduccion_dano_total": 30,
    },
    {
        "codigo": "medio",
        "etiqueta": "Medio",
        "precio_minimo": Decimal("50.01"),
        "precio_maximo": Decimal("200.00"),
        "bonificacion_tiempo": 15,
        "deduccion_tardanza": 10,
        "deduccion_dano_parcial": 30,
        "deduccion_dano_total": 60,
    },
    {
        "codigo": "alto",
        "etiqueta": "Alto",
        "precio_minimo": Decimal("200.01"),
        "precio_maximo": Decimal("500.00"),
        "bonificacion_tiempo": 20,
        "deduccion_tardanza": 15,
        "deduccion_dano_parcial": 45,
        "deduccion_dano_total": 90,
    },
    {
        "codigo": "muy_alto",
        "etiqueta": "Muy alto",
        "precio_minimo": Decimal("500.01"),
        "precio_maximo": Decimal("1500.00"),
        "bonificacion_tiempo": 25,
        "deduccion_tardanza": 20,
        "deduccion_dano_parcial": 65,
        "deduccion_dano_total": 130,
    },
    {
        "codigo": "critico",
        "etiqueta": "Crítico",
        "precio_minimo": Decimal("1500.01"),
        "precio_maximo": None,
        "bonificacion_tiempo": 30,
        "deduccion_tardanza": 25,
        "deduccion_dano_parcial": 90,
        "deduccion_dano_total": 180,
    },
)

