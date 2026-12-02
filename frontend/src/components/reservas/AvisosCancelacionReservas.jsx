import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { AlertTriangle, CalendarOff, Check } from 'lucide-react'

import { api } from '../../api/client'
import { formatearFechaReserva } from '../../reservas/estadoReserva'
import Boton from '../ui/Boton'

/**
 * Notifica al prestatario dentro de la app cuando una o más de sus reservas
 * fueron canceladas automáticamente al declararse un día no laborable (PRTCAD-256).
 */
export default function AvisosCancelacionReservas({ onAvisoDescartado = null }) {
  const [avisos, setAvisos] = useState([])
  const [descartandoId, setDescartandoId] = useState(null)

  useEffect(() => {
    let activa = true
    api
      .get('/reservas/avisos-cancelacion/')
      .then((datos) => {
        if (activa && Array.isArray(datos)) {
          setAvisos(datos)
        }
      })
      .catch(() => {})
    return () => {
      activa = false
    }
  }, [])

  async function marcarVisto(reservaId) {
    setDescartandoId(reservaId)
    try {
      await api.post(`/reservas/${reservaId}/marcar-aviso-visto/`, {})
      setAvisos((actuales) => actuales.filter((item) => item.id !== reservaId))
      onAvisoDescartado?.(reservaId)
    } catch {
      // Si falla la red, mantener visible para reintentar
    } finally {
      setDescartandoId(null)
    }
  }

  if (avisos.length === 0) return null

  const todasPorDiaNoLaborable = avisos.every((item) =>
    (item.motivo_cancelacion || '').toLowerCase().includes('día no laborable'),
  )
  const todasPorMantenimiento = avisos.every((item) =>
    (item.motivo_cancelacion || '').toLowerCase().includes('mantenimiento'),
  )

  let tituloAviso
  if (todasPorDiaNoLaborable) {
    tituloAviso = avisos.length === 1
      ? 'Tu reserva fue cancelada por día no laborable'
      : `${avisos.length} reservas fueron canceladas por días no laborables`
  } else if (todasPorMantenimiento) {
    tituloAviso = avisos.length === 1
      ? 'Tu reserva fue cancelada por mantenimiento del ejemplar'
      : `${avisos.length} reservas fueron canceladas por mantenimiento de ejemplares`
  } else {
    tituloAviso = avisos.length === 1
      ? 'Tu reserva fue cancelada automáticamente'
      : `${avisos.length} reservas fueron canceladas automáticamente`
  }

  const IconoAviso = todasPorDiaNoLaborable ? CalendarOff : AlertTriangle

  return (
    <section
      aria-label="Avisos de reservas canceladas automáticamente"
      className="rounded-2xl border border-amber-300 bg-amber-50/90 p-4 shadow-xs sm:p-5 dark:border-amber-700/60 dark:bg-amber-950/30"
      role="status"
      aria-live="polite"
    >
      <div className="flex items-start gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-amber-200/80 text-amber-900 dark:bg-amber-900/60 dark:text-amber-200">
          <IconoAviso aria-hidden="true" className="size-5" />
        </span>
        <div className="min-w-0 flex-1 space-y-3">
          <div>
            <h3 className="text-sm font-bold text-amber-950 dark:text-amber-100">
              {tituloAviso}
            </h3>
            <p className="mt-0.5 text-xs text-amber-900/90 dark:text-amber-200/90">
              No se aplicó ninguna penalización a tu reputación. Puedes programar una nueva fecha cuando lo necesites.
            </p>
          </div>

          <ul className="space-y-2.5">
            {avisos.map((reserva) => (
              <li
                key={reserva.id}
                className="flex flex-col gap-3 rounded-xl border border-amber-300/80 bg-white/90 p-3.5 sm:flex-row sm:items-center sm:justify-between dark:border-amber-800/60 dark:bg-superficie/90"
              >
                <div className="min-w-0 space-y-1">
                  <p className="text-sm font-bold text-texto">
                    {reserva.material?.nombre || 'Material reservado'}
                    {reserva.fecha_inicio && (
                      <span className="ml-2 font-normal text-xs text-texto-suave">
                        (programada: {formatearFechaReserva(reserva.fecha_inicio)})
                      </span>
                    )}
                  </p>
                  {reserva.motivo_cancelacion && (
                    <p className="text-xs text-texto-suave">{reserva.motivo_cancelacion}</p>
                  )}
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  <Link
                    to="/panel/reservas/nueva"
                    className="inline-flex items-center rounded-lg border border-acento-300 px-3 py-1.5 text-xs font-semibold text-acento-800 transition-colors hover:bg-acento-50 dark:border-acento-700 dark:text-acento-300 dark:hover:bg-acento-900/30"
                  >
                    Reservar otra fecha
                  </Link>
                  <Boton
                    tipo="button"
                    variante="secundario"
                    tamanio="pequeno"
                    icono={Check}
                    cargando={descartandoId === reserva.id}
                    deshabilitado={descartandoId !== null}
                    onClick={() => marcarVisto(reserva.id)}
                  >
                    Entendido
                  </Boton>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  )
}
