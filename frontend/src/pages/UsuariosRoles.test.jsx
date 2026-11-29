import { describe, expect, it } from 'vitest'

import { necesitaConfirmacion } from '../components/ModalCrearUsuario'
import {
  OPCIONES_FILTRO_REPUTACION,
  OPCIONES_FILTRO_ROL,
  OPCIONES_FILTRO_TIPO,
  construirParametrosUsuarios,
  obtenerPresentacionReputacion,
  obtenerPresentacionRol,
  tieneFiltrosUsuariosActivos,
} from './UsuariosRoles'
import { construirDatosRegistroApi, validarDatosRegistro } from './RegistroUsuario'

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

  it('asigna colores y etiquetas diferenciadas por rol', () => {
    const admin = obtenerPresentacionRol('administrador')
    const gestor = obtenerPresentacionRol('gestor')
    const prestatario = obtenerPresentacionRol('prestatario')

    expect(admin.etiqueta).toBe('Administrador')
    expect(gestor.etiqueta).toBe('Gestor de Almacén')
    expect(prestatario.etiqueta).toBe('Prestatario')

    expect(admin.badge).toContain('violet')
    expect(gestor.badge).toContain('teal')
    expect(prestatario.badge).toContain('slate')
    expect(admin.select).not.toBe(gestor.select)
  })
})

describe('validación de dominio en registro y creación admin', () => {
  const base = {
    nombre: 'Ana',
    apellido: 'Torres',
    email: 'ana@unsa.edu.pe',
    dni: '12345678',
    telefono: '987654321',
    tipo: 'alumno',
    facultad: 'FISI',
    departamentoCarrera: '',
    password: 'ClaveSegura123',
    confirmarPassword: 'ClaveSegura123',
  }

  it('exige @unsa.edu.pe por defecto para registro público', () => {
    expect(validarDatosRegistro(base)).toEqual({})
    const conGmail = validarDatosRegistro({ ...base, email: 'ana@gmail.com' })
    expect(conGmail.email).toContain('@unsa.edu.pe')
  })

  it('permite otros dominios cuando exigirDominioInstitucional es false (admin)', () => {
    expect(
      validarDatosRegistro({ ...base, email: 'externo@gmail.com' }, { exigirDominioInstitucional: false }),
    ).toEqual({})
  })

  it('solo incluye rol en el payload cuando incluirRol es true', () => {
    const publico = construirDatosRegistroApi({ ...base, rol: 'administrador' })
    expect(publico).not.toHaveProperty('rol')

    const admin = construirDatosRegistroApi({ ...base, rol: 'gestor' }, { incluirRol: true })
    expect(admin.rol).toBe('gestor')
  })

  it.each([
    ['gestor', 'gestor@unsa.edu.pe', true],
    ['gestor', 'gestor@gmail.com', false],
    ['administrador', 'admin@unsa.edu.pe', true],
    ['administrador', 'admin@gmail.com', false],
    ['prestatario', 'prestatario@unsa.edu.pe', false],
    ['prestatario', 'prestatario@gmail.com', true],
  ])('decide la confirmación para %s con %s', (rol, email, esperado) => {
    expect(necesitaConfirmacion(rol, email)).toBe(esperado)
  })

  it('compara el dominio institucional sin distinguir mayúsculas ni espacios externos', () => {
    expect(necesitaConfirmacion('prestatario', ' PRESTATARIO@UNSA.EDU.PE ')).toBe(false)
    expect(necesitaConfirmacion('gestor', ' GESTOR@UNSA.EDU.PE ')).toBe(true)
  })
})
