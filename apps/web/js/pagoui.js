// Pantallas del pago en línea: confirmación, envío a Izipay (o simulador) y verificación al volver.
import { api } from './api.js';
import { confirmar } from './confirmar.js';
import { avisar, el } from './dom.js';
import { t } from './i18n.js';
import { claveResultadoPago, datosFormularioPago, esperarPago } from './pago.js';

export function botonPagar(solicitud, plan) {
  return el('button', { class: 'boton boton-secundario boton-pagar', type: 'button',
    onclick: ev => pagar(solicitud.id, plan.nombre, ev.currentTarget) }, t('pago.pagar'));
}

// Pide la orden al servidor, confirma con la persona (plan, monto y moneda) y la lleva a la pasarela.
export async function pagar(solicitudId, nombrePlan, boton) {
  if (boton) boton.disabled = true;
  let enviado = false;
  try {
    let r;
    try { r = await api.pagarSolicitud(solicitudId); }
    catch (e) { avisar(e.message); return; }
    let datos;
    try { datos = datosFormularioPago(r); } catch { avisar(t('pago.no_disponible')); return; }
    const nota = r.simulado ? ` ${t('pago.nota_simulador')}` : '';
    const ok = await confirmar({ titulo: t('pago.titulo'),
      mensaje: `${t('pago.msg', { plan: nombrePlan, monto: r.monto, moneda: r.moneda })}${nota}`,
      aceptar: r.simulado ? t('pago.pagar_sim') : t('pago.pagar') });
    if (!ok) return;
    const form = el('form', { method: 'post', action: datos.accion, hidden: true },
      datos.campos.map(([name, value]) => el('input', { type: 'hidden', name, value })));
    document.body.append(form);
    enviado = true;
    form.submit();
  } finally { if (boton && !enviado) boton.disabled = false; }
}

// Al volver de la pasarela: espera la confirmación y muestra el resultado.
export async function verificarRetorno(ordenId, destino, alTerminar) {
  history.replaceState(null, '', '#/mi-espacio?pestana=negocio');   // para no repetir al recargar
  const cartel = el('p', { class: 'aviso-plan aviso-pago', role: 'status' }, t('pago.verificando'));
  destino.prepend(cartel);
  let r = null;
  try { r = await esperarPago(ordenId, api.estadoPago); } catch (e) { r = { estado: 'error', mensaje: e.message }; }
  cartel.remove();
  const clave = claveResultadoPago(r && r.estado, r && r.tipo);
  avisar(clave ? t(clave) : r && r.estado === 'error' ? r.mensaje : t('pago.sin_confirmar'));
  if (r && r.estado === 'pagada' && destino.isConnected) alTerminar();
}
