import { useState } from 'react'

import {
  OPCIONES_FILTRO_CATEGORIA,
  OPCIONES_FILTRO_TIER,
} from '../constantes/catalogo'
import Campo from './ui/Campo'
import Boton from './ui/Boton'

function BarraBusqueda({ onBuscar, cargando = false, valoresIniciales = {} }) {
  const [q, setQ] = useState(valoresIniciales.q || '')
  const [categoria, setCategoria] = useState(valoresIniciales.categoria || '')
  const [tierMinimo, setTierMinimo] = useState(valoresIniciales.tierMinimo || '')

  function manejarEnvio(evento) {
    evento.preventDefault()
    if (onBuscar) {
      onBuscar({
        q: q.trim(),
        categoria,
        tierMinimo,
      })
    }
  }

  function manejarLimpiar() {
    setQ('')
    setCategoria('')
    setTierMinimo('')
    if (onBuscar) {
      onBuscar({
        q: '',
        categoria: '',
        tierMinimo: '',
      })
    }
  }

  const hayFiltrosActivos = q.trim() !== '' || categoria !== '' || tierMinimo !== ''

  return (
    <form
      role="search"
      onSubmit={manejarEnvio}
      className="rounded-xl border border-borde bg-superficie p-5"
    >
      <div className="grid gap-4 md:grid-cols-[minmax(0,2fr)_1fr_1fr]">
        <Campo
          etiqueta="Buscar por nombre"
          tipo="search"
          valor={q}
          onCambio={(evento) => setQ(evento.target.value)}
          placeholder="Ej. Laptop, Proyector, Libro..."
          deshabilitado={cargando}
        />
        <Campo
          etiqueta="Categoría"
          opciones={OPCIONES_FILTRO_CATEGORIA}
          valor={categoria}
          onCambio={(evento) => setCategoria(evento.target.value)}
          deshabilitado={cargando}
        />
        <Campo
          etiqueta="Tier mínimo"
          opciones={OPCIONES_FILTRO_TIER}
          valor={tierMinimo}
          onCambio={(evento) => setTierMinimo(evento.target.value)}
          deshabilitado={cargando}
        />
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Boton tipo="submit" cargando={cargando}>
          Buscar
        </Boton>
        {hayFiltrosActivos && (
          <Boton variante="secundario" tipo="button" deshabilitado={cargando} onClick={manejarLimpiar}>
            Limpiar
          </Boton>
        )}
      </div>
    </form>
  )
}

export default BarraBusqueda