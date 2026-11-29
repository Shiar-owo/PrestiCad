import { useContext } from 'react'
import { Navigate, Route, Routes } from 'react-router'

import SesionContext from '../contextos/SesionContext'
import PanelPrivado from '../components/layout/PanelPrivado'
import { RedirigirAutenticado, RequerirRol, RequerirSesion } from './Guards'
import CatalogoMateriales from '../pages/CatalogoMateriales'
import Login from '../pages/Login'
import RegistroUsuario from '../pages/RegistroUsuario'
import PanelInicio from '../pages/PanelInicio'
import MisPrestamos from '../prestamos/MisPrestamos'
import MisReservas from '../pages/MisReservas'
import ReservarMaterial from '../pages/ReservarMaterial'
import ColaReservas from '../pages/ColaReservas'
import HistorialReservas from '../pages/HistorialReservas'
import GestionarReservas, { SeccionGestionReservasLayout } from '../pages/GestionarReservas'
import HistorialPrestamos from '../prestamos/HistorialPrestamos'
import HistorialMaterial from '../prestamos/HistorialMaterial'
import Materiales from '../pages/Materiales'
import RegistrarPrestamo from '../pages/RegistrarPrestamo'
import DevolucionPrestamo from '../pages/DevolucionPrestamo'
import SeleccionarPrestamoDevolucion from '../pages/SeleccionarPrestamoDevolucion'
import GestionarPrestamos, {
  SeccionGestionPrestamosLayout,
} from '../pages/GestionarPrestamos'
import ReportesDanos from '../pages/ReportesDanos'
import PerfilUsuario from '../pages/PerfilUsuario'
import UsuariosRoles from '../pages/UsuariosRoles'
import DiasNoLaborables from '../pages/DiasNoLaborables'
import Pagina404 from '../pages/Pagina404'

function RutaLogin() {
  const { iniciarSesion } = useContext(SesionContext)
  return <Login onLoginExitoso={iniciarSesion} />
}

function RutaPerfil() {
  const { actualizarPerfil } = useContext(SesionContext)
  return <PerfilUsuario onPerfilActualizado={actualizarPerfil} />
}

function Rutas() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/catalogo" replace />} />

      <Route path="/catalogo" element={<CatalogoMateriales />} />

      <Route
        path="/login"
        element={
          <RedirigirAutenticado>
            <RutaLogin />
          </RedirigirAutenticado>
        }
      />
      <Route
        path="/registro"
        element={
          <RedirigirAutenticado>
            <RegistroUsuario />
          </RedirigirAutenticado>
        }
      />

      <Route
        path="/panel"
        element={
          <RequerirSesion>
            <PanelPrivado />
          </RequerirSesion>
        }
      >
        <Route index element={<PanelInicio />} />
        <Route
          path="prestamos"
          element={
            <RequerirRol roles={['prestatario']}>
              <MisPrestamos />
            </RequerirRol>
          }
        />
        <Route
          path="reservas"
          element={
            <RequerirRol roles={['prestatario']}>
              <MisReservas />
            </RequerirRol>
          }
        />
        <Route
          path="reservas/nueva"
          element={
            <RequerirRol roles={['prestatario']}>
              <ReservarMaterial />
            </RequerirRol>
          }
        />
        <Route path="perfil" element={<RutaPerfil />} />
        <Route
          path="inventario"
          element={
            <RequerirRol roles={['gestor', 'administrador']}>
              <Materiales />
            </RequerirRol>
          }
        />
        <Route
          path="inventario/:materialId/historial"
          element={
            <RequerirRol roles={['gestor', 'administrador']}>
              <HistorialMaterial />
            </RequerirRol>
          }
        />
        <Route
          path="catalogo"
          element={
            <RequerirRol roles={['gestor', 'administrador']}>
              <CatalogoMateriales />
            </RequerirRol>
          }
        />
        <Route
          element={
            <RequerirRol roles={['gestor', 'administrador']}>
              <SeccionGestionPrestamosLayout />
            </RequerirRol>
          }
        >
          <Route path="gestion-prestamos" element={<GestionarPrestamos />} />
          <Route
            path="prestamo"
            element={
              <RequerirRol roles={['gestor', 'administrador']}>
                <RegistrarPrestamo />
              </RequerirRol>
            }
          />
          <Route
            path="devolucion"
            element={
              <RequerirRol roles={['gestor', 'administrador']}>
                <SeleccionarPrestamoDevolucion />
              </RequerirRol>
            }
          />
          <Route
            path="devolucion/:prestamoId"
            element={
              <RequerirRol roles={['gestor', 'administrador']}>
                <DevolucionPrestamo />
              </RequerirRol>
            }
          />
          <Route path="historial" element={<HistorialPrestamos />} />
          <Route path="reportes" element={<ReportesDanos />} />
        </Route>
        <Route
          path="cola-reservas"
          element={
            <RequerirRol roles={['gestor', 'administrador']}>
              <SeccionGestionReservasLayout />
            </RequerirRol>
          }
        >
          <Route index element={<GestionarReservas />} />
          <Route path="solicitudes" element={<ColaReservas modo="solicitudes" />} />
          <Route path="confirmadas" element={<ColaReservas modo="confirmadas" />} />
          <Route path="disponibilidad" element={<ColaReservas modo="disponibilidad" />} />
          <Route path="historial" element={<HistorialReservas />} />
        </Route>
      </Route>

      <Route
        path="/admin/roles"
        element={
          <RequerirSesion>
            <RequerirRol roles={['administrador']}>
              <UsuariosRoles />
            </RequerirRol>
          </RequerirSesion>
        }
      />
      <Route
        path="/admin/dias-no-laborables"
        element={
          <RequerirSesion>
            <RequerirRol roles={['administrador']}>
              <DiasNoLaborables />
            </RequerirRol>
          </RequerirSesion>
        }
      />

      <Route path="*" element={<Pagina404 />} />
    </Routes>
  )
}

export default Rutas
