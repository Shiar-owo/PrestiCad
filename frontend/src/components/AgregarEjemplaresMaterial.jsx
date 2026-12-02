import { useEffect, useId, useRef, useState } from 'react'
import { Image as ImageIcon, Minus, PackagePlus, Plus } from 'lucide-react'

import { api, ErrorApi } from '../api/client'
import {
  construirCuerpoAltaInstancias,
  mapearErroresAltaInstancias,
  redimensionarFilasAlta,
  validarFilasAlta,
} from '../inventario/agregarEjemplares'
import Boton from './ui/Boton'
import Campo from './ui/Campo'
import ErrorAlerta from './ui/ErrorAlerta'
import Tarjeta from './ui/Tarjeta'

const OPCIONES_ESTADO_INICIAL_EJEMPLAR = [
  { valor: 'disponible', etiqueta: 'Disponible' },
  { valor: 'en_mantenimiento', etiqueta: 'En mantenimiento' },
]

function obtenerMensajeError(error) {
  if (!(error instanceof ErrorApi) || !error.datos) {
    return 'No se pudieron agregar los ejemplares. Inténtalo de nuevo.'
  }
  const respuesta = error.datos
  if (Array.isArray(respuesta.instancias) && typeof respuesta.instancias[0] === 'string') {
    return respuesta.instancias[0]
  }
  const mensajes = Object.entries(respuesta)
    .filter(([campo]) => !['indice', 'campo', 'mensaje', 'instancias'].includes(campo))
    .flatMap(([, valor]) => Array.isArray(valor) ? valor : [valor])
    .filter((valor) => typeof valor === 'string')
  return mensajes.join(' ') || 'Revisa los datos de los ejemplares.'
}

