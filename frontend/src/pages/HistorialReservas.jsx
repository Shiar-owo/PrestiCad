import { useEffect, useMemo, useRef, useState } from 'react'
import { CalendarDays, Package, Search } from 'lucide-react'
import { Link } from 'react-router'

import { api } from '../api/client'
import SelectorPrestatario from '../components/prestamos/SelectorPrestatario'
import BadgeEstado from '../components/ui/BadgeEstado'
import Boton from '../components/ui/Boton'
import ErrorAlerta from '../components/ui/ErrorAlerta'
import EstadoVacio from '../components/ui/EstadoVacio'
import Skeleton from '../components/ui/Skeleton'
import Tarjeta from '../components/ui/Tarjeta'
import ControlesPaginacion from '../components/ui/ControlesPaginacion'
import useTituloPagina from '../hooks/useTituloPagina'
import { normalizarTextoBusqueda } from '../reservas/busquedaTexto'
import { ETIQUETAS_ESTADO_RESERVA, textoEstadoReserva, formatearFechaReserva } from '../reservas/estadoReserva'

const TAMANO_PAGINA = 25
const ESTADOS = [
  ['todos', 'Todos los estados'],
  ...Object.entries(ETIQUETAS_ESTADO_RESERVA),
]

function campoClase() {
  return 'mt-1 w-full rounded-lg border border-borde bg-white px-3 py-2 text-sm text-texto shadow-xs focus:border-acento-500 focus:outline-none focus:ring-2 focus:ring-acento-500/20 dark:bg-superficie'
}

function sanitizarNombre(valor) {
  return valor.replace(/[^\p{L}\s]/gu, '')
}

function valorMotivo(reserva) {
  if (reserva.motivo_rechazo) return `Motivo de rechazo: ${reserva.motivo_rechazo}`
  if (reserva.motivo_cancelacion) return `Motivo de cancelación: ${reserva.motivo_cancelacion}`
  return ''
}

