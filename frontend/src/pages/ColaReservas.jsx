import { useContext, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import {
  CheckCircle2,
  FileText,
  PackageCheck,
  RefreshCw,
  Search,
  ShieldAlert,
  XCircle,
} from 'lucide-react'

import { Calendar } from 'lucide-react'

import { api, ErrorApi } from '../api/client'
import BadgeEstado from '../components/ui/BadgeEstado'
import Boton from '../components/ui/Boton'
import SelectorPrestatario from '../components/prestamos/SelectorPrestatario'
import ErrorAlerta from '../components/ui/ErrorAlerta'
import ErrorModal from '../components/ui/ErrorModal'
import ExitoModal from '../components/ui/ExitoModal'
import EstadoVacio from '../components/ui/EstadoVacio'
import Skeleton from '../components/ui/Skeleton'
import Tarjeta from '../components/ui/Tarjeta'
import ControlesPaginacion from '../components/ui/ControlesPaginacion'
import { ETIQUETAS_TIER } from '../constantes/catalogo'
import SesionContext from '../contextos/SesionContext'
import useTituloPagina from '../hooks/useTituloPagina'
import {
  formatearFechaReserva,
  textoEstadoReserva,
} from '../reservas/estadoReserva'
import { filtrarReservasPorPrestatario } from '../reservas/filtrosReserva'
import { normalizarTextoBusqueda } from '../reservas/busquedaTexto'
import CalendarioDisponibilidad from '../components/reservas/CalendarioDisponibilidad'
import { formatearDuracionMinutos } from '../constantes/checklistPrestamo'

function extraerMensajeError(error, porDefecto) {
  if (error instanceof ErrorApi && error.datos) {
    if (typeof error.datos.detail === 'string') return error.datos.detail
    const primerMensaje = Object.values(error.datos).flat()[0]
    if (primerMensaje) return String(primerMensaje)
  }
  return porDefecto
}

function MiniaturaMaterialReserva({ material }) {
  if (!material) return null
  return (
    <div className="flex size-14 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-borde bg-superficie-alta">
      {material.foto ? (
        <img
          src={material.foto}
          alt={`Foto de ${material.nombre}`}
          loading="lazy"
          className="size-full object-cover"
        />
      ) : (
        <PackageCheck aria-hidden="true" className="size-6 text-texto-suave" />
      )}
    </div>
  )
}

export default function ColaReservas({ modo = 'todas' }) {
  useTituloPagina('Reservas')
  const { usuario } = useContext(SesionContext)
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const materialIdUrl = searchParams.get('materialId') || ''

  const esGestor = ['gestor', 'administrador'].includes(usuario?.rol)

  const [materiales, setMateriales] = useState([])
  const [busquedaMaterial, setBusquedaMaterial] = useState('')
  const [busquedaDni, setBusquedaDni] = useState('')
  const [busquedaNombre, setBusquedaNombre] = useState('')
  const [materialIdSeleccionado, setMaterialIdSeleccionado] = useState(materialIdUrl)
  const [cargandoMateriales, setCargandoMateriales] = useState(true)
  const [errorMateriales, setErrorMateriales] = useState('')
  const [sugerenciasMaterialAbiertas, setSugerenciasMaterialAbiertas] = useState(false)
  const contenedorMaterialRef = useRef(null)

  const [cola, setCola] = useState(null)
  const [cargandoCola, setCargandoCola] = useState(false)
  const [errorCola, setErrorCola] = useState('')
  const [recarga, setRecarga] = useState(0)
  const [paginaExcepciones, setPaginaExcepciones] = useState(1)
  const [paginaConfirmadas, setPaginaConfirmadas] = useState(1)

  const [procesandoId, setProcesandoId] = useState('')
  const [mensajePopupExito, setMensajePopupExito] = useState('')
  const [errorAccion, setErrorAccion] = useState('')

  // Estado para formulario de motivo (rechazar o cancelar)
  const [accionConMotivo, setAccionConMotivo] = useState(null) // { id, tipo: 'rechazar' | 'cancelar', etiqueta }
  const [motivoTexto, setMotivoTexto] = useState('')
  const [errorMotivo, setErrorMotivo] = useState('')

  useEffect(() => {
    let activa = true
    setCargandoMateriales(true)
    setErrorMateriales('')

    api
      .get('/materiales/')
      .then((datos) => {
        if (!activa) return
        const lista = Array.isArray(datos)
          ? datos
          : Array.isArray(datos?.results)
            ? datos.results
            : []
        setMateriales(lista)
      })
      .catch(() => {
        if (activa) {
          setErrorMateriales('No se pudo cargar la lista de materiales del catálogo.')
        }
      })
      .finally(() => {
        if (activa) setCargandoMateriales(false)
      })

    return () => {
      activa = false
    }
  }, [])

  useEffect(() => {
    setAccionConMotivo(null)
    setErrorAccion('')
    if (modo === 'disponibilidad') {
      setBusquedaDni('')
      setBusquedaNombre('')
      setPaginaExcepciones(1)
      setPaginaConfirmadas(1)
    }
  }, [modo])

  useEffect(() => {
    if (modo === 'disponibilidad') {
      setCargandoCola(false)
      setErrorCola('')
      return undefined
    }

    let activa = true
    setCargandoCola(true)
    setErrorCola('')

    const parametros = new URLSearchParams({
      page_excepciones: String(paginaExcepciones),
      page_confirmadas: String(paginaConfirmadas),
      page_size: '12',
    })
    if (busquedaDni.trim()) parametros.set('dni', busquedaDni.trim())
    if (busquedaNombre.trim()) parametros.set('nombre', busquedaNombre.trim())

    const url = materialIdSeleccionado
      ? `/reservas/cola/${materialIdSeleccionado}/?${parametros.toString()}`
      : `/reservas/cola/?${parametros.toString()}`

    const temporizador = window.setTimeout(() => {
      api
        .get(url)
        .then((datos) => {
          if (!activa) return
          setCola(datos)
          if (datos.paginacion?.excepciones?.page) {
            setPaginaExcepciones(datos.paginacion.excepciones.page)
          }
          if (datos.paginacion?.confirmadas?.page) {
            setPaginaConfirmadas(datos.paginacion.confirmadas.page)
          }
        })
        .catch(() => {
          if (activa) setErrorCola('No fue posible consultar las reservas.')
        })
        .finally(() => {
          if (activa) setCargandoCola(false)
        })
    }, busquedaDni.trim() || busquedaNombre.trim() ? 250 : 0)

    return () => {
      activa = false
      window.clearTimeout(temporizador)
    }
  }, [modo, materialIdSeleccionado, recarga, paginaExcepciones, paginaConfirmadas, busquedaDni, busquedaNombre])

  const materialesFiltrados = useMemo(() => {
    const termino = normalizarTextoBusqueda(busquedaMaterial)
    if (!termino) return materiales
    return materiales.filter(
      (m) =>
        normalizarTextoBusqueda(m.nombre).includes(termino) ||
        normalizarTextoBusqueda(m.codigo_material).includes(termino),
    )
  }, [materiales, busquedaMaterial])

  const sugerenciasMaterial = materialesFiltrados.slice(0, 8)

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

  useEffect(() => {
    if (!materialIdSeleccionado) return
    const material = materiales.find(
      (item) => String(item.id) === String(materialIdSeleccionado),
    )
    if (material) setBusquedaMaterial(material.nombre)
  }, [materialIdSeleccionado, materiales])

  function seleccionarMaterial(nuevoId) {
    setMaterialIdSeleccionado(nuevoId)
    setPaginaExcepciones(1)
    setPaginaConfirmadas(1)
    setErrorAccion('')
    setAccionConMotivo(null)
    setSugerenciasMaterialAbiertas(false)
    if (nuevoId) {
      setSearchParams({ materialId: nuevoId }, { replace: true })
    } else {
      setSearchParams({}, { replace: true })
    }
  }

  function manejarCambioBusquedaMaterial(valor) {
    setBusquedaMaterial(valor)
    if (materialIdSeleccionado) seleccionarMaterial('')
    setSugerenciasMaterialAbiertas(Boolean(valor.trim()))
  }

  async function manejarAprobarExcepcion(reserva) {
    setErrorAccion('')
    setMensajePopupExito('')
    setProcesandoId(reserva.id)

    try {
      const respuesta = await api.post(`/reservas/${reserva.id}/aprobar-excepcion/`, {})
      if (respuesta?.estado === 'reservada') {
        const mensaje = `Excepción académica aprobada para ${reserva.usuario?.nombre_completo || reserva.usuario?.dni}. Se asignó un ejemplar con 30 minutos de tolerancia para el recojo.`
        setMensajePopupExito(mensaje)
      } else {
        const mensaje = `La solicitud de excepción de ${reserva.usuario?.nombre_completo || reserva.usuario?.dni} fue aprobada.`
        setMensajePopupExito(mensaje)
      }
      setRecarga((v) => v + 1)
    } catch (err) {
      setErrorAccion(
        extraerMensajeError(
          err,
          'No se pudo aprobar la excepción académica.',
        ),
      )
    } finally {
      setProcesandoId('')
    }
  }

  async function confirmarAccionConMotivo(evento) {
    evento.preventDefault()
    if (!accionConMotivo) return

    const motivoLimpio = motivoTexto.trim()
    if (!motivoLimpio) {
      const mensaje = accionConMotivo.tipo === 'rechazar'
        ? 'El motivo de rechazo es obligatorio.'
        : 'El motivo de cancelación es obligatorio.'
      setErrorMotivo(mensaje)
      setErrorAccion(mensaje)
      return
    }

    setErrorMotivo('')
    setErrorAccion('')
    setMensajePopupExito('')
    setProcesandoId(accionConMotivo.id)

    try {
      if (accionConMotivo.tipo === 'rechazar') {
        await api.post(`/reservas/${accionConMotivo.id}/rechazar/`, {
          motivo: motivoLimpio,
        })
        const mensaje = 'La solicitud de excepción fue rechazada correctamente.'
        setMensajePopupExito(mensaje)
      } else {
        await api.post(`/reservas/${accionConMotivo.id}/cancelar/`, {
          motivo: motivoLimpio,
        })
        const mensaje = 'La reserva confirmada fue cancelada, liberando el ejemplar sin penalizar al prestatario.'
        setMensajePopupExito(mensaje)
      }
      setAccionConMotivo(null)
      setMotivoTexto('')
      setRecarga((v) => v + 1)
    } catch (err) {
      setErrorAccion(
        extraerMensajeError(
          err,
          'No fue posible completar la acción sobre la reserva.',
        ),
      )
    } finally {
      setProcesandoId('')
    }
  }

  if (cargandoMateriales) {
    return (
      <div className="space-y-3" role="status" aria-live="polite">
        <p className="text-sm text-texto-suave">Cargando materiales y reservas…</p>
        <Skeleton className="h-24 rounded-xl" />
        <Skeleton className="h-44 rounded-xl" />
      </div>
    )
  }

  if (errorMateriales) {
    return <ErrorAlerta mensaje={errorMateriales} />
  }

  const enEsperaExcepciones = cola?.en_espera_excepciones || []
  const reservasConfirmadas = cola?.reservas_confirmadas || []
  const instanciasDisponibles = cola?.instancias_disponibles || []
  const filtrosPrestatario = { dni: busquedaDni, nombre: busquedaNombre }
  const enEsperaFiltradas = filtrarReservasPorPrestatario(
    enEsperaExcepciones,
    filtrosPrestatario,
  )
  const reservasConfirmadasFiltradas = filtrarReservasPorPrestatario(
    reservasConfirmadas,
    filtrosPrestatario,
  )
  const hayFiltrosPrestatario = Boolean(busquedaDni.trim() || busquedaNombre.trim())
  const totalExcepciones = cola?.paginacion?.excepciones?.count ?? enEsperaFiltradas.length
  const totalConfirmadas = cola?.paginacion?.confirmadas?.count ?? reservasConfirmadasFiltradas.length

  return (
    <section aria-labelledby="titulo-cola-reservas" className="mx-auto w-full max-w-7xl space-y-6">
      <header className="flex flex-col gap-4 rounded-2xl border border-borde bg-gradient-to-r from-superficie via-superficie to-acento-50 p-5 shadow-sm sm:flex-row sm:items-center sm:justify-between sm:p-6 dark:to-superficie-alta">
        <div className="flex items-start gap-4">
          <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-marca-600/15 text-marca-700 dark:bg-marca-500/15 dark:text-marca-300">
            <Calendar aria-hidden="true" className="size-6" />
          </span>
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-acento-700 dark:text-acento-300">Gestión de reservas</p>
            <h2 id="titulo-cola-reservas" className="mt-1 text-xl font-bold text-texto">
              Reservas
            </h2>
            <p className="mt-1 max-w-3xl text-sm leading-relaxed text-texto-suave">
              Consulta el calendario de disponibilidad, evalúa excepciones académicas y administra las reservas confirmadas. Las reservas se gestionan por fechas: un mismo ejemplar puede tener múltiples reservas en distintas temporadas.
            </p>
          </div>
        </div>
        <Boton
          variante="secundario"
          tamanio="pequeno"
          icono={RefreshCw}
          onClick={() => setRecarga((v) => v + 1)}
          deshabilitado={cargandoCola}
        >
          Actualizar
        </Boton>
      </header>

      {/* Selector y buscador de material */}
      <Tarjeta id="disponibilidad" className="space-y-4 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borde pb-3">
          <div>
            <h3 className="text-base font-bold text-texto">
              {modo === 'disponibilidad' ? 'Filtrar materiales' : 'Filtrar reservas'}
            </h3>
            <p className="mt-0.5 text-xs text-texto-suave">
              {modo === 'disponibilidad'
                ? 'Busca por nombre o código del material para consultar su disponibilidad.'
                : 'Busca por material, DNI o nombre del prestatario.'}
            </p>
          </div>
          <span className="rounded-full bg-superficie-alta px-3 py-1 text-xs font-semibold text-texto-suave">
            {materialesFiltrados.length} materiales
          </span>
        </div>
        <div className={`grid gap-4 ${modo === 'disponibilidad' ? 'max-w-xl' : 'md:grid-cols-2 xl:grid-cols-3'}`}>
          <div className="relative" ref={contenedorMaterialRef}>
            <label
              htmlFor="buscar-material-cola"
              className="block text-xs font-semibold text-texto"
            >
              Filtrar material por nombre o código
            </label>
            <div className="relative mt-1">
              <Search
                aria-hidden="true"
                className="pointer-events-none absolute left-3 top-2.5 size-4 text-texto-suave"
              />
              <input
                id="buscar-material-cola"
                type="search"
                value={busquedaMaterial}
                onChange={(e) => manejarCambioBusquedaMaterial(e.target.value)}
                onFocus={() =>
                  setSugerenciasMaterialAbiertas(Boolean(busquedaMaterial.trim()))
                }
                placeholder="Ej. Laptop, Osciloscopio, EQP-001…"
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={
                  sugerenciasMaterialAbiertas && sugerenciasMaterial.length > 0
                }
                aria-controls="sugerencias-material-cola"
                className="w-full rounded-lg border border-borde bg-white py-2 pl-9 pr-3 text-sm text-texto shadow-xs transition focus:border-acento-500 focus:outline-none focus:ring-2 focus:ring-acento-500/20 dark:bg-superficie"
              />
            </div>
            {sugerenciasMaterialAbiertas && sugerenciasMaterial.length > 0 && (
              <ul
                id="sugerencias-material-cola"
                role="listbox"
                aria-label="Materiales coincidentes"
                className="absolute left-0 right-0 top-full z-40 mt-1 max-h-60 divide-y divide-borde overflow-y-auto rounded-xl border border-borde bg-white shadow-2xl ring-1 ring-black/5 dark:bg-superficie"
              >
                {sugerenciasMaterial.map((material) => {
                  const disponibles =
                    material.unidades_disponibles ??
                    material.resumen_instancias?.disponible ??
                    0
                  return (
                    <li key={material.id} role="option" aria-selected="false">
                      <button
                        type="button"
                        onMouseDown={(evento) => evento.preventDefault()}
                        onClick={() => {
                          setBusquedaMaterial(material.nombre)
                          seleccionarMaterial(material.id)
                        }}
                        className="grid w-full grid-cols-[auto_minmax(0,1fr)] items-center gap-x-2.5 px-3.5 py-2.5 text-left transition-colors hover:bg-acento-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-acento-600 focus-visible:outline-offset-[-2px] dark:hover:bg-acento-500/10 cursor-pointer"
                      >
                        <span className="rounded-md border border-borde/40 bg-superficie-alta px-2 py-0.5 font-mono text-xs font-bold text-texto">
                          {material.codigo_material}
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate text-sm font-semibold text-texto">
                            {material.nombre}
                          </span>
                          <span className="block text-xs text-texto-suave">
                            {disponibles} de {material.stock}{' '}
                            {material.stock === 1 ? 'ejemplar' : 'ejemplares'} disponibles
                          </span>
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>

          {modo !== 'disponibilidad' && <SelectorPrestatario
            incluirInactivos
            valor={busquedaDni}
            etiqueta="Buscar por DNI"
            ayuda="Escribe el DNI y elige una coincidencia para filtrar las reservas."
            onCambio={(valor) => {
              setBusquedaDni(valor)
              if (busquedaNombre) setBusquedaNombre('')
              setPaginaExcepciones(1)
              setPaginaConfirmadas(1)
            }}
            onSeleccionar={(prestatario) => {
              setBusquedaDni(prestatario.dni)
              setBusquedaNombre('')
              setPaginaExcepciones(1)
              setPaginaConfirmadas(1)
            }}
          />}

          {modo !== 'disponibilidad' && <SelectorPrestatario
            modo="nombre"
            incluirInactivos
            valor={busquedaNombre}
            etiqueta="Buscar por nombre"
            ayuda="Escribe un nombre y elige una coincidencia para filtrar las reservas."
            onCambio={(valor) => {
              setBusquedaNombre(valor)
              if (busquedaDni) setBusquedaDni('')
              setPaginaExcepciones(1)
              setPaginaConfirmadas(1)
            }}
            onSeleccionar={(prestatario) => {
              setBusquedaNombre(prestatario.nombre_completo)
              setBusquedaDni('')
              setPaginaExcepciones(1)
              setPaginaConfirmadas(1)
            }}
          />}
        </div>
        {(materialIdSeleccionado || busquedaMaterial.trim() || (modo !== 'disponibilidad' && hayFiltrosPrestatario)) && (
          <div className="flex flex-wrap justify-end gap-2">
            <Boton
              variante="secundario"
              tamanio="pequeno"
              onClick={() => {
                setBusquedaMaterial('')
                seleccionarMaterial('')
                setBusquedaDni('')
                setBusquedaNombre('')
                setPaginaExcepciones(1)
                setPaginaConfirmadas(1)
              }}
            >
              Limpiar filtros
            </Boton>
          </div>
        )}
      </Tarjeta>

      {errorAccion && (
        <ErrorModal
          titulo="No se pudo completar la acción"
          mensaje={errorAccion}
          onCerrar={() => setErrorAccion('')}
        />
      )}
      <ExitoModal
        titulo="Acción completada"
        mensaje={mensajePopupExito}
        onCerrar={() => setMensajePopupExito('')}
      />

      {/* Modal/Panel para ingresar motivo de rechazo o cancelación */}
      {accionConMotivo && (
        <Tarjeta className="border-amber-300 bg-amber-50/50 p-5 dark:border-amber-700 dark:bg-amber-950/30">
          <form onSubmit={confirmarAccionConMotivo} className="space-y-3" noValidate>
            <h3 className="text-sm font-bold text-texto">
              {accionConMotivo.tipo === 'rechazar'
                ? `Rechazar solicitud de excepción (${accionConMotivo.etiqueta})`
                : `Cancelar reserva confirmada (${accionConMotivo.etiqueta})`}
            </h3>
            <div>
              <label
                htmlFor="input-motivo-reserva"
                className="block text-xs font-semibold text-texto"
              >
                Motivo {accionConMotivo.tipo === 'rechazar' ? 'de rechazo' : 'de cancelación'} *
              </label>
              <textarea
                id="input-motivo-reserva"
                rows={2}
                value={motivoTexto}
                onChange={(e) => {
                  setMotivoTexto(e.target.value)
                  setErrorMotivo('')
                }}
                className="mt-1 w-full rounded-lg border border-borde bg-white px-3 py-2 text-sm text-texto dark:bg-superficie"
              />
              {errorMotivo && (
                <p className="mt-1 text-xs font-medium text-error">{errorMotivo}</p>
              )}
            </div>
            <div className="flex flex-wrap gap-2">
              <Boton
                tipo="submit"
                variante="peligro"
                tamanio="pequeno"
                cargando={procesandoId === accionConMotivo.id}
              >
                Confirmar {accionConMotivo.tipo === 'rechazar' ? 'rechazo' : 'cancelación'}
              </Boton>
              <Boton
                tipo="button"
                variante="secundario"
                tamanio="pequeno"
                onClick={() => {
                  setAccionConMotivo(null)
                  setMotivoTexto('')
                  setErrorMotivo('')
                }}
              >
                Cerrar
              </Boton>
            </div>
          </form>
        </Tarjeta>
      )}

      {modo === 'disponibilidad' ? (
        materialIdSeleccionado ? (
          <Tarjeta className="space-y-4 p-5 sm:p-6">
            <div className="flex items-start gap-3 border-b border-borde pb-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-acento-100 text-acento-700 dark:bg-acento-500/15 dark:text-acento-300">
                <Calendar aria-hidden="true" className="size-5" />
              </span>
              <div>
                <h3 className="text-base font-bold text-texto">Disponibilidad por fechas</h3>
                <p className="mt-0.5 text-xs text-texto-suave">Consulta la ocupación de este material en el calendario.</p>
              </div>
            </div>
            <p className="text-xs text-texto-suave">
              Vista del calendario de ocupación del material. Los días en verde tienen al menos un
              ejemplar libre; los días en rojo están completamente reservados o prestados.
            </p>
            <CalendarioDisponibilidad key={`${materialIdSeleccionado}-${recarga}`} materialId={materialIdSeleccionado} />
          </Tarjeta>
        ) : (
          <EstadoVacio
            titulo="Selecciona un material"
            mensaje="Busca y elige un material por nombre o código para consultar su calendario de disponibilidad."
          />
        )
      ) : (
        <>
      {cargandoCola && (
        <div className="space-y-3" role="status">
          <Skeleton className="h-24 rounded-xl" />
          <Skeleton className="h-36 rounded-xl" />
        </div>
      )}

      {errorCola && <ErrorAlerta mensaje={errorCola} />}

      {!cargandoCola && cola && (
        <div className="space-y-6">
          {/* Resumen del material y ejemplares libres o vista general */}
          <Tarjeta className="space-y-5 p-5 sm:p-6">
            <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
              <div className="flex min-w-0 items-start gap-4">
                {cola.material && (
                  <div className="flex size-20 shrink-0 items-center justify-center overflow-hidden rounded-xl border border-borde bg-superficie-alta sm:size-24">
                    {cola.material.foto ? (
                      <img
                        src={cola.material.foto}
                        alt={`Foto de ${cola.material.nombre}`}
                        loading="lazy"
                        className="size-full object-cover"
                      />
                    ) : (
                      <PackageCheck aria-hidden="true" className="size-9 text-texto-suave" />
                    )}
                  </div>
                )}
                <div className="min-w-0">
                  <span className="text-xs font-semibold uppercase tracking-wide text-acento-700 dark:text-acento-300">
                    {cola.material ? (
                      `Código de Material: ${cola.material.codigo_material} · Tier mínimo: ${
                        ETIQUETAS_TIER[cola.material.tier_minimo_requerido] ||
                        cola.material.tier_minimo_requerido
                      }`
                    ) : (
                      'Vista general del almacén (sin material seleccionado)'
                    )}
                  </span>
                  <h3 className="text-lg font-bold text-texto">
                    {cola.material ? cola.material.nombre : 'Todas las reservas y solicitudes activas'}
                  </h3>
                  {cola.material && (
                    <p className="mt-1 text-sm text-texto-suave">
                      Tiempo máximo de reserva:{' '}
                      <span className="font-semibold text-texto">
                        {formatearDuracionMinutos(cola.material.tiempo_maximo_prestamo)}
                      </span>
                    </p>
                  )}
                </div>
              </div>
              <div className="grid gap-2 sm:grid-cols-2 xl:min-w-[28rem]">
                {cola.material && (
                  <div className="rounded-xl bg-marca-50 p-3 dark:bg-marca-950/40">
                    <span className="block text-xs font-semibold text-marca-800 dark:text-marca-300">
                      Ejemplares disponibles
                    </span>
                    <span className="mt-1 block text-2xl font-bold tabular-nums text-marca-800 dark:text-marca-200">
                      {instanciasDisponibles.length}
                    </span>
                  </div>
                )}
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 dark:border-amber-700 dark:bg-amber-900">
                  <span className="block text-xs font-semibold text-amber-900 dark:text-amber-200">
                    Pendientes de revisión
                  </span>
                  <span className="mt-1 block text-2xl font-bold tabular-nums text-amber-900 dark:text-amber-100">
                    {totalExcepciones}
                  </span>
                </div>
                <div className="rounded-xl border border-acento-200 bg-acento-50 p-3 dark:border-acento-700 dark:bg-acento-900">
                  <span className="block text-xs font-semibold text-acento-900 dark:text-acento-200">
                    Reservas pendientes de recojo
                  </span>
                  <span className="mt-1 block text-2xl font-bold tabular-nums text-acento-900 dark:text-acento-100">
                    {totalConfirmadas}
                  </span>
                </div>
              </div>
            </div>

            {cola.material && (
              <div>
                <p className="text-xs font-semibold text-texto-suave">
                  Ejemplares físicos disponibles (sin préstamo activo):
                </p>
                {instanciasDisponibles.length === 0 ? (
                  <p className="mt-1 text-xs text-texto-suave">
                    No hay ejemplares en estado Disponible en este momento (pueden tener reservas futuras programadas).
                  </p>
                ) : (
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {instanciasDisponibles.map((inst) => (
                      <span
                        key={inst.id}
                        className="rounded-md border border-marca-300 bg-marca-50 px-2.5 py-1 font-mono text-xs font-semibold text-marca-800 dark:border-marca-800 dark:bg-marca-950/40 dark:text-marca-300"
                      >
                        {inst.codigo_ejemplar}
                        {inst.ubicacion ? ` (${inst.ubicacion})` : ''}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}
          </Tarjeta>

          {/* Excepciones académicas pendientes de revisión */}
          {(modo === 'todas' || modo === 'solicitudes') && <section id="solicitudes-pendientes" aria-labelledby="subtitulo-excepciones" className="scroll-mt-6 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borde pb-3">
            <h3
              id="subtitulo-excepciones"
              className="flex items-center gap-2 text-base font-bold text-texto"
            >
              <ShieldAlert aria-hidden="true" className="size-5 text-amber-600" />
              Excepciones académicas pendientes de revisión
            </h3>
            <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-bold tabular-nums text-amber-900 dark:bg-amber-950/60 dark:text-amber-200">{totalExcepciones}</span>
            </div>
            {enEsperaFiltradas.length === 0 ? (
              <p className="rounded-xl border border-borde bg-superficie p-4 text-sm text-texto-suave">
                {hayFiltrosPrestatario
                  ? 'No hay solicitudes de excepción académica que coincidan con los filtros de prestatario.'
                  : 'No hay solicitudes de excepción académica pendientes para este material.'}
              </p>
            ) : (
              <ul className="grid gap-3">
                {enEsperaFiltradas.map((reserva) => (
                  <li key={reserva.id}>
                    <Tarjeta className="space-y-4 border-l-4 border-l-amber-400 p-4 sm:p-5 dark:border-l-amber-500">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="flex min-w-0 items-start gap-3">
                          <MiniaturaMaterialReserva material={reserva.material} />
                          <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-bold text-texto">
                              {reserva.usuario?.nombre_completo}
                            </span>
                            <span className="text-xs text-texto-suave">
                              DNI {reserva.usuario?.dni} · Tier{' '}
                              {ETIQUETAS_TIER[reserva.usuario?.reputacion_tier] ||
                                reserva.usuario?.reputacion_tier}{' '}
                              ({reserva.usuario?.reputacion_puntaje} pts)
                            </span>
                            <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900 dark:bg-amber-950/60 dark:text-amber-200">
                              Excepción académica
                            </span>
                          </div>
                          {reserva.material && (
                            <p className="mt-0.5 text-xs font-semibold text-acento-700 dark:text-acento-300">
                              Material: {reserva.material.nombre} ({reserva.material.codigo_material})
                            </p>
                          )}
                          <p className="mt-1 text-xs text-texto-suave">
                            Solicitada: {formatearFechaReserva(reserva.fecha_solicitud || reserva.fecha_creacion || reserva.created_at)}
                            {' · Límite de revisión: '}
                            {formatearFechaReserva(reserva.fecha_limite_espera)}
                          </p>
                          </div>
                        </div>
                        <BadgeEstado
                          estado={reserva.estado}
                          texto={textoEstadoReserva(reserva, reserva.estado)}
                        />
                      </div>

                      <p className="rounded-lg bg-superficie-alta/50 p-3 text-sm leading-relaxed text-texto">
                        <span className="font-semibold">Justificación:</span>{' '}
                        {reserva.justificacion}
                      </p>

                      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                        <div className="flex flex-wrap items-center gap-3 text-xs">
                          <span className="font-semibold text-texto">Garantía adjunta:</span>
                          {(reserva.garantia?.documento_identidad_disponible ?? reserva.garantia?.tiene_documento_identidad) ? (
                            <a
                              href={`/api/reservas/${reserva.id}/garantia/documento-identidad/`}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 font-semibold text-acento-700 underline dark:text-acento-300"
                            >
                              <FileText aria-hidden="true" className="size-3.5" />
                              DNI (PDF)
                            </a>
                          ) : (
                            <span className="text-error">Sin DNI</span>
                          )}
                          {(reserva.garantia?.compromiso_responsabilidad_disponible ?? reserva.garantia?.tiene_compromiso_responsabilidad) ? (
                            <a
                              href={`/api/reservas/${reserva.id}/garantia/compromiso/`}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 font-semibold text-acento-700 underline dark:text-acento-300"
                            >
                              <FileText aria-hidden="true" className="size-3.5" />
                              Compromiso (PDF)
                            </a>
                          ) : (
                            <span className="text-error">Sin Compromiso</span>
                          )}
                        </div>

                        {esGestor && (
                          <div className="flex flex-wrap gap-2">
                            <Boton
                              variante="accion"
                              tamanio="pequeno"
                              icono={CheckCircle2}
                              cargando={procesandoId === reserva.id}
                              deshabilitado={
                                Boolean(procesandoId) ||
                                !reserva.garantia?.garantia_completa
                              }
                              title={
                                !reserva.garantia?.garantia_completa
                                  ? 'La solicitud requiere que ambos documentos de garantía estén completos para poder ser aprobada.'
                                  : undefined
                              }
                              onClick={() => manejarAprobarExcepcion(reserva)}
                            >
                              Aprobar excepción
                            </Boton>
                            <Boton
                              variante="peligro-secundario"
                              tamanio="pequeno"
                              icono={XCircle}
                              deshabilitado={Boolean(procesandoId)}
                              onClick={() => {
                                setAccionConMotivo({
                                  id: reserva.id,
                                  tipo: 'rechazar',
                                  etiqueta: `${reserva.usuario?.nombre_completo} · Excepción`,
                                })
                                setMotivoTexto('')
                                setErrorMotivo('')
                              }}
                            >
                              Rechazar
                            </Boton>
                          </div>
                        )}
                      </div>
                    </Tarjeta>
                  </li>
                ))}
              </ul>
            )}
            <ControlesPaginacion
              pagina={paginaExcepciones}
              total={totalExcepciones}
              tamano={12}
              onCambiar={setPaginaExcepciones}
              cargando={cargandoCola}
            />
          </section>}

          {/* Reservas confirmadas vigentes */}
          {(modo === 'todas' || modo === 'confirmadas') && <section id="reservas-confirmadas" aria-labelledby="subtitulo-confirmadas" className="scroll-mt-6 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borde pb-3">
            <h3
              id="subtitulo-confirmadas"
              className="flex items-center gap-2 text-base font-bold text-texto"
            >
              <PackageCheck aria-hidden="true" className="size-5 text-marca-700 dark:text-marca-400" />
              Reservas confirmadas pendientes de recojo
            </h3>
            <span className="rounded-full bg-acento-100 px-3 py-1 text-xs font-bold tabular-nums text-acento-900 dark:bg-acento-950/60 dark:text-acento-200">{totalConfirmadas}</span>
            </div>
            {reservasConfirmadasFiltradas.length === 0 ? (
              <EstadoVacio
                titulo={hayFiltrosPrestatario ? 'Sin coincidencias' : 'Sin reservas confirmadas activas'}
                mensaje={
                  hayFiltrosPrestatario
                    ? 'No hay reservas confirmadas que coincidan con el DNI o nombre ingresado.'
                    : 'Las reservas confirmadas con ejemplar asignado y su límite de recojo aparecerán aquí.'
                }
              />
            ) : (
              <ul className="grid gap-3">
                {reservasConfirmadasFiltradas.map((reserva) => (
                  <li key={reserva.id}>
                    <Tarjeta className="space-y-4 p-4 sm:p-5">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="flex min-w-0 items-start gap-3">
                          <MiniaturaMaterialReserva material={reserva.material} />
                          <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-bold text-texto">
                              {reserva.usuario?.nombre_completo}
                            </span>
                            <span className="text-xs text-texto-suave">
                              DNI {reserva.usuario?.dni} · Tier{' '}
                              {ETIQUETAS_TIER[reserva.usuario?.reputacion_tier] ||
                                reserva.usuario?.reputacion_tier}
                            </span>
                            {reserva.es_excepcion && (
                              <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900 dark:bg-amber-950/60 dark:text-amber-200">
                                Excepción académica
                              </span>
                            )}
                          </div>
                          {reserva.material && (
                            <p className="mt-0.5 text-xs font-semibold text-acento-700 dark:text-acento-300">
                              Material: {reserva.material.nombre} ({reserva.material.codigo_material})
                            </p>
                          )}
                          <p className="mt-1 text-xs text-texto-suave">
                            Ejemplar reservado:{' '}
                            <strong className="font-mono text-texto">
                              {reserva.instancia?.codigo_ejemplar}
                            </strong>{' '}
                            · Límite de recojo (30 min de tolerancia):{' '}
                            <strong className="text-texto">
                              {formatearFechaReserva(reserva.fecha_limite_recojo)}
                            </strong>
                          </p>
                          </div>
                        </div>

                        <BadgeEstado
                          estado={reserva.estado}
                          texto={textoEstadoReserva(reserva, reserva.estado)}
                        />
                      </div>

                      <p className="rounded-lg bg-superficie-alta/50 p-3 text-sm leading-relaxed text-texto">
                        <span className="font-semibold">Justificación:</span>{' '}
                        {reserva.justificacion}
                      </p>

                      {esGestor && (
                        <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                          <Boton
                            tamanio="pequeno"
                            onClick={() =>
                              navigate(
                                `/panel/prestamo?dni=${encodeURIComponent(reserva.usuario?.dni || '')}&reservaId=${encodeURIComponent(reserva.id)}`,
                              )
                            }
                          >
                            Entregar / Convertir en préstamo
                          </Boton>
                          <Boton
                            variante="peligro-secundario"
                            tamanio="pequeno"
                            icono={XCircle}
                            deshabilitado={Boolean(procesandoId)}
                            onClick={() => {
                              setAccionConMotivo({
                                id: reserva.id,
                                tipo: 'cancelar',
                                etiqueta: `${reserva.usuario?.nombre_completo} · ${reserva.instancia?.codigo_ejemplar || ''}`,
                              })
                              setMotivoTexto('')
                              setErrorMotivo('')
                            }}
                          >
                            Cancelar reserva
                          </Boton>
                        </div>
                      )}
                    </Tarjeta>
                  </li>
                ))}
              </ul>
            )}
            <ControlesPaginacion
              pagina={paginaConfirmadas}
              total={totalConfirmadas}
              tamano={12}
              onCambiar={setPaginaConfirmadas}
              cargando={cargandoCola}
            />
          </section>}
        </div>
      )}
        </>
      )}
    </section>
  )
}
