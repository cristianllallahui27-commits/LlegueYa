// Edición y baja de un negocio por su dueño (pestaña «Mi negocio»). Solo se muestran los campos que permite su plan vigente;
// el servidor vuelve a validar todo. Fotos, productos y carta se gestionan al registrar el negocio o con su propio botón.
import { api } from './api.js';
import { confirmar } from './confirmar.js';
import { avisar, el, icono } from './dom.js';
import { t } from './i18n.js';
import { fechaLima } from './util.js';

const campo = (id, etiqueta, control) => el('div', { class: 'campo' }, el('label', { class: 'etiqueta', for: id }, etiqueta), control);

export function ventanaEditarNegocio(s, niveles, alGuardar) {
  const l = (niveles.find(n => n.id === s.nivel) || niveles[0]).limites;
  const entrada = (id, valor, max, extra = {}) => el('input', { id, name: id, value: valor || '', maxlength: max, ...extra });
  const nombre = entrada('ed-negocio', s.negocio, 120, { required: true });
  const desc = el('textarea', { id: 'ed-descripcion', name: 'descripcion', rows: 4, maxlength: l.descripcion, required: true });
  desc.value = s.descripcion || '';
  const direccion = entrada('ed-direccion', s.direccion, 160, { required: true });
  const contacto = entrada('ed-contacto', s.contacto, 120, { required: true });
  const whatsapp = l.contacto ? entrada('ed-whatsapp', s.whatsapp, 20, { inputmode: 'tel', placeholder: '51999999999' }) : null;
  const horario = l.completo ? entrada('ed-horario', s.horario, 120, { placeholder: t('neg.horario_ej') }) : null;
  const enlace = l.completo ? entrada('ed-enlace', s.enlace, 200, { type: 'url', placeholder: 'https://' }) : null;
  const servicios = l.servicios > 0 ? entrada('ed-servicios', (s.servicios || []).join(', '), 600) : null;
  const habitaciones = l.capacidad ? entrada('ed-habitaciones', s.habitaciones ?? '', 5, { type: 'number', min: 0, inputmode: 'numeric' }) : null;
  const aforo = l.capacidad ? entrada('ed-aforo', s.capacidad ?? '', 5, { type: 'number', min: 0, inputmode: 'numeric' }) : null;

  const cuerpo = el('div', { class: 'negocio-modal-cuerpo' },
    campo('ed-negocio', t('neg.nombre'), nombre),
    campo('ed-descripcion', t('neg.ofreces'), desc),
    campo('ed-direccion', t('neg.direccion'), direccion),
    campo('ed-contacto', t('neg.contacto'), contacto),
    whatsapp ? campo('ed-whatsapp', 'WhatsApp', whatsapp) : null,
    horario ? campo('ed-horario', t('neg.horario'), horario) : null,
    enlace ? campo('ed-enlace', t('neg.enlace'), enlace) : null,
    servicios ? campo('ed-servicios', t('neg.servicios'), servicios) : null,
    habitaciones ? campo('ed-habitaciones', t('neg.habitaciones'), habitaciones) : null,
    aforo ? campo('ed-aforo', t('neg.aforo'), aforo) : null);

  const cerrar = () => { d.close(); };
  const pie = el('div', { class: 'negocio-modal-pie' }, el('div', { class: 'negocio-acciones' },
    el('button', { class: 'boton boton-borde', type: 'button', onclick: cerrar }, t('btn.cancelar')),
    el('button', { class: 'boton boton-principal', type: 'submit' }, t('btn.guardar_cambios'))));
  const form = el('form', { class: 'form-plan form-negocio form-modal', novalidate: true }, cuerpo, pie);
  const d = el('dialog', { class: 'dialogo-negocio', 'aria-labelledby': 'editar-negocio-titulo' },
    el('header', { class: 'negocio-modal-cab' }, el('h2', { id: 'editar-negocio-titulo' }, t('neg.editar_titulo')),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('btn.cerrar'), onclick: cerrar }, icono('cerrar'))),
    form);
  d.addEventListener('close', () => { document.body.classList.remove('modal-abierto'); d.remove(); });

  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const datos = { negocio: nombre.value.trim(), descripcion: desc.value.trim(), direccion: direccion.value.trim(), contacto: contacto.value.trim() };
    if (!datos.negocio || !datos.descripcion || !datos.contacto) { avisar(t('neg.completa')); return; }
    if (datos.direccion.length < 8) { avisar(t('neg.direccion_completa')); return; }
    if (whatsapp) datos.whatsapp = whatsapp.value.trim();
    if (horario) { datos.horario = horario.value.trim(); datos.enlace = enlace.value.trim(); }
    if (servicios) datos.servicios = servicios.value.split(',').map(x => x.trim()).filter(Boolean);
    if (habitaciones) {
      if (habitaciones.value !== '') datos.habitaciones = Number(habitaciones.value);
      if (aforo.value !== '') datos.capacidad = Number(aforo.value);
    }
    if (!(await confirmar({ titulo: t('neg.editar_titulo'), mensaje: t('neg.editar_msg', { negocio: datos.negocio }), aceptar: t('btn.guardar_cambios') }))) return;
    const boton = form.querySelector('button[type="submit"]');
    boton.disabled = true;
    try {
      await api.cambiarDatosNegocio(s.id, datos);
      d.close(); avisar(t('neg.editado')); alGuardar();
    } catch (e) { avisar(e.message); }
    finally { boton.disabled = false; }
  });
  document.body.append(d);
  document.body.classList.add('modal-abierto');
  d.showModal();
  nombre.focus();
}

// «Editar» (los guías editan su ficha, que ya tiene su botón) y «Dar de baja». La baja no se ofrece mientras haya un plan con fecha
// de fin vigente: el botón queda desactivado con la fecha, sin hablar de otros planes.
export function gestionNegocio(s, niveles, recargar) {
  if (!['pendiente', 'aprobada'].includes(s.estado)) return null;
  const baja = s.baja || { permitida: true, desde: null, motivo: null };
  const motivo = baja.permitida ? '' : baja.motivo === 'pago' ? t('neg.baja_pago') : t('neg.baja_desde', { fecha: fechaLima(baja.desde) });
  const botonBaja = el('button', { class: 'boton boton-borde', type: 'button', disabled: !baja.permitida || null,
    title: motivo || null,
    onclick: async () => {
      if (!(await confirmar({ titulo: t('neg.baja_titulo'), mensaje: t('neg.baja_msg', { negocio: s.negocio }), aceptar: t('neg.baja'), peligro: true }))) return;
      try { await api.darDeBajaNegocio(s.id); avisar(t('neg.baja_hecha')); recargar(); }
      catch (e) { avisar(e.message); }
    } }, icono('papelera'), t('neg.baja'));
  return el('div', { class: 'gestion-carta' },
    el('div', { class: 'post-pie' },
      s.rubro === 'guia' ? null : el('button', { class: 'boton boton-borde', type: 'button', onclick: () => ventanaEditarNegocio(s, niveles, recargar) }, icono('editar'), t('neg.editar')),
      botonBaja),
    baja.permitida ? null : el('p', { class: 'nota' }, motivo));
}
