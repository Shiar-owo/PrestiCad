import {
  OPCIONES_FILTRO_CATEGORIA,
  OPCIONES_FILTRO_TIER,
} from '../constantes/catalogo'
import Campo from './ui/Campo'
import Boton from './ui/Boton'

/**
 * BarraBusqueda — controles de filtro del catálogo.
 *
 * El padre controla el estado: pasa q / categoria / tierMinimo como props
 * y los callbacks onCambioQ / onCambioCategoria / onCambioTier para cada
 * cambio individual. El debounce para texto lo gestiona el padre.
 * El botón "Limpiar" llama a onLimpiar si hay filtros activos.
 */
function BarraBusqueda({
  q = '',
  categoria = '',
  tierMinimo = '',
  onCambioQ,
  onCambioCategoria,
  onCambioTier,
  onLimpiar,
  cargando = false,
}) {
  const hayFiltrosActivos = q.trim() !== '' || categoria !== '' || tierMinimo !== ''

  return (
    <div className="rounded-xl border border-borde bg-superficie p-5">
      <div className="grid gap-4 md:grid-cols-[minmax(0,2fr)_1fr_1fr]">
        <Campo
          etiqueta="Buscar por nombre"
          tipo="search"
          valor={q}
          onCambio={(evento) => onCambioQ?.(evento.target.value)}
          placeholder="Ej. Laptop, Proyector, Libro..."
        />
        <Campo
          etiqueta="Categoría"
          opciones={OPCIONES_FILTRO_CATEGORIA}
          valor={categoria}
          onCambio={(evento) => onCambioCategoria?.(evento.target.value)}
        />
        <Campo
          etiqueta="Tier mínimo"
          opciones={OPCIONES_FILTRO_TIER}
          valor={tierMinimo}
          onCambio={(evento) => onCambioTier?.(evento.target.value)}
        />
      </div>

      {hayFiltrosActivos && (
        <div className="mt-4">
          <Boton variante="secundario" tipo="button" deshabilitado={cargando} onClick={onLimpiar}>
            Limpiar
          </Boton>
        </div>
      )}
    </div>
  )
}

export default BarraBusqueda