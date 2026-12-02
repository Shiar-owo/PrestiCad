import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, Image as ImageIcon, Layers, Lock, Package, Trash2 } from 'lucide-react'

import { api, ErrorApi } from '../api/client'
import { validarFoto } from '../validaciones'
import Boton from './ui/Boton'
import Campo from './ui/Campo'
import ErrorAlerta from './ui/ErrorAlerta'
import Tarjeta from './ui/Tarjeta'

const CAMPOS_MASIVOS = [
  {
    campo: 'color',
    etiqueta: 'Color',
    descripcion: 'Sobrescribe el color en todos los ejemplares.',
    placeholder: 'Ej. Negro, Gris espacial',
  },
  {
    campo: 'ubicacion',
    etiqueta: 'Estante o ubicación',
    descripcion: 'Mueve todos los ejemplares al mismo estante o gabinete.',
    placeholder: 'Ej. Estante B-3, Laboratorio 2',
  },
  {
    campo: 'observaciones',
    etiqueta: 'Observaciones',
    descripcion: 'Aplica una nota común a todos los ejemplares.',
    placeholder: 'Ej. Incluye funda protectora y cable de carga',
  },
]

const OPCIONES_ESTADO_MANUAL = [
  { valor: 'disponible', etiqueta: 'Disponible' },
  { valor: 'en_mantenimiento', etiqueta: 'En mantenimiento' },
]

const ETIQUETAS_ESTADO_BLOQUEADO = {
  prestado: 'Prestado',
  reservado: 'Reservado',
}

const ESTILOS_ESTADO = {
  disponible: {
    fondo: 'bg-marca-100 text-marca-800 dark:bg-marca-500/15 dark:text-marca-300',
    punto: 'bg-marca-600 dark:bg-marca-400',
    etiqueta: 'Disponible',
  },
  reservado: {
    fondo: 'bg-amber-100 text-amber-900 dark:bg-amber-500/15 dark:text-amber-300',
    punto: 'bg-amber-600 dark:bg-amber-400',
    etiqueta: 'Reservado',
  },
  prestado: {
    fondo: 'bg-acento-100 text-acento-800 dark:bg-acento-500/15 dark:text-acento-300',
    punto: 'bg-acento-600 dark:bg-acento-400',
    etiqueta: 'Prestado',
  },
  en_mantenimiento: {
    fondo: 'bg-rose-100 text-rose-800 dark:bg-rose-500/15 dark:text-rose-300',
    punto: 'bg-rose-600 dark:bg-rose-400',
    etiqueta: 'En mantenimiento',
  },
}

function crearDatosInstancia(instancia) {
  return {
    codigo_ejemplar: instancia?.codigo_ejemplar || '',
    numero_serie: instancia?.numero_serie || '',
    estado: instancia?.estado || 'disponible',
    color: instancia?.color || '',
    ubicacion: instancia?.ubicacion || '',
    observaciones: instancia?.observaciones || '',
  }
}

function crearMensajeError(error) {
  if (error instanceof ErrorApi && error.datos) {
    return Object.values(error.datos).flat().join(' ')
  }
  return 'No se pudo guardar el cambio. Inténtalo de nuevo.'
}

