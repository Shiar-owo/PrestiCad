function normalizarTexto(valor) {
  return String(valor ?? '')
    .trim()
    .toLocaleLowerCase('es')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
}

export function filtrarReservasPorPrestatario(reservas = [], { dni = '', nombre = '' } = {}) {
  const lista = Array.isArray(reservas) ? reservas : []
  const dniFiltro = String(dni ?? '').trim()
  const nombreFiltro = normalizarTexto(nombre)

  if (!dniFiltro && !nombreFiltro) return lista

  return lista.filter((reserva) => {
    const usuario = reserva?.usuario || {}
    const coincideDni = !dniFiltro || String(usuario.dni ?? '').includes(dniFiltro)
    const coincideNombre =
      !nombreFiltro || normalizarTexto(usuario.nombre_completo).includes(nombreFiltro)
    return coincideDni && coincideNombre
  })
}