export default function HistorialReservas() {
  useTituloPagina('Historial de reservas')
  const [estado, setEstado] = useState('todos')
  const [dni, setDni] = useState('')
  const [nombre, setNombre] = useState('')
  const [material, setMaterial] = useState('')
  const [materialesCatalogo, setMaterialesCatalogo] = useState([])
  const [sugerenciasMaterialAbiertas, setSugerenciasMaterialAbiertas] = useState(false)
  const contenedorMaterialRef = useRef(null)
  const [fechaDesde, setFechaDesde] = useState('')
  const [fechaHasta, setFechaHasta] = useState('')
  const [pagina, setPagina] = useState(1)
  const [intento, setIntento] = useState(0)
  const [consulta, setConsulta] = useState({ cargando: true, error: '', datos: null })
  const rangoInvalido = Boolean(fechaDesde && fechaHasta && fechaDesde > fechaHasta)

  useEffect(() => {
    let activa = true
    api
      .get('/materiales/')
      .then((datos) => {
        if (!activa) return
        const lista = Array.isArray(datos)
          ? datos
          : Array.isArray(datos?.results)
            ? datos.results
            : []
        setMaterialesCatalogo(lista)
      })
      .catch(() => {})
    return () => {
      activa = false
    }
  }, [])

  useEffect(() => {
    function manejarClickFuera(evento) {
      if (
        contenedorMaterialRef.current &&
        !contenedorMaterialRef.current.contains(evento.target)
      ) {
        setSugerenciasMaterialAbiertas(false)
      }
    }
    function manejarTecla(evento) {
      if (evento.key === 'Escape') setSugerenciasMaterialAbiertas(false)
    }
    document.addEventListener('mousedown', manejarClickFuera)
    document.addEventListener('keydown', manejarTecla)
    return () => {
      document.removeEventListener('mousedown', manejarClickFuera)
      document.removeEventListener('keydown', manejarTecla)
    }
  }, [])

  const sugerenciasMaterial = useMemo(() => {
    const termino = normalizarTextoBusqueda(material)
    if (!termino) return []
    return materialesCatalogo
      .filter(
        (item) =>
          normalizarTextoBusqueda(item.nombre).includes(termino) ||
          normalizarTextoBusqueda(item.codigo_material).includes(termino),
      )
      .slice(0, 8)
  }, [materialesCatalogo, material])

  useEffect(() => {
    let activa = true
    if (rangoInvalido) {
      setConsulta({ cargando: false, error: 'La fecha inicial no puede ser posterior a la fecha final.', datos: null })
      return () => { activa = false }
    }
    const hayTexto = Boolean(dni.trim() || nombre.trim() || material.trim())
    const temporizador = window.setTimeout(() => {
      setConsulta((actual) => ({ ...actual, cargando: true, error: '' }))
      const params = new URLSearchParams({ page: String(pagina), page_size: String(TAMANO_PAGINA), estado })
      if (dni.trim()) params.set('dni', dni.trim())
      if (nombre.trim()) params.set('nombre', nombre.trim())
      if (material.trim()) params.set('material', material.trim())
      if (fechaDesde) params.set('recojo_desde', fechaDesde)
      if (fechaHasta) params.set('recojo_hasta', fechaHasta)
      api.get(`/reservas/historial/?${params.toString()}`)
        .then((datos) => {
          if (!Array.isArray(datos?.results) || !Number.isInteger(datos?.count)) throw new Error('Respuesta inválida')
          if (activa) setConsulta({ cargando: false, error: '', datos })
        })
        .catch(() => {
          if (activa) setConsulta((actual) => ({ ...actual, cargando: false, error: 'No fue posible consultar el historial de reservas.' }))
        })
    }, hayTexto ? 250 : 0)
    return () => {
      activa = false
      window.clearTimeout(temporizador)
    }
  }, [estado, dni, nombre, material, fechaDesde, fechaHasta, pagina, intento, rangoInvalido])

  function cambiarFiltro(setter, valor) {
    setter(valor)
    setPagina(1)
  }

  const hayFiltros = estado !== 'todos' || dni || nombre || material || fechaDesde || fechaHasta

  function limpiarFiltros() {
    setEstado('todos')
    setDni('')
    setNombre('')
    setMaterial('')
    setFechaDesde('')
    setFechaHasta('')
    setPagina(1)
  }

  const reservas = consulta.datos?.results || []
  const total = consulta.datos?.count || 0

  return (
    <section aria-label="Historial de reservas" aria-busy={consulta.cargando} className="mx-auto w-full max-w-7xl space-y-5">
      <header>
        <h2 className="text-xl font-bold text-texto">Historial de reservas</h2>
        <p className="mt-1 text-sm text-texto-suave">Consulta solicitudes pendientes y cerradas, cancelaciones, vencimientos y reservas convertidas en préstamo.</p>
      </header>

      <Tarjeta className="space-y-4 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borde pb-3">
          <div><h3 className="text-base font-bold text-texto">Filtrar historial</h3><p className="mt-0.5 text-xs text-texto-suave">Busca por estado, prestatario, material y rango de recojo programado.</p></div>
          <span className="rounded-full bg-superficie-alta px-3 py-1 text-xs font-semibold text-texto-suave">{total} reservas</span>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          <label className="text-xs font-semibold text-texto">Estado
            <select value={estado} onChange={(e) => cambiarFiltro(setEstado, e.target.value)} className={campoClase()}>
              {ESTADOS.map(([valor, etiqueta]) => <option key={valor} value={valor}>{etiqueta}</option>)}
            </select>
          </label>
          <SelectorPrestatario
            incluirInactivos
            etiqueta="DNI del prestatario"
            valor={dni}
            ayuda="Escribe el DNI para elegir a la persona y filtrar sus reservas."
            controlClassName="h-10 py-0"
            onCambio={(valor) => {
              cambiarFiltro(setDni, valor)
              if (nombre) setNombre('')
            }}
            onSeleccionar={(prestatario) => {
              cambiarFiltro(setDni, prestatario.dni)
              setNombre('')
            }}
          />
          <SelectorPrestatario
            modo="nombre"
            incluirInactivos
            etiqueta="Nombre del prestatario"
            valor={nombre}
            ayuda="Escribe un nombre y elige a la persona para filtrar sus reservas."
            controlClassName="h-10 py-0"
            onCambio={(valor) => {
              cambiarFiltro(setNombre, sanitizarNombre(valor))
              if (dni) setDni('')
            }}
            onSeleccionar={(prestatario) => {
              cambiarFiltro(setNombre, prestatario.nombre_completo)
              setDni('')
            }}
          />
          <div className="relative" ref={contenedorMaterialRef}>
            <label htmlFor="buscar-material-historial-reservas" className="block text-xs font-semibold text-texto">
              Material
            </label>
            <div className="relative">
              <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-3 size-4 text-texto-suave" />
              <input
                id="buscar-material-historial-reservas"
                type="search"
                value={material}
                onChange={(e) => {
                  const valor = e.target.value
                  cambiarFiltro(setMaterial, valor)
                  setSugerenciasMaterialAbiertas(Boolean(valor.trim()))
                }}
                onFocus={() => setSugerenciasMaterialAbiertas(Boolean(material.trim()))}
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={sugerenciasMaterialAbiertas && sugerenciasMaterial.length > 0}
                aria-controls="sugerencias-material-historial-reservas"
                className={`${campoClase()} pl-9`}
                placeholder="Nombre o código"
              />
            </div>
            {sugerenciasMaterialAbiertas && sugerenciasMaterial.length > 0 && (
              <ul
                id="sugerencias-material-historial-reservas"
                role="listbox"
                aria-label="Materiales coincidentes"
                className="absolute left-0 right-0 top-full z-40 mt-1 max-h-60 divide-y divide-borde overflow-y-auto rounded-xl border border-borde bg-white shadow-2xl ring-1 ring-black/5 dark:bg-superficie"
              >
                {sugerenciasMaterial.map((item) => (
                  <li key={item.id} role="option" aria-selected="false">
                    <button
                      type="button"
                      onMouseDown={(evento) => evento.preventDefault()}
                      onClick={() => {
                        cambiarFiltro(setMaterial, item.nombre)
                        setSugerenciasMaterialAbiertas(false)
                      }}
                      className="grid w-full grid-cols-[auto_minmax(0,1fr)] items-center gap-x-2.5 px-3.5 py-2.5 text-left transition-colors hover:bg-acento-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-acento-600 focus-visible:outline-offset-[-2px] dark:hover:bg-acento-500/10 cursor-pointer"
                    >
                      <span className="rounded-md border border-borde/40 bg-superficie-alta px-2 py-0.5 font-mono text-xs font-bold text-texto">
                        {item.codigo_material}
                      </span>
                      <span className="min-w-0 truncate text-sm font-semibold text-texto">
                        {item.nombre}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <label className="text-xs font-semibold text-texto">Recojo desde
            <input type="date" value={fechaDesde} max={fechaHasta || undefined} onChange={(e) => cambiarFiltro(setFechaDesde, e.target.value)} className={campoClase()} />
          </label>
          <label className="text-xs font-semibold text-texto">Recojo hasta
            <input type="date" value={fechaHasta} min={fechaDesde || undefined} onChange={(e) => cambiarFiltro(setFechaHasta, e.target.value)} className={campoClase()} />
          </label>
        </div>
        {hayFiltros && <div className="flex justify-end">
          <Boton variante="secundario" tamanio="pequeno" onClick={() => { limpiarFiltros(); setSugerenciasMaterialAbiertas(false) }}>Limpiar filtros</Boton>
        </div>}
      </Tarjeta>

      {consulta.error && <ErrorAlerta mensaje={consulta.error} />}
      {consulta.error && !rangoInvalido && <Boton variante="secundario" onClick={() => setIntento((v) => v + 1)}>Reintentar</Boton>}
      {consulta.cargando && !consulta.datos ? <div className="space-y-3" role="status"><Skeleton className="h-36 rounded-xl" /><Skeleton className="h-36 rounded-xl" /></div> : null}
      {consulta.cargando && consulta.datos && <p className="text-xs text-texto-suave" role="status" aria-live="polite">Actualizando historial…</p>}
      {!consulta.cargando && !consulta.error && reservas.length === 0 && <EstadoVacio titulo="Sin reservas para esta búsqueda" mensaje="Prueba con otros filtros para consultar el historial." />}

      {reservas.length > 0 && (
        <ul className="grid gap-4">
          {reservas.map((reserva) => {
            const motivo = valorMotivo(reserva)
            return (
              <li key={reserva.id}>
                <Tarjeta className="space-y-4 p-5 shadow-sm sm:p-6">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex min-w-0 items-start gap-3">
                      {reserva.material?.foto ? <img src={reserva.material.foto} alt={`Foto de ${reserva.material.nombre}`} className="size-16 shrink-0 rounded-xl border border-borde object-cover" /> : <span className="flex size-16 shrink-0 items-center justify-center rounded-xl border border-borde bg-superficie-alta text-texto-suave"><Package className="size-7" aria-hidden="true" /></span>}
                      <div><h3 className="font-bold text-texto">{reserva.material?.nombre || 'Material'}</h3><p className="mt-1 text-xs text-texto-suave">Código: {reserva.material?.codigo_material || '—'} · Prestatario: {reserva.usuario?.nombre_completo || '—'} · DNI {reserva.usuario?.dni || '—'}</p></div>
                    </div>
                    <BadgeEstado estado={reserva.estado} texto={textoEstadoReserva(reserva)} />
                  </div>
                  <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
                    <div className="rounded-xl bg-superficie-alta/50 p-3"><dt className="text-xs font-semibold uppercase tracking-wide text-texto-suave">Fecha de solicitud</dt><dd className="mt-1 font-medium text-texto">{formatearFechaReserva(reserva.fecha_solicitud || reserva.created_at)}</dd></div>
                    {reserva.fecha_inicio && <div className="rounded-xl bg-superficie-alta/50 p-3"><dt className="text-xs font-semibold uppercase tracking-wide text-texto-suave">Recojo programado</dt><dd className="mt-1 font-medium text-texto">{formatearFechaReserva(reserva.fecha_inicio)}</dd></div>}
                    {reserva.fecha_fin && <div className="rounded-xl bg-superficie-alta/50 p-3"><dt className="text-xs font-semibold uppercase tracking-wide text-texto-suave">Devolución programada</dt><dd className="mt-1 font-medium text-texto">{formatearFechaReserva(reserva.fecha_fin)}</dd></div>}
                    {reserva.fecha_confirmacion && <div className="rounded-xl bg-superficie-alta/50 p-3"><dt className="text-xs font-semibold uppercase tracking-wide text-texto-suave">Confirmada</dt><dd className="mt-1 font-medium text-texto">{formatearFechaReserva(reserva.fecha_confirmacion)}</dd></div>}
                    {reserva.fecha_limite_recojo && <div className="rounded-xl bg-superficie-alta/50 p-3"><dt className="text-xs font-semibold uppercase tracking-wide text-texto-suave">Límite de recojo</dt><dd className="mt-1 font-medium text-texto">{formatearFechaReserva(reserva.fecha_limite_recojo)}</dd></div>}
                    {reserva.fecha_recojo && <div className="rounded-xl bg-superficie-alta/50 p-3"><dt className="text-xs font-semibold uppercase tracking-wide text-texto-suave">Convertida en préstamo</dt><dd className="mt-1 font-medium text-texto">{formatearFechaReserva(reserva.fecha_recojo)}</dd></div>}
                  </dl>
                  {reserva.justificacion && <p className="rounded-xl bg-superficie-alta/50 p-3 text-sm text-texto"><span className="font-semibold">Justificación: </span>{reserva.justificacion}</p>}
                  {motivo && <p className="rounded-xl bg-red-50 p-3 text-sm text-red-800 dark:bg-red-950/30 dark:text-red-200">{motivo}</p>}
                  {reserva.es_excepcion && <p className="inline-flex items-center gap-2 text-xs font-semibold text-amber-800 dark:text-amber-300"><CalendarDays aria-hidden="true" className="size-4" />Solicitud por excepción académica</p>}
                  {reserva.penalizacion_reserva && <p className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/30 dark:text-red-200">
                    La persona perdió <strong>{reserva.penalizacion_reserva.puntos_perdidos} puntos</strong> por un problema relacionado con esta reserva.
                    {reserva.penalizacion_reserva.fecha && <> Fecha: {formatearFechaReserva(reserva.penalizacion_reserva.fecha)}.</>}
                  </p>}
                  {reserva.prestamo_id && <Link
                    to={`/panel/historial?prestamoId=${encodeURIComponent(reserva.prestamo_id)}`}
                    className="inline-flex items-center rounded-lg border border-acento-300 px-3 py-2 text-sm font-semibold text-acento-800 transition-colors hover:bg-acento-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento-600 dark:border-acento-700 dark:text-acento-300 dark:hover:bg-acento-900/30"
                  >
                    Ver préstamo asociado (ID de Préstamo: #{reserva.prestamo_id})
                  </Link>}
                </Tarjeta>
              </li>
            )
          })}
        </ul>
      )}
      {!consulta.cargando && !consulta.error && <ControlesPaginacion pagina={pagina} total={total} tamano={TAMANO_PAGINA} onCambiar={setPagina} cargando={consulta.cargando} />}
    </section>
  )
}