function EditorInstanciasMaterial({ material, alcance, onCambiarAlcance, onGuardado, onCancelar }) {
  const instancias = material.instancias || []
  const [instanciaId, setInstanciaId] = useState(instancias[0]?.id || '')
  const instancia = instancias.find((fila) => fila.id === instanciaId)
  const [datos, setDatos] = useState(() => crearDatosInstancia(instancia))
  const [foto, setFoto] = useState(null)
  const [vistaPrevia, setVistaPrevia] = useState('')
  const [quitarFoto, setQuitarFoto] = useState(false)
  const [errorFoto, setErrorFoto] = useState('')
  const [valoresMasivos, setValoresMasivos] = useState({
    color: '',
    ubicacion: '',
    observaciones: '',
  })
  const [camposMasivos, setCamposMasivos] = useState({})
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)
  const enviandoRef = useRef(false)
  const urlPreviaRef = useRef('')

  useEffect(() => {
    setDatos(crearDatosInstancia(instancia))
    setFoto(null)
    setVistaPrevia('')
    setQuitarFoto(false)
    setErrorFoto('')
    setError('')
    if (urlPreviaRef.current) {
      URL.revokeObjectURL(urlPreviaRef.current)
      urlPreviaRef.current = ''
    }
  }, [instancia?.id])

  useEffect(() => () => {
    if (urlPreviaRef.current) URL.revokeObjectURL(urlPreviaRef.current)
  }, [])

  function manejarFoto(evento) {
    const archivo = evento.target.files?.[0] || null
    if (urlPreviaRef.current) URL.revokeObjectURL(urlPreviaRef.current)
    urlPreviaRef.current = archivo ? URL.createObjectURL(archivo) : ''
    setFoto(archivo)
    setVistaPrevia(urlPreviaRef.current)
    setQuitarFoto(false)
    const mensajeFoto = validarFoto(archivo) || ''
    setErrorFoto(mensajeFoto)
    if (mensajeFoto) setError('')
  }

  function quitarFotoActual() {
    if (urlPreviaRef.current) URL.revokeObjectURL(urlPreviaRef.current)
    urlPreviaRef.current = ''
    setFoto(null)
    setVistaPrevia('')
    setQuitarFoto(true)
    setErrorFoto('')
  }

  async function guardarInstancia(evento) {
    evento.preventDefault()
    if (enviandoRef.current || !instancia) return

    const mensajeFoto = validarFoto(foto)
    if (mensajeFoto) {
      setErrorFoto(mensajeFoto)
      return
    }

    enviandoRef.current = true
    setEnviando(true)
    setError('')
    setErrorFoto('')
    try {
      const campos = { ...datos }
      if (['prestado', 'reservado'].includes(instancia.estado)) {
        delete campos.estado
      }
      if (foto) {
        const formulario = new FormData()
        Object.entries(campos).forEach(([campo, valor]) => formulario.append(campo, valor))
        formulario.append('foto', foto)
        await api.patch(`/instancias/${instancia.id}/`, formulario)
      } else {
        if (quitarFoto) campos.foto = null
        await api.patch(`/instancias/${instancia.id}/`, campos)
      }
      onGuardado()
    } catch (errorApi) {
      setError(crearMensajeError(errorApi))
    } finally {
      enviandoRef.current = false
      setEnviando(false)
    }
  }

  async function aplicarATodas(evento) {
    evento.preventDefault()
    if (enviandoRef.current) return

    const campos = Object.fromEntries(
      CAMPOS_MASIVOS
        .filter(({ campo }) => camposMasivos[campo])
        .map(({ campo }) => [campo, valoresMasivos[campo]]),
    )
    if (!Object.keys(campos).length) {
      setError('Marca al menos un campo que quieras aplicar a todos los ejemplares.')
      return
    }

    enviandoRef.current = true
    setEnviando(true)
    setError('')
    try {
      const resultados = await Promise.allSettled(
        instancias.map((fila) => api.patch(`/instancias/${fila.id}/`, campos)),
      )
      const fallidos = resultados.filter((resultado) => resultado.status === 'rejected').length
      if (fallidos) {
        setError(`No se pudieron actualizar ${fallidos} de ${instancias.length} ejemplares. Revisa la ficha y vuelve a intentarlo.`)
        return
      }
      onGuardado()
    } catch (errorApi) {
      setError(crearMensajeError(errorApi))
    } finally {
      enviandoRef.current = false
      setEnviando(false)
    }
  }

  const esMasivo = alcance === 'todas'
  const estadoBloqueado = ['prestado', 'reservado'].includes(instancia?.estado)
  const opcionesEstadoInstancia = estadoBloqueado
    ? [
      {
        valor: instancia.estado,
        etiqueta: instancia.estado_display || ETIQUETAS_ESTADO_BLOQUEADO[instancia.estado] || instancia.estado,
      },
    ]
    : OPCIONES_ESTADO_MANUAL
  const codigoMaterial = material.codigo_material || material.codigo_inventario || ''
  const estiloEstadoActual = ESTILOS_ESTADO[instancia?.estado] || {
    fondo: 'bg-superficie-alta text-texto',
    punto: 'bg-texto-suave',
    etiqueta: instancia?.estado_display || instancia?.estado || '—',
  }
  const camposSeleccionados = CAMPOS_MASIVOS.filter(({ campo }) => camposMasivos[campo]).length
  const fotoVisible = vistaPrevia || (!quitarFoto ? instancia?.foto : '')

  return (
    <section className="space-y-5">
      <header className="rounded-2xl border border-borde bg-gradient-to-r from-superficie via-superficie to-acento-50 p-5 shadow-sm sm:p-6 dark:to-superficie-alta">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-3.5">
            <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-acento-600/15 text-acento-700 dark:bg-acento-500/15 dark:text-acento-300">
              {esMasivo
                ? <Layers aria-hidden="true" className="size-5" />
                : <Package aria-hidden="true" className="size-5" />}
            </span>
            <div className="min-w-0">
              <p className="text-xs font-bold uppercase tracking-wider text-acento-700 dark:text-acento-300">
                {esMasivo ? 'Edición masiva' : 'Edición individual'}
              </p>
              <h3 className="mt-0.5 text-xl font-bold text-texto">
                {esMasivo ? `Aplicar campos a todos: ${material.nombre}` : `Editar ejemplar: ${material.nombre}`}
              </h3>
              <p className="mt-1 text-sm text-texto-suave">
                {esMasivo
                  ? 'Activa solo los campos que quieres sobrescribir; los demás datos individuales se conservarán.'
                  : 'Selecciona un ejemplar y actualiza únicamente sus datos individuales.'}
              </p>
              <div className="mt-2.5 flex flex-wrap items-center gap-2 text-xs">
                {codigoMaterial && (
                  <span className="inline-flex items-center rounded-md border border-borde bg-fondo px-2.5 py-0.5 font-mono font-semibold text-texto-suave">
                    {codigoMaterial}
                  </span>
                )}
                <span className="inline-flex items-center rounded-full bg-superficie-alta px-2.5 py-0.5 font-semibold text-texto">
                  {instancias.length} ejemplar{instancias.length === 1 ? '' : 'es'}
                </span>
                {!esMasivo && (
                  <span className="text-texto-suave">
                    <span className="text-error" aria-hidden="true">*</span> Campos obligatorios.
                  </span>
                )}
              </div>
            </div>
          </div>
          <div className="shrink-0">
            <Boton tipo="button" variante="secundario" icono={ArrowLeft} onClick={onCambiarAlcance}>
              Cambiar alcance
            </Boton>
          </div>
        </div>
      </header>

      {error && <ErrorAlerta mensaje={error} />}

      <Tarjeta className="p-5 sm:p-6">
        {!instancias.length ? (
          <div className="grid gap-4">
            <p className="text-sm text-texto-suave">Este material no tiene ejemplares registrados.</p>
            <div>
              <Boton tipo="button" variante="secundario" onClick={onCancelar}>Cancelar</Boton>
            </div>
          </div>
        ) : esMasivo ? (
          <form onSubmit={aplicarATodas} className="space-y-5">
            {instancias.length === 1 && (
              <p className="rounded-xl border border-borde bg-fondo/50 px-3.5 py-2.5 text-xs text-texto-suave">
                Este material solo tiene 1 ejemplar registrado. Puedes continuar aquí o editarlo con todos sus campos desde <strong>Elegir un ejemplar</strong>.
              </p>
            )}

            <div className="grid gap-3">
              {CAMPOS_MASIVOS.map(({ campo, etiqueta, descripcion, placeholder }) => {
                const activo = Boolean(camposMasivos[campo])
                return (
                  <div
                    key={campo}
                    className={`rounded-xl border p-4 transition-colors ${
                      activo
                        ? 'border-marca-500/60 bg-marca-500/5'
                        : 'border-borde bg-fondo/40'
                    }`}
                  >
                    <label className="flex cursor-pointer items-start gap-3">
                      <input
                        type="checkbox"
                        checked={activo}
                        onChange={(evento) => {
                          const marcado = evento.target.checked
                          setCamposMasivos((actuales) => ({
                            ...actuales,
                            [campo]: marcado,
                          }))
                          if (marcado) setError('')
                        }}
                        className="mt-0.5 size-4 shrink-0 cursor-pointer rounded border-borde accent-marca-600"
                      />
                      <span className="block">
                        <span className="block text-sm font-semibold text-texto">
                          Actualizar {etiqueta.toLowerCase()}
                        </span>
                        <span className="mt-0.5 block text-xs text-texto-suave">
                          {activo ? descripcion : 'Sin cambios · conservará el valor actual de cada ejemplar.'}
                        </span>
                      </span>
                    </label>

                    {activo && (
                      <div className="mt-3 border-t border-borde/60 pt-3 pl-7">
                        <Campo
                          etiqueta={`Nuevo valor para ${etiqueta.toLowerCase()}`}
                          tipo={campo === 'observaciones' ? 'area' : 'text'}
                          rows={campo === 'observaciones' ? 2 : undefined}
                          valor={valoresMasivos[campo]}
                          placeholder={placeholder}
                          ayuda="Si lo dejas vacío, este campo se limpiará en todos los ejemplares."
                          onCambio={(evento) => setValoresMasivos((actuales) => ({
                            ...actuales,
                            [campo]: evento.target.value,
                          }))}
                          maxLength={campo === 'ubicacion' ? 100 : campo === 'color' ? 30 : undefined}
                        />
                      </div>
                    )}
                  </div>
                )
              })}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-borde pt-5">
              <p className="text-xs text-texto-suave" role="status" aria-live="polite">
                {camposSeleccionados > 0
                  ? `${camposSeleccionados} campo${camposSeleccionados === 1 ? '' : 's'} por aplicar a ${instancias.length} ejemplar${instancias.length === 1 ? '' : 'es'}.`
                  : 'Marca al menos un campo para habilitar la actualización masiva.'}
              </p>
              <div className="flex flex-wrap gap-3">
                <Boton tipo="button" variante="secundario" onClick={onCancelar} deshabilitado={enviando}>
                  Cancelar
                </Boton>
                <Boton tipo="submit" cargando={enviando} deshabilitado={enviando}>
                  Aplicar a {instancias.length} ejemplar{instancias.length === 1 ? '' : 'es'}
                </Boton>
              </div>
            </div>
          </form>
        ) : (
          <form onSubmit={guardarInstancia} className="space-y-5">
            <div className="rounded-xl border border-borde bg-superficie-alta/35 p-4">
              <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
                <label className="grid gap-1.5 text-sm font-semibold text-texto">
                  Ejemplar a editar
                  <select
                    value={instanciaId}
                    onChange={(evento) => setInstanciaId(evento.target.value)}
                    className="w-full rounded-lg border border-borde bg-white px-3 py-2 text-sm font-normal text-texto focus:outline-acento-600 dark:bg-superficie"
                  >
                    {instancias.map((fila) => (
                      <option
                        key={fila.id}
                        value={fila.id}
                        className="bg-white text-texto dark:bg-superficie"
                      >
                        {fila.codigo_ejemplar} — {fila.numero_serie || 'Sin N° de serie'} — {fila.estado_display || fila.estado}
                      </option>
                    ))}
                  </select>
                </label>

                {instancia && (
                  <div className="flex flex-wrap items-center gap-2 sm:pb-0.5">
                    <span
                      title="El código patrimonial del ejemplar es inmutable"
                      className="inline-flex items-center gap-1.5 rounded-md border border-borde bg-fondo px-2.5 py-1.5 font-mono text-xs font-semibold text-texto-suave"
                    >
                      <Lock aria-hidden="true" className="size-3.5 opacity-75" />
                      {instancia.codigo_ejemplar}
                    </span>
                    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${estiloEstadoActual.fondo}`}>
                      <span aria-hidden="true" className={`size-1.5 rounded-full ${estiloEstadoActual.punto}`} />
                      {instancia.estado_display || estiloEstadoActual.etiqueta}
                    </span>
                  </div>
                )}
              </div>
            </div>

            <div className="grid items-start gap-4 sm:grid-cols-2">
              <Campo
                etiqueta="Estado"
                opciones={opcionesEstadoInstancia}
                valor={datos.estado}
                deshabilitado={estadoBloqueado}
                controlClassName={estadoBloqueado ? 'cursor-not-allowed opacity-70' : ''}
                requerido={!estadoBloqueado}
                ayuda={
                  estadoBloqueado
                    ? 'Ejemplar Prestado o Reservado: debe seguir su devolución o gestión de reserva para volver a Disponible.'
                    : ''
                }
                onCambio={(evento) => setDatos((actuales) => ({ ...actuales, estado: evento.target.value }))}
              />
              <Campo
                etiqueta="Número de serie (opcional)"
                valor={datos.numero_serie}
                maxLength={80}
                onCambio={(evento) => setDatos((actuales) => ({ ...actuales, numero_serie: evento.target.value }))}
              />
              <Campo
                etiqueta="Color del ejemplar (opcional)"
                valor={datos.color}
                maxLength={30}
                onCambio={(evento) => setDatos((actuales) => ({ ...actuales, color: evento.target.value }))}
              />
              <Campo
                etiqueta="Estante o ubicación (opcional)"
                valor={datos.ubicacion}
                maxLength={100}
                onCambio={(evento) => setDatos((actuales) => ({ ...actuales, ubicacion: evento.target.value }))}
              />
              <Campo
                etiqueta="Observaciones (opcional)"
                tipo="area"
                rows={2}
                valor={datos.observaciones}
                onCambio={(evento) => setDatos((actuales) => ({ ...actuales, observaciones: evento.target.value }))}
                className="sm:col-span-2"
              />
            </div>

            <div className="flex flex-col gap-4 rounded-xl border border-dashed border-borde bg-fondo/40 p-4 sm:flex-row sm:items-center">
              {fotoVisible ? (
                <img
                  className="size-24 shrink-0 rounded-xl border border-borde object-cover shadow-xs"
                  src={fotoVisible}
                  alt={`Foto de ${instancia?.codigo_ejemplar}`}
                />
              ) : (
                <span className="flex size-24 shrink-0 flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-borde bg-superficie text-xs text-texto-suave">
                  <ImageIcon aria-hidden="true" className="size-5 opacity-60" />
                  Sin foto
                </span>
              )}
              <div className="min-w-0 flex-1 space-y-2">
                <div>
                  <span className="block text-sm font-semibold text-texto">
                    Foto de este ejemplar (opcional)
                  </span>
                  {errorFoto ? (
                    <p className="mt-0.5 text-xs text-error">{errorFoto}</p>
                  ) : (
                    <p className="mt-0.5 text-xs text-texto-suave">
                      Formatos JPG, PNG o WEBP, tamaño máximo 4 MB.
                    </p>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    onChange={manejarFoto}
                    className="block max-w-full cursor-pointer text-sm text-texto-suave file:mr-3 file:cursor-pointer file:rounded-lg file:border file:border-borde file:bg-superficie-alta file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-texto file:transition-colors hover:file:bg-borde/40"
                  />
                  {!quitarFoto && instancia?.foto && !foto && (
                    <Boton
                      tipo="button"
                      variante="peligro-secundario"
                      tamanio="pequeno"
                      icono={Trash2}
                      onClick={quitarFotoActual}
                    >
                      Quitar foto actual
                    </Boton>
                  )}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-3 border-t border-borde pt-5">
              <Boton tipo="button" variante="secundario" onClick={onCancelar} deshabilitado={enviando}>
                Cancelar
              </Boton>
              <Boton tipo="submit" cargando={enviando} deshabilitado={enviando}>
                Guardar ejemplar
              </Boton>
            </div>
          </form>
        )}
      </Tarjeta>
    </section>
  )
}

export default EditorInstanciasMaterial
