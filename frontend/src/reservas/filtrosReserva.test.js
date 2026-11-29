import { describe, expect, it } from 'vitest'

import { filtrarReservasPorPrestatario } from './filtrosReserva'

const reservas = [
  { id: '1', usuario: { dni: '12345678', nombre_completo: 'Ana Torres' } },
  { id: '2', usuario: { dni: '87654321', nombre_completo: 'Luis Pérez' } },
  { id: '3', usuario: { dni: '12340000', nombre_completo: 'Ángela Ríos' } },
  { id: '4', usuario: null },
]

describe('filtrarReservasPorPrestatario', () => {
  it('devuelve todas las reservas cuando no hay filtros', () => {
    expect(filtrarReservasPorPrestatario(reservas)).toEqual(reservas)
  })

  it('filtra por DNI parcial', () => {
    expect(filtrarReservasPorPrestatario(reservas, { dni: '1234' })).toEqual([
      reservas[0],
      reservas[2],
    ])
  })

  it('filtra por nombre sin distinguir mayúsculas ni tildes', () => {
    expect(filtrarReservasPorPrestatario(reservas, { nombre: 'angela' })).toEqual([
      reservas[2],
    ])
    expect(filtrarReservasPorPrestatario(reservas, { nombre: 'PEREZ' })).toEqual([
      reservas[1],
    ])
  })

  it('combina los filtros de DNI y nombre', () => {
    expect(
      filtrarReservasPorPrestatario(reservas, { dni: '1234', nombre: 'ana' }),
    ).toEqual([reservas[0]])
  })

  it('tolera listas o reservas inválidas', () => {
    expect(filtrarReservasPorPrestatario(null)).toEqual([])
    expect(filtrarReservasPorPrestatario(reservas, { dni: '999' })).toEqual([])
  })
})
