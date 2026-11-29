import { useEffect, useState } from 'react'

import { api, ErrorApi } from '../api/client'
import { ETIQUETAS_ROL } from '../constantes/roles'
import {
  construirDatosRegistroApi,
  DATOS_INICIALES_REGISTRO,
  DOMINIO_INSTITUCIONAL,
  mapearErroresRegistroApi,
  TIPOS_USUARIO,
  validarDatosRegistro,
} from '../pages/RegistroUsuario'
import Boton from './ui/Boton'
import Campo from './ui/Campo'
import CampoTelefono from './ui/CampoTelefono'
import ErrorAlerta from './ui/ErrorAlerta'

const OPCIONES_ROL_CREACION = [
  { valor: 'gestor', etiqueta: ETIQUETAS_ROL.gestor },
  { valor: 'administrador', etiqueta: ETIQUETAS_ROL.administrador },
  { valor: 'prestatario', etiqueta: ETIQUETAS_ROL.prestatario },
]

const ESTILOS_SELECT_ROL = {
  gestor:        'border-teal-300 bg-teal-50 text-teal-900 dark:border-teal-700/70 dark:bg-teal-500/15 dark:text-teal-200',
  administrador: 'border-violet-300 bg-violet-50 text-violet-900 dark:border-violet-700/70 dark:bg-violet-500/15 dark:text-violet-200',
  prestatario:   'border-slate-300 bg-slate-50 text-slate-700 dark:border-slate-600/60 dark:bg-slate-500/15 dark:text-slate-300',
}

export function necesitaConfirmacion(rol, email) {
  const esInstitucional = email.trim().toLowerCase().endsWith(`@${DOMINIO_INSTITUCIONAL}`)
  return (esInstitucional && rol !== 'prestatario') || (rol === 'prestatario' && !esInstitucional)
}

