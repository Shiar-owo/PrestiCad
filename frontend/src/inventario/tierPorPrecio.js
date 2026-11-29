import {
  UMBRAL_PRECIO_ALTO_VALOR,
  UMBRAL_PRECIO_TIER_RESTRINGIDO,
} from '../constantes/catalogo'

export function tierSugeridoPorPrecio(precio) {
  if (precio === '' || precio === null || precio === undefined || typeof precio === 'boolean') {
    return null
  }
  const valor = Number(precio)
  if (!Number.isFinite(valor) || valor < 0) return null
  if (valor > UMBRAL_PRECIO_ALTO_VALOR) return 'avanzado'
  if (valor <= UMBRAL_PRECIO_TIER_RESTRINGIDO) return 'restringido'
  return 'estandar'
}

export function requiereConfirmacionTier(precio, tierSeleccionado) {
  const sugerido = tierSugeridoPorPrecio(precio)
  return Boolean(sugerido && tierSeleccionado && tierSeleccionado !== sugerido)
}
