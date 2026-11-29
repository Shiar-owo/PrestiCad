import { describe, expect, it } from 'vitest'

import { requiereConfirmacionTier, tierSugeridoPorPrecio } from './tierPorPrecio'

describe('Tier sugerido por precio', () => {
  it.each([
    [0, 'restringido'],
    [50, 'restringido'],
    [50.01, 'restringido'],
    [100, 'restringido'],
    [100.01, 'estandar'],
    [200, 'estandar'],
    [400, 'estandar'],
    [400.01, 'avanzado'],
    ['450.00', 'avanzado'],
  ])('sugiere el Tier esperado para precio %s', (precio, tierEsperado) => {
    expect(tierSugeridoPorPrecio(precio)).toBe(tierEsperado)
  })

  it.each(['', null, undefined, -1, 'abc', Number.NaN, true, false])(
    'devuelve null cuando el precio no es válido (%s)',
    (precioInvalido) => {
      expect(tierSugeridoPorPrecio(precioInvalido)).toBeNull()
    },
  )

  it('requiere confirmación solo cuando el Tier elegido difiere del sugerido', () => {
    expect(requiereConfirmacionTier(120, 'estandar')).toBe(false)
    expect(requiereConfirmacionTier(120, 'restringido')).toBe(true)
    expect(requiereConfirmacionTier(120, 'avanzado')).toBe(true)
    expect(requiereConfirmacionTier('', 'avanzado')).toBe(false)
    expect(requiereConfirmacionTier(120, '')).toBe(false)
  })
})
