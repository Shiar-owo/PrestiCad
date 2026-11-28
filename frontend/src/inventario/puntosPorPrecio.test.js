import { describe, expect, it } from 'vitest'

import {
  RANGOS_PRECIO_PUNTOS,
  calcularPuntosSugeridosPorPrecio,
  coincidenPuntosConSugerencia,
  formatearRangoPrecio,
  obtenerRangoPrecio,
} from './puntosPorPrecio'

describe('cálculo sugerido de puntos por rango de precios (PRTCAD-233)', () => {
  it.each([
    [0, 'economico', { bonificacion_tiempo: '10', deduccion_tardanza: '5', deduccion_dano_parcial: '15', deduccion_dano_total: '30' }],
    [50, 'economico', { bonificacion_tiempo: '10', deduccion_tardanza: '5', deduccion_dano_parcial: '15', deduccion_dano_total: '30' }],
    [50.01, 'medio', { bonificacion_tiempo: '15', deduccion_tardanza: '10', deduccion_dano_parcial: '30', deduccion_dano_total: '60' }],
    [200, 'medio', { bonificacion_tiempo: '15', deduccion_tardanza: '10', deduccion_dano_parcial: '30', deduccion_dano_total: '60' }],
    [200.01, 'alto', { bonificacion_tiempo: '20', deduccion_tardanza: '15', deduccion_dano_parcial: '45', deduccion_dano_total: '90' }],
    [500, 'alto', { bonificacion_tiempo: '20', deduccion_tardanza: '15', deduccion_dano_parcial: '45', deduccion_dano_total: '90' }],
    [500.01, 'muy_alto', { bonificacion_tiempo: '25', deduccion_tardanza: '20', deduccion_dano_parcial: '65', deduccion_dano_total: '130' }],
    ['1200', 'muy_alto', { bonificacion_tiempo: '25', deduccion_tardanza: '20', deduccion_dano_parcial: '65', deduccion_dano_total: '130' }],
    [1500, 'muy_alto', { bonificacion_tiempo: '25', deduccion_tardanza: '20', deduccion_dano_parcial: '65', deduccion_dano_total: '130' }],
    [1500.01, 'critico', { bonificacion_tiempo: '30', deduccion_tardanza: '25', deduccion_dano_parcial: '90', deduccion_dano_total: '180' }],
    [5000, 'critico', { bonificacion_tiempo: '30', deduccion_tardanza: '25', deduccion_dano_parcial: '90', deduccion_dano_total: '180' }],
  ])('asigna el rango y puntos esperados para precio %s', (precio, codigoEsperado, puntosEsperados) => {
    const rango = obtenerRangoPrecio(precio)

    expect(rango?.codigo).toBe(codigoEsperado)
    expect(calcularPuntosSugeridosPorPrecio(precio)).toEqual(puntosEsperados)
  })

  it.each(['', null, undefined, -0.01, -100, 'abc', Number.NaN, true, false])(
    'devuelve null cuando el precio no es válido (%s)',
    (precioInvalido) => {
      expect(obtenerRangoPrecio(precioInvalido)).toBeNull()
      expect(calcularPuntosSugeridosPorPrecio(precioInvalido)).toBeNull()
    },
  )

  it('mantiene progresión creciente y valores dentro de [0, 500] en todos los rangos', () => {
    for (let i = 0; i < RANGOS_PRECIO_PUNTOS.length; i += 1) {
      const actual = RANGOS_PRECIO_PUNTOS[i]
      expect(actual.bonificacion_tiempo).toBeGreaterThanOrEqual(0)
      expect(actual.deduccion_dano_total).toBeLessThanOrEqual(500)
      expect(actual.deduccion_dano_total).toBeGreaterThan(actual.deduccion_dano_parcial)
      if (i > 0) {
        const previo = RANGOS_PRECIO_PUNTOS[i - 1]
        expect(actual.bonificacion_tiempo).toBeGreaterThan(previo.bonificacion_tiempo)
        expect(actual.deduccion_tardanza).toBeGreaterThan(previo.deduccion_tardanza)
        expect(actual.deduccion_dano_parcial).toBeGreaterThan(previo.deduccion_dano_parcial)
        expect(actual.deduccion_dano_total).toBeGreaterThan(previo.deduccion_dano_total)
      }
    }
  })

  it('detecta si los puntos del formulario coinciden con la sugerencia o fueron personalizados', () => {
    const sugerencia = calcularPuntosSugeridosPorPrecio(350)

    expect(coincidenPuntosConSugerencia({
      bonificacion_tiempo: 20,
      deduccion_tardanza: '15',
      deduccion_dano_parcial: 45,
      deduccion_dano_total: '90',
    }, sugerencia)).toBe(true)

    expect(coincidenPuntosConSugerencia({
      bonificacion_tiempo: '25',
      deduccion_tardanza: '15',
      deduccion_dano_parcial: '45',
      deduccion_dano_total: '90',
    }, sugerencia)).toBe(false)

    expect(coincidenPuntosConSugerencia({
      bonificacion_tiempo: '',
      deduccion_tardanza: '15',
      deduccion_dano_parcial: '45',
      deduccion_dano_total: '90',
    }, sugerencia)).toBe(false)
  })

  it('formatea correctamente rangos cerrados y el rango superior abierto', () => {
    expect(formatearRangoPrecio(RANGOS_PRECIO_PUNTOS[0])).toBe('S/ 0.00 – S/ 50.00')
    expect(formatearRangoPrecio(RANGOS_PRECIO_PUNTOS[1])).toBe('S/ 50.01 – S/ 200.00')
    expect(formatearRangoPrecio(RANGOS_PRECIO_PUNTOS[4])).toBe('Más de S/ 1500.00')
    expect(formatearRangoPrecio(null)).toBe('')
  })
})
