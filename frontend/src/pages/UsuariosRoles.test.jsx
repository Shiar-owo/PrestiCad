import { describe, expect, it } from 'vitest'

import {
  OPCIONES_FILTRO_REPUTACION,
  OPCIONES_FILTRO_ROL,
  OPCIONES_FILTRO_TIPO,
  construirParametrosUsuarios,
  obtenerPresentacionReputacion,
  tieneFiltrosUsuariosActivos,
} from './UsuariosRoles'

describe('filtros y reputación en UsuariosRoles', () => {
  it('expone las opciones esperadas para rol, reputación y tipo', () => {
    expect(OPCIONES_FILTRO_ROL.map((o) => o.valor)).toEqual(['', 'prestatario', 'gestor', 'administrador'])
    expect(OPCIONES_FILTRO_REPUTACION.map((o) => o.valor)).toEqual(['', 'restringido', 'estandar', 'avanzado'])
    expect(OPCIONES_FILTRO_TIPO.map((o) => o.valor)).toEqual(['', 'alumno', 'docente', 'administrativo'])
  })

  it('construye URLSearchParams incluyendo solo filtros activos', () => {
    const base = construirParametrosUsuarios({ pagina: 2 })
    expect(base.toString()).toBe('page=2&page_size=25')

    const completo = construirParametrosUsuarios({
      pagina: 1,
      busquedaNombre: '  Ana  ',
      filtroRol: 'prestatario',
      filtroReputacion: 'avanzado',
      filtroTipo: 'docente',
    })
    expect(completo.get('page')).toBe('1')
    expect(completo.get('page_size')).toBe('25')
    expect(completo.get('q')).toBe('Ana')
    expect(completo.get('rol')).toBe('prestatario')
    expect(completo.get('reputacion_tier')).toBe('avanzado')
    expect(completo.get('tipo')).toBe('docente')
  })

  it('detecta cuando hay filtros activos', () => {
    expect(tieneFiltrosUsuariosActivos({})).toBe(false)
    expect(tieneFiltrosUsuariosActivos({ busquedaNombre: '   ' })).toBe(false)
    expect(tieneFiltrosUsuariosActivos({ filtroRol: 'gestor' })).toBe(true)
    expect(tieneFiltrosUsuariosActivos({ filtroReputacion: 'restringido' })).toBe(true)
    expect(tieneFiltrosUsuariosActivos({ filtroTipo: 'alumno' })).toBe(true)
  })

  it('muestra reputación solo para prestatarios y devuelve null para gestor/administrador', () => {
    expect(obtenerPresentacionReputacion({ rol: 'gestor', reputacion_tier: 'estandar' })).toBeNull()
    expect(obtenerPresentacionReputacion({ rol: 'administrador', reputacion_tier: 'estandar' })).toBeNull()
    expect(obtenerPresentacionReputacion({ rol: 'prestatario', reputacion_tier: 'restringido' })?.etiqueta).toBe('Restringido')
    expect(obtenerPresentacionReputacion({ rol: 'prestatario', reputacion_tier: 'estandar' })?.etiqueta).toBe('Estándar')
    expect(obtenerPresentacionReputacion({ rol: 'prestatario', reputacion_tier: 'avanzado' })?.etiqueta).toBe('Avanzado')
  })
})
