import { describe, expect, it } from 'vitest'

import {
  armarChecklistDevolucion,
  construirFormularioDevolucion,
  validarChecklistDevolucion,
  validarJustificacionTardanza,
} from './validacionesDevolucion'

const checklistValido = [
  { elemento: 'Carcasa', estado: 'sin_cambios', observacion: '' },
  {
    elemento: 'Cable',
    estado: 'dano_parcial',
    observacion: 'Cortado',
    foto: { name: 'cable.png', type: 'image/png', size: 100 },
  },
]

describe('validarChecklistDevolucion', () => {
  it('acepta un checklist con estados válidos, incluso con daño', () => {
    expect(validarChecklistDevolucion(checklistValido)).toEqual({})
  })

  it('rechaza listas vacías o ausentes', () => {
    expect(validarChecklistDevolucion([])).toHaveProperty('checklist')
    expect(validarChecklistDevolucion(undefined)).toHaveProperty('checklist')
  })

  it('marca la fila que no tiene elemento descrito', () => {
    const errores = validarChecklistDevolucion([
      { elemento: '   ', estado: 'sin_cambios', observacion: '' },
    ])

    expect(errores.filas[0].elemento).toContain('elemento')
  })

  it('marca la fila que tiene un estado fuera de la taxonomía', () => {
    const errores = validarChecklistDevolucion([
      { elemento: 'Carcasa', estado: 'regular', observacion: '' },
    ])

    expect(errores.filas[0].estado).toContain('estado')
  })
})

describe('armarChecklistDevolucion', () => {
  it('prellena las filas del checklist inicial en estado sin_cambios', () => {
    const filas = armarChecklistDevolucion([
      {
        elemento: ' Pantalla ',
        observacion: 'ok',
        foto_url: '/api/prestamos/fotos/1/',
      },
    ])

    expect(filas).toEqual([
      {
        elemento: 'Pantalla',
        observacionInicial: 'ok',
        fotoInicialUrl: '/api/prestamos/fotos/1/',
        estado: 'sin_cambios',
        observacion: '',
        foto: null,
        fotoPrevia: '',
      },
    ])
  })

  it('devuelve una lista vacía si no hay checklist inicial', () => {
    expect(armarChecklistDevolucion(null)).toEqual([])
    expect(armarChecklistDevolucion(undefined)).toEqual([])
  })
})

describe('validarJustificacionTardanza y construirFormularioDevolucion (PRTCAD-254)', () => {
  it('permite justificación vacía cuando no se solicita exoneración de tardanza', () => {
    expect(validarJustificacionTardanza({
      diasTardanza: 2,
      justificacionTardanza: '',
      tardanzaJustificada: false,
    })).toBe('')
  })

  it('exige escribir el motivo cuando se marca exoneración de tardanza', () => {
    expect(validarJustificacionTardanza({
      diasTardanza: 1,
      justificacionTardanza: '   ',
      tardanzaJustificada: true,
    })).toMatch(/Indica el motivo/)

    expect(validarJustificacionTardanza({
      diasTardanza: 1,
      justificacionTardanza: 'Certificado médico validado por coordinación.',
      tardanzaJustificada: true,
    })).toBe('')
  })

  it('rechaza justificaciones que superan 500 caracteres', () => {
    expect(validarJustificacionTardanza({
      diasTardanza: 1,
      justificacionTardanza: 'a'.repeat(501),
      tardanzaJustificada: false,
    })).toMatch(/500 caracteres/)
  })

  it('incluye justificacion_tardanza y tardanza_justificada en el FormData cuando aplican', () => {
    const form = construirFormularioDevolucion(
      [{ elemento: 'Carcasa', estado: 'sin_cambios', observacion: '', foto: null }],
      { justificacionTardanza: '  Cierre de sede  ', tardanzaJustificada: true },
    )
    expect(form.get('justificacion_tardanza')).toBe('Cierre de sede')
    expect(form.get('tardanza_justificada')).toBe('true')

    const formSinTardanza = construirFormularioDevolucion(
      [{ elemento: 'Carcasa', estado: 'sin_cambios', observacion: '', foto: null }],
    )
    expect(formSinTardanza.get('justificacion_tardanza')).toBeNull()
    expect(formSinTardanza.get('tardanza_justificada')).toBeNull()
  })
})
