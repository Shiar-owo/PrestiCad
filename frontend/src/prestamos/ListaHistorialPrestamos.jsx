import BadgeEstado from '../components/ui/BadgeEstado'
import DetallePrestamo from '../components/prestamos/DetallePrestamo'
import { esDevoluble } from '../constantes/devolucion'
import { obtenerResumenBalancePuntos, textoEstadoPrestamo } from './estadoPrestamo'
import { obtenerPrestamoAdyacente } from './historialPrestamos'

export default function ListaHistorialPrestamos({
  prestamos,
  seleccionado = null,
  onSeleccionar = () => {},
  onAnteriorPagina = null,
  onSiguientePagina = null,
  hayPaginaAnterior = false,
  hayPaginaSiguiente = false,
  onDevolucion = null,
  puedeEditarGarantia = false,
}) {
  if (seleccionado) {
    const estaEnLista = prestamos.some((prestamo) => prestamo.id === seleccionado.id)
    const anterior = obtenerPrestamoAdyacente(prestamos, seleccionado.id, 'anterior')
    const siguiente = obtenerPrestamoAdyacente(prestamos, seleccionado.id, 'siguiente')

    return (
      <DetallePrestamo
        etiquetaVolver="Volver al historial"
        onVolver={() => onSeleccionar(null)}
        prestamo={seleccionado}
        puedeEditarGarantia={puedeEditarGarantia}
        onAnterior={estaEnLista ? (anterior ? () => onSeleccionar(anterior) : onAnteriorPagina) : null}
        onSiguiente={estaEnLista ? (siguiente ? () => onSeleccionar(siguiente) : onSiguientePagina) : null}
        hayAnterior={estaEnLista && (Boolean(anterior) || hayPaginaAnterior)}
        haySiguiente={estaEnLista && (Boolean(siguiente) || hayPaginaSiguiente)}
        onDevolucion={
          onDevolucion ? () => onDevolucion(seleccionado.id) : undefined
        }
      />
    )
  }

  return (
    <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {prestamos.map((prestamo) => {
        const materialNombre = prestamo.material_snapshot?.nombre || prestamo.material_nombre
        const materialCodigo = prestamo.material_snapshot?.codigo_material || prestamo.material_codigo
        const codigoEjemplar = prestamo.instancia_snapshot?.codigo_ejemplar || prestamo.codigo_ejemplar
        const balance = obtenerResumenBalancePuntos(prestamo)

        return (
          <article
            key={prestamo.id}
            className="rounded-xl border border-borde bg-white dark:bg-superficie p-5 hover:shadow-md hover:border-acento-200 transition-all cursor-pointer group"
            onClick={() => onSeleccionar(prestamo)}
          >
            <div className="flex items-start justify-between mb-3">
              <div>
                <h4 className="font-bold text-texto text-sm leading-tight group-hover:text-acento-700 dark:group-hover:text-acento-300">
                  {materialNombre}
                </h4>
                <p className="text-xs text-texto-suave font-mono mt-0.5">
                  {materialCodigo}
                </p>
              </div>
              <BadgeEstado
                estado={prestamo.estado}
                texto={textoEstadoPrestamo(prestamo)}
                className="text-[10px]"
              />
            </div>

            <div className="space-y-2 mb-4">
              <div className="flex items-center justify-between text-xs">
                <span className="text-texto-suave">Prestatario</span>
                <span className="font-medium text-texto">{prestamo.prestatario_nombre}</span>
              </div>
              {prestamo.entregado_por?.nombre && (
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="text-texto-suave shrink-0">Entregado por</span>
                  <span className="font-medium text-texto truncate text-right" title={`${prestamo.entregado_por.nombre} · DNI ${prestamo.entregado_por.dni} · ${prestamo.entregado_por.rol_display || prestamo.entregado_por.rol}`}>
                    {prestamo.entregado_por.nombre} · DNI {prestamo.entregado_por.dni} · {prestamo.entregado_por.rol_display || prestamo.entregado_por.rol}
                  </span>
                </div>
              )}
              {prestamo.recibido_por?.nombre && (
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="text-texto-suave shrink-0">Recibido por</span>
                  <span className="font-medium text-texto truncate text-right" title={`${prestamo.recibido_por.nombre} · DNI ${prestamo.recibido_por.dni} · ${prestamo.recibido_por.rol_display || prestamo.recibido_por.rol}`}>
                    {prestamo.recibido_por.nombre} · DNI {prestamo.recibido_por.dni} · {prestamo.recibido_por.rol_display || prestamo.recibido_por.rol}
                  </span>
                </div>
              )}
              {codigoEjemplar && (
                <div className="flex items-center justify-between text-xs">
                  <span className="text-texto-suave">Código de ejemplar</span>
                  <span className="font-medium text-texto-suave font-mono">
                    {codigoEjemplar}
                  </span>
                </div>
              )}
            <div className="flex items-center justify-between text-xs">
              <span className="text-texto-suave">Fecha entrega</span>
              <span className="font-medium text-texto-suave">
                {prestamo.fecha_entrega
                  ? new Intl.DateTimeFormat('es-PE', { dateStyle: 'short' }).format(new Date(prestamo.fecha_entrega))
                  : '—'}
              </span>
            </div>
            <div className="flex items-center justify-between text-xs">
              <span className="text-texto-suave">Fecha límite</span>
              <span className="font-medium text-texto-suave">
                {prestamo.fecha_limite
                  ? new Intl.DateTimeFormat('es-PE', { dateStyle: 'short' }).format(new Date(prestamo.fecha_limite))
                  : '—'}
              </span>
            </div>
            {prestamo.fecha_devolucion && (
              <div className="flex items-center justify-between text-xs">
                <span className="text-texto-suave">Fecha devolución</span>
                <span className="font-semibold text-texto">
                  {new Intl.DateTimeFormat('es-PE', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(prestamo.fecha_devolucion))}
                </span>
              </div>
            )}
            {balance && (
              <div
                className={`mt-2 flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs ${
                  balance.tono === 'positivo'
                    ? 'border-emerald-200 bg-emerald-50 dark:border-emerald-800/60 dark:bg-emerald-950/30'
                    : balance.tono === 'negativo'
                      ? 'border-red-200 bg-red-50 dark:border-red-800/60 dark:bg-red-950/30'
                      : 'border-borde bg-superficie-alta/60'
                }`}
              >
                <span className="font-semibold text-texto-suave">
                  Balance ({balance.etiqueta})
                </span>
                <span
                  className={`font-extrabold ${
                    balance.tono === 'positivo'
                      ? 'text-emerald-700 dark:text-emerald-300'
                      : balance.tono === 'negativo'
                        ? 'text-red-700 dark:text-red-300'
                        : 'text-texto'
                  }`}
                >
                  {balance.texto}
                </span>
              </div>
            )}
          </div>

          <div className="mt-4 pt-4 border-t border-borde flex items-center justify-between gap-2">
            <button
              type="button"
              className="flex-1 text-sm font-medium text-acento-700 hover:text-acento-900 dark:text-acento-300 dark:hover:text-acento-100 underline underline-offset-4 px-3 py-2 rounded-lg hover:bg-acento-50 dark:hover:bg-acento-900/20 transition-colors"
              onClick={(evento) => {
                evento.stopPropagation()
                onSeleccionar(prestamo)
              }}
            >
              Ver detalle
            </button>
            {esDevoluble(prestamo.estado) && onDevolucion && (
              <button
                type="button"
                className="flex-1 text-sm font-medium text-marca-700 hover:text-marca-900 dark:text-marca-300 dark:hover:text-marca-100 px-3 py-2 rounded-lg hover:bg-marca-50 dark:hover:bg-marca-900/20 transition-colors border border-marca-200 dark:border-marca-800"
                onClick={(evento) => {
                  evento.stopPropagation()
                  onDevolucion(prestamo.id)
                }}
              >
                Devolver
              </button>
            )}
          </div>
        </article>
      )})}
    </div>
  )
}
