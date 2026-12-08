// Lógica pura del pago en línea (Izipay o su simulador): sin DOM, para poder probarla con Jest.

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const esOrdenValida = v => UUID.test(String(v || ''));

// Datos del formulario que se envía a la pasarela. Solo se admite una ruta de este mismo sitio o una dirección https.
export function datosFormularioPago(respuesta) {
  const accion = String((respuesta && respuesta.accion) || '');
  if (!(/^\/(?!\/)/.test(accion) || /^https:\/\/[^\s/]+/i.test(accion))) throw new Error('accion');
  const campos = Object.entries((respuesta && respuesta.campos) || {}).map(([k, v]) => [String(k), String(v)]);
  if (!campos.length) throw new Error('campos');
  return { accion, campos };
}

// Resultado final → clave de texto. `null`: todavía no es definitivo.
export function claveResultadoPago(estado, tipo) {
  if (estado === 'pagada') return tipo === 'cambio' ? 'pago.ok_cambio' : 'pago.ok_inicial';
  if (estado === 'rechazada') return 'pago.rechazado';
  if (estado === 'revisar') return 'pago.revisar';
  return null;
}

// Consulta cada `pausa` ms (máx. `intentos`) mientras la orden siga «creada» o «en_proceso».
export async function esperarPago(ordenId, consultar, { pausa = 2000, intentos = 15, dormir = ms => new Promise(r => setTimeout(r, ms)) } = {}) {
  let ultimo = null;
  for (let i = 0; i < intentos; i++) {
    ultimo = await consultar(ordenId);
    if (!ultimo || (ultimo.estado !== 'creada' && ultimo.estado !== 'en_proceso')) return ultimo;
    if (i < intentos - 1) await dormir(pausa);
  }
  return { ...(ultimo || {}), estado: 'pendiente' };   // tiempo agotado
}