function AgregarEjemplaresMaterial({ material, ocultarEncabezado = false, onGuardado, onCancelar }) {
  const idCantidad = useId()
  const contadorIds = useRef(0)
  const urlsPrevia = useRef(new Set())
  const enviandoRef = useRef(false)
  const [cantidad, setCantidad] = useState(1)
  const [ejemplares, setEjemplares] = useState(() =>
    redimensionarFilasAlta([], 1, material, () => `alta-${++contadorIds.current}`),
  )
  const [erroresFilas, setErroresFilas] = useState({})
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)

  useEffect(() => () => {
    urlsPrevia.current.forEach((url) => URL.revokeObjectURL(url))
    urlsPrevia.current.clear()
  }, [])

  function liberarVistaPrevia(url) {
    if (!url) return
    URL.revokeObjectURL(url)
    urlsPrevia.current.delete(url)
  }

  function aplicarCantidad(valor) {
    const entero = Number(valor)
    if (!Number.isInteger(entero) || entero < 1 || entero > 50) return
    const siguientes = redimensionarFilasAlta(
      ejemplares,
      entero,
      material,
      () => `alta-${++contadorIds.current}`,
    )
    const idsConservados = new Set(siguientes.map((fila) => fila.id))
    ejemplares
      .filter((fila) => !idsConservados.has(fila.id))
      .forEach((fila) => liberarVistaPrevia(fila.vistaPrevia))
    setEjemplares(siguientes)
    setCantidad(siguientes.length)
    setErroresFilas({})
    setError('')
  }

  function cambiarCantidad(evento) {
    aplicarCantidad(evento.target.value)
  }

  function actualizarFila(indice, campo, valor) {
    setEjemplares((actuales) => actuales.map((fila, posicion) =>
      posicion === indice ? { ...fila, [campo]: valor } : fila,
    ))
    setErroresFilas((actuales) => {
      if (!actuales[indice]?.[campo]) return actuales
      const errorFila = { ...actuales[indice] }
      delete errorFila[campo]
      const siguientes = { ...actuales }
      if (Object.keys(errorFila).length) siguientes[indice] = errorFila
      else delete siguientes[indice]
      return siguientes
    })
  }

  function manejarFoto(indice, evento) {
    const archivo = evento.target.files?.[0] || null
    const fila = ejemplares[indice]
    liberarVistaPrevia(fila?.vistaPrevia)
    const vistaPrevia = archivo ? URL.createObjectURL(archivo) : ''
    if (vistaPrevia) urlsPrevia.current.add(vistaPrevia)
    actualizarFila(indice, 'foto', archivo)
    actualizarFila(indice, 'vistaPrevia', vistaPrevia)
  }

  async function enviar(evento) {
    evento.preventDefault()
    if (enviandoRef.current) return

    const errores = validarFilasAlta(ejemplares, material)
    const porFila = {}
    errores.forEach(({ indice, campo, mensaje }) => {
      porFila[indice] = { ...porFila[indice], [campo]: mensaje }
    })
    setErroresFilas(porFila)
    setError('')
    if (errores.length) return

    enviandoRef.current = true
    setEnviando(true)
    try {
      await api.post(
        `/materiales/${material.id}/instancias/`,
        construirCuerpoAltaInstancias(ejemplares),
      )
      await onGuardado()
    } catch (errorApi) {
      const erroresApi = mapearErroresAltaInstancias(errorApi)
      setErroresFilas(erroresApi)
      setError(Object.keys(erroresApi).length ? '' : obtenerMensajeError(errorApi))
    } finally {
      enviandoRef.current = false
      setEnviando(false)
    }
  }

  const stockActual = material?.instancias?.length || Number(material?.stock) || 0
  const stockResultante = stockActual + ejemplares.length

  return (
    <Tarjeta className={ocultarEncabezado ? 'p-5 sm:p-6' : 'mt-4 border-acento-200 p-4 sm:p-5 dark:border-acento-800'}>
      <form onSubmit={enviar} noValidate className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-borde bg-superficie-alta/35 p-4">
          <div className="min-w-0">
            {!ocultarEncabezado && (
              <h5 className="flex items-center gap-2 text-sm font-bold text-texto">
                <PackagePlus aria-hidden="true" className="size-4 text-marca-700 dark:text-marca-300" />
                Agregar ejemplares
              </h5>
            )}
            <p className={`${ocultarEncabezado ? '' : 'mt-1'} text-xs text-texto-suave`}>
              Puedes añadir de 1 a 50 ejemplares con código único.{' '}
              <span className="text-error" aria-hidden="true">*</span> Campos obligatorios.
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center rounded-full bg-fondo px-2.5 py-0.5 font-semibold text-texto-suave">
                Stock actual: {stockActual}
              </span>
              <span className="inline-flex items-center rounded-full bg-marca-100 px-2.5 py-0.5 font-semibold text-marca-800 dark:bg-marca-500/15 dark:text-marca-300">
                Nuevo stock: {stockResultante}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor={idCantidad} className="text-xs font-semibold text-texto">
              Cantidad <span aria-hidden="true" className="text-error">*</span>
            </label>
            <div className="inline-flex items-center overflow-hidden rounded-lg border border-borde bg-white dark:bg-superficie">
              <button
                type="button"
                aria-label="Reducir cantidad"
                disabled={cantidad <= 1 || enviando}
                onClick={() => aplicarCantidad(cantidad - 1)}
                className="flex size-9 cursor-pointer items-center justify-center text-texto transition-colors hover:bg-superficie-alta disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Minus aria-hidden="true" className="size-4" />
              </button>
              <input
                id={idCantidad}
                type="number"
                value={cantidad}
                onChange={cambiarCantidad}
                min={1}
                max={50}
                step={1}
                required
                className="w-14 border-x border-borde bg-transparent py-1.5 text-center text-sm font-semibold tabular-nums text-texto focus:outline-none"
              />
              <button
                type="button"
                aria-label="Aumentar cantidad"
                disabled={cantidad >= 50 || enviando}
                onClick={() => aplicarCantidad(cantidad + 1)}
                className="flex size-9 cursor-pointer items-center justify-center text-texto transition-colors hover:bg-superficie-alta disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Plus aria-hidden="true" className="size-4" />
              </button>
            </div>
          </div>
        </div>

        {error && <ErrorAlerta mensaje={error} />}

        <div className="grid gap-4">
          {ejemplares.map((fila, indice) => (
            <div key={fila.id} className="space-y-4 rounded-xl border border-borde bg-fondo/40 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borde/70 pb-2.5">
                <h6 className="text-sm font-bold text-texto">
                  Ejemplar nuevo #{indice + 1}
                </h6>
                {fila.codigo_ejemplar?.trim() && (
                  <span className="inline-flex items-center rounded-md border border-borde bg-superficie px-2 py-0.5 font-mono text-xs font-semibold text-texto-suave">
                    {fila.codigo_ejemplar.trim()}
                  </span>
                )}
              </div>

              {erroresFilas[indice] && (
                <ErrorAlerta mensaje={Object.values(erroresFilas[indice]).join(' ')} />
              )}

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <Campo
                  etiqueta="Código de ejemplar"
                  valor={fila.codigo_ejemplar}
                  error={erroresFilas[indice]?.codigo_ejemplar}
                  onCambio={(evento) => actualizarFila(indice, 'codigo_ejemplar', evento.target.value)}
                  maxLength={50}
                  requerido
                />
                <Campo
                  etiqueta="Estado inicial"
                  opciones={OPCIONES_ESTADO_INICIAL_EJEMPLAR}
                  valor={fila.estado || 'disponible'}
                  onCambio={(evento) => actualizarFila(indice, 'estado', evento.target.value)}
                  requerido
                />
                <Campo
                  etiqueta="Número de serie (opcional)"
                  valor={fila.numero_serie}
                  onCambio={(evento) => actualizarFila(indice, 'numero_serie', evento.target.value)}
                  maxLength={80}
                />
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <Campo
                  etiqueta="Color (opcional)"
                  valor={fila.color}
                  onCambio={(evento) => actualizarFila(indice, 'color', evento.target.value)}
                  maxLength={30}
                />
                <Campo
                  etiqueta="Estante o ubicación (opcional)"
                  valor={fila.ubicacion}
                  onCambio={(evento) => actualizarFila(indice, 'ubicacion', evento.target.value)}
                  maxLength={100}
                />
              </div>

              <div className="grid items-start gap-3 sm:grid-cols-2">
                <Campo
                  etiqueta="Observaciones (opcional)"
                  tipo="area"
                  valor={fila.observaciones}
                  onCambio={(evento) => actualizarFila(indice, 'observaciones', evento.target.value)}
                  rows={2}
                />
                <div className="flex items-center gap-3 rounded-xl border border-dashed border-borde bg-superficie/70 p-3">
                  {fila.vistaPrevia ? (
                    <img
                      className="size-16 shrink-0 rounded-lg border border-borde object-cover"
                      src={fila.vistaPrevia}
                      alt={`Vista previa del ejemplar ${indice + 1}`}
                    />
                  ) : (
                    <span className="flex size-16 shrink-0 items-center justify-center rounded-lg border border-dashed border-borde bg-fondo text-texto-suave">
                      <ImageIcon aria-hidden="true" className="size-5 opacity-60" />
                    </span>
                  )}
                  <div className="min-w-0 flex-1 space-y-1">
                    <label className="block text-xs font-semibold text-texto" htmlFor={`alta-foto-${fila.id}`}>
                      Foto del ejemplar (opcional)
                    </label>
                    {erroresFilas[indice]?.foto ? (
                      <p className="text-xs text-error">{erroresFilas[indice].foto}</p>
                    ) : (
                      <p className="text-[11px] text-texto-suave">JPG, PNG o WEBP · máx. 4 MB.</p>
                    )}
                    <input
                      id={`alta-foto-${fila.id}`}
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      aria-invalid={Boolean(erroresFilas[indice]?.foto)}
                      onChange={(evento) => manejarFoto(indice, evento)}
                      className="block w-full cursor-pointer text-xs text-texto-suave file:mr-2.5 file:cursor-pointer file:rounded-lg file:border file:border-borde file:bg-superficie-alta file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-texto file:transition-colors hover:file:bg-borde/40"
                    />
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-3 border-t border-borde pt-5">
          <Boton tipo="button" variante="secundario" onClick={onCancelar} deshabilitado={enviando}>
            Cancelar
          </Boton>
          <Boton tipo="submit" cargando={enviando} deshabilitado={enviando}>
            Agregar {ejemplares.length === 1 ? '1 ejemplar' : `${ejemplares.length} ejemplares`}
          </Boton>
        </div>
      </form>
    </Tarjeta>
  )
}

export default AgregarEjemplaresMaterial
