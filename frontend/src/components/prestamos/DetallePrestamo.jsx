import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ChevronLeft, ChevronRight, ExternalLink, RotateCcw, Trash2, Upload } from 'lucide-react'

import { api, ErrorApi } from '../../api/client'
import { ETIQUETAS_ESTADO, esMaterialAltoValor } from '../../constantes/catalogo'
import { esDevoluble } from '../../constantes/devolucion'
import {
  DURACION_MAXIMA_PRESTAMO_MINUTOS,
  formatearDuracionMinutos,
} from '../../constantes/checklistPrestamo'
import { obtenerResumenBalancePuntos, textoEstadoPrestamo } from '../../prestamos/estadoPrestamo'
import BadgeEstado from '../ui/BadgeEstado'
import Boton from '../ui/Boton'
import ErrorAlerta from '../ui/ErrorAlerta'
import Skeleton from '../ui/Skeleton'
import Tarjeta from '../ui/Tarjeta'
import ExitoModal from '../ui/ExitoModal'

function mostrarFecha(fecha) {
  const valor = new Date(fecha)
  if (Number.isNaN(valor.getTime())) return fecha

  return new Intl.DateTimeFormat('es-PE', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(valor)
}

function formatearActorPrestamo(actor) {
  if (!actor) return null
  const partes = [actor.nombre]
  if (actor.dni) partes.push(`DNI ${actor.dni}`)
  const rol = actor.rol_display || actor.rol
  if (rol) partes.push(rol)
  return partes.filter(Boolean).join(' · ')
}

const DOCUMENTOS_GARANTIA = [
  {
    tipo: 'documento-identidad',
    campo: 'documento_identidad_disponible',
    etiqueta: 'Documento de identidad',
    nombreArchivo: 'documento_identidad',
  },
  {
    tipo: 'compromiso',
    campo: 'compromiso_responsabilidad_disponible',
    etiqueta: 'Compromiso de responsabilidad',
    nombreArchivo: 'compromiso_responsabilidad',
  },
]

function mensajeError(error, accion) {
  if (error instanceof ErrorApi && error.datos) {
    if (typeof error.datos.detail === 'string') return error.datos.detail
    const mensaje = Object.values(error.datos).flat()[0]
    if (mensaje) return String(mensaje)
  }
  return `No se pudo ${accion} el documento. Intenta nuevamente.`
}

export default function DetallePrestamo({
  prestamo,
  onVolver,
  etiquetaVolver = 'Volver a mis préstamos',
  onDevolucion = null,
  puedeEditarGarantia = false,
  onAnterior = null,
  onSiguiente = null,
  hayAnterior = false,
  haySiguiente = false,
}) {
  const [detalle, setDetalle] = useState(null)
  const [cargando, setCargando] = useState(true)
  const [intento, setIntento] = useState(0)
  const [archivos, setArchivos] = useState({})
  const [accion, setAccion] = useState('')
  const [error, setError] = useState('')
  const [errorArchivos, setErrorArchivos] = useState({})
  const [mensajeExito, setMensajeExito] = useState('')
  const fileInputRef = useRef({})

  useEffect(() => {
    let activa = true
    setCargando(true)
    setDetalle(null)
    setError('')
    setArchivos({})
    setErrorArchivos({})

    api.get(`/prestamos/${prestamo.id}/historial/`)
      .then((datos) => {
        if (activa) setDetalle(datos)
      })
      .catch(() => {
        if (activa) setError('No se pudo cargar el detalle completo del préstamo.')
      })
      .finally(() => {
        if (activa) setCargando(false)
      })

    return () => {
      activa = false
    }
  }, [prestamo.id, intento])

  async function gestionarDocumento(documento, eliminar = false, archivoDirecto = null) {
    if (estado === 'devuelto') return
    const archivo = archivoDirecto ?? archivos[documento.nombreArchivo]
    if (!eliminar && !archivo) {
      setErrorArchivos((actual) => ({
        ...actual,
        [documento.nombreArchivo]: 'Selecciona un archivo PDF para reemplazar el documento.',
      }))
      return
    }
    if (eliminar && !window.confirm(
      `¿Eliminar ${documento.etiqueta.toLowerCase()}? Debe quedar al menos un PDF de garantía.`,
    )) return

    setAccion(documento.tipo)
    setError('')
    setErrorArchivos((actual) => ({ ...actual, [documento.nombreArchivo]: '' }))
    try {
      const formulario = new FormData()
      if (eliminar) formulario.append('eliminar', 'true')
      else formulario.append('archivo', archivo)
      await api.patch(`/prestamos/${prestamo.id}/garantia/${documento.tipo}/`, formulario)
      setArchivos((actual) => ({ ...actual, [documento.nombreArchivo]: null }))
      setMensajeExito(`El documento de ${documento.etiqueta.toLowerCase()} se ${eliminar ? 'eliminó' : 'actualizó'} correctamente.`)
      setIntento((actual) => actual + 1)
    } catch (errorApi) {
      setErrorArchivos((actual) => ({
        ...actual,
        [documento.nombreArchivo]: mensajeError(errorApi, eliminar ? 'eliminar' : 'reemplazar'),
      }))
    } finally {
      setAccion('')
    }
  }

  const estado = detalle?.estado ?? prestamo.estado_visible ?? prestamo.estado
  const esPrestamoFinalizado = estado === 'devuelto'
  const puedeModificarGarantia = puedeEditarGarantia && !esPrestamoFinalizado
  const esExcepcion = detalle?.es_excepcion ?? prestamo.es_excepcion

  // Priorizar snapshots históricos para que los cambios posteriores en catálogo o
  // inventario no alteren la información registrada al momento del préstamo/devolución.
  const tieneMaterialSnapshot = Boolean(detalle?.material_snapshot && Object.keys(detalle.material_snapshot).length > 0)
  const tieneInstanciaSnapshot = Boolean(detalle?.instancia_snapshot && Object.keys(detalle.instancia_snapshot).length > 0)

  const material = tieneMaterialSnapshot
    ? {
        ...detalle.material,
        ...detalle.material_snapshot,
        // Conservar URL pública de la foto del material relacional si el snapshot no tiene una URL utilizable
        foto: detalle.material?.foto || detalle.material_snapshot.foto,
      }
    : detalle?.material

  const instancia = tieneInstanciaSnapshot
    ? {
        ...detalle.instancia,
        ...detalle.instancia_snapshot,
        // Conservar URL pública de la foto de instancia si existe en la relación viva
        foto: detalle.instancia?.foto || detalle.instancia_snapshot.foto,
      }
    : detalle?.instancia

  const esRegistroHistorico = tieneMaterialSnapshot || tieneInstanciaSnapshot
  const documentos = detalle?.documentos_garantia
  const totalDocumentos = DOCUMENTOS_GARANTIA.filter((documento) => (
    documentos?.[documento.campo]
  )).length

  return (
    <>
      <ExitoModal mensaje={mensajeExito} onCerrar={() => setMensajeExito('')} />
      <Tarjeta className="max-w-[1700px] mx-auto p-0" aria-labelledby="prestamo-detalle-titulo">
      <header className="bg-superficie/50 border-b border-borde p-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Boton
            variante="fantasma"
            tamanio="pequeno"
            tipo="button"
            icono={ArrowLeft}
            onClick={onVolver}
          >
            {etiquetaVolver}
          </Boton>
          {(onAnterior || onSiguiente) && (
            <nav className="mt-0 flex flex-wrap gap-1" aria-label="Navegar entre préstamos">
              <Boton
                variante="secundario"
                tamanio="pequeno"
                tipo="button"
                icono={ChevronLeft}
                deshabilitado={!hayAnterior}
                onClick={onAnterior}
              >
                Anterior
              </Boton>
              <Boton
                variante="secundario"
                tamanio="pequeno"
                tipo="button"
                icono={ChevronRight}
                deshabilitado={!haySiguiente}
                onClick={onSiguiente}
              >
                Siguiente
              </Boton>
            </nav>
          )}
        </div>
        <div className="flex items-end gap-2">
          <h3 id="prestamo-detalle-titulo" className="text-base font-bold text-texto">
            Detalle del préstamo
          </h3>
          <span className="px-2 py-0.5 rounded text-[9px] font-bold bg-acento-100 text-acento-800 dark:bg-acento-200 dark:text-acento-900">
            #{prestamo.id}
          </span>
          {esRegistroHistorico && (
            <span
              className="px-2 py-0.5 rounded text-[9px] font-bold bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border border-borde"
              title="Los datos mostrados reflejan el estado del material y ejemplar al momento en que se realizó el préstamo."
            >
              Registro Histórico
            </span>
          )}
        </div>
      </header>

      {cargando && (
        <div className="p-3 grid gap-2 sm:grid-cols-2" role="status" aria-live="polite">
          <Skeleton className="h-14 rounded-md" />
          <Skeleton className="h-14 rounded-md" />
          <p className="text-xs text-texto-suave">Cargando ficha e historial del ejemplar…</p>
        </div>
      )}
      {error && (
        <div className="p-3 grid gap-2">
          <ErrorAlerta mensaje={error} />
          <Boton
            variante="secundario"
            tipo="button"
            className="w-fit"
            onClick={() => setIntento((actual) => actual + 1)}
          >
            Reintentar
          </Boton>
        </div>
      )}

      {!cargando && detalle && (
        <div className="p-3 space-y-3">
          {/* Fila: Datos del préstamo */}
          <section className="rounded-xl border border-borde bg-white dark:bg-superficie p-3">
            <div className="flex items-center gap-1 mb-2">
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-marca-100 text-marca-800 dark:bg-marca-900/30 dark:text-marca-300 text-[11px] font-bold uppercase tracking-wider">
                Datos del préstamo
              </span>
            </div>
            <table className="w-full border-collapse">
              <tbody>
                <tr className="border-b border-borde/50 last:border-0">
                  <td className="w-1/4 p-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                      Prestatario
                    </span>
                    <span className="text-lg font-bold text-texto break-words">
                      {detalle.prestatario_nombre} · DNI {detalle.prestatario_dni}
                    </span>
                  </td>
                  <td className="w-1/4 p-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                      Fecha entrega
                    </span>
                    <span className="text-lg font-bold text-texto">{mostrarFecha(detalle.fecha_entrega)}</span>
                  </td>
                  <td className="w-1/4 p-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                      Fecha límite
                    </span>
                    <span className="text-lg font-bold text-texto">{mostrarFecha(detalle.fecha_limite)}</span>
                  </td>
                  <td className="w-1/4 p-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                      Duración
                    </span>
                    <span className="text-lg font-bold text-texto">
                      {detalle.tiempo_prestamo_minutos
                        ? formatearDuracionMinutos(detalle.tiempo_prestamo_minutos)
                        : detalle.tiempo_prestamo_dias + ' días'}
                    </span>
                  </td>
                </tr>
                <tr className="border-b border-borde/50 last:border-0">
                  <td className="w-1/4 p-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                      Estado
                    </span>
                    <span className="text-base">
                      <BadgeEstado estado={estado} texto={textoEstadoPrestamo({ es_excepcion: esExcepcion }, estado)} className="text-[11px]" />
                    </span>
                  </td>
                  <td className="w-1/4 p-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                      Fecha devolución
                    </span>
                    <span className="text-lg font-bold text-texto">
                      {detalle.fecha_devolucion
                        ? mostrarFecha(detalle.fecha_devolucion)
                        : 'Pendiente'}
                    </span>
                  </td>
                  <td className="w-1/4 p-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                      Entregado por
                    </span>
                    <span className="text-base font-bold text-texto break-words">
                      {formatearActorPrestamo(detalle.entregado_por) || 'No registrado'}
                    </span>
                  </td>
                  <td className="w-1/4 p-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                      Recibido por
                    </span>
                    <span className="text-base font-bold text-texto break-words">
                      {detalle.recibido_por
                        ? formatearActorPrestamo(detalle.recibido_por)
                        : 'Pendiente de devolución'}
                    </span>
                  </td>
                </tr>
                {esExcepcion && (
                  <tr className="border-b border-borde/50 last:border-0">
                    <td className="p-2" colSpan={4}>
                      <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                        Modalidad
                      </span>
                      <span className="text-base font-bold text-texto">Excepción académica</span>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </section>

          {/* Dos columnas: Material e Instancia con tamaño uniforme */}
          <div className="grid gap-3 lg:grid-cols-2">
            {/* Columna izquierda: Ficha del material */}
            <section className="rounded-xl border border-borde bg-white dark:bg-superficie p-3">
              <div className="flex items-center gap-1 mb-2">
                <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-marca-100 text-marca-800 dark:bg-marca-900/30 dark:text-marca-300 text-[11px] font-bold uppercase tracking-wider">
                  Ficha del material
                </span>
              </div>
              <div className="flex flex-col gap-2">
                {material?.foto && (
                  <div className="flex justify-center">
                    <div className="h-36 w-36 rounded-lg border border-borde overflow-hidden shadow-sm max-w-[300px]">
                      <img
                        src={material.foto}
                        alt={`Foto de ${material.nombre}`}
                        className="w-full h-full object-cover"
                      />
                    </div>
                  </div>
                )}
                <table className="w-full border-collapse text-left">
                  <tbody>
                    <tr className="border-b border-borde/50 last:border-0">
                      <td className="w-1/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Material
                        </span>
                        <span className="text-base font-bold text-texto break-words">
                          {material?.nombre || prestamo.material_nombre}
                        </span>
                      </td>
                      <td className="w-2/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Código Material
                        </span>
                        <span className="text-base font-bold text-texto-suave font-mono break-words">
                          {material?.codigo_material || material?.codigo_inventario || prestamo.material_codigo}
                        </span>
                      </td>
                    </tr>
                    <tr className="border-b border-borde/50 last:border-0">
                      <td className="w-1/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Tipo
                        </span>
                        <span className="text-base font-bold text-texto">{material?.tipo || 'No especificado'}</span>
                      </td>
                      <td className="w-2/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Marca y modelo
                        </span>
                        <span className="text-base font-bold text-texto">
                          {[material?.marca, material?.modelo].filter(Boolean).join(' · ') || 'No especificados'}
                        </span>
                      </td>
                    </tr>
                    <tr className="border-b border-borde/50 last:border-0">
                      <td className="w-1/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Serie
                        </span>
                        <span className="text-base font-semibold text-texto">{material?.numero_serie || 'No registrado'}</span>
                      </td>
                      <td className="w-2/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Color
                        </span>
                        <span className="text-base font-semibold text-texto">{material?.color || 'No registrado'}</span>
                      </td>
                    </tr>
                    {instancia && (
                      <tr className="border-b border-borde/50 last:border-0">
                        <td className="w-1/3 p-1">
                          <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                            Estado
                          </span>
                          <span className="text-sm">
                            <BadgeEstado estado={instancia.estado_display || instancia.estado} texto={instancia.estado_display || instancia.estado} className="text-[10px]" />
                          </span>
                        </td>
                        <td className="w-2/3 p-1">
                          <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                            Número de serie
                          </span>
                          <span className="text-base font-bold text-texto">
                            {instancia.numero_serie || 'No registrado'}
                          </span>
                        </td>
                      </tr>
                    )}
                    <tr className="border-b border-borde/50 last:border-0">
                      <td className="w-1/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Tier mínimo
                        </span>
                        <span className="text-base font-semibold text-texto">{material?.tier_minimo_requerido}</span>
                      </td>
                      <td className="w-2/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Tiempo máximo
                        </span>
                        <span className="text-base font-semibold text-texto">
                          {material?.tiempo_maximo_prestamo
                            ? formatearDuracionMinutos(Math.min(
                              Number(material.tiempo_maximo_prestamo),
                              DURACION_MAXIMA_PRESTAMO_MINUTOS,
                            ))
                            : 'No definido'}
                        </span>
                      </td>
                    </tr>
                    <tr className="border-b border-borde/50 last:border-0">
                      <td className="w-1/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Bonificación
                        </span>
                        <span className="text-base font-semibold text-texto">{material?.bonificacion_tiempo} pts</span>
                      </td>
                      <td className="w-2/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Deducción tardanza
                        </span>
                        <span className="text-base font-semibold text-texto">{material?.deduccion_tardanza} pts/día</span>
                      </td>
                    </tr>
                    <tr className="border-b border-borde/50 last:border-0">
                      <td className="w-1/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Daño parcial
                        </span>
                        <span className="text-base font-semibold text-texto">{material?.deduccion_dano_parcial} pts</span>
                      </td>
                      <td className="w-2/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Daño total
                        </span>
                        <span className="text-base font-semibold text-texto">{material?.deduccion_dano_total} pts</span>
                      </td>
                    </tr>
                    <tr className="border-b border-borde/50 last:border-0">
                      <td className="w-1/3 p-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Costos rep./repos.
                        </span>
                        <span className="text-base font-semibold text-texto">
                          {material?.costo_reparacion ?? 'No definido'} / {material?.costo_reposicion ?? 'No definido'}
                        </span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>

            {/* Columna derecha: Ejemplar entregado */}
            <section className="rounded-xl border border-borde bg-white dark:bg-superficie p-3">
              <div className="flex items-center gap-1 mb-2">
                <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-marca-100 text-marca-800 dark:bg-marca-900/30 dark:text-marca-300 text-[11px] font-bold uppercase tracking-wider">
                  Ejemplar entregado
                </span>
              </div>
              <div className="flex flex-col gap-2 items-center">
                {instancia ? (
                  <>
                      <div className="flex items-center gap-3">
                      {instancia.foto && (
                        <div className="h-36 w-36 rounded-lg border border-borde overflow-hidden shadow-sm max-w-[300px]">
                          <img
                            src={instancia.foto}
                            alt={`Foto de ${instancia.codigo_ejemplar}`}
                            className="w-full h-full object-cover"
                          />
                        </div>
                      )}
                    </div>
                    <table className="w-full border-collapse text-left">
                      <tbody>
                        <tr className="border-b border-borde/50 last:border-0">
                          <td className="w-1/3 p-1">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                              Código de Ejemplar
                            </span>
                            <span className="text-base font-bold text-texto-suave font-mono break-words">
                              {instancia.codigo_ejemplar}
                            </span>
                          </td>
                          <td className="w-2/3 p-1">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                              Estado
                            </span>
                            <span className="text-sm">
                              <BadgeEstado estado={instancia.estado_display || instancia.estado} texto={instancia.estado_display || instancia.estado} className="text-[10px]" />
                            </span>
                          </td>
                        </tr>
                        <tr className="border-b border-borde/50 last:border-0">
                          <td className="w-1/3 p-1">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                              Color
                            </span>
                            <span className="text-base font-semibold text-texto">{instancia.color || 'No registrado'}</span>
                          </td>
                          <td className="w-2/3 p-1">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                              Ubicación
                            </span>
                            <span className="text-base font-semibold text-texto">{instancia.ubicacion || 'No registrada'}</span>
                          </td>
                        </tr>
                        <tr className="border-b border-borde/50 last:border-0">
                          <td className="w-1/3 p-1">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                              Observaciones
                            </span>
                            <span className="text-sm text-texto-suave">
                              {instancia.observaciones || 'Sin observaciones'}
                            </span>
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </>
                ) : (
                  <div className="rounded border border-borde bg-amarillo-50 dark:bg-amarillo-900/10 p-3 text-center">
                    <p className="text-xs text-amarillo-700 dark:text-amarillo-300">
                      Este préstamo no tiene un ejemplar individual asociado.
                    </p>
                  </div>
                )}
              </div>
            </section>
          </div>

          {/* Checklist al entregar - mismo estilo que el resto */}
          <section className="rounded-xl border border-borde bg-white dark:bg-superficie p-3">
            <div className="flex items-center gap-1 mb-2">
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-marca-100 text-marca-800 dark:bg-marca-900/30 dark:text-marca-300 text-[11px] font-bold uppercase tracking-wider">
                Checklist al entregar
              </span>
            </div>
            {detalle.checklist_inicial?.length ? (
              <div className="space-y-1.5">
                {detalle.checklist_inicial.map((elemento, indice) => (
                  <div key={`${elemento.elemento}-${indice}`} className="rounded border border-borde bg-superficie p-2">
                    <div className="flex items-start gap-2">
                      <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave shrink-0">
                        {elemento.elemento}
                      </span>
                    </div>
                    {elemento.foto_url && (
                      <figure className="mt-1 aspect-[4/3] w-full max-w-xs overflow-hidden rounded border border-borde bg-white dark:bg-superficie">
                        <img
                          src={elemento.foto_url}
                          alt={`Foto de ${elemento.elemento}`}
                          className="h-full w-full object-contain"
                        />
                      </figure>
                    )}
                    {elemento.observacion && (
                      <div className="mt-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                          Observación
                        </span>
                        <span className="text-sm text-texto-suave">{elemento.observacion}</span>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-xs text-texto-suave">No se registró checklist inicial.</p>
            )}
          </section>

          {/* Checklist al devolver - solo si está devuelto */}
          {detalle.estado === 'devuelto' && (() => {
            const balanceDetalle = obtenerResumenBalancePuntos(detalle)
            const resumenDev = detalle.resultado_devolucion
            return (
            <section className="rounded-xl border border-borde bg-white dark:bg-superficie p-3">
              <div className="flex items-center justify-between gap-2 mb-2 flex-wrap">
                <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-marca-100 text-marca-800 dark:bg-marca-900/30 dark:text-marca-300 text-[11px] font-bold uppercase tracking-wider">
                  Checklist al devolver
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  {balanceDetalle && (
                    <span
                      className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                        balanceDetalle.tono === 'positivo'
                          ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300'
                          : balanceDetalle.tono === 'negativo'
                            ? 'bg-red-100 text-red-800 dark:bg-red-950/60 dark:text-red-300'
                            : 'bg-superficie-alta text-texto'
                      }`}
                    >
                      Balance: {balanceDetalle.texto}
                    </span>
                  )}
                  {detalle.hay_dano !== null && (
                    <span className={`px-1.5 py-0.5 rounded text-[11px] font-bold uppercase tracking-wider ${
                      detalle.hay_dano
                        ? 'bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-300'
                        : 'bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-300'
                    }`}>
                      {detalle.hay_dano ? 'Con daño detectado' : 'Sin daño'}
                    </span>
                  )}
                </div>
              </div>
              {resumenDev && balanceDetalle && (
                <div className="mb-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border border-borde bg-superficie-alta/40 px-3 py-2 text-xs text-texto-suave">
                  <span>
                    Balance total:{' '}
                    <strong
                      className={
                        balanceDetalle.tono === 'positivo'
                          ? 'text-emerald-700 dark:text-emerald-300'
                          : balanceDetalle.tono === 'negativo'
                            ? 'text-red-700 dark:text-red-300'
                            : 'text-texto'
                      }
                    >
                      {balanceDetalle.texto}
                    </strong>
                  </span>
                  {resumenDev.bonificacion > 0 && (
                    <span>Bonificación: <strong className="text-emerald-700 dark:text-emerald-300">+{resumenDev.bonificacion} pts</strong></span>
                  )}
                  {resumenDev.deduccion_tardanza > 0 && (
                    <span>Tardanza: <strong className="text-red-700 dark:text-red-300">−{resumenDev.deduccion_tardanza} pts</strong></span>
                  )}
                  {resumenDev.tardanza_justificada && (
                    <span>Tardanza: <strong className="text-emerald-700 dark:text-emerald-300">exonerada (0 pts)</strong></span>
                  )}
                  {resumenDev.deduccion_dano > 0 && (
                    <span>Daño: <strong className="text-red-700 dark:text-red-300">−{resumenDev.deduccion_dano} pts</strong></span>
                  )}
                  {resumenDev.reputacion_antes !== null
                    && resumenDev.reputacion_antes !== undefined
                    && resumenDev.reputacion_despues !== null
                    && resumenDev.reputacion_despues !== undefined && (
                    <span>
                      Reputación: <strong className="text-texto">{resumenDev.reputacion_antes} → {resumenDev.reputacion_despues} pts</strong>
                    </span>
                  )}
                </div>
              )}
              {detalle.checklist_final?.length ? (
                <div className="space-y-1.5">
                  {detalle.checklist_final.map((elemento, indice) => (
                    <div key={`final-${elemento.elemento}-${indice}`} className="rounded border border-borde bg-superficie p-2">
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave shrink-0">
                          {elemento.elemento}
                        </span>
                        {elemento.estado && (
                          <span className={`px-1.5 py-0.5 rounded text-[11px] font-bold uppercase tracking-wider shrink-0 ${
                            elemento.estado === 'sin_cambios'
                              ? 'bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-300'
                              : elemento.estado === 'dano_parcial'
                              ? 'bg-yellow-100 text-yellow-700 dark:bg-yellow-900/30 dark:text-yellow-300'
                              : 'bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-300'
                          }`}>
                            {elemento.estado === 'sin_cambios' ? 'Sin cambios'
                              : elemento.estado === 'dano_parcial' ? 'Daño parcial'
                              : 'Daño total'}
                          </span>
                        )}
                      </div>
                      {elemento.foto_url && (
                        <figure className="mt-1 aspect-[4/3] w-full max-w-xs overflow-hidden rounded border border-borde bg-white dark:bg-superficie">
                          <img
                            src={elemento.foto_url}
                            alt={`Foto devolución de ${elemento.elemento}`}
                            className="h-full w-full object-contain"
                          />
                        </figure>
                      )}
                      {elemento.observacion && (
                        <div className="mt-1">
                          <span className="text-[11px] font-bold uppercase tracking-wider text-texto-suave block mb-0.5">
                            Observación
                          </span>
                          <span className="text-sm text-texto-suave">{elemento.observacion}</span>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <p className="mt-2 text-xs text-texto-suave">No se registró checklist de devolución.</p>
              )}
              {detalle.hay_dano && detalle.reporte_url && (
                <div className="mt-2">
                  <a
                    href={detalle.reporte_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 rounded px-2 py-1 text-xs font-semibold text-acento-700 underline dark:text-acento-300"
                  >
                    <ExternalLink aria-hidden="true" className="size-3.5" />
                    Descargar reporte de daño (PDF)
                  </a>
                </div>
              )}
              {(detalle.justificacion_tardanza || detalle.tardanza_justificada) && (
                <div className="mt-2.5 rounded-lg border border-amber-300 bg-amber-50/70 p-2.5 text-xs dark:border-amber-700/60 dark:bg-amber-950/30">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-bold uppercase tracking-wider text-amber-900 dark:text-amber-200">
                      Justificación de retraso
                    </span>
                    {detalle.tardanza_justificada && (
                      <span className="rounded-full border border-emerald-300 bg-emerald-100 px-2 py-0.5 text-[11px] font-bold text-emerald-800 dark:border-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
                        Tardanza exonerada (0 pts)
                      </span>
                    )}
                  </div>
                  {detalle.justificacion_tardanza && (
                    <p className="mt-1 text-sm text-texto">{detalle.justificacion_tardanza}</p>
                  )}
                </div>
              )}
            </section>
            )
          })()}

          {/* Documentos de garantía */}
          <section className="rounded-xl border border-borde bg-white dark:bg-superficie p-3">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-marca-100 text-marca-800 dark:bg-marca-900/30 dark:text-marca-300 text-[11px] font-bold uppercase tracking-wider">
                Documentos de garantía
              </span>
              {puedeEditarGarantia && esPrestamoFinalizado && (
                <span className="text-xs font-medium text-texto-suave">
                  Préstamo finalizado · registro de solo lectura
                </span>
              )}
            </div>
            {!esExcepcion && !esMaterialAltoValor(material) ? (
              <p className="mt-2 text-xs text-texto-suave">
                Este material no requiere documentos de garantía.
              </p>
            ) : (
              <ul className="mt-2 grid gap-1.5">
                {DOCUMENTOS_GARANTIA.map((documento) => {
                  const disponible = Boolean(documentos?.[documento.campo])
                  const otroDisponible = totalDocumentos > Number(disponible)

                  return (
                    <li key={documento.tipo} className="rounded border border-borde bg-white p-2 dark:bg-superficie">
                      <div className="flex items-center justify-between gap-1">
                        <div className="flex items-center gap-1">
                          <p className="text-base font-semibold text-texto">{documento.etiqueta}</p>
                          {disponible ? (
                            <a
                              href={`/api/prestamos/${prestamo.id}/garantia/${documento.tipo}/`}
                              target="_blank"
                              rel="noreferrer"
                              className="text-base font-semibold text-acento-700 underline dark:text-acento-300"
                            >
                              Visualizar PDF
                            </a>
                          ) : (
                            <span className="text-sm text-texto-suave">No disponible</span>
                          )}
                        </div>
                        {puedeModificarGarantia && (
                          <div className="flex gap-0.5">
                            <label className="cursor-pointer">
                              <input
                                key={`${documento.tipo}-${intento}`}
                                type="file"
                                accept="application/pdf,.pdf"
                                className="sr-only"
                                ref={(el) => {
                                  fileInputRef.current[documento.tipo] = el
                                }}
                                onChange={(evento) => {
                                  const archivoSeleccionado = evento.target.files?.[0] ?? null
                                  setArchivos((actual) => ({
                                    ...actual,
                                    [documento.nombreArchivo]: archivoSeleccionado,
                                  }))
                                  if (archivoSeleccionado) {
                                    gestionarDocumento(documento, false, archivoSeleccionado)
                                  }
                                }}
                              />
                            </label>
                            <Boton
                              tipo="button"
                              variant="secundario"
                              tamanio="pequeno"
                              icono={Upload}
                              cargando={accion === documento.tipo}
                              deshabilitado={Boolean(accion)}
                              onClick={() => fileInputRef.current[documento.tipo]?.click()}
                            >
                              Reemplazar
                            </Boton>
                            {disponible && otroDisponible && (
                              <Boton
                                tipo="button"
                                variant="peligro"
                                tamanio="pequeno"
                                icono={Trash2}
                                deshabilitado={Boolean(accion)}
                                onClick={() => gestionarDocumento(documento, true)}
                              >
                                Eliminar
                              </Boton>
                            )}
                          </div>
                        )}
                        {disponible && !otroDisponible && puedeModificarGarantia && (
                          <p className="text-sm text-texto-suave">
                            No se puede eliminar: debe quedar al menos un PDF.
                          </p>
                        )}
                        {errorArchivos[documento.nombreArchivo] && (
                          <ErrorAlerta mensaje={errorArchivos[documento.nombreArchivo]} className="mt-0.5" />
                        )}
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>

          {onDevolucion && esDevoluble(estado) && (
            <div className="mt-3 flex justify-end">
              <Boton
                tipo="button"
                icono={RotateCcw}
                className="mt-0"
                onClick={onDevolucion}
              >
                Registrar devolución
              </Boton>
            </div>
          )}
        </div>
      )}
    </Tarjeta>
    </>
  )
}
