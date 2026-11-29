import { useContext, useEffect, useState } from 'react'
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
  const [filtros, setFiltros] = useState({ q: '', categoria: '', tierMinimo: '' })
  const [materialFicha, setMaterialFicha] = useState(null)

  useEffect(() => {
    buscarMateriales(filtros, 1)
  }, [])

  async function buscarMateriales(nuevosFiltros, nuevaPagina = 1) {
    setCargando(true)
    setError('')
    setFiltros(nuevosFiltros)

    try {
      const params = new URLSearchParams()
      if (nuevosFiltros.q) params.set('q', nuevosFiltros.q)
      if (nuevosFiltros.categoria) params.set('categoria', nuevosFiltros.categoria)
      if (nuevosFiltros.tierMinimo) params.set('tier_minimo', nuevosFiltros.tierMinimo)
      params.set('page', String(nuevaPagina))
      params.set('page_size', '25')

      const queryString = params.toString() ? `?${params.toString()}` : ''
      const datos = await api.get(`/materiales/buscar/${queryString}`)
      setMateriales(Array.isArray(datos.results) ? datos.results : [])
      setTotal(Number(datos.count) || 0)
      setPagina(nuevaPagina)
    } catch {
      setError('No se pudo cargar la lista de materiales. Por favor, inténtalo nuevamente.')
    } finally {
      setCargando(false)
    }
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

      <BarraBusqueda cargando={cargando} valoresIniciales={filtros} onBuscar={buscarMateriales} />

      <ResultadosMateriales
        materiales={materiales}
        total={total}
        cargando={cargando}
        error={error}
        onSeleccionarMaterial={manejarSeleccionarMaterial}
      />
      {!cargando && !error && <ControlesPaginacion pagina={pagina} total={total} onCambiar={(n) => buscarMateriales(filtros, n)} cargando={cargando} />}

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
