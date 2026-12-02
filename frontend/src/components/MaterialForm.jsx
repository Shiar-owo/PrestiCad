import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowUpRight,
  Award,
  FileText,
  Image as ImageIcon,
  Layers,
  Package,
  PackagePlus,
  ShieldCheck,
  SlidersHorizontal,
} from 'lucide-react'

import { api, ErrorApi } from '../api/client'
import {
  validarCodigoMaterial,
  validarFoto,
  validarNombre,
  validarPuntosReputacion,
} from '../validaciones'
import {
  ETIQUETAS_ESTADO,
  ETIQUETAS_TIER,
  OPCIONES_TIER,
  OPCIONES_TIPO,
  UMBRAL_PRECIO_ALTO_VALOR,
  UMBRAL_PRECIO_TIER_RESTRINGIDO,
} from '../constantes/catalogo'
import {
  DURACION_MAXIMA_MATERIAL_MINUTOS,
  DURACION_MAXIMA_PRESTAMO_DIAS,
  DURACION_MINIMA_MATERIAL_MINUTOS,
  TIEMPO_MAXIMO_DEFAULT_POR_TIER,
  calcularMinutosDuracionPersonalizada,
  limitarValorCampoDuracion,
} from '../constantes/checklistPrestamo'
import {
  MAXIMO_EJEMPLARES_REGISTRO,
  codigoEjemplarPorDefecto,
  construirCuerpoRegistroMaterial,
  crearEjemplares,
  ejemplosCodigosEjemplares,
  mapearErroresPorFila,
  redimensionarEjemplares,
  validarCodigosDuplicados,
  validarFotosEjemplares,
} from '../inventario/registroMaterial'
import {
  validarCostoMaterial,
  validarCostosMaterial,
} from '../inventario/validacionCostosMaterial'
import {
  CAMPOS_PUNTOS_REPUTACION,
  RANGOS_PRECIO_PUNTOS,
  calcularPuntosSugeridosPorPrecio,
  coincidenPuntosConSugerencia,
  formatearRangoPrecio,
  obtenerRangoPrecio,
} from '../inventario/puntosPorPrecio'
import {
  requiereConfirmacionTier,
  tierSugeridoPorPrecio,
} from '../inventario/tierPorPrecio'
import Campo from './ui/Campo'
import Boton from './ui/Boton'
import Tarjeta from './ui/Tarjeta'
import ErrorAlerta from './ui/ErrorAlerta'
import AgregarEjemplaresMaterial from './AgregarEjemplaresMaterial'
import EditorInstanciasMaterial from './EditorInstanciasMaterial'

// Parámetros de reputación en puntos: se sugieren a partir del rango de precio
// del material (PRTCAD-233) y siguen siendo editables manualmente (HU04 criterio 3).
const CAMPOS_PUNTOS = [
  { campo: 'bonificacion_tiempo', etiqueta: 'Bonificación por tiempo' },
  { campo: 'deduccion_tardanza', etiqueta: 'Deducción por tardanza' },
  { campo: 'deduccion_dano_parcial', etiqueta: 'Deducción por daño parcial' },
  { campo: 'deduccion_dano_total', etiqueta: 'Deducción por daño total' },
]

const OPCIONES_ESTADO_INICIAL_EJEMPLAR = [
  { valor: 'disponible', etiqueta: 'Disponible' },
]

const ETIQUETAS_CAMPOS_ERROR = {
  nombre: 'Nombre',
  codigo_material: 'Código de Material',
  codigo_ejemplar: 'Código de Ejemplar',
  tipo: 'Tipo',
  stock: 'Stock',
  estado: 'Estado',
  estado_inicial_ejemplares: 'Estado',
  tiempo_maximo_prestamo: 'Tiempo máximo de préstamo',
  costo_reparacion: 'Costo de reparación',
  costo_reposicion: 'Costo de reposición',
  foto: 'Foto',
  formulario: 'Registro',
}

function convertirErroresALista(error) {
  if (Array.isArray(error)) return error.flatMap(convertirErroresALista)
  if (error && typeof error === 'object') {
    return Object.values(error).flatMap(convertirErroresALista)
  }
  return [String(error)]
}

const DATOS_INICIALES = {
  nombre: '',
  descripcion: '',
  codigo_material: '',
  tipo: 'equipo',
  stock: 1,
  modo: 'unico',
  precio: '',
  marca: '',
  modelo: '',
  numero_serie: '',
  color: '',
  ubicacion: '',
  observaciones: '',
  foto: null,
  vistaPreviaFoto: '',
  tier_minimo_requerido: 'estandar',
  tiempo_maximo_dias: '1',
  tiempo_maximo_horas: '0',
  tiempo_maximo_minutos: '0',
  tiempo_maximo_personalizado: false,
  bonificacion_tiempo: '15',
  deduccion_tardanza: '10',
  deduccion_dano_parcial: '30',
  deduccion_dano_total: '60',
  estado_inicial_ejemplares: 'disponible',
  costo_reparacion: '',
  costo_reposicion: '',
  estado: 'disponible',
}

export function obtenerInstanciasElegiblesEstadoGeneral(material) {
  if (!Array.isArray(material?.instancias)) return []
  return material.instancias.filter((inst) => ['disponible', 'en_mantenimiento'].includes(inst.estado))
}

export function puedeCambiarEstadoGeneral(material) {
  return obtenerInstanciasElegiblesEstadoGeneral(material).length > 0
}

export function obtenerEstadoGeneralInicial(material) {
  if (!material) return 'disponible'
  const instancias = Array.isArray(material.instancias) ? material.instancias : []
  const estadosElegibles = new Set(
    instancias
      .filter((inst) => ['disponible', 'en_mantenimiento'].includes(inst.estado))
      .map((inst) => inst.estado),
  )
  if (estadosElegibles.size > 1) {
    return ''
  }
  if (estadosElegibles.size === 0) {
    return material.estado || 'disponible'
  }
  if (estadosElegibles.has('en_mantenimiento') || material.estado === 'en_mantenimiento') {
    return 'en_mantenimiento'
  }
  return 'disponible'
}

function crearDatosIniciales(material) {
  const tierInicial = material?.tier_minimo_requerido || 'estandar'
  const defaultTier =
    TIEMPO_MAXIMO_DEFAULT_POR_TIER[tierInicial] || TIEMPO_MAXIMO_DEFAULT_POR_TIER.estandar
  const minutosIniciales = Math.min(
    Number(material?.tiempo_maximo_prestamo || defaultTier.minutos),
    DURACION_MAXIMA_MATERIAL_MINUTOS,
  )
  return {
    ...DATOS_INICIALES,
    ...Object.fromEntries(
      Object.entries(DATOS_INICIALES).map(([campo, inicial]) => [campo, material?.[campo] ?? inicial]),
    ),
    tiempo_maximo_dias: String(Math.floor(minutosIniciales / 1440)),
    tiempo_maximo_horas: String(Math.floor((minutosIniciales % 1440) / 60)),
    tiempo_maximo_minutos: String(minutosIniciales % 60),
    tiempo_maximo_personalizado: Boolean(material?.tiempo_maximo_prestamo),
    estado: obtenerEstadoGeneralInicial(material),
    modo: 'unico',
    foto: null,
    vistaPreviaFoto: material?.foto || '',
  }
}

function validar(datos) {
  const errores = {}

  if (datos.precio === '' || datos.precio === null || datos.precio === undefined) {
    errores.precio = 'El precio es obligatorio.'
  } else if (!Number.isFinite(Number(datos.precio))) {
    errores.precio = 'Ingresa un precio válido.'
  } else if (Number(datos.precio) < 0) {
    errores.precio = 'El precio no puede ser negativo.'
  }

  const errorNombre = validarNombre(datos.nombre)
  if (errorNombre) {
    errores.nombre = errorNombre
  }

  const errorCodigo = validarCodigoMaterial(datos.codigo_material)
  if (errorCodigo) {
    errores.codigo_material = errorCodigo
  }

  {
    const minutos = calcularMinutosDuracionPersonalizada(
      datos.tiempo_maximo_dias,
      datos.tiempo_maximo_horas,
      datos.tiempo_maximo_minutos,
    )
    if (
      !Number.isInteger(minutos)
      || minutos < DURACION_MINIMA_MATERIAL_MINUTOS
      || minutos > DURACION_MAXIMA_MATERIAL_MINUTOS
    ) {
      errores.tiempo_maximo_prestamo =
        `El tiempo máximo de préstamo del material debe estar entre 1 hora (60 minutos) y ${DURACION_MAXIMA_PRESTAMO_DIAS} días (${DURACION_MAXIMA_MATERIAL_MINUTOS} minutos).`
    }
  }

  for (const { campo } of CAMPOS_PUNTOS) {
    const error = validarPuntosReputacion(datos[campo])
    if (error) {
      errores[campo] = error
    }
  }

  Object.assign(errores, validarCostosMaterial(datos))

  const errorFoto = validarFoto(datos.foto)
  if (errorFoto) {
    errores.foto = errorFoto
  }

  return errores
}

