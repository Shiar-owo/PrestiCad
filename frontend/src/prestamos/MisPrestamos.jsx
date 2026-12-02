import { useContext, useEffect, useReducer, useState } from 'react'
import { ClipboardCheck, Search } from 'lucide-react'

import { api } from '../api/client'
import useTituloPagina from '../hooks/useTituloPagina'
import ListaPrestamos from '../components/prestamos/ListaPrestamos'
import Boton from '../components/ui/Boton'
import Skeleton from '../components/ui/Skeleton'
import ErrorAlerta from '../components/ui/ErrorAlerta'
import ResumenLimitesPrestatario from '../components/prestamos/ResumenLimitesPrestatario'
import { MAXIMO_ACTIVOS_POR_TIER } from '../constantes/catalogo'
import SesionContext from '../contextos/SesionContext'
import {
  ESTADO_CONSULTA_INICIAL,
  reducirConsultaPrestamos,
} from './consultaPrestamos'
import { obtenerEstadoVisible } from './estadoPrestamo'

function CabeceraMisPrestamos({ usuario, prestamosActivos }) {
  return (
    <div className="space-y-5">
      <header className="flex items-start gap-4 rounded-2xl border border-borde bg-gradient-to-r from-superficie via-superficie to-acento-50 p-5 shadow-sm sm:p-6 dark:to-superficie-alta">
        <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-marca-600/15 text-marca-700 dark:bg-marca-500/15 dark:text-marca-300">
          <ClipboardCheck aria-hidden="true" className="size-6" />
        </span>
        <div>
          <p className="text-xs font-bold uppercase tracking-wider text-acento-700 dark:text-acento-300">Tu actividad</p>
          <h2 className="mt-1 text-2xl font-bold text-texto">Mis Préstamos</h2>
          <p className="mt-1 text-sm text-texto-suave">Revisa el estado y las fechas de devolución de tus ejemplares.</p>
        </div>
      </header>
      <ResumenLimitesPrestatario
        prestamosActivos={prestamosActivos}
        maximoPrestamos={
          usuario?.maximo_prestamos_activos
          ?? MAXIMO_ACTIVOS_POR_TIER[usuario?.reputacion_tier]
          ?? 3
        }
        reservasActivas={usuario?.reservas_activas ?? 0}
        maximoReservas={usuario?.maximo_reservas_activas ?? MAXIMO_ACTIVOS_POR_TIER[usuario?.reputacion_tier] ?? 3}
      />
    </div>
  )
}

export default function MisPrestamos() {
  useTituloPagina('Mis Préstamos')
  const { usuario, refrescarSesion } = useContext(SesionContext)
  const [consulta, dispatch] = useReducer(
    reducirConsultaPrestamos,
    ESTADO_CONSULTA_INICIAL,
  )
  const [totalPrestamos, setTotalPrestamos] = useState(0)
  const [prestamosActivosServidor, setPrestamosActivosServidor] = useState(null)
  const [intento, setIntento] = useState(0)
  const [nombreMaterial, setNombreMaterial] = useState('')
  const [estado, setEstado] = useState('todos')
  const [pagina, setPagina] = useState(1)

  useEffect(() => {
    let activa = true
    const parametros = new URLSearchParams({
      page: String(pagina),
      page_size: '12',
      estado,
    })
    if (nombreMaterial.trim()) parametros.set('nombre', nombreMaterial.trim())

    const temporizador = window.setTimeout(() => {
      dispatch({ tipo: 'iniciar' })
      api.get(`/prestamos/mis-prestamos/?${parametros.toString()}`)
        .then((datos) => {
          if (!Array.isArray(datos?.results)) {
            throw new Error('La respuesta de préstamos no tiene el formato esperado.')
          }
          if (activa) {
            setTotalPrestamos(datos.count || 0)
            setPrestamosActivosServidor(datos.prestamos_activos ?? null)
            dispatch({
              tipo: 'exito',
              prestamos: datos.results,
            })
          }
        })
        .catch(() => {
          if (activa) {
            dispatch({
              tipo: 'error',
              mensaje: 'No fue posible consultar tus préstamos. Intenta nuevamente.',
            })
          }
        })
    }, nombreMaterial.trim() ? 250 : 0)

    return () => {
      activa = false
      window.clearTimeout(temporizador)
    }
  }, [intento, nombreMaterial, estado, pagina])

  useEffect(() => {
    refrescarSesion().catch(() => {})
  }, [refrescarSesion])

  const prestamosActivos = consulta.cargando || consulta.error
    ? usuario?.prestamos_activos ?? 0
    : prestamosActivosServidor ?? consulta.prestamos.filter((prestamo) => (
      ['activo', 'vencido'].includes(obtenerEstadoVisible(prestamo))
    )).length
  const cabecera = <CabeceraMisPrestamos usuario={usuario} prestamosActivos={prestamosActivos} />

  return (
    <section className="mx-auto w-full max-w-6xl space-y-5" aria-label="Mis Préstamos">
      {cabecera}
      <div className="grid gap-4 rounded-2xl border border-borde bg-superficie p-4 shadow-sm sm:grid-cols-[minmax(0,1fr)_15rem] sm:items-end sm:p-5">
        <div>
          <label htmlFor="buscar-material-mis-prestamos" className="block text-sm font-semibold text-texto">
            Buscar por nombre del material
          </label>
          <div className="relative mt-1.5">
            <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-2.5 size-4 text-texto-suave" />
            <input
              id="buscar-material-mis-prestamos"
              type="search"
              value={nombreMaterial}
              onChange={(evento) => {
                setNombreMaterial(evento.target.value)
                setPagina(1)
              }}
              placeholder="Escribe el nombre del material…"
              className="w-full rounded-lg border border-borde bg-white py-2 pl-9 pr-3 text-sm text-texto shadow-xs focus:border-acento-500 focus:outline-none focus:ring-2 focus:ring-acento-500/20 dark:bg-superficie"
            />
          </div>
        </div>
        <p className="text-xs text-texto-suave sm:text-right">
          {totalPrestamos} {totalPrestamos === 1 ? 'préstamo encontrado' : 'préstamos encontrados'}
        </p>
      </div>

      {consulta.error && (
        <div className="space-y-3">
          <ErrorAlerta mensaje={consulta.error} />
          <Boton variante="secundario" className="w-full sm:w-auto" onClick={() => setIntento((valor) => valor + 1)}>
            Reintentar
          </Boton>
        </div>
      )}

      {consulta.cargando && (
        <div className="space-y-3" role="status" aria-live="polite">
          <p className="text-sm text-texto-suave">Cargando tus préstamos…</p>
          <Skeleton className="h-20 rounded-xl" />
          <Skeleton className="h-20 rounded-xl" />
        </div>
      )}

      {!consulta.cargando && !consulta.error && (
        <ListaPrestamos
          prestamos={consulta.prestamos}
          totalPrestamos={totalPrestamos}
          filtro={estado}
          busquedaNombre={nombreMaterial.trim()}
          onCambiarFiltro={(nuevoEstado) => {
            setEstado(nuevoEstado)
            setPagina(1)
          }}
          pagina={pagina}
          onCambiarPagina={setPagina}
        />
      )}
    </section>
  )
}
