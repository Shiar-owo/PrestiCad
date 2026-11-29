import { describe, expect, it } from 'vitest'

import { OPCIONES_FILTRO_TIER, OPCIONES_FILTRO_TIPO } from '../constantes/catalogo'
import {
  construirParametrosInventario,
  tieneFiltrosInventarioActivos,
} from '../pages/Materiales'

describe('filtros de inventario y catálogo', () => {
  it('expone las opciones de Tipo y Tier mínimo', () => {
    expect(OPCIONES_FILTRO_TIPO.map((o) => o.valor)).toEqual(['', 'equipo', 'libro', 'objeto'])
    expect(OPCIONES_FILTRO_TIER.map((o) => o.valor)).toEqual(['', 'restringido', 'estandar', 'avanzado'])
  })

  it('construye URLSearchParams para /materiales/gestion/ con tipo y tier_minimo', () => {
    const base = construirParametrosInventario({ pagina: 2 })
    expect(base.toString()).toBe('page=2&page_size=25')

    const completo = construirParametrosInventario({
      pagina: 1,
      busquedaNombre: '  Osciloscopio ',
      filtroTipo: 'equipo',
      filtroTier: 'estandar',
    })
    expect(completo.get('page')).toBe('1')
    expect(completo.get('page_size')).toBe('25')
    expect(completo.get('q')).toBe('Osciloscopio')
    expect(completo.get('tipo')).toBe('equipo')
    expect(completo.get('tier_minimo')).toBe('estandar')
  })

  it('detecta cuando hay filtros activos en inventario', () => {
    expect(tieneFiltrosInventarioActivos({})).toBe(false)
    expect(tieneFiltrosInventarioActivos({ busquedaNombre: '  ' })).toBe(false)
    expect(tieneFiltrosInventarioActivos({ filtroTipo: 'libro' })).toBe(true)
    expect(tieneFiltrosInventarioActivos({ filtroTier: 'avanzado' })).toBe(true)
  })
})