function EncabezadoSeccion({ children, subtitulo = '', icono: Icono = null }) {
  return (
    <div className="border-b border-borde pb-2.5">
      <h4 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-acento-700 dark:text-acento-300">
        {Icono && <Icono aria-hidden="true" className="size-4 shrink-0" />}
        <span>{children}</span>
      </h4>
      {subtitulo && <p className="mt-1 text-xs text-texto-suave">{subtitulo}</p>}
    </div>
  )
}

function MaterialForm({ material, onGuardado, onCancelar }) {
  const esEdicion = Boolean(material)
  const instanciasMaterial = Array.isArray(material?.instancias) ? material.instancias : []
  const instanciasBloqueadas = instanciasMaterial.filter((inst) =>
    ['prestado', 'reservado'].includes(inst.estado),
  )
  const instanciasModificables = obtenerInstanciasElegiblesEstadoGeneral(material)
  const estadoGeneralBloqueado = esEdicion && !puedeCambiarEstadoGeneral(material)
  const [alcanceEdicion, setAlcanceEdicion] = useState(null)
  const contadorIds = useRef(0)
  const urlsTemporales = useRef(new Set())
  const enviandoRef = useRef(false)
  const [datos, setDatos] = useState(() => crearDatosIniciales(material))
  const [reposicionVinculadaAlPrecio, setReposicionVinculadaAlPrecio] = useState(() =>
    !material || material.costo_reposicion == null || Number(material.costo_reposicion) === Number(material.precio),
  )
  const [puntosVinculadosAlPrecio, setPuntosVinculadosAlPrecio] = useState(() => {
    if (!material) return true
    const sugerenciaInicial = calcularPuntosSugeridosPorPrecio(material.precio)
    return coincidenPuntosConSugerencia(material, sugerenciaInicial)
  })
  const [ejemplares, setEjemplares] = useState(() =>
    material ? [] : crearEjemplares(1, () => `ejemplar-${++contadorIds.current}`),
  )
  const [cantidadEjemplares, setCantidadEjemplares] = useState('1')
  const [errores, setErrores] = useState({})
  const [erroresFilas, setErroresFilas] = useState({})
  const [enviando, setEnviando] = useState(false)
  const [mensajeExito, setMensajeExito] = useState('')
  const [mostrarErroresEmergente, setMostrarErroresEmergente] = useState(false)
  const [estadoGeneralModificado, setEstadoGeneralModificado] = useState(false)
  const [estadoPendienteConfirmacion, setEstadoPendienteConfirmacion] = useState(null)
  const [tierPendienteConfirmacion, setTierPendienteConfirmacion] = useState(null)

  useEffect(() => () => {
    urlsTemporales.current.forEach((url) => URL.revokeObjectURL(url))
    urlsTemporales.current.clear()
  }, [])

  function crearVistaPrevia(archivo) {
    const url = URL.createObjectURL(archivo)
    urlsTemporales.current.add(url)
    return url
  }

  function liberarVistaPrevia(url) {
    if (url && urlsTemporales.current.has(url)) {
      URL.revokeObjectURL(url)
      urlsTemporales.current.delete(url)
    }
  }

  function liberarVistasDeFilas(filas) {
    filas.forEach((fila) => liberarVistaPrevia(fila.vistaPrevia))
  }

  function redimensionarFilas(cantidad, modo = datos.modo) {
    const filasRedimensionadas = redimensionarEjemplares(
      ejemplares,
      cantidad,
      () => `ejemplar-${++contadorIds.current}`,
    )
    const siguiente = modo === 'detalle'
      ? filasRedimensionadas.map((fila, indice) => ({
        ...fila,
        codigo_ejemplar: fila.codigo_ejemplar || codigoEjemplarPorDefecto(datos.codigo_material, indice),
        color: fila.color || datos.color,
      }))
      : filasRedimensionadas
    const idsConservados = new Set(siguiente.map((fila) => fila.id))
    liberarVistasDeFilas(ejemplares.filter((fila) => !idsConservados.has(fila.id)))
    setEjemplares(siguiente)
    setErroresFilas({})
    return siguiente
  }

  function cambiarModo(modo) {
    const cantidad = modo === 'unico' ? 1 : Math.max(ejemplares.length, 2)
    redimensionarFilas(cantidad, modo)
    setCantidadEjemplares(String(cantidad))
    setErrores((previos) => ({ ...previos, stock: '' }))
    actualizar('modo', modo)
  }

  function cambiarCantidadEjemplares(valor) {
    setCantidadEjemplares(valor)
    const cantidad = Number(valor)
    const cantidadValida = valor !== ''
      && Number.isInteger(cantidad)
      && cantidad >= 2
      && cantidad <= MAXIMO_EJEMPLARES_REGISTRO

    setErrores((previos) => ({
      ...previos,
      stock: cantidadValida
        ? ''
        : `El stock debe ser un número entero entre 2 y ${MAXIMO_EJEMPLARES_REGISTRO}.`,
    }))

    if (cantidadValida) redimensionarFilas(cantidad)
  }

  const rangoPrecioActual = obtenerRangoPrecio(datos.precio)
  const tierSugeridoActual = tierSugeridoPorPrecio(datos.precio)
  const puntosSugeridosActuales = calcularPuntosSugeridosPorPrecio(datos.precio)
  const puntosCoincidenConPrecio = coincidenPuntosConSugerencia(datos, puntosSugeridosActuales)

  function aplicarPuntosSugeridos() {
    if (!puntosSugeridosActuales) return
    setDatos((previos) => ({
      ...previos,
      ...puntosSugeridosActuales,
    }))
    setErrores((previos) => ({
      ...previos,
      bonificacion_tiempo: '',
      deduccion_tardanza: '',
      deduccion_dano_parcial: '',
      deduccion_dano_total: '',
    }))
    setPuntosVinculadosAlPrecio(true)
  }

  function aplicarTier(valor) {
    setDatos((previos) => {
      const defaultTiempoTier =
        TIEMPO_MAXIMO_DEFAULT_POR_TIER[valor] || TIEMPO_MAXIMO_DEFAULT_POR_TIER.estandar
      return {
        ...previos,
        tier_minimo_requerido: valor,
        ...(!previos.tiempo_maximo_personalizado
          ? {
            tiempo_maximo_dias: String(Math.floor(defaultTiempoTier.minutos / 1440)),
            tiempo_maximo_horas: String(Math.floor((defaultTiempoTier.minutos % 1440) / 60)),
            tiempo_maximo_minutos: String(defaultTiempoTier.minutos % 60),
            tiempo_maximo_personalizado: false,
          }
          : {}),
      }
    })
  }

  function actualizar(campo, valor) {
    if (campo === 'precio') {
      const tierAutomatico = tierSugeridoPorPrecio(valor) || datos.tier_minimo_requerido
      setTierPendienteConfirmacion(null)
      const sugeridosPrecio = calcularPuntosSugeridosPorPrecio(valor)
      if (reposicionVinculadaAlPrecio) {
        setErrores((previos) => ({
          ...previos,
          costo_reposicion: validarCostoMaterial(valor),
        }))
      }
      setDatos((previos) => {
        const cambioTier = tierAutomatico !== previos.tier_minimo_requerido
        const defaultTiempoTier =
          TIEMPO_MAXIMO_DEFAULT_POR_TIER[tierAutomatico] || TIEMPO_MAXIMO_DEFAULT_POR_TIER.estandar
        return {
          ...previos,
          precio: valor,
          tier_minimo_requerido: tierAutomatico,
          ...(puntosVinculadosAlPrecio && sugeridosPrecio ? sugeridosPrecio : {}),
          ...(cambioTier && !previos.tiempo_maximo_personalizado
            ? {
              tiempo_maximo_dias: String(Math.floor(defaultTiempoTier.minutos / 1440)),
              tiempo_maximo_horas: String(Math.floor((defaultTiempoTier.minutos % 1440) / 60)),
              tiempo_maximo_minutos: String(defaultTiempoTier.minutos % 60),
              tiempo_maximo_personalizado: false,
            }
            : {}),
          ...(reposicionVinculadaAlPrecio ? { costo_reposicion: valor } : {}),
        }
      })
      return
    }
    if (CAMPOS_PUNTOS_REPUTACION.includes(campo)) {
      setPuntosVinculadosAlPrecio(false)
    }
    if (campo === 'costo_reposicion') {
      setReposicionVinculadaAlPrecio(false)
    }
    if (campo === 'costo_reparacion' || campo === 'costo_reposicion') {
      setErrores((previos) => ({
        ...previos,
        [campo]: validarCostoMaterial(valor),
      }))
    }
    if (campo === 'tier_minimo_requerido') {
      if (requiereConfirmacionTier(datos.precio, valor)) {
        setTierPendienteConfirmacion(valor)
        return
      }
      aplicarTier(valor)
      return
    }
    if (!esEdicion && datos.modo === 'detalle' && campo === 'estado') {
      setEjemplares(ejemplares.map((fila) => ({ ...fila, estado: valor })))
    }
    if (!esEdicion && datos.modo === 'detalle' && ['codigo_material', 'color'].includes(campo)) {
      setEjemplares(ejemplares.map((fila, indice) => {
        if (campo === 'codigo_material') {
          const codigoAnterior = codigoEjemplarPorDefecto(datos.codigo_material, indice)
          if (!fila.codigo_ejemplar || fila.codigo_ejemplar === codigoAnterior) {
            return { ...fila, codigo_ejemplar: codigoEjemplarPorDefecto(valor, indice) }
          }
        }
        if (campo === 'color' && (!fila.color || fila.color === datos.color)) {
          return { ...fila, color: valor }
        }
        return fila
      }))
    }
    setDatos((previos) => {
      const siguientes = { ...previos, [campo]: valor }
      if (campo === 'tiempo_maximo_dias' || campo === 'tiempo_maximo_horas' || campo === 'tiempo_maximo_minutos') {
        siguientes.tiempo_maximo_personalizado = true
      }
      return siguientes
    })
  }

  function actualizarFila(indice, campo, valor) {
    if (!esEdicion && datos.modo === 'detalle' && campo === 'estado') {
      const filasActualizadas = ejemplares.map((fila, posicion) =>
        posicion === indice ? { ...fila, estado: valor } : fila,
      )
      setEjemplares(filasActualizadas)
      if (filasActualizadas.length > 0) {
        const todasDisponibles = filasActualizadas.every((fila) => fila.estado === 'disponible')
        const todasEnMantenimiento = filasActualizadas.every((fila) => fila.estado === 'en_mantenimiento')
        if (todasDisponibles || todasEnMantenimiento) {
          setDatos((previos) => ({
            ...previos,
            estado: todasEnMantenimiento ? 'en_mantenimiento' : 'disponible',
          }))
        }
      }
      return
    }
    const filasActualizadas = ejemplares.map((fila, posicion) =>
      posicion === indice ? { ...fila, [campo]: valor } : fila,
    )
    setEjemplares(filasActualizadas)
  }

  function manejarArchivoFoto(evento) {
    const archivo = evento.target.files?.[0] || null
    liberarVistaPrevia(datos.vistaPreviaFoto)
    actualizar('foto', archivo)
    actualizar('vistaPreviaFoto', archivo ? crearVistaPrevia(archivo) : material?.foto || '')
    setErrores((previos) => ({ ...previos, foto: validarFoto(archivo) }))
  }

  function manejarFotoEjemplar(indice, evento) {
    const archivo = evento.target.files?.[0] || null
    const fila = ejemplares[indice]
    liberarVistaPrevia(fila?.vistaPrevia)
    const vistaPrevia = archivo ? crearVistaPrevia(archivo) : ''
    setEjemplares(ejemplares.map((actual, posicion) =>
      posicion === indice ? { ...actual, foto: archivo, vistaPrevia } : actual,
    ))
    setErroresFilas((previos) => {
      const siguientes = { ...previos }
      const error = validarFoto(archivo)
      if (error) siguientes[indice] = { ...siguientes[indice], foto: error }
      else if (siguientes[indice]) {
        const { foto, ...resto } = siguientes[indice]
        if (Object.keys(resto).length) siguientes[indice] = resto
        else delete siguientes[indice]
      }
      return siguientes
    })
  }

  // Los parámetros en blanco no se envían: el backend los resuelve con los
  // valores por defecto configurados. Los costos vacíos se envían como null
  // para limpiarlos en la edición.
  function construirCampos() {
    const cuerpo = {
      nombre: datos.nombre.trim(),
      descripcion: datos.descripcion.trim(),
      codigo_material: datos.codigo_material.trim(),
      tipo: datos.tipo,
      precio: datos.precio === '' ? '' : Number(datos.precio),
      marca: datos.marca.trim(),
      modelo: datos.modelo.trim(),
      color: datos.color.trim(),
      costo_reparacion: datos.costo_reparacion === '' ? null : Number(datos.costo_reparacion),
      costo_reposicion: datos.costo_reposicion === '' ? null : Number(datos.costo_reposicion),
    }

    if (!esEdicion) {
      cuerpo.stock = Number(datos.stock)
      cuerpo.numero_serie = datos.numero_serie.trim()
      cuerpo.estado_inicial_ejemplares = datos.estado_inicial_ejemplares
      if (datos.modo === 'detalle') {
        cuerpo.estado = datos.estado
      }
    }

    if (datos.tier_minimo_requerido) {
      cuerpo.tier_minimo_requerido = datos.tier_minimo_requerido
    }

    cuerpo.tiempo_maximo_prestamo = calcularMinutosDuracionPersonalizada(
      datos.tiempo_maximo_dias,
      datos.tiempo_maximo_horas,
      datos.tiempo_maximo_minutos,
    )

    for (const { campo } of CAMPOS_PUNTOS) {
      if (datos[campo] !== '') {
        cuerpo[campo] = Number(datos[campo])
      }
    }

    if (
      esEdicion &&
      !estadoGeneralBloqueado &&
      estadoGeneralModificado &&
      ['disponible', 'en_mantenimiento'].includes(datos.estado)
    ) {
      cuerpo.estado = datos.estado
    }

    return cuerpo
  }

  function solicitarCambioEstadoGeneral(nuevoEstado) {
    if (estadoGeneralBloqueado) return
    if (!['disponible', 'en_mantenimiento'].includes(nuevoEstado)) return
    setEstadoPendienteConfirmacion(nuevoEstado)
  }

  function confirmarCambioEstadoGeneral() {
    if (!estadoPendienteConfirmacion) return
    actualizar('estado', estadoPendienteConfirmacion)
    setEstadoGeneralModificado(true)
    setEstadoPendienteConfirmacion(null)
  }

  // Sin foto nueva se manda el objeto de siempre (JSON). Con foto, todo tiene
  // que viajar en el mismo multipart, así que se arma un FormData.
  function construirCuerpo() {
    const campos = construirCampos()

    if (!datos.foto) {
      return campos
    }

    const formulario = new FormData()
    for (const [campo, valor] of Object.entries(campos)) {
      // Un `null` appendeado se convierte en la cadena "null" y el backend lo
      // rechaza. La cadena vacía sí la DRF la traduce a null en los campos
      // que admiten nulo, que es justo lo que limpia los costos.
      formulario.append(campo, valor === null ? '' : valor)
    }
    formulario.append('foto', datos.foto)

    return formulario
  }

  function mostrarErroresDelBackend(datosError) {
    const erroresApi = {}
    const erroresDeFila = mapearErroresPorFila(datosError)
    for (const campo of Object.keys(datosError)) {
      if (campo === 'detail' || campo === 'indice') {
        if (campo === 'indice') continue
        erroresApi.formulario = convertirErroresALista(datosError[campo]).join(' | ')
        continue
      }
      if (campo === 'instancias') {
        erroresApi.formulario = convertirErroresALista(datosError[campo]).join(' | ')
        continue
      }
      erroresApi[campo] = convertirErroresALista(datosError[campo]).join(' | ')
    }
    setErrores(erroresApi)
    setErroresFilas(erroresDeFila)
    setMostrarErroresEmergente(true)
  }

  async function manejarEnvio(evento) {
    evento.preventDefault()
    if (enviandoRef.current) return

    const erroresFormulario = validar(datos)
    let erroresDeFila = {}
    if (!esEdicion && datos.modo !== 'unico') {
      const cantidad = Number(cantidadEjemplares)
      if (cantidadEjemplares === ''
        || !Number.isInteger(cantidad)
        || cantidad < 2
        || cantidad > MAXIMO_EJEMPLARES_REGISTRO
        || cantidad !== ejemplares.length) {
        erroresFormulario.stock = `El stock debe ser un número entero entre 2 y ${MAXIMO_EJEMPLARES_REGISTRO}.`
      }
      const erroresCodigo = datos.modo === 'detalle' ? validarCodigosDuplicados(ejemplares) : []
      if (datos.modo === 'detalle') {
        ejemplares.forEach((fila, indice) => {
          if (!fila.codigo_ejemplar.trim()) {
            erroresDeFila[indice] = {
              ...(erroresDeFila[indice] || {}),
              codigo_ejemplar: 'El código del ejemplar es obligatorio.',
            }
          }
        })
      }
      erroresCodigo.forEach(({ indice, mensaje }) => {
        erroresDeFila[indice] = { ...(erroresDeFila[indice] || {}), codigo_ejemplar: mensaje }
      })
      validarFotosEjemplares(ejemplares).forEach(({ indice, mensaje }) => {
        erroresDeFila[indice] = { ...(erroresDeFila[indice] || {}), foto: mensaje }
      })
    }
    setErrores(erroresFormulario)
    setErroresFilas(erroresDeFila)
    if (Object.keys(erroresFormulario).length > 0 || Object.keys(erroresDeFila).length > 0) {
      setMostrarErroresEmergente(true)
      return
    }

    enviandoRef.current = true
    setEnviando(true)
    setMensajeExito('')
    try {
      const cuerpo = esEdicion
        ? construirCuerpo()
        : construirCuerpoRegistroMaterial({
          modo: datos.modo,
          datos: {
            ...construirCampos(),
            foto: datos.foto,
            ubicacion: datos.ubicacion,
            observaciones: datos.observaciones,
          },
          ejemplares,
        })
      let resultadoRegistro = null
      if (esEdicion) {
        await api.put(`/materiales/${material.id}/`, cuerpo)
      } else {
        resultadoRegistro = await api.post('/materiales/', cuerpo)
      }

      setMensajeExito(
        esEdicion ? 'Material actualizado correctamente.' : 'Material registrado correctamente.',
      )
      setErrores({})
      setErroresFilas({})
      setMostrarErroresEmergente(false)
      if (!esEdicion) {
        liberarVistaPrevia(datos.vistaPreviaFoto)
        liberarVistasDeFilas(ejemplares)
        setDatos(crearDatosIniciales(null))
        setReposicionVinculadaAlPrecio(true)
        setEjemplares(crearEjemplares(1, () => `ejemplar-${++contadorIds.current}`))
      }
      if (onGuardado) {
        onGuardado(resultadoRegistro ? { material: resultadoRegistro, modo: datos.modo } : null)
      }
    } catch (error) {
      if (error instanceof ErrorApi && error.datos) {
        mostrarErroresDelBackend(error.datos)
      } else {
        setErrores({
          formulario: 'No se pudo conectar con el servidor. Inténtalo de nuevo.',
        })
        setMostrarErroresEmergente(true)
      }
    } finally {
      enviandoRef.current = false
      setEnviando(false)
    }
  }

  const mensajesErroresEmergente = [
    ...Object.entries(errores).flatMap(([campo, mensaje]) =>
      String(mensaje).split(' | ').filter(Boolean).map((detalle) => ({
        campo: ETIQUETAS_CAMPOS_ERROR[campo] || campo.replaceAll('_', ' '),
        detalle,
      })),
    ),
    ...Object.entries(erroresFilas).flatMap(([indice, erroresFila]) =>
      Object.entries(erroresFila).flatMap(([campo, mensaje]) =>
        String(mensaje).split(' | ').filter(Boolean).map((detalle) => ({
          campo: `Ejemplar ${Number(indice) + 1} · ${ETIQUETAS_CAMPOS_ERROR[campo] || campo.replaceAll('_', ' ')}`,
          detalle,
        })),
      ),
    ),
  ]

  if (esEdicion && alcanceEdicion === 'agregar') {
    const cantidadActual = material.instancias?.length || material.stock || 0
    const codigoMaterial = material.codigo_material || material.codigo_inventario || ''
    return (
      <section aria-labelledby="titulo-agregar-existencia" className="space-y-5">
        <header className="rounded-2xl border border-borde bg-gradient-to-r from-superficie via-superficie to-acento-50 p-5 shadow-sm sm:p-6 dark:to-superficie-alta">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex items-start gap-3.5">
              <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-marca-600/15 text-marca-700 dark:bg-marca-500/15 dark:text-marca-300">
                <PackagePlus aria-hidden="true" className="size-5" />
              </span>
              <div className="min-w-0">
                <p className="text-xs font-bold uppercase tracking-wider text-acento-700 dark:text-acento-300">
                  Añadir nueva existencia
                </p>
                <h3 id="titulo-agregar-existencia" className="mt-0.5 text-xl font-bold text-texto">
                  {material.nombre}
                </h3>
                <p className="mt-1 text-sm text-texto-suave">
                  Registra nuevos ejemplares físicos (de 1 a 50). Cada código debe ser único.
                </p>
                <div className="mt-2.5 flex flex-wrap items-center gap-2">
                  {codigoMaterial && (
                    <span className="inline-flex items-center rounded-md border border-borde bg-fondo px-2.5 py-0.5 font-mono text-xs font-semibold text-texto-suave">
                      {codigoMaterial}
                    </span>
                  )}
                  <span className="inline-flex items-center rounded-full bg-superficie-alta px-2.5 py-0.5 text-xs font-semibold text-texto">
                    Stock actual: {cantidadActual} ejemplar{cantidadActual === 1 ? '' : 'es'}
                  </span>
                </div>
              </div>
            </div>
            <div className="shrink-0">
              <Boton tipo="button" variante="secundario" icono={ArrowLeft} onClick={() => setAlcanceEdicion(null)}>
                Cambiar alcance
              </Boton>
            </div>
          </div>
        </header>
        <AgregarEjemplaresMaterial
          material={material}
          ocultarEncabezado
          onGuardado={onGuardado}
          onCancelar={() => setAlcanceEdicion(null)}
        />
      </section>
    )
  }

  if (esEdicion && alcanceEdicion && alcanceEdicion !== 'general') {
    return (
      <EditorInstanciasMaterial
        material={material}
        alcance={alcanceEdicion}
        onCambiarAlcance={() => setAlcanceEdicion(null)}
        onGuardado={onGuardado}
        onCancelar={onCancelar}
      />
    )
  }

  if (esEdicion && !alcanceEdicion) {
    const cantidad = material.instancias?.length || material.stock || 0
    const codigoMaterial = material.codigo_material || material.codigo_inventario || ''
    const tieneDisponibles = material.unidades_disponibles !== undefined && material.unidades_disponibles !== null
    const disponibles = Number(material.unidades_disponibles) || 0
    const opcionesAlcance = [
      {
        id: 'general',
        etiqueta: 'Datos generales',
        descripcion: 'Modifica nombre, descripción, precio, tier, puntos de reputación, plazo máximo y ficha técnica.',
        icono: FileText,
        tonoIcono: 'bg-marca-600/15 text-marca-700 dark:bg-marca-500/15 dark:text-marca-300',
      },
      {
        id: 'instancia',
        etiqueta: 'Elegir un ejemplar',
        descripcion: 'Edita de forma individual el estado, número de serie, color, ubicación, foto u observaciones.',
        icono: Package,
        tonoIcono: 'bg-acento-600/15 text-acento-700 dark:bg-acento-500/15 dark:text-acento-300',
      },
      {
        id: 'todas',
        etiqueta: 'Aplicar campos a todos',
        descripcion: `Actualiza color, ubicación u observaciones en ${cantidad === 1 ? 'el ejemplar actual' : `los ${cantidad} ejemplares`} sin perder datos individuales.`,
        icono: Layers,
        tonoIcono: 'bg-acento-600/15 text-acento-700 dark:bg-acento-500/15 dark:text-acento-300',
      },
      {
        id: 'agregar',
        etiqueta: 'Añadir nueva existencia',
        descripcion: 'Registra uno o más ejemplares físicos nuevos para ampliar el stock de este material.',
        icono: PackagePlus,
        tonoIcono: 'bg-marca-600/15 text-marca-700 dark:bg-marca-500/15 dark:text-marca-300',
      },
    ]

    return (
      <section aria-labelledby="titulo-alcance-edicion-material" className="space-y-5">
        <header className="rounded-2xl border border-borde bg-gradient-to-r from-superficie via-superficie to-acento-50 p-5 shadow-sm sm:p-6 dark:to-superficie-alta">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex items-start gap-4">
              {material.foto ? (
                <img
                  src={material.foto}
                  alt={`Foto de ${material.nombre}`}
                  className="size-14 shrink-0 rounded-xl border border-borde object-cover shadow-xs"
                  width="56"
                  height="56"
                />
              ) : (
                <span className="flex size-14 shrink-0 items-center justify-center rounded-xl bg-marca-600/15 text-marca-700 dark:bg-marca-500/15 dark:text-marca-300">
                  <Package aria-hidden="true" className="size-6" />
                </span>
              )}
              <div className="min-w-0">
                <p className="text-xs font-bold uppercase tracking-wider text-acento-700 dark:text-acento-300">
                  Edición de material
                </p>
                <h3 id="titulo-alcance-edicion-material" className="mt-0.5 text-xl font-bold text-texto">
                  Editar material: {material.nombre}
                </h3>
                <p className="mt-1 text-sm text-texto-suave">
                  Elige qué información quieres modificar.
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  {codigoMaterial && (
                    <span className="inline-flex items-center rounded-md border border-borde bg-fondo px-2.5 py-0.5 font-mono text-xs font-semibold text-texto-suave">
                      {codigoMaterial}
                    </span>
                  )}
                  <span className="inline-flex items-center rounded-full bg-superficie-alta px-2.5 py-0.5 text-xs font-semibold text-texto">
                    {cantidad} ejemplar{cantidad === 1 ? '' : 'es'}
                  </span>
                  {tieneDisponibles && (
                    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${disponibles > 0
                      ? 'bg-marca-100 text-marca-800 dark:bg-marca-500/15 dark:text-marca-300'
                      : 'bg-amber-100 text-amber-900 dark:bg-amber-500/15 dark:text-amber-300'
                    }`}
                    >
                      <span
                        aria-hidden="true"
                        className={`size-1.5 rounded-full ${disponibles > 0 ? 'bg-marca-600 dark:bg-marca-400' : 'bg-amber-600 dark:bg-amber-400'}`}
                      />
                      {disponibles} disponible{disponibles === 1 ? '' : 's'}
                    </span>
                  )}
                </div>
              </div>
            </div>
            <div className="shrink-0">
              <Boton tipo="button" variante="secundario" icono={ArrowLeft} onClick={onCancelar}>
                Cancelar
              </Boton>
            </div>
          </div>
        </header>

        <div className="grid gap-4 sm:grid-cols-2">
          {opcionesAlcance.map(({ id, etiqueta, descripcion, icono: Icono, tonoIcono }) => (
            <button
              key={id}
              type="button"
              onClick={() => setAlcanceEdicion(id)}
              className="group flex min-h-32 w-full cursor-pointer items-start justify-between gap-4 rounded-2xl border border-borde bg-superficie p-5 text-left shadow-sm transition duration-200 hover:-translate-y-0.5 hover:border-acento-400 hover:bg-superficie-alta hover:shadow-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acento-600"
            >
              <span className="flex items-start gap-3.5">
                <span className={`flex size-11 shrink-0 items-center justify-center rounded-xl ${tonoIcono}`}>
                  <Icono aria-hidden="true" className="size-5" />
                </span>
                <span className="block">
                  <span className="block text-sm font-semibold text-texto">{etiqueta}</span>
                  <span className="mt-1 block text-xs leading-relaxed text-texto-suave">{descripcion}</span>
                </span>
              </span>
              <ArrowUpRight
                aria-hidden="true"
                className="mt-0.5 size-4 shrink-0 text-texto-suave transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-texto"
              />
            </button>
          ))}
        </div>
      </section>
    )
  }

  const opcionesEstadoGeneral = estadoGeneralBloqueado
    ? [{ valor: datos.estado, etiqueta: ETIQUETAS_ESTADO[datos.estado] || datos.estado }]
    : datos.estado === ''
      ? [
        { valor: '', etiqueta: 'Mixto (disponibles y en mantenimiento)' },
        ...OPCIONES_ESTADO_INICIAL_EJEMPLAR,
      ]
      : OPCIONES_ESTADO_INICIAL_EJEMPLAR
  const ejemplosCodigoLote = ejemplosCodigosEjemplares(
    datos.codigo_material,
    cantidadEjemplares,
  )

  const codigoMaterialActual = material?.codigo_material || material?.codigo_inventario || ''
  const cantidadActual = material?.instancias?.length || material?.stock || 0

  return (
    <section className="space-y-5">
      {esEdicion ? (
        <header className="rounded-2xl border border-borde bg-gradient-to-r from-superficie via-superficie to-acento-50 p-5 shadow-sm sm:p-6 dark:to-superficie-alta">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex items-start gap-3.5">
              <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-marca-600/15 text-marca-700 dark:bg-marca-500/15 dark:text-marca-300">
                <FileText aria-hidden="true" className="size-5" />
              </span>
              <div className="min-w-0">
                <p className="text-xs font-bold uppercase tracking-wider text-acento-700 dark:text-acento-300">
                  Datos generales
                </p>
                <h3 className="mt-0.5 text-xl font-bold text-texto">
                  Editar material: {material.nombre}
                </h3>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-texto-suave">
                  {codigoMaterialActual && (
                    <span className="inline-flex items-center rounded-md border border-borde bg-fondo px-2.5 py-0.5 font-mono font-semibold text-texto-suave">
                      {codigoMaterialActual}
                    </span>
                  )}
                  <span className="inline-flex items-center rounded-full bg-superficie-alta px-2.5 py-0.5 font-semibold text-texto">
                    {cantidadActual} ejemplar{cantidadActual === 1 ? '' : 'es'}
                  </span>
                  <span>
                    <span className="text-error" aria-hidden="true">*</span> Campos obligatorios.
                  </span>
                </div>
              </div>
            </div>
            <div className="shrink-0">
              <Boton tipo="button" variante="secundario" icono={ArrowLeft} onClick={() => setAlcanceEdicion(null)}>
                Cambiar alcance
              </Boton>
            </div>
          </div>
        </header>
      ) : (
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-lg font-bold text-texto">Registrar material</h3>
            <p className="mt-1 text-xs text-texto-suave">
              <span className="text-error" aria-hidden="true">*</span> Campos obligatorios.
            </p>
          </div>
        </header>
      )}

      {mensajeExito && (
        <p className="mb-4 text-sm font-semibold text-marca-700 dark:text-marca-300" role="status">
          {mensajeExito}
        </p>
      )}

      {estadoPendienteConfirmacion && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onMouseDown={(evento) => {
            if (evento.target === evento.currentTarget) setEstadoPendienteConfirmacion(null)
          }}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="confirmar-estado-general-titulo"
            className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-xl border border-borde bg-white p-6 shadow-xl dark:bg-superficie"
          >
            <h3 id="confirmar-estado-general-titulo" className="text-lg font-bold text-texto">
              Confirmar cambio de estado general
            </h3>
            <p className="mt-2 text-sm text-texto">
              ¿De verdad quieres cambiar el estado general de <strong>{material.nombre}</strong> a{' '}
              <strong>
                {estadoPendienteConfirmacion === 'en_mantenimiento' ? 'En mantenimiento' : 'Disponible'}
              </strong>
              ?
            </p>
            <p className="mt-2 text-sm text-texto-suave">
              {instanciasModificables.length > 0
                ? `Este cambio se aplicará al guardar a ${instanciasModificables.length} ejemplar${instanciasModificables.length === 1 ? '' : 'es'} que actualmente está${instanciasModificables.length === 1 ? '' : 'n'} en estado Disponible o En mantenimiento.`
                : 'Actualmente no hay ejemplares en estado Disponible o En mantenimiento que puedan ser modificados manualmente.'}
            </p>

            {instanciasBloqueadas.length > 0 && (
              <div className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-900 dark:border-amber-700/60 dark:bg-amber-950/40 dark:text-amber-200">
                <p className="font-bold">
                  Atención: {instanciasBloqueadas.length} ejemplar{instanciasBloqueadas.length === 1 ? '' : 'es'} en estado Prestado o Reservado no será{instanciasBloqueadas.length === 1 ? '' : 'n'} modificado{instanciasBloqueadas.length === 1 ? '' : 's'}
                </p>
                <p className="mt-1">
                  Por regla de negocio, los ejemplares en estado <strong>Prestado</strong> o{' '}
                  <strong>Reservado</strong> deben seguir su procedimiento correspondiente (registro de
                  devolución o gestión de reserva) para volver a estar en <strong>Disponible</strong>.
                </p>
                <ul className="mt-2 list-disc space-y-0.5 pl-4 font-mono">
                  {instanciasBloqueadas.map((inst) => (
                    <li key={inst.id}>
                      {inst.codigo_ejemplar} ({inst.estado_display || (inst.estado === 'prestado' ? 'Prestado' : 'Reservado')})
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="mt-6 flex flex-wrap justify-end gap-2">
              <Boton
                tipo="button"
                variante="secundario"
                onClick={() => setEstadoPendienteConfirmacion(null)}
              >
                Cancelar
              </Boton>
              <Boton tipo="button" onClick={confirmarCambioEstadoGeneral}>
                Sí, cambiar estado
              </Boton>
            </div>
          </section>
        </div>
      )}

      {tierPendienteConfirmacion && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onMouseDown={(evento) => {
            if (evento.target === evento.currentTarget) setTierPendienteConfirmacion(null)
          }}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="confirmar-tier-titulo"
            className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-xl border border-borde bg-white p-6 shadow-xl dark:bg-superficie"
          >
            <h3 id="confirmar-tier-titulo" className="text-lg font-bold text-texto">
              Confirmar cambio de Tier
            </h3>
            <p className="mt-2 text-sm text-texto">
              El precio actual sugiere el Tier{' '}
              <strong>{ETIQUETAS_TIER[tierSugeridoActual] || tierSugeridoActual}</strong>, pero elegiste{' '}
              <strong>{ETIQUETAS_TIER[tierPendienteConfirmacion] || tierPendienteConfirmacion}</strong>.
            </p>
            <p className="mt-3 text-sm font-semibold text-texto">
              Precio actual: S/ {Number(datos.precio).toLocaleString('es-PE', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}
            </p>
            <div className="mt-2 text-sm text-texto-suave">
              <p className="font-medium text-texto">Rangos de Tier sugeridos por precio:</p>
              <ul className="mt-1 list-inside list-disc space-y-1">
                <li>Restringido: S/ 0.00 a S/ {UMBRAL_PRECIO_TIER_RESTRINGIDO.toFixed(2)}</li>
                <li>
                  Estándar: S/ {(UMBRAL_PRECIO_TIER_RESTRINGIDO + 0.01).toFixed(2)} a S/ {UMBRAL_PRECIO_ALTO_VALOR.toFixed(2)}
                </li>
                <li>Avanzado obligatorio y Alto valor: más de S/ {UMBRAL_PRECIO_ALTO_VALOR.toFixed(2)}</li>
              </ul>
            </div>
            <p className="mt-2 text-sm text-texto-suave">
              El Tier elegido se mantendrá hasta que cambies el precio del material.
            </p>
            <div className="mt-6 flex flex-wrap justify-end gap-2">
              <Boton
                tipo="button"
                variante="secundario"
                onClick={() => setTierPendienteConfirmacion(null)}
              >
                Cancelar
              </Boton>
              <Boton
                tipo="button"
                onClick={() => {
                  aplicarTier(tierPendienteConfirmacion)
                  setTierPendienteConfirmacion(null)
                }}
              >
                Sí, usar este Tier
              </Boton>
            </div>
          </section>
        </div>
      )}

      {mostrarErroresEmergente && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onMouseDown={(evento) => {
            if (evento.target === evento.currentTarget) setMostrarErroresEmergente(false)
          }}
        >
          <section
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="errores-registro-material-titulo"
            className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-xl border border-borde bg-white p-6 shadow-xl dark:bg-superficie"
          >
            <h3 id="errores-registro-material-titulo" className="text-lg font-bold text-error">
              No se pudo {esEdicion ? 'guardar los cambios' : 'registrar el material'}
            </h3>
            <p className="mt-1 text-sm text-texto-suave">Corrige estos problemas e inténtalo de nuevo:</p>
            <ul className="mt-4 list-disc space-y-2 pl-5 text-sm text-texto">
              {mensajesErroresEmergente.map(({ campo, detalle }, indice) => (
                <li key={`${campo}-${indice}`}>
                  {campo !== 'Registro' && <strong>{campo}: </strong>}
                  {detalle}
                </li>
              ))}
            </ul>
            <div className="mt-6 flex justify-end">
              <Boton tipo="button" onClick={() => setMostrarErroresEmergente(false)}>
                Entendido
              </Boton>
            </div>
          </section>
        </div>
      )}

      <Tarjeta className="p-5 sm:p-6">
        <form onSubmit={manejarEnvio} noValidate className="space-y-6">
          {errores.formulario && <ErrorAlerta mensaje={errores.formulario} />}

          <section className="space-y-4">
            <EncabezadoSeccion
              icono={SlidersHorizontal}
              subtitulo={esEdicion
                ? `Código de material: ${codigoMaterialActual || '—'} (inmutable).`
                : 'Datos principales de catálogo, clasificación y valoración.'}
            >
              Información general
            </EncabezadoSeccion>

            <div className="grid items-start gap-4 sm:grid-cols-2">
              <Campo
                etiqueta="Nombre"
                valor={datos.nombre}
                onCambio={(evento) => actualizar('nombre', evento.target.value)}
                error={errores.nombre}
                maxLength={150}
                requerido
              />
              {!esEdicion && (
                <Campo
                  etiqueta="Código de Material"
                  valor={datos.codigo_material}
                  onCambio={(evento) => actualizar('codigo_material', evento.target.value)}
                  error={errores.codigo_material}
                  maxLength={30}
                  requerido
                />
              )}
              {!esEdicion && datos.modo === 'unico' && (
                <Campo
                  etiqueta="Código de Ejemplar"
                  valor={datos.codigo_material.trim()
                    ? codigoEjemplarPorDefecto(datos.codigo_material, 0)
                    : ''}
                  ayuda="Se genera automáticamente para el único ejemplar registrado."
                  readOnly
                />
              )}
              <Campo
                etiqueta="Tipo"
                opciones={OPCIONES_TIPO}
                valor={datos.tipo}
                onCambio={(evento) => actualizar('tipo', evento.target.value)}
                requerido
              />
              {!esEdicion && (
                <Campo
                  etiqueta="Modo de registro (opcional)"
                  opciones={[
                    { valor: 'unico', etiqueta: 'Único' },
                    { valor: 'lote', etiqueta: 'Lote idéntico' },
                    { valor: 'detalle', etiqueta: 'Por detalle' },
                  ]}
                  valor={datos.modo}
                  onCambio={(evento) => cambiarModo(evento.target.value)}
                />
              )}
              <Campo
                etiqueta="Precio (S/)"
                tipo="number"
                min="0"
                step="0.01"
                valor={datos.precio}
                onCambio={(evento) => actualizar('precio', evento.target.value)}
                error={errores.precio}
                requerido
                ayuda={`≤ S/ ${UMBRAL_PRECIO_TIER_RESTRINGIDO}: Restringido · S/ ${(UMBRAL_PRECIO_TIER_RESTRINGIDO + 0.01).toFixed(2)}–${UMBRAL_PRECIO_ALTO_VALOR}: Estándar · > S/ ${UMBRAL_PRECIO_ALTO_VALOR}: Alto valor y Tier Avanzado.`}
              />
              {(esEdicion || (!esEdicion && datos.modo === 'detalle')) && (
                <Campo
                  etiqueta="Estado general"
                  opciones={opcionesEstadoGeneral}
                  valor={datos.estado}
                  deshabilitado={estadoGeneralBloqueado}
                  controlClassName={estadoGeneralBloqueado ? 'cursor-not-allowed opacity-70' : ''}
                  onCambio={(evento) => esEdicion
                    ? solicitarCambioEstadoGeneral(evento.target.value)
                    : actualizar('estado', evento.target.value)}
                  error={errores.estado}
                  ayuda={esEdicion
                    ? estadoGeneralBloqueado
                      ? `Sin ejemplares modificables manualmente (actual: ${ETIQUETAS_ESTADO[datos.estado] || datos.estado}).`
                      : estadoGeneralModificado
                        ? `Confirmado: al guardar, los ejemplares elegibles pasarán a "${datos.estado === 'en_mantenimiento' ? 'En mantenimiento' : 'Disponible'}".`
                        : 'Solo afecta a ejemplares Disponibles o En mantenimiento; Prestados y Reservados se conservan.'
                    : datos.estado === 'en_mantenimiento'
                      ? 'Todos los ejemplares iniciarán En mantenimiento.'
                      : 'Puedes marcar algunos ejemplares En mantenimiento; si todos quedan así, el material cambia también.'}
                  requerido={!esEdicion}
                />
              )}
              {!esEdicion && datos.modo !== 'unico' && (
                <Campo
                  etiqueta="Stock"
                  tipo="number"
                  min="2"
                  max={MAXIMO_EJEMPLARES_REGISTRO}
                  step="1"
                  valor={cantidadEjemplares}
                  ayuda={`Rango permitido: 2–${MAXIMO_EJEMPLARES_REGISTRO} ejemplares.`}
                  onCambio={(evento) => cambiarCantidadEjemplares(evento.target.value)}
                  error={errores.stock}
                  requerido
                />
              )}
              {!esEdicion && ['unico', 'lote'].includes(datos.modo) && (
                <Campo
                  etiqueta="Estado inicial"
                  opciones={OPCIONES_ESTADO_INICIAL_EJEMPLAR}
                  valor={datos.estado_inicial_ejemplares}
                  onCambio={(evento) => actualizar('estado_inicial_ejemplares', evento.target.value)}
                  requerido
                />
              )}
              {!esEdicion && datos.modo === 'lote' && (
                <p className="rounded-lg border border-borde bg-fondo/50 px-3 py-2 text-xs text-texto-suave sm:col-span-2" role="status" aria-live="polite">
                  Los códigos de ejemplar se generan a partir del Código de Material.
                  {ejemplosCodigoLote && (
                    <> Ejemplo: <code className="font-mono text-texto">{ejemplosCodigoLote.primero}</code> a <code className="font-mono text-texto">{ejemplosCodigoLote.ultimo}</code>.</>
                  )}
                </p>
              )}
              <Campo
                etiqueta="Descripción (opcional)"
                tipo="area"
                valor={datos.descripcion}
                onCambio={(evento) => actualizar('descripcion', evento.target.value)}
                rows={2}
                className="sm:col-span-2"
              />
            </div>
          </section>

          <section className="space-y-4">
            <EncabezadoSeccion
              icono={ImageIcon}
              subtitulo="Características físicas comunes del material e imagen de catálogo."
            >
              Ficha técnica e imagen
            </EncabezadoSeccion>

            {!esEdicion && datos.modo === 'lote' && (
              <p role="status" className="rounded-lg border border-amber-300/70 bg-amber-50/70 px-3 py-2 text-xs text-amber-900 dark:border-amber-700/50 dark:bg-amber-950/30 dark:text-amber-200">
                Al crear por lote no se asignan números de serie; podrás añadirlos después editando cada ejemplar.
              </p>
            )}

            <div className="grid gap-4 sm:grid-cols-3">
              <Campo
                etiqueta="Marca (opcional)"
                valor={datos.marca}
                onCambio={(evento) => actualizar('marca', evento.target.value)}
                maxLength={60}
              />
              <Campo
                etiqueta="Modelo (opcional)"
                valor={datos.modelo}
                onCambio={(evento) => actualizar('modelo', evento.target.value)}
                maxLength={60}
              />
              <Campo
                etiqueta={!esEdicion && datos.modo === 'unico'
                  ? 'Color del ejemplar (opcional)'
                  : !esEdicion
                    ? datos.modo === 'lote'
                      ? 'Color de los ejemplares (opcional)'
                      : 'Color predeterminado (opcional)'
                    : 'Color del material (opcional)'}
                valor={datos.color}
                onCambio={(evento) => actualizar('color', evento.target.value)}
                maxLength={30}
              />
            </div>

            {!esEdicion && (datos.modo === 'unico' || datos.modo === 'lote') && (
              <div className="grid gap-4 sm:grid-cols-2">
                {datos.modo === 'unico' && (
                  <Campo
                    etiqueta="Número de serie (opcional)"
                    valor={datos.numero_serie}
                    onCambio={(evento) => actualizar('numero_serie', evento.target.value)}
                    maxLength={50}
                  />
                )}
                <Campo
                  etiqueta={datos.modo === 'lote' ? 'Estante por defecto (opcional)' : 'Estante (opcional)'}
                  valor={datos.ubicacion}
                  onCambio={(evento) => actualizar('ubicacion', evento.target.value)}
                  maxLength={100}
                />
                <Campo
                  etiqueta={datos.modo === 'lote' ? 'Observaciones de los ejemplares (opcional)' : 'Observaciones del ejemplar (opcional)'}
                  tipo="area"
                  valor={datos.observaciones}
                  onCambio={(evento) => actualizar('observaciones', evento.target.value)}
                  rows={2}
                  className="sm:col-span-2"
                />
              </div>
            )}

            <div className="flex flex-col gap-4 rounded-xl border border-dashed border-borde bg-fondo/40 p-4 sm:flex-row sm:items-center">
              {datos.vistaPreviaFoto ? (
                <img
                  className="size-24 shrink-0 rounded-xl border border-borde object-cover shadow-xs"
                  src={datos.vistaPreviaFoto}
                  alt="Vista previa de la foto"
                />
              ) : (
                <span className="flex size-24 shrink-0 flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-borde bg-superficie text-xs text-texto-suave">
                  <ImageIcon aria-hidden="true" className="size-5 opacity-60" />
                  Sin foto
                </span>
              )}
              <div className="min-w-0 flex-1 space-y-1.5">
                <span className="block text-sm font-semibold text-texto">
                  Foto del material (opcional)
                </span>
                {errores.foto ? (
                  <p className="text-xs text-error">{errores.foto}</p>
                ) : (
                  <p className="text-xs text-texto-suave">
                    Formatos JPG, PNG o WEBP, tamaño máximo 4 MB.
                  </p>
                )}
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  aria-invalid={Boolean(errores.foto)}
                  onChange={manejarArchivoFoto}
                  className="block w-full cursor-pointer text-sm text-texto-suave file:mr-3 file:cursor-pointer file:rounded-lg file:border file:border-borde file:bg-superficie-alta file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-texto file:transition-colors hover:file:bg-borde/40"
                />
              </div>
            </div>
          </section>

          {!esEdicion && datos.modo === 'detalle' && (
            <section className="space-y-4">
              <EncabezadoSeccion icono={Package}>Detalle de los ejemplares</EncabezadoSeccion>
              <div className="grid gap-4">
                {ejemplares.map((fila, indice) => (
                  <Tarjeta key={fila.id} className="grid gap-4 border border-borde p-4">
                    <h5 className="text-sm font-bold text-texto">Ejemplar {indice + 1}</h5>
                    {erroresFilas[indice] && (
                      <ErrorAlerta
                        mensaje={Object.values(erroresFilas[indice]).join(' ')}
                      />
                    )}
                    <div className="grid gap-4 sm:grid-cols-2">
                      {datos.modo === 'detalle' && (
                        <Campo
                          etiqueta="Código de Ejemplar"
                          valor={fila.codigo_ejemplar}
                          placeholder={`${datos.codigo_material.trim() || 'CODIGO'}-${String(indice + 1).padStart(2, '0')}`}
                          onCambio={(evento) => actualizarFila(indice, 'codigo_ejemplar', evento.target.value)}
                          error={erroresFilas[indice]?.codigo_ejemplar}
                          maxLength={50}
                          requerido={!esEdicion}
                          deshabilitado={esEdicion}
                          ayuda={esEdicion ? 'El código del ejemplar es inmutable.' : ''}
                        />
                      )}
                      <Campo
                        etiqueta="Número de serie (opcional)"
                        valor={fila.numero_serie}
                        onCambio={(evento) => actualizarFila(indice, 'numero_serie', evento.target.value)}
                        maxLength={80}
                      />
                      <Campo
                        etiqueta="Color del ejemplar (opcional)"
                        valor={fila.color}
                        onCambio={(evento) => actualizarFila(indice, 'color', evento.target.value)}
                        maxLength={30}
                      />
                      <Campo
                        etiqueta="Estado del ejemplar"
                        opciones={OPCIONES_ESTADO_INICIAL_EJEMPLAR}
                        valor={fila.estado}
                        deshabilitado={datos.estado === 'en_mantenimiento'}
                        onCambio={(evento) => actualizarFila(indice, 'estado', evento.target.value)}
                        requerido
                      />
                      <Campo
                        etiqueta="Estante (opcional)"
                        valor={fila.ubicacion}
                        onCambio={(evento) => actualizarFila(indice, 'ubicacion', evento.target.value)}
                        maxLength={100}
                      />
                      <Campo
                        etiqueta={datos.modo === 'detalle' ? 'Descripción individual (opcional)' : 'Observaciones (opcional)'}
                        tipo="area"
                        valor={fila.observaciones}
                        onCambio={(evento) => actualizarFila(indice, 'observaciones', evento.target.value)}
                        rows={2}
                      />
                    </div>
                    <div className="grid gap-2">
                      <label className="text-sm font-semibold text-texto" htmlFor={`foto-ejemplar-${fila.id}`}>
                        Foto del ejemplar (opcional)
                      </label>
                      <input
                        id={`foto-ejemplar-${fila.id}`}
                        type="file"
                        accept="image/jpeg,image/png,image/webp"
                        aria-invalid={Boolean(erroresFilas[indice]?.foto)}
                        onChange={(evento) => manejarFotoEjemplar(indice, evento)}
                        className="block w-full cursor-pointer text-sm text-texto-suave file:mr-3 file:cursor-pointer file:rounded-lg file:border file:border-borde file:bg-superficie-alta file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-texto file:transition-colors hover:file:bg-borde/40"
                      />
                      {erroresFilas[indice]?.foto && (
                        <p className="text-xs text-error">{erroresFilas[indice].foto}</p>
                      )}
                      {fila.vistaPrevia && (
                        <img
                          className="h-24 w-24 rounded-lg border border-borde object-cover"
                          src={fila.vistaPrevia}
                          alt={`Vista previa del ejemplar ${indice + 1}`}
                        />
                      )}
                    </div>
                  </Tarjeta>
                ))}
              </div>
            </section>
          )}

          <section className="space-y-4">
            <EncabezadoSeccion
              icono={ShieldCheck}
              subtitulo="Nivel de acceso requerido, duración máxima permitida y costos por daño."
            >
              Acceso, plazo y costos
            </EncabezadoSeccion>

            <div className="grid items-start gap-4 sm:grid-cols-2">
              <Campo
                etiqueta={esEdicion ? 'Tier mínimo requerido' : 'Tier mínimo'}
                opciones={OPCIONES_TIER}
                valor={datos.tier_minimo_requerido}
                onCambio={(evento) => actualizar('tier_minimo_requerido', evento.target.value)}
                deshabilitado={Number(datos.precio) > UMBRAL_PRECIO_ALTO_VALOR}
                controlClassName={Number(datos.precio) > UMBRAL_PRECIO_ALTO_VALOR ? 'cursor-not-allowed opacity-70' : ''}
                ayuda={Number(datos.precio) > UMBRAL_PRECIO_ALTO_VALOR
                  ? 'Alto valor exige Tier Avanzado automáticamente.'
                  : tierSugeridoActual
                    ? `Sugerido por precio: ${ETIQUETAS_TIER[tierSugeridoActual]}. Cambiarlo pedirá confirmación.`
                    : ''}
              />
              <div className="grid content-start gap-2 rounded-xl border border-borde/80 bg-fondo/40 p-3">
                <span className="text-sm font-semibold text-texto">Tiempo máximo de préstamo</span>
                <div className="grid grid-cols-3 gap-2">
                  <Campo
                    etiqueta="Días"
                    tipo="number"
                    min="0"
                    max={DURACION_MAXIMA_PRESTAMO_DIAS}
                    step="1"
                    valor={datos.tiempo_maximo_dias}
                    onCambio={(evento) => actualizar(
                      'tiempo_maximo_dias',
                      limitarValorCampoDuracion('tiempo_maximo_dias', evento.target.value),
                    )}
                    error={errores.tiempo_maximo_prestamo}
                  />
                  <Campo
                    etiqueta="Horas"
                    tipo="number"
                    min="0"
                    max="23"
                    step="1"
                    valor={datos.tiempo_maximo_horas}
                    onCambio={(evento) => actualizar(
                      'tiempo_maximo_horas',
                      limitarValorCampoDuracion('tiempo_maximo_horas', evento.target.value),
                    )}
                  />
                  <Campo
                    etiqueta="Minutos"
                    tipo="number"
                    min="0"
                    max="59"
                    step="1"
                    valor={datos.tiempo_maximo_minutos}
                    onCambio={(evento) => actualizar(
                      'tiempo_maximo_minutos',
                      limitarValorCampoDuracion('tiempo_maximo_minutos', evento.target.value),
                    )}
                  />
                </div>
                <p className="text-xs text-texto-suave">
                  Entre 1 hora y {DURACION_MAXIMA_PRESTAMO_DIAS} días (predeterminado: 3 días).
                </p>
              </div>
              <Campo
                etiqueta="Costo de reparación (S/, opcional)"
                tipo="number"
                min="0"
                step="0.01"
                valor={datos.costo_reparacion}
                ayuda="Aplicado solo ante daño parcial; valor no negativo."
                onCambio={(evento) => actualizar('costo_reparacion', evento.target.value)}
                error={errores.costo_reparacion}
              />
              <Campo
                etiqueta="Costo de reposición (S/, opcional)"
                tipo="number"
                min="0"
                step="0.01"
                valor={datos.costo_reposicion}
                ayuda="Por defecto toma el precio; editable y no negativo."
                onCambio={(evento) => actualizar('costo_reposicion', evento.target.value)}
                error={errores.costo_reposicion}
              />
            </div>
          </section>

          <section className="space-y-4">
            <EncabezadoSeccion
              icono={Award}
              subtitulo="Sugeridos automáticamente según el rango de precio (0 a 350 pts); si dejas un campo vacío se usará la sugerencia."
            >
              Parámetros de reputación
            </EncabezadoSeccion>

            <div
              className="space-y-2.5 rounded-xl border border-borde bg-superficie-alta/40 p-3.5 text-xs"
              role="status"
              aria-live="polite"
            >
              {rangoPrecioActual ? (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-texto">
                        Rango de precio: {rangoPrecioActual.etiqueta} ({formatearRangoPrecio(rangoPrecioActual)})
                      </span>
                      <span
                        className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                          puntosCoincidenConPrecio
                            ? 'border-emerald-300 bg-emerald-100 text-emerald-800 dark:border-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300'
                            : 'border-amber-300 bg-amber-100 text-amber-900 dark:border-amber-700 dark:bg-amber-950/60 dark:text-amber-300'
                        }`}
                      >
                        {puntosCoincidenConPrecio ? 'Sugerencia aplicada' : 'Personalizados'}
                      </span>
                    </div>
                    {!puntosCoincidenConPrecio && (
                      <Boton
                        tipo="button"
                        variante="secundario"
                        tamanio="pequeno"
                        onClick={aplicarPuntosSugeridos}
                      >
                        Aplicar puntos sugeridos
                      </Boton>
                    )}
                  </div>
                  <p className="text-texto-suave">
                    Sugerencia:{' '}
                    <strong className="text-texto">+{rangoPrecioActual.bonificacion_tiempo}</strong> bonif. ·{' '}
                    <strong className="text-texto">-{rangoPrecioActual.deduccion_tardanza}</strong> tardanza ·{' '}
                    <strong className="text-texto">-{rangoPrecioActual.deduccion_dano_parcial}</strong> daño parcial ·{' '}
                    <strong className="text-texto">-{rangoPrecioActual.deduccion_dano_total}</strong> daño total.
                  </p>
                </>
              ) : (
                <p className="text-texto-suave">
                  Ingresa el precio arriba para calcular los puntos sugeridos automáticamente.
                </p>
              )}

              <details className="border-t border-borde/60 pt-1.5">
                <summary className="cursor-pointer font-semibold text-marca-700 hover:underline dark:text-marca-400">
                  Ver tabla de rangos de precios
                </summary>
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-borde text-texto-suave">
                        <th className="py-1.5 pr-3 font-semibold">Rango</th>
                        <th className="py-1.5 pr-3 font-semibold">Precio</th>
                        <th className="py-1.5 px-2 text-right font-semibold">Bonif.</th>
                        <th className="py-1.5 px-2 text-right font-semibold">Tardanza</th>
                        <th className="py-1.5 px-2 text-right font-semibold">Daño parcial</th>
                        <th className="py-1.5 pl-2 text-right font-semibold">Daño total</th>
                      </tr>
                    </thead>
                    <tbody>
                      {RANGOS_PRECIO_PUNTOS.map((rango) => {
                        const activo = rangoPrecioActual?.codigo === rango.codigo
                        return (
                          <tr
                            key={rango.codigo}
                            className={`border-b border-borde/40 last:border-b-0 ${
                              activo ? 'bg-marca-500/15 font-semibold text-texto' : 'text-texto-suave'
                            }`}
                          >
                            <td className="py-1.5 pr-3">{rango.etiqueta}</td>
                            <td className="whitespace-nowrap py-1.5 pr-3">{formatearRangoPrecio(rango)}</td>
                            <td className="py-1.5 px-2 text-right">+{rango.bonificacion_tiempo}</td>
                            <td className="py-1.5 px-2 text-right">-{rango.deduccion_tardanza}</td>
                            <td className="py-1.5 px-2 text-right">-{rango.deduccion_dano_parcial}</td>
                            <td className="py-1.5 pl-2 text-right">-{rango.deduccion_dano_total}</td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </details>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {CAMPOS_PUNTOS.map(({ campo, etiqueta }) => (
                <Campo
                  key={campo}
                  etiqueta={`${etiqueta} (opcional)`}
                  tipo="number"
                  min="0"
                  max="350"
                  step="1"
                  valor={datos[campo]}
                  onCambio={(evento) => actualizar(campo, evento.target.value)}
                  error={errores[campo]}
                />
              ))}
            </div>
          </section>

          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-borde pt-5">
            {onCancelar && (
              <Boton variante="secundario" tipo="button" deshabilitado={enviando} onClick={onCancelar}>
                Cancelar
              </Boton>
            )}
            <Boton tipo="submit" cargando={enviando}>
              {esEdicion ? 'Guardar cambios' : 'Registrar material'}
            </Boton>
          </div>
        </form>
      </Tarjeta>
    </section>
  )
}

export default MaterialForm