function ModalCrearUsuario({
  datosIniciales = { ...DATOS_INICIALES_REGISTRO, rol: 'gestor' },
  erroresIniciales = {},
  onCerrar,
  onCreado,
  onSolicitarConfirmacionDominio,
}) {
  const [datos, setDatos] = useState({
    ...DATOS_INICIALES_REGISTRO,
    rol: 'gestor',
    ...datosIniciales,
  })
  const [errores, setErrores] = useState(erroresIniciales)
  const [enviando, setEnviando] = useState(false)

  useEffect(() => {
    function manejarEscape(evento) {
      if (evento.key === 'Escape' && !enviando) onCerrar()
    }
    document.addEventListener('keydown', manejarEscape)
    return () => document.removeEventListener('keydown', manejarEscape)
  }, [enviando, onCerrar])

  function actualizar(campo, valor) {
    setDatos((previos) => ({ ...previos, [campo]: valor }))
    setErrores((previos) => ({ ...previos, [campo]: undefined, formulario: undefined }))
  }

  async function manejarEnvio(evento) {
    evento.preventDefault()
    const erroresDelFormulario = validarDatosRegistro(datos, {
      exigirDominioInstitucional: false,
    })
    setErrores(erroresDelFormulario)
    if (Object.keys(erroresDelFormulario).length > 0) {
      return
    }

    const payload = construirDatosRegistroApi(
      { ...datos, rol: datos.rol || 'gestor' },
      { incluirRol: true },
    )
    if (necesitaConfirmacion(payload.rol, payload.email)) {
      onSolicitarConfirmacionDominio(payload, datos)
      return
    }

    setEnviando(true)
    try {
      await api.post('/usuarios/', payload)
      onCreado(payload)
    } catch (error) {
      if (error instanceof ErrorApi && error.datos) {
        setErrores(mapearErroresRegistroApi(error.datos))
      } else {
        setErrores({
          formulario: 'No se pudo conectar con el servidor. Inténtalo de nuevo.',
        })
      }
    } finally {
      setEnviando(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      onMouseDown={(evento) => {
        if (evento.target === evento.currentTarget && !enviando) onCerrar()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-crear-usuario-titulo"
        className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-borde bg-white p-6 shadow-2xl dark:bg-superficie"
      >
        <div className="mb-4 flex items-start justify-between gap-4">
          <div>
            <h3 id="modal-crear-usuario-titulo" className="text-lg font-bold text-texto">
              Crear nuevo usuario
            </h3>
            <p className="mt-1 text-sm text-texto-suave">
              Registra una cuenta manualmente. Se solicita confirmación para Gestores y Administradores
              con correo <strong>@{DOMINIO_INSTITUCIONAL}</strong>, y para Prestatarios con correo externo.
            </p>
          </div>
          <Boton variante="secundario" tamanio="pequeno" deshabilitado={enviando} onClick={onCerrar}>
            Cerrar
          </Boton>
        </div>

        <form onSubmit={manejarEnvio} noValidate className="grid gap-4">
          {errores.formulario && <ErrorAlerta mensaje={errores.formulario} />}

          <div className="grid gap-4 sm:grid-cols-2">
            <Campo
              etiqueta="Nombre"
              valor={datos.nombre}
              onCambio={(evento) => actualizar('nombre', evento.target.value)}
              error={errores.nombre}
              requerido
            />
            <Campo
              etiqueta="Apellido"
              valor={datos.apellido}
              onCambio={(evento) => actualizar('apellido', evento.target.value)}
              error={errores.apellido}
              requerido
            />
            <Campo
              etiqueta="Correo electrónico"
              tipo="email"
              valor={datos.email}
              onCambio={(evento) => actualizar('email', evento.target.value)}
              error={errores.email}
              placeholder="ejemplo@gmail.com"
              requerido
            />
            <Campo
              etiqueta="DNI"
              valor={datos.dni}
              onCambio={(evento) => actualizar('dni', evento.target.value)}
              error={errores.dni}
              maxLength={8}
              inputMode="numeric"
              ayuda="8 dígitos numéricos."
              requerido
            />
            <CampoTelefono
              etiqueta="Teléfono / Celular"
              valor={datos.telefono}
              onCambio={(evento) => actualizar('telefono', evento.target.value)}
              error={errores.telefono}
              requerido
            />
            <Campo
              etiqueta="Tipo de usuario"
              opciones={TIPOS_USUARIO}
              valor={datos.tipo}
              onCambio={(evento) => actualizar('tipo', evento.target.value)}
              requerido
            />
            <div className="flex flex-col gap-1">
              <label className="text-sm font-medium text-texto" htmlFor="modal-crear-rol">
                Rol <span className="text-red-500">*</span>
              </label>
              <select
                id="modal-crear-rol"
                value={datos.rol || 'gestor'}
                onChange={(evento) => actualizar('rol', evento.target.value)}
                className={`scheme-light w-full rounded-lg border px-3 py-2 text-sm transition focus:outline-none focus:ring-2 focus:ring-acento/50 dark:scheme-dark ${ESTILOS_SELECT_ROL[datos.rol || 'gestor']}`}
              >
                {OPCIONES_ROL_CREACION.map(({ valor, etiqueta }) => (
                  <option
                    key={valor}
                    value={valor}
                    className="bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-50"
                  >
                    {etiqueta}
                  </option>
                ))}
              </select>
              {errores.rol && <p className="text-xs text-red-600 dark:text-red-400">{errores.rol}</p>}
            </div>
            <Campo
              etiqueta="Facultad"
              valor={datos.facultad}
              onCambio={(evento) => actualizar('facultad', evento.target.value)}
              error={errores.facultad}
              requerido
            />
            <Campo
              etiqueta="Departamento / Carrera (opcional)"
              valor={datos.departamentoCarrera}
              onCambio={(evento) => actualizar('departamentoCarrera', evento.target.value)}
              error={errores.departamentoCarrera}
            />
            <Campo
              etiqueta="Contraseña inicial"
              tipo="password"
              valor={datos.password}
              onCambio={(evento) => actualizar('password', evento.target.value)}
              error={errores.password}
              ayuda="Mínimo 8 caracteres."
              requerido
            />
            <Campo
              etiqueta="Confirmar contraseña"
              tipo="password"
              valor={datos.confirmarPassword}
              onCambio={(evento) => actualizar('confirmarPassword', evento.target.value)}
              error={errores.confirmarPassword}
              ayuda="Repite la contraseña inicial."
              requerido
            />
          </div>

          <div className="mt-2 flex justify-end gap-2">
            <Boton variante="secundario" tipo="button" deshabilitado={enviando} onClick={onCerrar}>
              Cancelar
            </Boton>
            <Boton tipo="submit" cargando={enviando}>
              Crear usuario
            </Boton>
          </div>
        </form>
      </section>
    </div>
  )
}

export default ModalCrearUsuario
