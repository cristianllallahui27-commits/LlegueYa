// Pantallas del pago en línea: confirmación, envío a Izipay (o simulador) y verificación al volver.
import { api } from './api.js';
import { confirmar, pedirTexto } from './confirmar.js';
import { avisar, el, icono } from './dom.js';
import { fechaHoraLima, t } from './i18n.js';
import { operacionValida } from './negocio-logica.js';
import { claveResultadoPago, datosFormularioPago, esperarPago } from './pago.js';
import { precioPlan } from './util.js';

// Botón de pago de un negocio. Si el plan trae link de Izipay (Link de Pago), el flujo es: copiar el código, pagar en Izipay
// y avisar con el número de operación («Ya pagué»); si no, el cobro en línea de siempre (Izipay con claves o simulador).
export function botonPagar(solicitud, plan, alTerminar = null) {
  if (plan && plan.link_pago) return bloquePagoLink(solicitud, plan, alTerminar);
  return el('button', { class: 'boton boton-secundario boton-pagar', type: 'button',
    onclick: ev => pagar(solicitud.id, plan.nombre, ev.currentTarget) }, t('pago.pagar'));
}

// Ofrece pagar justo después de pedir el plan.
export async function ofrecerPago(solicitud, plan, alTerminar = null) {
  if (plan && plan.link_pago) return abrirPagoLink(solicitud, plan, alTerminar);
  return pagar(solicitud.id, plan.nombre);
}

function bloquePagoLink(solicitud, plan, alTerminar) {
  const r = solicitud.pago_reportado;
  if (r) {
    return el('div', { class: 'pago-reportado', role: 'status' },
      el('p', { class: 'aviso-plan aviso-pago' }, icono('reloj', 'ico ico-mini'), ` ${t('pago.link_reportado')}`),
      el('p', { class: 'nota' }, t('pago.link_reportado_det', { op: r.operacion, fecha: fechaHoraLima(r.fecha) })),
      el('button', { class: 'boton boton-texto', type: 'button', onclick: () => abrirPagoLink(solicitud, plan, alTerminar) }, t('pago.link_corregir')));
  }
  return el('button', { class: 'boton boton-secundario boton-pagar', type: 'button',
    onclick: () => abrirPagoLink(solicitud, plan, alTerminar) }, t('pago.link_btn'));
}

async function copiar(texto) {
  try { await navigator.clipboard.writeText(texto); avisar(t('pago.link_copiado')); }
  catch { avisar(t('pago.link_no_copio')); }
}

// Pide el número de operación, confirma y avisa a administración (queda «por verificar»).
async function reportar(solicitud, alTerminar, cerrar) {
  let op = '', mensaje = t('pago.link_op_msg');
  for (;;) {
    const v = await pedirTexto({ titulo: t('pago.link_op_titulo'), mensaje, aceptar: t('btn.continuar'), ayuda: t('pago.link_op_ph') });
    if (v === null) return;
    if (operacionValida(v)) { op = v.trim(); break; }
    mensaje = t('pago.link_op_invalido');
  }
  if (!(await confirmar({ titulo: t('pago.link_confirmar_titulo'), mensaje: t('pago.link_confirmar_msg', { op: op.toUpperCase() }), aceptar: t('pago.link_confirmar_ok') }))) return;
  try { await api.reportarPago(solicitud.id, op); avisar(t('pago.link_enviado')); cerrar(); if (alTerminar) alTerminar(); }
  catch (e) { avisar(e.message); }
}

// Ventana de pago con el link de Izipay: código de solicitud (con «Copiar»), enlace en pestaña nueva y «Ya pagué».
export async function abrirPagoLink(solicitud, plan, alTerminar = null) {
  let simulador = false;
  try { simulador = !!((await api.planes()).pagos || {}).simulador; } catch { /* sin simulador */ }
  return new Promise(resolver => {
    const codigo = solicitud.codigo_pago || '';
    const d = el('dialog', { class: 'dialogo confirmar pago-link', 'aria-labelledby': 'pago-link-titulo' });
    const cerrar = () => { d.close(); d.remove(); resolver(); };
    d.addEventListener('cancel', ev => { ev.preventDefault(); cerrar(); });
    d.append(el('div', { class: 'confirmar-cuerpo' },
      el('h2', { id: 'pago-link-titulo' }, t('pago.link_titulo')),
      el('p', {}, t('pago.link_resumen', { plan: plan.nombre, monto: precioPlan(plan).split(' / ')[0] })),
      el('p', { class: 'etiqueta' }, t('pago.link_codigo')),
      el('div', { class: 'pago-codigo' },
        el('code', { class: 'pago-codigo-texto', tabindex: '0' }, codigo),
        el('button', { class: 'boton boton-borde', type: 'button', onclick: () => copiar(codigo) }, t('pago.link_copiar'))),
      el('p', { class: 'nota' }, t('pago.link_pegar')),
      el('a', { class: 'boton boton-principal boton-pagar', href: plan.link_pago, target: '_blank', rel: 'noopener noreferrer' }, t('pago.link_abrir')),
      el('p', { class: 'nota' }, t('pago.link_luego')),
      el('div', { class: 'confirmar-acciones' },
        el('button', { class: 'boton boton-borde', type: 'button', onclick: cerrar }, t('btn.cerrar')),
        el('button', { class: 'boton boton-secundario', type: 'button', onclick: () => reportar(solicitud, alTerminar, cerrar) }, t('pago.link_ya_pague'))),
      simulador ? el('button', { class: 'boton boton-texto', type: 'button', onclick: () => { cerrar(); pagar(solicitud.id, plan.nombre); } }, t('pago.sim_btn')) : null));
    document.body.append(d);
    d.showModal();
  });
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
