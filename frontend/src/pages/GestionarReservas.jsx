import { useContext } from 'react'
import { ArrowUpRight, CalendarDays, Clock3, History, PackageCheck, ShieldAlert } from 'lucide-react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'

import SesionContext from '../contextos/SesionContext'
import useTituloPagina from '../hooks/useTituloPagina'
import { OPCIONES_GESTION_RESERVAS } from '../reservas/navegacionReservas'

const ICONOS = {
  'solicitudes-pendientes': ShieldAlert,
  'reservas-confirmadas': PackageCheck,
  disponibilidad: CalendarDays,
  'historial-reservas': History,
}

function clasePestana({ isActive }) {
  return `inline-flex items-center gap-2 rounded-lg px-3.5 py-2.5 text-sm font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento-600 ${
    isActive
      ? 'bg-marca-700 text-white shadow-sm dark:bg-marca-600 dark:text-white'
      : 'text-texto-suave hover:bg-superficie-alta hover:text-texto'
  }`
}

export function SeccionGestionReservasLayout() {
  const location = useLocation()
  const esIndex = location.pathname.replace(/\/+$/, '') === '/panel/cola-reservas'

  return (
    <div className="space-y-6">
      <div className="overflow-hidden rounded-2xl border border-borde bg-superficie shadow-sm">
        <div className="flex flex-col gap-4 p-5 sm:p-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex items-start gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-marca-600/15 text-marca-700 dark:bg-marca-500/15 dark:text-marca-300">
              <CalendarDays aria-hidden="true" className="size-5" />
            </span>
            <div>
              <p className="text-xs font-bold uppercase tracking-wider text-acento-700 dark:text-acento-300">Área de gestión</p>
              <Link to="/panel/cola-reservas" className="mt-0.5 inline-block text-lg font-bold text-texto hover:text-marca-700 dark:hover:text-marca-300">Reservas</Link>
              <p className="mt-0.5 text-xs text-texto-suave">Solicitudes, reservas confirmadas, disponibilidad e historial.</p>
            </div>
          </div>
          {!esIndex && (
            <nav aria-label="Opciones de Reservas" className="flex flex-wrap gap-1.5 rounded-xl bg-fondo p-1.5">
              {OPCIONES_GESTION_RESERVAS.map(({ id, etiqueta, a }) => {
                const Icono = ICONOS[id] || Clock3
                return a ? (
                  <NavLink key={id} to={a} className={clasePestana}>
                    <Icono aria-hidden="true" className="size-4" /><span>{etiqueta}</span>
                  </NavLink>
                ) : (
                  <span key={id} aria-disabled="true" title="Próximamente" className={`${clasePestana({ isActive: false })} cursor-not-allowed opacity-60`}>
                    <Icono aria-hidden="true" className="size-4" /><span>{etiqueta}</span>
                    <span className="rounded bg-superficie-alta px-1.5 py-0.5 text-[10px] uppercase tracking-wide">Próximamente</span>
                  </span>
                )
              })}
            </nav>
          )}
        </div>
      </div>
      <Outlet />
    </div>
  )
}

export default function GestionarReservas() {
  useTituloPagina('Reservas')
  const { usuario } = useContext(SesionContext)
  if (!usuario) return null

  return (
    <section aria-labelledby="titulo-gestionar-reservas" className="mx-auto w-full max-w-7xl space-y-6">
      <header className="rounded-2xl border border-borde bg-gradient-to-r from-superficie via-superficie to-acento-50 p-5 shadow-sm sm:p-6 dark:to-superficie-alta">
        <p className="text-xs font-bold uppercase tracking-wider text-acento-700 dark:text-acento-300">Centro de trabajo</p>
        <h2 id="titulo-gestionar-reservas" className="mt-1 text-2xl font-bold text-texto">Reservas</h2>
        <p className="mt-1 max-w-2xl text-sm text-texto-suave">Selecciona el módulo de reservas con el que deseas trabajar.</p>
      </header>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {OPCIONES_GESTION_RESERVAS.map(({ id, etiqueta, a, descripcion, proxima }) => {
          const Icono = ICONOS[id] || Clock3
          const contenido = (
            <>
              <span className="flex items-start gap-3">
                <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-marca-600/15 text-marca-700 dark:bg-marca-500/15 dark:text-marca-300"><Icono aria-hidden="true" className="size-5" /></span>
                <span className="block"><span className="block text-sm font-semibold text-texto">{etiqueta}{proxima && <span className="ml-2 rounded-full border border-borde bg-superficie-alta px-2 py-1 text-[10px] uppercase tracking-wide text-texto-suave">Próximamente</span>}</span><span className="mt-1 block text-xs text-texto-suave">{descripcion}</span></span>
              </span>
              {!proxima && <ArrowUpRight aria-hidden="true" className="mt-0.5 size-4 text-texto-suave transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />}
            </>
          )
          const clases = 'group flex min-h-32 items-start justify-between gap-4 rounded-2xl border border-borde bg-superficie p-5 shadow-sm transition duration-200'
          return a ? (
            <Link key={id} to={a} className={`${clases} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento-600 hover:-translate-y-0.5 hover:border-acento-400 hover:bg-superficie-alta hover:shadow-md`}>{contenido}</Link>
          ) : (
            <div key={id} aria-disabled="true" className={`${clases} cursor-not-allowed opacity-70`}>{contenido}</div>
          )
        })}
      </div>
    </section>
  )
}
