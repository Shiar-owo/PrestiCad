import { useContext, useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'

import { api } from '../api/client'
import SesionContext from '../contextos/SesionContext'
import useTituloPagina from '../hooks/useTituloPagina'
import FiltroPrestamos from '../components/prestamos/FiltroPrestamos'
import SelectorPrestatario from '../components/prestamos/SelectorPrestatario'
import {
  construirRutaHistorial,
  iniciarCargaHistorial,
  TAMANO_PAGINA_HISTORIAL,
  validarRespuestaHistorial,
} from './historialPrestamos'
import ListaHistorialPrestamos from './ListaHistorialPrestamos'
import Boton from '../components/ui/Boton'
import Campo from '../components/ui/Campo'
import Skeleton from '../components/ui/Skeleton'
import ErrorAlerta from '../components/ui/ErrorAlerta'
import EstadoVacio from '../components/ui/EstadoVacio'
import Tarjeta from '../components/ui/Tarjeta'

const CONSULTA_INICIAL = { cargando: true, error: '', datos: null }

function normalizarDniUrl(valor) {
  const limpio = String(valor || '').trim()
  return /^\d{8}$/.test(limpio) ? limpio : ''
}

export default function HistorialPrestamos() {
  useTituloPagina('Historial de préstamos')
  const { usuario } = useContext(SesionContext)
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const dniInicialUrl = normalizarDniUrl(searchParams.get('dni'))
  const nombreInicialUrl = dniInicialUrl ? '' : (searchParams.get('nombre') || '').trim()
  const prestamoIdParametro = Number(searchParams.get('prestamoId'))
  const prestamoIdUrl = Number.isInteger(prestamoIdParametro) && prestamoIdParametro > 0
    ? prestamoIdParametro
    : null
  const [estado, setEstado] = useState('todos')
  const [nombreEntrada, setNombreEntrada] = useState(nombreInicialUrl)
  const [nombreFiltro, setNombreFiltro] = useState(nombreInicialUrl)
  const [dniEntrada, setDniEntrada] = useState(dniInicialUrl)
  const [dniFiltro, setDniFiltro] = useState(dniInicialUrl)
  const [fechaDesde, setFechaDesde] = useState('')
  const [fechaHasta, setFechaHasta] = useState('')
  const [pagina, setPagina] = useState(1)
  const [intento, setIntento] = useState(0)
  const [consulta, setConsulta] = useState(CONSULTA_INICIAL)
  const [prestamoSeleccionado, setPrestamoSeleccionado] = useState(
    () => (prestamoIdUrl ? { id: prestamoIdUrl } : null),
  )
  const navegacionPendiente = useRef('')
  const ultimaQueryRef = useRef(searchParams.toString())

  const rangoFechasInvalido = Boolean(fechaDesde && fechaHasta && fechaDesde > fechaHasta)
  const queryActual = searchParams.toString()

  function sincronizarUrl({ dni = '', nombre = '' }) {
    const parametros = new URLSearchParams()
    if (dni) parametros.set('dni', dni)
    else if (nombre) parametros.set('nombre', nombre)
    const texto = parametros.toString()
    ultimaQueryRef.current = texto
    setSearchParams(parametros, { replace: true })
  }

  useEffect(() => {
    if (queryActual === ultimaQueryRef.current) return
    ultimaQueryRef.current = queryActual
    const dniUrl = normalizarDniUrl(searchParams.get('dni'))
    const nombreUrl = dniUrl ? '' : (searchParams.get('nombre') || '').trim()
    setPrestamoSeleccionado(prestamoIdUrl ? { id: prestamoIdUrl } : null)
    navegacionPendiente.current = ''
    setDniEntrada(dniUrl)
    setDniFiltro(dniUrl)
    setNombreEntrada(nombreUrl)
    setNombreFiltro(nombreUrl)
    setPagina(1)
  }, [queryActual, searchParams, prestamoIdUrl])

  useEffect(() => {
    if (dniFiltro) return undefined
    const limpio = nombreEntrada.trim()
    if (limpio === nombreFiltro) return undefined
    const temporizador = window.setTimeout(() => {
      setPrestamoSeleccionado(null)
      navegacionPendiente.current = ''
      setNombreFiltro(limpio)
      sincronizarUrl({ dni: '', nombre: limpio })
      setPagina(1)
    }, 300)
    return () => window.clearTimeout(temporizador)
  }, [nombreEntrada, nombreFiltro, dniFiltro])

  useEffect(() => {
    let activa = true

    if (rangoFechasInvalido) {
      setConsulta((actual) => ({
        cargando: false,
        error: 'La fecha inicial no puede ser posterior a la fecha final.',
        datos: actual.datos,
      }))
      return undefined
    }

    setConsulta(iniciarCargaHistorial)

    api.get(construirRutaHistorial({
      estado, pagina, dni: dniFiltro, nombre: nombreFiltro, fechaDesde, fechaHasta,
    }))
      .then(validarRespuestaHistorial)
      .then((datos) => {
        if (activa) {
          if (navegacionPendiente.current) {
            const indice = navegacionPendiente.current === 'anterior' ? datos.results.length - 1 : 0
            setPrestamoSeleccionado(datos.results[indice] || null)
            navegacionPendiente.current = ''
          }
          setConsulta({ cargando: false, error: '', datos })
        }
      })
      .catch(() => {
        if (activa) {
          const conservarDatos = Boolean(navegacionPendiente.current || prestamoSeleccionado)
          navegacionPendiente.current = ''
          setConsulta((actual) => ({
            cargando: false,
            error: 'No fue posible consultar el historial. Intenta nuevamente.',
            datos: conservarDatos ? actual.datos : null,
          }))
        }
      })

    return () => {
      activa = false
    }
  }, [estado, pagina, dniFiltro, nombreFiltro, fechaDesde, fechaHasta, intento, rangoFechasInvalido])

  function limpiarFiltros() {
    setPrestamoSeleccionado(null)
    navegacionPendiente.current = ''
    setEstado('todos')
    setNombreEntrada('')
    setNombreFiltro('')
    setDniEntrada('')
    setDniFiltro('')
    setFechaDesde('')
    setFechaHasta('')
    sincronizarUrl({ dni: '', nombre: '' })
    setPagina(1)
  }

  function cambiarFecha(setter, valor) {
    setPrestamoSeleccionado(null)
    navegacionPendiente.current = ''
    setter(valor)
    setPagina(1)
  }

  function cambiarEstado(nuevoEstado) {
    setPrestamoSeleccionado(null)
    navegacionPendiente.current = ''
    setEstado(nuevoEstado)
    setPagina(1)
  }

  function cambiarPaginaDesdeDetalle(direccion) {
    const hayPagina = direccion === 'anterior' ? consulta.datos?.previous : consulta.datos?.next
    if (!hayPagina) return

    navegacionPendiente.current = direccion
    setPagina((actual) => actual + (direccion === 'anterior' ? -1 : 1))
  }

  function cambiarPaginaDesdeLista(direccion) {
    setPrestamoSeleccionado(null)
    navegacionPendiente.current = ''
    setPagina((actual) => actual + (direccion === 'anterior' ? -1 : 1))
  }

  function seleccionarPrestamo(prestamo) {
    setPrestamoSeleccionado(prestamo)
    if (!prestamo && prestamoIdUrl) {
      const parametros = new URLSearchParams(searchParams)
      parametros.delete('prestamoId')
      const texto = parametros.toString()
      ultimaQueryRef.current = texto
      setSearchParams(parametros, { replace: true })
    }
  }

  const count = consulta.datos?.count ?? 0
  const next = consulta.datos?.next ?? null
  const previous = consulta.datos?.previous ?? null
  const results = consulta.datos?.results ?? []
  const totalPaginas = Math.max(1, Math.ceil(count / TAMANO_PAGINA_HISTORIAL))

  return (
    <section aria-label="Historial de préstamos" aria-busy={consulta.cargando}>
      <header className="mb-5">
        <h2 className="text-xl font-bold text-texto">Historial de préstamos</h2>
        <p className="mt-1 text-sm text-texto-suave">
          Consulta y filtra el historial de préstamos del sistema.
        </p>
      </header>

      <Tarjeta className="my-4 space-y-4 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borde pb-3">
          <div>
            <h3 className="text-base font-bold text-texto">Filtrar historial</h3>
            <p className="mt-0.5 text-xs text-texto-suave">Busca por estado, prestatario y fecha de entrega.</p>
          </div>
          <span className="rounded-full bg-superficie-alta px-3 py-1 text-xs font-semibold text-texto-suave">
            {count} {count === 1 ? 'préstamo' : 'préstamos'}
          </span>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          <FiltroPrestamos estado={estado} onCambiar={cambiarEstado} className="w-full" controlClassName="h-10 py-0" />
          <div className="grid gap-2">
            <SelectorPrestatario
              modo="nombre"
              incluirInactivos
              etiqueta="Buscar por nombre"
              valor={nombreEntrada}
              controlClassName="h-10 py-0"
              ayuda="Escribe un nombre para elegir al prestatario; las opciones muestran su DNI."
              onCambio={(valor) => {
                setPrestamoSeleccionado(null)
                navegacionPendiente.current = ''
                setNombreEntrada(valor)
                if (dniFiltro || dniEntrada) {
                  setDniEntrada('')
                  setDniFiltro('')
                  sincronizarUrl({ dni: '', nombre: valor.trim() })
                } else if (!valor.trim() && nombreFiltro) {
                  setNombreFiltro('')
                  sincronizarUrl({ dni: '', nombre: '' })
                }
                setPagina(1)
              }}
              onSeleccionar={(prestatario) => {
                setPrestamoSeleccionado(null)
                navegacionPendiente.current = ''
                setNombreEntrada(prestatario.nombre_completo)
                setNombreFiltro('')
                setDniEntrada(prestatario.dni)
                setDniFiltro(prestatario.dni)
                sincronizarUrl({ dni: prestatario.dni, nombre: '' })
                setPagina(1)
              }}
            />
          </div>
          <div className="grid gap-2">
            <SelectorPrestatario
              incluirInactivos
              valor={dniEntrada}
              etiqueta="Buscar por DNI"
              controlClassName="h-10 py-0"
              ayuda="Escribe el DNI para elegir un prestatario y filtrar sus préstamos."
              onCambio={(valor) => {
                setPrestamoSeleccionado(null)
                navegacionPendiente.current = ''
                setDniEntrada(valor)
                const dniCompleto = valor.length === 8 ? valor : ''
                if (dniCompleto !== dniFiltro) {
                  setDniFiltro(dniCompleto)
                  setNombreEntrada('')
                  setNombreFiltro('')
                  sincronizarUrl({ dni: dniCompleto, nombre: '' })
                }
                setPagina(1)
              }}
              onSeleccionar={(prestatario) => {
                setPrestamoSeleccionado(null)
                navegacionPendiente.current = ''
                setNombreEntrada('')
                setNombreFiltro('')
                setDniEntrada(prestatario.dni)
                setDniFiltro(prestatario.dni)
                sincronizarUrl({ dni: prestatario.dni, nombre: '' })
                setPagina(1)
              }}
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2 xl:col-span-3">
            <Campo
              etiqueta="Desde"
              tipo="date"
              valor={fechaDesde}
              max={fechaHasta || undefined}
              onCambio={(evento) => cambiarFecha(setFechaDesde, evento.target.value)}
              ayuda="Fecha inicial de entrega."
            />
            <Campo
              etiqueta="Hasta"
              tipo="date"
              valor={fechaHasta}
              min={fechaDesde || undefined}
              onCambio={(evento) => cambiarFecha(setFechaHasta, evento.target.value)}
              ayuda="Fecha final de entrega."
            />
          </div>
        </div>
        {(dniFiltro || dniEntrada || nombreFiltro || nombreEntrada || fechaDesde || fechaHasta || estado !== 'todos') && (
          <div className="flex justify-end">
            <Boton variante="secundario" tipo="button" tamanio="pequeno" onClick={limpiarFiltros}>
              Limpiar filtros
            </Boton>
          </div>
        )}
      </Tarjeta>

      {consulta.cargando && !consulta.datos && !prestamoSeleccionado ? (
        <div className="mt-4 space-y-3" role="status" aria-live="polite">
          <p className="text-sm text-texto-suave">Cargando historial de préstamos…</p>
          <Skeleton className="h-20 rounded-xl" />
          <Skeleton className="h-20 rounded-xl" />
        </div>
      ) : consulta.error && !prestamoSeleccionado ? (
        <div className="mt-4 grid gap-3">
          <ErrorAlerta mensaje={consulta.error} />
          {!rangoFechasInvalido && (
            <Boton variante="secundario" tipo="button" className="w-full sm:w-auto" onClick={() => setIntento((valor) => valor + 1)}>
              Reintentar
            </Boton>
          )}
        </div>
      ) : (
        <>
          {consulta.cargando && consulta.datos && (
            <p className="mb-3 text-xs text-texto-suave" role="status" aria-live="polite">
              Actualizando el historial…
            </p>
          )}

          {results.length === 0 && !prestamoSeleccionado ? (
            <div className="mt-6">
              <EstadoVacio
                titulo={dniFiltro || nombreFiltro || fechaDesde || fechaHasta
                  ? 'Sin préstamos para esta búsqueda'
                  : estado === 'todos' ? 'Aún no hay préstamos registrados' : 'Sin préstamos con este estado'}
                mensaje={
                  dniFiltro || nombreFiltro || fechaDesde || fechaHasta
                    ? 'No se encontraron préstamos que coincidan con los filtros aplicados.'
                    : estado === 'todos'
                    ? 'Los préstamos del sistema aparecerán aquí al registrar una entrega.'
                    : 'Prueba con otro filtro de estado.'
                }
              />
            </div>
          ) : (
            <ListaHistorialPrestamos
              prestamos={results}
              seleccionado={prestamoSeleccionado}
              onSeleccionar={seleccionarPrestamo}
              onAnteriorPagina={() => cambiarPaginaDesdeDetalle('anterior')}
              onSiguientePagina={() => cambiarPaginaDesdeDetalle('siguiente')}
              hayPaginaAnterior={Boolean(previous)}
              hayPaginaSiguiente={Boolean(next)}
              puedeEditarGarantia={['gestor', 'administrador'].includes(usuario?.rol)}
              onDevolucion={
                ['gestor', 'administrador'].includes(usuario?.rol)
                  ? (prestamoId) => navigate(`/panel/devolucion/${prestamoId}`)
                  : null
              }
            />
          )}

          {consulta.error && prestamoSeleccionado && (
            <div className="mt-4 grid gap-3">
              <ErrorAlerta mensaje={consulta.error} />
              {!rangoFechasInvalido && (
                <Boton variante="secundario" tipo="button" className="w-fit" onClick={() => setIntento((valor) => valor + 1)}>
                  Reintentar
                </Boton>
              )}
            </div>
          )}

          {count > 0 && !prestamoSeleccionado && (
            <nav className="mt-6 flex flex-wrap items-center justify-center gap-3" aria-label="Páginas del historial">
              <Boton
                variante="secundario"
                tipo="button"
                deshabilitado={!previous}
                onClick={() => cambiarPaginaDesdeLista('anterior')}
              >
                Anterior
              </Boton>
              <span className="text-sm text-texto-suave" aria-live="polite">
                Página {pagina} de {totalPaginas} · {count} préstamos
              </span>
              <Boton
                variante="secundario"
                tipo="button"
                deshabilitado={!next}
                onClick={() => cambiarPaginaDesdeLista('siguiente')}
              >
                Siguiente
              </Boton>
            </nav>
          )}
        </>
      )}
    </section>
  )
}
