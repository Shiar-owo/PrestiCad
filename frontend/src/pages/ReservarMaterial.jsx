import { useContext, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { ArrowLeft, CalendarCheck, Clock, Download, Package, Search, ShieldAlert } from 'lucide-react'

import { api, ErrorApi } from '../api/client'
import BadgeEstado from '../components/ui/BadgeEstado'
import Boton from '../components/ui/Boton'
import ErrorAlerta from '../components/ui/ErrorAlerta'
import ErrorModal from '../components/ui/ErrorModal'
import ExitoModal from '../components/ui/ExitoModal'
import Skeleton from '../components/ui/Skeleton'
import Tarjeta from '../components/ui/Tarjeta'
import CalendarioDisponibilidad from '../components/reservas/CalendarioDisponibilidad'
import SelectorFechaHoraDesplegable from '../components/ui/SelectorFechaHoraDesplegable'
import { ETIQUETAS_TIER, ETIQUETAS_TIPO, MAXIMO_ACTIVOS_POR_TIER } from '../constantes/catalogo'
import SesionContext from '../contextos/SesionContext'
import useTituloPagina from '../hooks/useTituloPagina'
import {
  calcularMinutosHabilesReserva,
  calcularSugerenciaSiguienteDia,
  construirFormularioReservaExcepcional,
  contarReservasActivas,
  cruzaFinDeSemana,
  esElegiblePorTier,
  esReservaActiva,
  formatearFechaReserva,
  formatearFechaHoraInput,
  obtenerFechaLocal,
  obtenerMaximoFinReserva,
  obtenerMinimaHoraFinReserva,
  obtenerMinimaHoraInicioReserva,
  obtenerMinimoFinReserva,
  obtenerMinimoInicioReserva,
  obtenerMaximoMinutosReserva,
  HORA_RESERVA_MAXIMO_FIN,
  HORA_RESERVA_MINIMO_INICIO,
  TEXTO_HORA_RESERVA_MAXIMO_FIN,
  requiereExcepcionAcademica,
  textoEstadoReserva,
  validarFormularioReserva,
  validarHorarioReserva,
} from '../reservas/estadoReserva'
import { formatearFechaCortaIso, useDiasNoLaborables } from '../reservas/diasNoLaborables'
import { formatearDuracionMinutos } from '../constantes/checklistPrestamo'
import {
  NOMBRE_FORMATO_COMPROMISO_RESPONSABILIDAD,
  URL_FORMATO_COMPROMISO_RESPONSABILIDAD,
} from '../constantes/garantia'

function extraerMensajeError(error) {
  if (error instanceof ErrorApi && error.datos) {
    if (typeof error.datos.detail === 'string') return error.datos.detail
    const primerCampo = Object.values(error.datos).flat()[0]
    if (primerCampo) return String(primerCampo)
  }
  return 'No se pudo registrar la solicitud de reserva. Verifica los datos e intenta nuevamente.'
}

function agregarFechaLimiteMaterial(mensaje, fechaInicio, material) {
  if (!mensaje?.includes('tiempo máximo permitido para este material')) return mensaje
  const limite = obtenerMaximoFinReserva(fechaInicio, material)
  if (!limite) return mensaje
  return `${mensaje}\nFecha y hora límite de reserva para este material: ${formatearFechaReserva(limite)}.`
}

export default function ReservarMaterial() {
  useTituloPagina('Reservar material')
  const { usuario, refrescarSesion } = useContext(SesionContext)
  const { diasNoLaborables } = useDiasNoLaborables()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const materialIdParam = searchParams.get('materialId') || ''

  const [materiales, setMateriales] = useState([])
  const [misReservas, setMisReservas] = useState([])
  const [cargando, setCargando] = useState(true)
  const [errorCarga, setErrorCarga] = useState('')

  const [materialId, setMaterialId] = useState(materialIdParam)
  const [busquedaMaterial, setBusquedaMaterial] = useState('')
  const [sugerenciasMaterialAbiertas, setSugerenciasMaterialAbiertas] = useState(false)
  const contenedorMaterialRef = useRef(null)
  const [justificacion, setJustificacion] = useState('')
  const [instanciaId, setInstanciaId] = useState('')
  const [fechaInicio, setFechaInicio] = useState('')
  const [fechaFin, setFechaFin] = useState('')
  const [documentoIdentidad, setDocumentoIdentidad] = useState(null)
  const [compromisoResponsabilidad, setCompromisoResponsabilidad] = useState(null)
  const [errores, setErrores] = useState({})
  const [errorEnvio, setErrorEnvio] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [reservaCreada, setReservaCreada] = useState(null)
  const [mostrarExitoReserva, setMostrarExitoReserva] = useState(false)

  const [instancias, setInstancias] = useState([])
  const [cargandoInstancias, setCargandoInstancias] = useState(false)
  const [fechaSeleccionada, setFechaSeleccionada] = useState('')
  const [fechaFinAvanzada, setFechaFinAvanzada] = useState('')
  const [horaInicio, setHoraInicio] = useState('')
  const [horaFin, setHoraFin] = useState('')

  useEffect(() => {
    let activa = true
    setCargando(true)
    setErrorCarga('')

    Promise.all([api.get('/materiales/'), api.get('/reservas/mis-reservas/')])
      .then(([listaMateriales, listaReservas]) => {
        if (!activa) return
        const mats = Array.isArray(listaMateriales)
          ? listaMateriales
          : Array.isArray(listaMateriales?.results)
            ? listaMateriales.results
            : []
        setMateriales(mats)
        setMisReservas(Array.isArray(listaReservas) ? listaReservas : [])
      })
      .catch(() => {
        if (activa) {
          setErrorCarga('No fue posible cargar el catálogo de materiales para reservar.')
        }
      })
      .finally(() => {
        if (activa) setCargando(false)
      })

    return () => {
      activa = false
    }
  }, [])

  useEffect(() => {
    let activa = true
    setInstancias([])
    setInstanciaId('')
    setCargandoInstancias(false)

    if (!materialId) {
      return () => {
        activa = false
      }
    }

    setCargandoInstancias(true)
    api
      .get(`/materiales/${materialId}/instancias/`)
      .then((resultado) => {
        if (!activa) return
        const lista = Array.isArray(resultado)
          ? resultado
          : Array.isArray(resultado?.results)
            ? resultado.results
            : []
        setInstancias(
          lista.filter((instancia) => !['en_mantenimiento', 'de_baja'].includes(instancia.estado)),
        )
      })
      .catch(() => {
        if (activa) setInstancias([])
      })
      .finally(() => {
        if (activa) setCargandoInstancias(false)
      })

    return () => {
      activa = false
    }
  }, [materialId])

  const materialSeleccionado = useMemo(
    () => materiales.find((m) => String(m.id) === String(materialId)) || null,
    [materiales, materialId],
  )

  const sugerenciasMaterial = useMemo(() => {
    const termino = busquedaMaterial.trim().toLowerCase()
    if (!termino) return []
    return materiales
      .filter(
        (material) =>
          material.nombre?.toLowerCase().includes(termino) ||
          material.codigo_material?.toLowerCase().includes(termino),
      )
      .slice(0, 8)
  }, [materiales, busquedaMaterial])

  useEffect(() => {
    if (!materialSeleccionado) return
    setBusquedaMaterial(materialSeleccionado.nombre)
  }, [materialSeleccionado])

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

  function manejarCambioBusquedaMaterial(valor) {
    setBusquedaMaterial(valor)
    setSugerenciasMaterialAbiertas(Boolean(valor.trim()))
    setMaterialId('')
    setErrores((actuales) => ({ ...actuales, materialId: '' }))
  }

  function seleccionarMaterial(material) {
    setMaterialId(String(material.id))
    setBusquedaMaterial(material.nombre)
    setSugerenciasMaterialAbiertas(false)
    setErrores((actuales) => ({ ...actuales, materialId: '' }))
  }

  const tierUsuario = usuario?.reputacion_tier || 'estandar'
  const maximoReservasActivas = usuario?.maximo_reservas_activas
    ?? MAXIMO_ACTIVOS_POR_TIER[tierUsuario]
    ?? 3
  const tierMaterial = materialSeleccionado?.tier_minimo_requerido || 'estandar'
  // Todos los Tiers usan un rango de fechas; Avanzado ya puede abarcar otro día.
  const esAvanzado = false
  const elegibleNormal = materialSeleccionado
    ? esElegiblePorTier(tierUsuario, tierMaterial)
    : true
  const aplicaExcepcion = materialSeleccionado
    ? requiereExcepcionAcademica(tierUsuario, tierMaterial)
    : false
  const bloqueadoPorTier = Boolean(
    materialSeleccionado && !elegibleNormal && !aplicaExcepcion,
  )

  const reservasActivas = useMemo(() => contarReservasActivas(misReservas), [misReservas])
  const yaTieneActivaEnMaterial = useMemo(
    () =>
      Boolean(
        materialSeleccionado &&
          misReservas.some(
            (r) =>
              esReservaActiva(r) &&
              String(r.material?.id || '') === String(materialSeleccionado.id),
          ),
      ),
    [misReservas, materialSeleccionado],
  )

  const unidadesDisponibles =
    materialSeleccionado?.unidades_disponibles ??
    materialSeleccionado?.resumen_instancias?.disponible ??
    0

  const erroresInicioActuales = esAvanzado
    ? validarHorarioReserva(fechaSeleccionada, horaInicio, '', true, null, null, materialSeleccionado, diasNoLaborables, fechaFinAvanzada)
    : validarHorarioReserva(undefined, undefined, undefined, false, fechaInicio, '', materialSeleccionado, diasNoLaborables)
  const inicioValidoParaFin = esAvanzado
    ? Boolean(fechaSeleccionada && horaInicio && !erroresInicioActuales.fecha && !erroresInicioActuales.horaInicio)
    : Boolean(fechaInicio && !erroresInicioActuales.fechaInicio)

  const sugerenciaSiguienteDia = useMemo(() => {
    if (esAvanzado) {
      if (!fechaSeleccionada || !horaInicio || erroresInicioActuales.fecha || erroresInicioActuales.horaInicio) return null
      return calcularSugerenciaSiguienteDia(fechaSeleccionada, horaInicio, materialSeleccionado, diasNoLaborables)
    }
    if (!fechaInicio || erroresInicioActuales.fechaInicio) return null
    return calcularSugerenciaSiguienteDia(fechaInicio, null, materialSeleccionado, diasNoLaborables)
  }, [esAvanzado, fechaSeleccionada, horaInicio, fechaInicio, erroresInicioActuales, materialSeleccionado, diasNoLaborables])

  function aplicarSugerenciaSiguienteDia() {
    if (!sugerenciaSiguienteDia?.esPosible) return
    if (esAvanzado) {
      setFechaFinAvanzada(sugerenciaSiguienteDia.fechaFinIso)
      setHoraFin(sugerenciaSiguienteDia.horaFin)
      setErrores((actuales) => ({ ...actuales, horaFin: '' }))
    } else {
      setFechaFin(sugerenciaSiguienteDia.fechaFinCompleta)
      setErrores((actuales) => ({ ...actuales, fechaFin: '' }))
    }
  }

  function actualizarFechaInicioReserva(valor) {
    if (!valor) {
      setFechaInicio('')
      setFechaFin('')
      setErrores((actuales) => ({ ...actuales, fechaInicio: '', fechaFin: '' }))
      return
    }
    const validacion = validarHorarioReserva(
      undefined,
      undefined,
      undefined,
      false,
      valor,
      fechaFin,
      materialSeleccionado,
      diasNoLaborables,
    )
    if (validacion.fechaInicio) {
      setFechaInicio('')
      setFechaFin('')
      setErrores((actuales) => ({
        ...actuales,
        fechaInicio: validacion.fechaInicio,
        fechaFin: '',
      }))
      return
    }
    setFechaInicio(valor)
    const finActual = fechaFin && new Date(fechaFin)
    const minimoFin = valor ? new Date(obtenerMinimoFinReserva(valor)) : null
    const maximoFin = valor ? new Date(obtenerMaximoFinReserva(valor, materialSeleccionado)) : null
    const finDebeLimpiarse = Boolean(
      finActual
      && (!Number.isNaN(finActual.getTime())
        && (!minimoFin
          || Number.isNaN(minimoFin.getTime())
          || finActual < minimoFin
          || !maximoFin
          || Number.isNaN(maximoFin.getTime())
          || finActual > maximoFin)),
    )
    if (finDebeLimpiarse) setFechaFin('')
    setErrores((actuales) => ({
      ...actuales,
      fechaInicio: validacion.fechaInicio || '',
      fechaFin: finDebeLimpiarse
        ? `El inicio cambió. Selecciona un fin válido de mínimo 1 hora y máximo ${formatearDuracionMinutos(obtenerMaximoMinutosReserva(materialSeleccionado))} para este material.`
        : validacion.fechaFin || '',
    }))
  }

  function actualizarFechaFinReserva(valor) {
    if (!valor) {
      setFechaFin('')
      setErrores((actuales) => ({ ...actuales, fechaFin: '' }))
      return
    }
    const validacion = validarHorarioReserva(
      undefined,
      undefined,
      undefined,
      false,
      fechaInicio,
      valor,
      materialSeleccionado,
      diasNoLaborables,
    )
    if (validacion.fechaFin) {
      setFechaFin('')
      setErrores((actuales) => ({ ...actuales, fechaFin: validacion.fechaFin }))
      return
    }
    setFechaFin(valor)
    setErrores((actuales) => ({
      ...actuales,
      fechaFin: validacion.fechaFin || '',
    }))
  }

  function actualizarFechaAvanzada(valor) {
    setFechaFinAvanzada('')
    if (!valor) {
      setFechaSeleccionada('')
      setErrores((actuales) => ({ ...actuales, fecha: '' }))
      return
    }
    const validacion = validarHorarioReserva(valor, horaInicio, horaFin, true, null, null, materialSeleccionado, diasNoLaborables)
    if (validacion.fecha) {
      setFechaSeleccionada('')
      setErrores((actuales) => ({ ...actuales, fecha: validacion.fecha }))
      return
    }
    setFechaSeleccionada(valor)
    setErrores((actuales) => ({
      ...actuales,
      fecha: validacion.fecha || '',
      horaInicio: validacion.horaInicio || '',
      horaFin: validacion.horaFin || '',
    }))
  }

  function actualizarHoraInicioAvanzada(valor) {
    if (!valor) {
      setHoraInicio('')
      setHoraFin('')
      setFechaFinAvanzada('')
      setErrores((actuales) => ({ ...actuales, horaInicio: '', horaFin: '' }))
      return
    }
    const validacion = validarHorarioReserva(fechaSeleccionada, valor, horaFin, true, null, null, materialSeleccionado, diasNoLaborables, fechaFinAvanzada)
    if (validacion.horaInicio) {
      setHoraInicio('')
      setHoraFin('')
      setFechaFinAvanzada('')
      setErrores((actuales) => ({ ...actuales, horaInicio: validacion.horaInicio }))
      return
    }
    setHoraInicio(valor)
    const [h, m] = valor.split(':').map(Number)
    if (h * 60 + m <= 16 * 60 + 30 && fechaFinAvanzada) {
      setFechaFinAvanzada('')
    }
    if (validacion.horaFin && horaFin) setHoraFin('')
    setErrores((actuales) => ({
      ...actuales,
      fecha: validacion.fecha || '',
      horaInicio: validacion.horaInicio || '',
      horaFin: validacion.horaFin && horaFin
        ? 'La hora de fin anterior ya no es posterior al nuevo inicio. Selecciónala nuevamente.'
        : validacion.horaFin || '',
    }))
  }

  function actualizarHoraFinAvanzada(valor) {
    if (!valor) {
      setHoraFin('')
      setErrores((actuales) => ({ ...actuales, horaFin: '' }))
      return
    }
    const validacion = validarHorarioReserva(
      fechaSeleccionada,
      horaInicio,
      valor,
      true,
      null,
      null,
      materialSeleccionado,
      diasNoLaborables,
      fechaFinAvanzada,
    )
    if (validacion.horaFin) {
      setHoraFin('')
      setErrores((actuales) => ({ ...actuales, horaFin: validacion.horaFin }))
      return
    }
    setHoraFin(valor)
    setErrores((actuales) => ({
      ...actuales,
      fecha: validacion.fecha || '',
      horaInicio: validacion.horaInicio || '',
      horaFin: validacion.horaFin || '',
    }))
  }

  async function manejarSubmit(evento) {
    evento.preventDefault()
    setErrorEnvio('')

    const nuevosErrores = validarFormularioReserva({
      materialId,
      instanciaId,
      fechaSeleccionada: esAvanzado ? fechaSeleccionada : undefined,
      fechaFinAvanzada: esAvanzado ? fechaFinAvanzada : undefined,
      horaInicio: esAvanzado ? horaInicio : undefined,
      horaFin: esAvanzado ? horaFin : undefined,
      fechaInicio: esAvanzado ? undefined : fechaInicio,
      fechaFin: esAvanzado ? undefined : fechaFin,
      justificacion,
      esExcepcion: aplicaExcepcion,
      esAvanzado,
      material: materialSeleccionado,
      documentoIdentidad,
      compromisoResponsabilidad,
      diasNoLaborables,
    })

    if (Object.keys(nuevosErrores).length > 0) {
      setErrores(nuevosErrores)
      const inicio = esAvanzado
        ? `${fechaSeleccionada}T${horaInicio}:00`
        : fechaInicio
      const mensajes = Object.values(nuevosErrores)
        .flat()
        .filter(Boolean)
        .map((mensaje) => agregarFechaLimiteMaterial(mensaje, inicio, materialSeleccionado))
      setErrorEnvio(mensajes.join('\n'))
      return
    }

    setErrores({})
    setEnviando(true)

    try {
      let respuesta
      if (aplicaExcepcion) {
        const fechaI = esAvanzado
          ? `${fechaSeleccionada}T${horaInicio}:00`
          : fechaInicio
        const fechaF = esAvanzado
          ? `${fechaFinAvanzada || fechaSeleccionada}T${horaFin}:00`
          : fechaFin
        const formData = construirFormularioReservaExcepcional({
          materialId,
          justificacion,
          fechaInicio: fechaI,
          fechaFin: fechaF,
          documentoIdentidad,
          compromisoResponsabilidad,
        })
        respuesta = await api.post('/reservas/excepcion/', formData)
      } else {
        const fechaI = esAvanzado
          ? `${fechaSeleccionada}T${horaInicio}:00`
          : fechaInicio || undefined
        const fechaF = esAvanzado
          ? `${fechaFinAvanzada || fechaSeleccionada}T${horaFin}:00`
          : fechaFin || undefined
        respuesta = await api.post('/reservas/', {
          material_id: materialId,
          instancia_id: instanciaId || undefined,
          fecha_inicio: fechaI,
          fecha_fin: fechaF,
          justificacion: justificacion.trim(),
        })
      }
      setReservaCreada(respuesta)
      setMostrarExitoReserva(true)
      refrescarSesion?.().catch(() => {})
    } catch (err) {
      const inicio = esAvanzado
        ? `${fechaSeleccionada}T${horaInicio}:00`
        : fechaInicio
      setErrorEnvio(agregarFechaLimiteMaterial(
        extraerMensajeError(err),
        inicio,
        materialSeleccionado,
      ))
    } finally {
      setEnviando(false)
    }
  }

  if (cargando) {
    return (
      <div className="space-y-3" role="status" aria-live="polite">
        <p className="text-sm text-texto-suave">Cargando datos para registrar tu reserva…</p>
        <Skeleton className="h-32 rounded-xl" />
        <Skeleton className="h-48 rounded-xl" />
      </div>
    )
  }

  if (errorCarga) {
    return (
      <section className="space-y-4">
        <ErrorAlerta mensaje={errorCarga} />
        <Link
          to="/panel/reservas"
          className="inline-flex items-center gap-2 text-sm font-semibold text-acento-700 hover:underline dark:text-acento-300"
        >
          <ArrowLeft aria-hidden="true" className="size-4" />
          Volver a mis reservas
        </Link>
      </section>
    )
  }

  if (reservaCreada) {
    const confirmada = reservaCreada.estado === 'reservada'
    return (
      <>
      <ExitoModal
        titulo={confirmada ? 'Reserva confirmada' : 'Solicitud registrada'}
        mensaje={confirmada
          ? 'La reserva fue aceptada y el ejemplar quedó asignado.'
          : 'La solicitud de excepción fue aceptada y quedó pendiente de revisión.'}
        onCerrar={() => setMostrarExitoReserva(false)}
        abierto={mostrarExitoReserva}
      />
      <Tarjeta className="p-6 space-y-5" aria-labelledby="titulo-reserva-exitosa">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            {confirmada ? (
              <CalendarCheck aria-hidden="true" className="size-6 text-marca-700 dark:text-marca-400" />
            ) : (
              <Clock aria-hidden="true" className="size-6 text-amber-600 dark:text-amber-400" />
            )}
            <h2 id="titulo-reserva-exitosa" className="text-xl font-bold text-texto">
              {confirmada
                ? 'Reserva confirmada'
                : 'Solicitud de excepción académica registrada'}
            </h2>
          </div>
          <BadgeEstado
            estado={reservaCreada.estado}
            texto={textoEstadoReserva(reservaCreada, reservaCreada.estado)}
          />
        </div>

        <p className="text-sm text-texto-suave">
          {confirmada
            ? 'Se ha bloqueado un ejemplar disponible para ti. Acércate al almacén antes de la fecha límite para concretar el préstamo.'
            : 'Tu solicitud excepcional con documentos de garantía quedó pendiente de revisión por el Gestor de Almacén.'}
        </p>

        <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 text-sm">
          <div className="rounded-lg border border-borde bg-superficie-alta/40 p-3">
            <dt className="text-xs font-semibold uppercase tracking-wide text-texto-suave">
              Material
            </dt>
            <dd className="mt-1 font-bold text-texto">
              {reservaCreada.material?.nombre} ({reservaCreada.material?.codigo_material})
            </dd>
          </div>

          {confirmada ? (
            <>
              <div className="rounded-lg border border-marca-200 bg-marca-50/50 p-3 dark:border-marca-700 dark:bg-marca-900">
                <dt className="text-xs font-semibold uppercase tracking-wide text-marca-800 dark:text-marca-300">
                  Ejemplar asignado
                </dt>
                <dd className="mt-1 font-bold text-texto">
                  {reservaCreada.instancia?.codigo_ejemplar || 'Asignado'}
                </dd>
                {reservaCreada.instancia?.foto && (
                  <img
                    src={reservaCreada.instancia.foto}
                    alt={`Foto del ejemplar ${reservaCreada.instancia.codigo_ejemplar}`}
                    className="mt-2 h-16 w-16 rounded-lg border border-borde object-cover"
                  />
                )}
              </div>
              <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-3 dark:border-amber-700 dark:bg-amber-900">
                <dt className="text-xs font-semibold uppercase tracking-wide text-amber-800 dark:text-amber-300">
                  Devolución
                </dt>
                <dd className="mt-1 font-bold text-texto">
                  {formatearFechaReserva(reservaCreada.fecha_fin)}
                </dd>
              </div>
            </>
          ) : (
            <>
              <div className="rounded-lg border border-borde bg-superficie-alta/40 p-3">
                <dt className="text-xs font-semibold uppercase tracking-wide text-texto-suave">
                  Estado de revisión
                </dt>
                <dd className="mt-1 font-bold text-texto">
                  Pendiente de revisión por el Gestor de Almacén
                </dd>
              </div>
            </>
          )}
        </dl>

        {cruzaFinDeSemana(reservaCreada.fecha_inicio, reservaCreada.fecha_fin) && (
          <div
            role="note"
            className="rounded-lg border border-borde bg-superficie-alta p-3.5 text-xs text-texto"
          >
            <strong>Aclaración para el trámite:</strong> El recojo y la devolución son de lunes a viernes en el horario de atención de 08:00 a 18:00. El recojo tiene 30 minutos de tolerancia (hasta las 18:00 si se programó a las 17:30).
          </div>
        )}

        <div className="flex flex-wrap gap-3 pt-2">
          <Boton onClick={() => navigate('/panel/reservas')}>Ver mis reservas</Boton>
          <Boton variante="secundario" onClick={() => navigate('/catalogo')}>
            Volver al catálogo
          </Boton>
        </div>
      </Tarjeta>
      </>
    )
  }

  return (
    <section aria-labelledby="titulo-reservar-material" className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link
            to="/panel/reservas"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-acento-700 hover:underline dark:text-acento-300"
          >
            <ArrowLeft aria-hidden="true" className="size-3.5" />
            Volver a mis reservas
          </Link>
          <h2 id="titulo-reservar-material" className="mt-1 text-xl font-bold text-texto">
            Reservar material
          </h2>
          <p className="mt-0.5 text-sm text-texto-suave">
            Tu Tier actual:{' '}
            <span className="font-semibold text-texto">
              {ETIQUETAS_TIER[tierUsuario] || tierUsuario}
            </span>{' '}
            ({usuario?.reputacion_puntaje ?? 0} pts) · Solicitudes activas:{' '}
            <span className="font-semibold text-texto">
              {reservasActivas} de {maximoReservasActivas}
            </span>
          </p>
        </div>
      </div>

      {reservasActivas >= maximoReservasActivas && (
        <ErrorAlerta
          mensaje={`Ya alcanzaste el máximo de ${maximoReservasActivas} solicitudes activas simultáneas para tu Tier (reservas confirmadas y excepciones pendientes de revisión).`}
        />
      )}

      {errorEnvio && (
        <ErrorModal
          titulo="No se pudo confirmar la reserva"
          mensaje={errorEnvio}
          onCerrar={() => setErrorEnvio('')}
        />
      )}

      <Tarjeta className="p-6">
        <form onSubmit={manejarSubmit} noValidate className="space-y-5">
          <p className="text-xs text-texto-suave">* Campos obligatorios.</p>

          <div className="relative" ref={contenedorMaterialRef}>
            <label
              htmlFor="buscar-material-reserva"
              className="block text-sm font-semibold text-texto"
            >
              Material a solicitar *
            </label>
            <div className="relative mt-1.5">
              <Search
                aria-hidden="true"
                className="pointer-events-none absolute left-3 top-2.5 size-4 text-texto-suave"
              />
              <input
                id="buscar-material-reserva"
                type="search"
                value={busquedaMaterial}
                onChange={(evento) => manejarCambioBusquedaMaterial(evento.target.value)}
                onFocus={() =>
                  setSugerenciasMaterialAbiertas(Boolean(busquedaMaterial.trim()))
                }
                placeholder="Escribe el nombre o código del material…"
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={
                  sugerenciasMaterialAbiertas && sugerenciasMaterial.length > 0
                }
                aria-controls="sugerencias-materiales-reserva"
                autoComplete="off"
                className="w-full rounded-lg border border-borde bg-white py-2 pl-9 pr-3 text-sm text-texto shadow-xs transition focus:border-acento-500 focus:outline-none focus:ring-2 focus:ring-acento-500/20 dark:bg-superficie"
              />
            </div>
            {sugerenciasMaterialAbiertas && sugerenciasMaterial.length > 0 && (
              <ul
                id="sugerencias-materiales-reserva"
                role="listbox"
                aria-label="Materiales coincidentes"
                className="absolute left-0 right-0 top-full z-40 mt-1 max-h-60 divide-y divide-borde overflow-y-auto rounded-xl border border-borde bg-white shadow-2xl ring-1 ring-black/5 dark:bg-superficie"
              >
                {sugerenciasMaterial.map((material) => {
                  const disponibles =
                    material.unidades_disponibles ??
                    material.resumen_instancias?.disponible ??
                    0
                  const tier =
                    ETIQUETAS_TIER[material.tier_minimo_requerido] ||
                    material.tier_minimo_requerido
                  return (
                    <li key={material.id} role="option" aria-selected="false">
                      <button
                        type="button"
                        onMouseDown={(evento) => evento.preventDefault()}
                        onClick={() => seleccionarMaterial(material)}
                        className="grid w-full grid-cols-[auto_minmax(0,1fr)] items-center gap-x-2.5 px-3.5 py-2.5 text-left transition-colors hover:bg-acento-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-acento-600 focus-visible:outline-offset-[-2px] dark:hover:bg-acento-500/10"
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
                            {' · Tier mínimo: '}{tier}
                          </span>
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
            {sugerenciasMaterialAbiertas &&
              busquedaMaterial.trim() &&
              sugerenciasMaterial.length === 0 && (
                <p
                  role="status"
                  className="absolute left-0 right-0 top-full z-40 mt-1 rounded-xl border border-borde bg-white px-3.5 py-3 text-sm text-texto-suave shadow-xl dark:bg-superficie"
                >
                  No se encontraron materiales con ese nombre o código.
                </p>
              )}
            {errores.materialId && (
              <p className="mt-1 text-xs font-medium text-error">{errores.materialId}</p>
            )}
          </div>

          {materialSeleccionado && (
            <div className="overflow-hidden rounded-2xl border border-borde bg-gradient-to-br from-superficie-alta/70 via-superficie to-superficie-alta/30 shadow-xs">
              <div className="flex flex-col gap-4 p-4 sm:flex-row sm:items-start sm:p-5">
                <div className="flex size-24 shrink-0 items-center justify-center overflow-hidden rounded-xl border border-borde bg-superficie-alta sm:size-28">
                  {materialSeleccionado.foto ? (
                    <img
                      src={materialSeleccionado.foto}
                      alt={`Foto del material ${materialSeleccionado.nombre}`}
                      loading="lazy"
                      className="size-full object-cover"
                    />
                  ) : (
                    <Package aria-hidden="true" className="size-10 text-texto-suave" />
                  )}
                </div>

                <div className="min-w-0 flex-1 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-full bg-acento-100 px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-acento-800 dark:bg-acento-500/15 dark:text-acento-200">
                          {ETIQUETAS_TIPO[materialSeleccionado.tipo] || materialSeleccionado.tipo}
                        </span>
                        <span className="font-mono text-xs font-semibold text-texto-suave">
                          {materialSeleccionado.codigo_material}
                        </span>
                      </div>
                      <h3 className="mt-1 text-lg font-bold text-texto">
                        {materialSeleccionado.nombre}
                      </h3>
                    </div>
                    <span
                      className={`rounded-full px-3 py-1.5 text-xs font-bold ${
                        unidadesDisponibles > 0
                          ? 'bg-marca-100 text-marca-800 dark:bg-marca-950/60 dark:text-marca-300'
                          : 'bg-amber-100 text-amber-900 dark:bg-amber-950/60 dark:text-amber-200'
                      }`}
                    >
                      {unidadesDisponibles} de {materialSeleccionado.stock}{' '}
                      {materialSeleccionado.stock === 1 ? 'unidad disponible' : 'unidades disponibles'}
                    </span>
                  </div>

                  <div className="grid gap-2 sm:grid-cols-3">
                    <div className="rounded-xl border border-borde/70 bg-superficie/80 px-3 py-2.5">
                      <span className="block text-[11px] font-semibold uppercase tracking-wide text-texto-suave">
                        Tiempo máximo de reserva
                      </span>
                      <span className="mt-1 block text-sm font-bold text-texto">
                        {formatearDuracionMinutos(obtenerMaximoMinutosReserva(materialSeleccionado))}
                      </span>
                    </div>
                    <div className="rounded-xl border border-borde/70 bg-superficie/80 px-3 py-2.5">
                      <span className="block text-[11px] font-semibold uppercase tracking-wide text-texto-suave">
                        Tier mínimo requerido
                      </span>
                      <span className="mt-1 block text-sm font-bold text-texto">
                        {ETIQUETAS_TIER[tierMaterial] || tierMaterial}
                      </span>
                    </div>
                    <div className="rounded-xl border border-borde/70 bg-superficie/80 px-3 py-2.5 sm:col-span-1">
                      <span className="block text-[11px] font-semibold uppercase tracking-wide text-texto-suave">
                        Modalidad
                      </span>
                      <span className="mt-1 block text-sm font-semibold text-texto">
                        {aplicaExcepcion
                          ? 'Pendiente de revisión'
                          : unidadesDisponibles > 0
                            ? 'Confirmación inmediata'
                            : 'Según disponibilidad'}
                      </span>
                    </div>
                  </div>
                </div>
              </div>

              <div className="space-y-3 px-4 pb-4 sm:px-5">
                {yaTieneActivaEnMaterial && (
                  <ErrorAlerta mensaje="Ya tienes una reserva confirmada o una excepción pendiente de revisión para este material." />
                )}

                {bloqueadoPorTier && (
                  <ErrorAlerta
                    mensaje={`Este material requiere Tier ${ETIQUETAS_TIER[tierMaterial] || tierMaterial} y tu cuenta tiene Tier ${ETIQUETAS_TIER[tierUsuario] || tierUsuario}.`}
                  />
                )}

                {aplicaExcepcion && (
                  <div className="rounded-lg border border-amber-300 bg-amber-50/80 p-3.5 text-xs text-amber-950 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100 space-y-1.5">
                    <p className="flex items-center gap-1.5 font-bold text-sm">
                      <ShieldAlert aria-hidden="true" className="size-4 shrink-0" />
                      Solicitud de Excepción por Necesidad Académica (HU13)
                    </p>
                    <p>
                      Tu cuenta se encuentra en Tier{' '}
                      <strong>{ETIQUETAS_TIER[tierUsuario] || tierUsuario}</strong> y este material exige Tier{' '}
                      <strong>{ETIQUETAS_TIER[tierMaterial] || tierMaterial}</strong>. Puedes registrar una solicitud excepcional adjuntando obligatoriamente tu documento de identidad y el compromiso de responsabilidad firmado en PDF (máximo 4 MB en total).
                    </p>
                    <p>
                      <a
                        href={URL_FORMATO_COMPROMISO_RESPONSABILIDAD}
                        download={NOMBRE_FORMATO_COMPROMISO_RESPONSABILIDAD}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 font-bold text-amber-900 underline hover:text-amber-950 dark:text-amber-200"
                      >
                        <Download aria-hidden="true" className="size-4" />
                        Descargar formato oficial de compromiso de responsabilidad (.pdf)
                      </a>
                    </p>
                    <p>
                      La solicitud quedará <strong>pendiente de revisión</strong> hasta que el Gestor de Almacén verifique la garantía y la apruebe manualmente.
                    </p>
                  </div>
                )}
              </div>
            </div>
          )}

          {materialSeleccionado && instancias.length > 0 && (
            <div>
              <label
                htmlFor="select-instancia-reserva"
                className="block text-sm font-semibold text-texto"
              >
                Ejemplar *
              </label>
              <select
                id="select-instancia-reserva"
                value={instanciaId}
                onChange={(e) => {
                  setInstanciaId(e.target.value)
                  setErrores((actual) => ({ ...actual, instanciaId: '' }))
                }}
                className="mt-1.5 w-full rounded-lg border border-borde bg-white px-3 py-2 text-sm text-texto dark:bg-superficie"
              >
                <option value="">Selecciona un ejemplar operativo…</option>
                {instancias.map((inst) => (
                  <option key={inst.id} value={inst.id}>
                    {inst.codigo_ejemplar}{inst.ubicacion ? ` (${inst.ubicacion})` : ''}
                    {inst.estado !== 'disponible'
                      ? ` — ${inst.estado === 'reservado' ? 'Reservado' : 'Prestado'}`
                      : ''}
                  </option>
                ))}
              </select>
              <p className="mt-1 text-xs text-texto-suave">
                La disponibilidad se confirma según las fechas y horas elegidas; una unidad reservada o prestada ahora podría estar libre en ese horario.
              </p>
              {errores.instanciaId && (
                <p className="mt-1 text-xs font-medium text-error">{errores.instanciaId}</p>
              )}
            </div>
          )}

          {materialSeleccionado && (
            <div className="space-y-1.5">
              <label className="block text-sm font-semibold text-texto">
                Disponibilidad y agenda en calendario
              </label>
              <CalendarioDisponibilidad
                materialId={materialSeleccionado.id}
                fechaSeleccionada={esAvanzado ? fechaSeleccionada : fechaInicio ? fechaInicio.slice(0, 10) : ''}
                fechaFinSeleccionada={
                  esAvanzado
                    ? fechaFinAvanzada
                    : fechaFin
                      ? fechaFin.slice(0, 10)
                      : ''
                }
                onSeleccionarFecha={(fechaIso) => {
                  if (esAvanzado) {
                    actualizarFechaAvanzada(fechaIso)
                  } else {
                    const inicio = `${fechaIso}T08:00`
                    const fin = `${fechaIso}T13:00`
                    actualizarFechaInicioReserva(inicio)
                    actualizarFechaFinReserva(fin)
                  }
                }}
              />
            </div>
          )}

          {materialSeleccionado && esAvanzado ? (
            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <SelectorFechaHoraDesplegable
                  id="input-fecha-reserva"
                  etiqueta="Fecha *"
                  soloFecha
                  valor={fechaSeleccionada}
                  minFecha={obtenerFechaLocal()}
                  error={errores.fecha}
                  onCambio={(fechaIso) => actualizarFechaAvanzada(fechaIso)}
                />
              </div>
              <div>
                <label
                  htmlFor="input-hora-inicio-reserva"
                  className="block text-xs font-semibold uppercase tracking-wide text-texto-suave mb-1"
                >
                  Hora de inicio *
                </label>
                <input
                  id="input-hora-inicio-reserva"
                  type="time"
                  value={horaInicio}
                  min={obtenerMinimaHoraInicioReserva(fechaSeleccionada)}
                  max={TEXTO_HORA_RESERVA_MAXIMO_FIN}
                  step="60"
                  aria-invalid={Boolean(errores.horaInicio)}
                  onChange={(e) => actualizarHoraInicioAvanzada(e.target.value)}
                  className="w-full rounded-lg border border-borde bg-white px-3 py-2 text-sm text-texto dark:bg-superficie"
                />
                {errores.horaInicio && (
                  <p className="mt-1 text-xs font-medium text-error" role="alert">{errores.horaInicio}</p>
                )}
              </div>
              <div>
                <label
                  htmlFor="input-hora-fin-reserva"
                  className="block text-xs font-semibold uppercase tracking-wide text-texto-suave mb-1"
                >
                  Hora de fin * {fechaFinAvanzada && fechaFinAvanzada !== fechaSeleccionada && (
                    <span className="text-marca-600 dark:text-marca-400 font-bold lowercase">
                      ({formatearFechaCortaIso(fechaFinAvanzada)})
                    </span>
                  )}
                </label>
                <input
                  id="input-hora-fin-reserva"
                  type="time"
                  value={horaFin}
                  min={fechaFinAvanzada && fechaFinAvanzada !== fechaSeleccionada ? '08:00' : obtenerMinimaHoraFinReserva(horaInicio)}
                  max={TEXTO_HORA_RESERVA_MAXIMO_FIN}
                  step="60"
                  disabled={!inicioValidoParaFin}
                  aria-invalid={Boolean(errores.horaFin)}
                  onChange={(e) => actualizarHoraFinAvanzada(e.target.value)}
                  className="w-full rounded-lg border border-borde bg-white px-3 py-2 text-sm text-texto dark:bg-superficie"
                />
                {errores.horaFin && (
                  <p className="mt-1 text-xs font-medium text-error" role="alert">{errores.horaFin}</p>
                )}
              </div>
              {sugerenciaSiguienteDia?.aplica && (
                <div
                  role="status"
                  className={`col-span-full rounded-lg border p-3 text-xs space-y-2 bg-superficie-alta ${
                    sugerenciaSiguienteDia.esPosible
                      ? 'border-marca-500 text-texto'
                      : 'border-amber-500 text-amber-800 dark:text-amber-200'
                  }`}
                >
                  <p className="font-semibold">{sugerenciaSiguienteDia.mensaje}</p>
                  {sugerenciaSiguienteDia.esPosible && (
                    <Boton
                      tipo="button"
                      variante="secundario"
                      tamanio="pequeno"
                      onClick={aplicarSugerenciaSiguienteDia}
                    >
                      Programar devolución para el {formatearFechaCortaIso(sugerenciaSiguienteDia.fechaFinIso)} a las 08:00
                    </Boton>
                  )}
                </div>
              )}
              <p className="text-xs text-texto-suave col-span-3">
                El recojo y la devolución son de lunes a viernes dentro del horario de atención de 08:00 a 18:00. La tolerancia para recojo dura 30 minutos.
              </p>
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <SelectorFechaHoraDesplegable
                  id="input-fecha-inicio-reserva"
                  etiqueta="Fecha y hora de inicio *"
                  valor={fechaInicio}
                  minFecha={obtenerMinimoInicioReserva()?.slice(0, 10)}
                  error={errores.fechaInicio}
                  onCambio={(nuevoValor) => actualizarFechaInicioReserva(nuevoValor)}
                />
              </div>
              <div>
                <SelectorFechaHoraDesplegable
                  id="input-fecha-fin-reserva"
                  etiqueta="Fecha y hora de fin *"
                  valor={fechaFin}
                  minFecha={fechaInicio ? fechaInicio.slice(0, 10) : obtenerMinimoInicioReserva()?.slice(0, 10)}
                  maxFecha={obtenerMaximoFinReserva(fechaInicio, materialSeleccionado)}
                  deshabilitado={!inicioValidoParaFin}
                  error={errores.fechaFin}
                  onCambio={(nuevoValor) => actualizarFechaFinReserva(nuevoValor)}
                />
              </div>
              {sugerenciaSiguienteDia?.aplica && (
                <div
                  role="status"
                  className={`col-span-full rounded-lg border p-3 text-xs space-y-2 bg-superficie-alta ${
                    sugerenciaSiguienteDia.esPosible
                      ? 'border-marca-500 text-texto'
                      : 'border-amber-500 text-amber-800 dark:text-amber-200'
                  }`}
                >
                  <p className="font-semibold">{sugerenciaSiguienteDia.mensaje}</p>
                  {sugerenciaSiguienteDia.esPosible && (
                    <Boton
                      tipo="button"
                      variante="secundario"
                      tamanio="pequeno"
                      onClick={aplicarSugerenciaSiguienteDia}
                    >
                      Programar devolución para el {formatearFechaCortaIso(sugerenciaSiguienteDia.fechaFinIso)} a las 08:00
                    </Boton>
                  )}
                </div>
              )}
              <p className="text-xs text-texto-suave col-span-2">
                Selecciona primero el inicio. El recojo y la devolución son de lunes a viernes dentro del horario de atención de 08:00 a 18:00. La tolerancia de recojo llega hasta las 18:00. Debe haber al menos 1 hora entre el recojo y la devolución.
              </p>
              {cruzaFinDeSemana(fechaInicio, fechaFin) && (
                <div
                  role="note"
                  className="col-span-2 rounded-lg border border-borde bg-superficie-alta p-3 text-xs text-texto space-y-1"
                >
                  <p className="font-bold">
                    Aclaración sobre días de fin de semana intermedios:
                  </p>
                  <p>
                    Tu reserva incluye días de fin de semana intermedios (duración total contabilizada:{' '}
                    <strong>{formatearDuracionMinutos(calcularMinutosHabilesReserva(fechaInicio, fechaFin))}</strong>).
                    Recojo y devolución: lunes a viernes dentro del horario de atención (08:00 a 18:00). La tolerancia de recojo termina a las 18:00.
                  </p>
                </div>
              )}
            </div>
          )}

          <div>
            <label
              htmlFor="textarea-justificacion-reserva"
              className="block text-sm font-semibold text-texto"
            >
              Justificación académica / motivo de uso *
            </label>
            <textarea
              id="textarea-justificacion-reserva"
              rows={3}
              value={justificacion}
              onChange={(e) => {
                setJustificacion(e.target.value)
                setErrores((actual) => ({ ...actual, justificacion: '' }))
              }}
              className="mt-1.5 w-full rounded-lg border border-borde bg-white px-3 py-2 text-sm text-texto dark:bg-superficie"
            />
            {errores.justificacion && (
              <p className="mt-1 text-xs font-medium text-error">{errores.justificacion}</p>
            )}
          </div>

          {aplicaExcepcion && (
            <div className="rounded-xl border border-amber-300 bg-amber-50/40 p-4 space-y-4 dark:border-amber-800 dark:bg-amber-950/20">
              <h3 className="text-sm font-bold text-texto">
                Documentos de garantía para Excepción Académica (PDF, máx. 4 MB en total) *
              </h3>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="archivo-dni-reserva"
                    className="block text-xs font-semibold text-texto"
                  >
                    Documento de identidad (PDF) *
                  </label>
                  <input
                    id="archivo-dni-reserva"
                    type="file"
                    accept="application/pdf,.pdf"
                    onChange={(e) => {
                      setDocumentoIdentidad(e.target.files?.[0] ?? null)
                      setErrores((actual) => ({
                        ...actual,
                        documentoIdentidad: '',
                        archivos: '',
                      }))
                    }}
                    className="mt-1 w-full rounded-lg border border-borde bg-white px-3 py-2 text-xs text-texto dark:bg-superficie"
                  />
                  {errores.documentoIdentidad && (
                    <p className="mt-1 text-xs font-medium text-error">
                      {errores.documentoIdentidad}
                    </p>
                  )}
                </div>

                <div>
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <label
                      htmlFor="archivo-compromiso-reserva"
                      className="block text-xs font-semibold text-texto"
                    >
                      Compromiso de responsabilidad firmado (PDF) *
                    </label>
                    <a
                      href={URL_FORMATO_COMPROMISO_RESPONSABILIDAD}
                      download={NOMBRE_FORMATO_COMPROMISO_RESPONSABILIDAD}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-xs font-semibold text-marca-700 hover:text-marca-800 underline dark:text-marca-400"
                      title="Descargar formato oficial de compromiso de responsabilidad"
                    >
                      <Download aria-hidden="true" className="size-3.5" />
                      Descargar formato PDF
                    </a>
                  </div>
                  <input
                    id="archivo-compromiso-reserva"
                    type="file"
                    accept="application/pdf,.pdf"
                    onChange={(e) => {
                      setCompromisoResponsabilidad(e.target.files?.[0] ?? null)
                      setErrores((actual) => ({
                        ...actual,
                        compromisoResponsabilidad: '',
                        archivos: '',
                      }))
                    }}
                    className="mt-1 w-full rounded-lg border border-borde bg-white px-3 py-2 text-xs text-texto dark:bg-superficie"
                  />
                  {errores.compromisoResponsabilidad && (
                    <p className="mt-1 text-xs font-medium text-error">
                      {errores.compromisoResponsabilidad}
                    </p>
                  )}
                </div>
              </div>

              {errores.archivos && (
                <p className="text-xs font-medium text-error">{errores.archivos}</p>
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3 pt-2">
            <Boton
              tipo="submit"
              cargando={enviando}
              deshabilitado={
                enviando ||
                reservasActivas >= maximoReservasActivas ||
                yaTieneActivaEnMaterial ||
                bloqueadoPorTier
              }
            >
              {aplicaExcepcion
                ? 'Enviar solicitud de excepción académica'
                : 'Confirmar reserva'}
            </Boton>
            <Boton
              tipo="button"
              variante="secundario"
              onClick={() => navigate('/panel/reservas')}
            >
              Cancelar
            </Boton>
          </div>
        </form>
      </Tarjeta>
    </section>
  )
}
