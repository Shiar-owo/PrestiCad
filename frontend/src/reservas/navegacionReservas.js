export const OPCIONES_GESTION_RESERVAS = [
  {
    id: 'solicitudes-pendientes',
    etiqueta: 'Solicitudes pendientes',
    a: '/panel/cola-reservas/solicitudes',
    descripcion: 'Revisión de excepciones académicas pendientes.',
  },
  {
    id: 'reservas-confirmadas',
    etiqueta: 'Reservas confirmadas',
    a: '/panel/cola-reservas/confirmadas',
    descripcion: 'Reservas activas y pendientes de recojo.',
  },
  {
    id: 'disponibilidad',
    etiqueta: 'Disponibilidad',
    a: '/panel/cola-reservas/disponibilidad',
    descripcion: 'Consulta el calendario de ocupación por material.',
  },
  {
    id: 'historial-reservas',
    etiqueta: 'Historial de reservas',
    a: null,
    descripcion: 'Próximamente: cambios de estado, cancelaciones y reservas completadas.',
    proxima: true,
  },
]
