/**
 * Cálculo sugerido de puntos de reputación a partir de rangos de precio (PRTCAD-233).
 * Mantiene paridad exacta con `RANGOS_PRECIO_PUNTOS_REPUTACION` en el backend.
 */

export const CAMPOS_PUNTOS_REPUTACION = [
  'bonificacion_tiempo',
  'deduccion_tardanza',
  'deduccion_dano_parcial',
  'deduccion_dano_total',
]

export const RANGOS_PRECIO_PUNTOS = [
  {
    codigo: 'economico',
    etiqueta: 'Económico',
    precioMinimo: 0,
    precioMaximo: 50,
    bonificacion_tiempo: 10,
    deduccion_tardanza: 5,
    deduccion_dano_parcial: 15,
    deduccion_dano_total: 30,
  },
  {
    codigo: 'medio',
    etiqueta: 'Medio',
    precioMinimo: 50.01,
    precioMaximo: 200,
    bonificacion_tiempo: 15,
    deduccion_tardanza: 10,
    deduccion_dano_parcial: 30,
    deduccion_dano_total: 60,
  },
  {
    codigo: 'alto',
    etiqueta: 'Alto',
    precioMinimo: 200.01,
    precioMaximo: 500,
    bonificacion_tiempo: 20,
    deduccion_tardanza: 15,
    deduccion_dano_parcial: 45,
    deduccion_dano_total: 90,
  },
  {
    codigo: 'muy_alto',
    etiqueta: 'Muy alto',
    precioMinimo: 500.01,
    precioMaximo: 1500,
    bonificacion_tiempo: 25,
    deduccion_tardanza: 20,
    deduccion_dano_parcial: 65,
    deduccion_dano_total: 130,
  },
  {
    codigo: 'critico',
    etiqueta: 'Crítico',
    precioMinimo: 1500.01,
    precioMaximo: null,
    bonificacion_tiempo: 30,
    deduccion_tardanza: 25,
    deduccion_dano_parcial: 90,
    deduccion_dano_total: 180,
  },
]

export function obtenerRangoPrecio(precio) {
  if (precio === '' || precio === null || precio === undefined || typeof precio === 'boolean') {
    return null
  }
  const valor = Number(precio)
  if (!Number.isFinite(valor) || valor < 0) return null
  return (
    RANGOS_PRECIO_PUNTOS.find(
      (rango) => rango.precioMaximo === null || valor <= rango.precioMaximo,
    ) || RANGOS_PRECIO_PUNTOS[RANGOS_PRECIO_PUNTOS.length - 1]
  )
}

export function calcularPuntosSugeridosPorPrecio(precio) {
  const rango = obtenerRangoPrecio(precio)
  if (!rango) return null
  return {
    bonificacion_tiempo: String(rango.bonificacion_tiempo),
    deduccion_tardanza: String(rango.deduccion_tardanza),
    deduccion_dano_parcial: String(rango.deduccion_dano_parcial),
    deduccion_dano_total: String(rango.deduccion_dano_total),
  }
}

export function coincidenPuntosConSugerencia(datos, sugerencia) {
  if (!datos || !sugerencia) return false
  return CAMPOS_PUNTOS_REPUTACION.every(
    (campo) =>
      datos[campo] !== ''
      && datos[campo] !== null
      && datos[campo] !== undefined
      && Number(datos[campo]) === Number(sugerencia[campo]),
  )
}

export function formatearRangoPrecio(rango) {
  if (!rango) return ''
  if (rango.precioMaximo === null) {
    return `Más de S/ ${(rango.precioMinimo - 0.01).toFixed(2)}`
  }
  return `S/ ${rango.precioMinimo.toFixed(2)} – S/ ${rango.precioMaximo.toFixed(2)}`
}
