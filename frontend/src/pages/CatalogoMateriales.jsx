import { useContext, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'

import { api } from '../api/client'
import SesionContext from '../contextos/SesionContext'
import useTituloPagina from '../hooks/useTituloPagina'
import BarraBusqueda from '../components/BarraBusqueda'
import ResultadosMateriales from '../components/ResultadosMateriales'
import FichaTecnicaModal from '../components/FichaTecnicaModal'
import ControlesPaginacion from '../components/ui/ControlesPaginacion'

function CatalogoMateriales({ onSeleccionarMaterial }) {
  useTituloPagina('Catálogo')
  const { usuario } = useContext(SesionContext)
  const navigate = useNavigate()
  const [materiales, setMateriales] = useState([])
  const [total, setTotal] = useState(0)
  const [pagina, setPagina] = useState(1)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState('')
  const [q, setQ] = useState('')
  const [categoria, setCategoria] = useState('')
  const [tierMinimo, setTierMinimo] = useState('')
  const [materialFicha, setMaterialFicha] = useState(null)
  const solicitudRef = useRef(0)
  const qAnteriorRef = useRef(q)

  // Búsqueda reactiva: debounce 300 ms en texto, inmediato en selects o al limpiar
  useEffect(() => {
    const cambioTexto = q !== qAnteriorRef.current
    qAnteriorRef.current = q
    const delay = cambioTexto && q ? 300 : 0
    if (delay === 0) {
      ejecutarBusqueda({ q, categoria, tierMinimo, pagina: 1 })
      setPagina(1)
      return undefined
    }
    const temporizador = setTimeout(() => {
      ejecutarBusqueda({ q, categoria, tierMinimo, pagina: 1 })
      setPagina(1)
    }, delay)
    return () => clearTimeout(temporizador)
  }, [q, categoria, tierMinimo])

  async function ejecutarBusqueda({ q: busq, categoria: cat, tierMinimo: tier, pagina: pag = 1 }) {
    const idSolicitud = ++solicitudRef.current
    setCargando(true)
    setError('')
    try {
      const params = new URLSearchParams()
      if (busq) params.set('q', busq.trim())
      if (cat) params.set('categoria', cat)
      if (tier) params.set('tier_minimo', tier)
      params.set('page', String(pag))
      params.set('page_size', '25')
      const datos = await api.get(`/materiales/buscar/?${params}`)
      if (idSolicitud !== solicitudRef.current) return
      setMateriales(Array.isArray(datos.results) ? datos.results : [])
      setTotal(Number(datos.count) || 0)
    } catch {
      if (idSolicitud !== solicitudRef.current) return
      setError('No se pudo cargar la lista de materiales. Por favor, inténtalo nuevamente.')
    } finally {
      if (idSolicitud === solicitudRef.current) setCargando(false)
    }
  }

  function manejarLimpiar() {
    setQ('')
    setCategoria('')
    setTierMinimo('')
    setPagina(1)
  }

  function manejarCambioPagina(nuevaPagina) {
    setPagina(nuevaPagina)
    ejecutarBusqueda({ q, categoria, tierMinimo, pagina: nuevaPagina })
  }

  function manejarSeleccionarMaterial(material) {
    setMaterialFicha(material)
    if (onSeleccionarMaterial) {
      onSeleccionarMaterial(material)
    }
  }

  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-8">
      <header className="mb-6">
        <h2 className="text-xl font-bold text-texto">Catálogo de Materiales</h2>
        <p className="mt-1 text-sm text-texto-suave">
          Busca y consulta los materiales disponibles para préstamo y reserva. Haz clic en cualquier material para ver su ficha técnica completa.
        </p>
      </header>

      <BarraBusqueda
        cargando={cargando}
        q={q}
        categoria={categoria}
        tierMinimo={tierMinimo}
        onCambioQ={setQ}
        onCambioCategoria={setCategoria}
        onCambioTier={setTierMinimo}
        onLimpiar={manejarLimpiar}
      />

      <ResultadosMateriales
        materiales={materiales}
        total={total}
        cargando={cargando}
        error={error}
        onSeleccionarMaterial={manejarSeleccionarMaterial}
      />
      {!cargando && !error && <ControlesPaginacion pagina={pagina} total={total} onCambiar={manejarCambioPagina} cargando={cargando} />}

      {materialFicha && (
        <FichaTecnicaModal
          material={materialFicha}
          onCerrar={() => setMaterialFicha(null)}
          onReservar={
            usuario?.rol === 'prestatario'
              ? (mat) => navigate(`/panel/reservas/nueva?materialId=${mat.id}`)
              : null
          }
        />
      )}
    </div>
  )
}

export default CatalogoMateriales
