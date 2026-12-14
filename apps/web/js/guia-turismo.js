// Guía de turismo acreditado: su acreditación (privada) y «Proponer un lugar» en «Mi negocio».
// Solo propone lugares de Arqueología o Naturaleza; se publican al instante con su nombre y administración puede editarlos o retirarlos.
import { api } from './api.js';
import { confirmar } from './confirmar.js';
import { avisar, el, icono, vaciar } from './dom.js';
import { t } from './i18n.js';
import { mensajePreparando, prepararParaSubir } from './imagen.js';
import { textoPlanGuia, ventanaEditarFicha } from './guia-ficha.js';
import { TIPOS_PROPUESTA, diasDePrueba, problemaPropuesta } from './negocio-logica.js';
import { TIPOS } from './util.js';
import { selectorUbicacion } from './vistas/mapa.js';

const MAX_FOTOS = 8;
const RUTA_ACRED = /^\/api\/v1\/publicidad\/acreditaciones\/[\w.-]+$/;

// Formulario en una ventana. `alPublicar` se llama al enviar la propuesta (queda en revisión; no se publica sola).
function ventanaProponer(s, alPublicar) {
  const campo = (id, etiqueta, control, ayuda) => el('div', { class: 'campo' }, el('label', { class: 'etiqueta', for: id }, etiqueta), control,
    ayuda ? el('p', { class: 'nota' }, ayuda) : null);
  const fotos = [];                       // [{ url, miniatura }] ya subidas al servidor
  const miniaturas = el('div', { class: 'fotos-negocio' });
  const notaFotos = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' });
  const elegir = el('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp,image/heic,image/heif', multiple: true, hidden: true });
  const botonFotos = el('button', { class: 'boton boton-borde', type: 'button', onclick: () => elegir.click() }, icono('foto'), t('guia.agregar_fotos'));
  const pintarFotos = () => {
    vaciar(miniaturas, fotos.map((f, i) => el('figure', { class: 'foto-negocio' },
      el('img', { src: f.url, alt: t('neg.foto_alt', { n: i + 1 }) }),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('neg.quitar_foto', { n: i + 1 }), onclick: () => { fotos.splice(i, 1); pintarFotos(); } }, icono('cerrar')))));
    notaFotos.textContent = t('neg.fotos_nota', { n: fotos.length, tope: MAX_FOTOS });
    botonFotos.hidden = fotos.length >= MAX_FOTOS;
  };
  elegir.addEventListener('change', async () => {
    const elegidas = [...elegir.files].slice(0, MAX_FOTOS - fotos.length);
    elegir.value = '';
    botonFotos.disabled = true;
    try {
      for (const archivo of elegidas) {
        notaFotos.textContent = mensajePreparando();
        const lista = await prepararParaSubir(archivo);
        notaFotos.textContent = t('guia.subiendo_foto');
        fotos.push({ url: (await api.subirFotoPropuesta(lista)).url });
      }
    } catch (e) { avisar(e.message); }
    finally { botonFotos.disabled = false; pintarFotos(); }
  });
  const tipo = el('select', { id: 'prop-tipo', name: 'tipo', required: true },
    TIPOS_PROPUESTA.map(id => el('option', { value: id }, TIPOS[id])));
  const nota = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' });
  const form = el('form', { class: 'form-plan form-lugar', novalidate: true },
    el('p', { class: 'nota' }, t('guia.proponer_intro', { guia: s.negocio })),
    el('div', { class: 'fila-campos' },
      campo('prop-nombre', t('adm.nombre'), el('input', { id: 'prop-nombre', name: 'nombre', required: true, minlength: 3, maxlength: 120 })),
      campo('prop-tipo', t('adm.tipo'), tipo, t('guia.tipos_ayuda'))),
    campo('prop-destino', t('adm.destino'), el('input', { id: 'prop-destino', name: 'destino', required: true, maxlength: 120, placeholder: t('guia.destino_ph') })),
    campo('prop-desc', t('adm.que_es'), el('textarea', { id: 'prop-desc', name: 'descripcion', rows: 5, required: true, minlength: 20, maxlength: 4000, placeholder: t('adm.que_es_ph') })),
    campo('prop-llegar', t('adm.como_llegar'), el('textarea', { id: 'prop-llegar', name: 'como_llegar', rows: 2, maxlength: 1000 })),
    el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('adm.ubicacion_mapa')), selectorUbicacion({ ayuda: t('guia.ubicacion_ayuda') })),
    campo('prop-fuente', t('guia.fuente'), el('input', { id: 'prop-fuente', name: 'fuente_url', type: 'url', placeholder: 'https://', maxlength: 500 }), t('guia.fuente_ayuda')),
    el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('guia.fotos_lugar')), notaFotos, miniaturas, botonFotos, elegir),
    nota,
    el('div', { class: 'negocio-acciones' },
      el('button', { class: 'boton boton-borde', type: 'button', onclick: () => pedirCierre() }, t('btn.cancelar')),
      el('button', { class: 'boton boton-principal', type: 'submit' }, t('guia.publicar'))));
  const sucio = () => fotos.length > 0 || [...form.elements].some(e => e.name && !e.closest('.mapa-selector') && e.tagName !== 'BUTTON' && e.name !== 'tipo' && String(e.value).trim() !== '');
  let preguntando = false;
  const pedirCierre = async () => {
    if (preguntando) return;
    if (sucio()) {
      preguntando = true;
      const descartar = await confirmar({ titulo: t('neg.descartar'), mensaje: t('neg.descartar_msg'), aceptar: t('neg.descartar_ok'), cancelar: t('neg.seguir'), peligro: true });
      preguntando = false;
      if (!descartar) return;
    }
    dialogo.close();
  };
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const d = new FormData(form);
    const datos = {
      nombre: String(d.get('nombre') || '').trim(), tipo: d.get('tipo'), destino: String(d.get('destino') || '').trim(),
      descripcion: String(d.get('descripcion') || '').trim(), como_llegar: String(d.get('como_llegar') || '').trim(),
      fuente_url: String(d.get('fuente_url') || '').trim(),
      lat: d.get('lat') ? Number(d.get('lat')) : null, lon: d.get('lon') ? Number(d.get('lon')) : null,
      fotos: fotos.map(f => ({ url: f.url })),
    };
    const problema = problemaPropuesta(datos);
    if (problema) { avisar(t(`guia.falta_${problema}`)); return; }
    if (!(await confirmar({ titulo: t('guia.publicar'), mensaje: t('guia.publicar_msg', { nombre: datos.nombre, guia: s.negocio }), aceptar: t('guia.publicar') }))) return;
    const boton = form.querySelector('button[type="submit"]');
    boton.disabled = true; nota.textContent = t('adm.guardando');
    try {
      const lugar = await api.proponerLugar(datos);
      avisar(t('guia.publicado'));
      dialogo.close();
      alPublicar(lugar);
    } catch (e) { nota.textContent = e.message; boton.disabled = false; }
  });
  const dialogo = el('dialog', { class: 'dialogo-negocio', 'aria-labelledby': 'propuesta-titulo' },
    el('header', { class: 'negocio-modal-cab' },
      el('h2', { id: 'propuesta-titulo' }, t('guia.proponer')),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('btn.cerrar'), onclick: pedirCierre }, icono('cerrar'))),
    el('div', { class: 'negocio-modal-cuerpo' }, form));
  dialogo.addEventListener('cancel', ev => { ev.preventDefault(); pedirCierre(); });   // Escape
  dialogo.addEventListener('close', () => { document.body.classList.remove('modal-abierto'); dialogo.remove(); });
  document.body.append(dialogo);
  document.body.classList.add('modal-abierto');
  dialogo.showModal();
  pintarFotos();
  dialogo.querySelector('#prop-nombre').focus();
  const medir = () => window.dispatchEvent(new Event('resize'));   // el mapa se mide al abrir la ventana
  requestAnimationFrame(() => requestAnimationFrame(medir));
  setTimeout(medir, 300);
}

// Bloque de «Mi negocio» para un negocio del rubro «Guía de turismo»; null para los demás rubros.
export function bloqueGuia(s) {
  if (s.rubro !== 'guia') return null;
  const a = s.acreditacion;
  const ver = a && RUTA_ACRED.test(a.url || '')
    ? el('a', { class: 'boton boton-texto', href: a.url, target: '_blank', rel: 'noopener noreferrer' }, icono('ojo'), t('neg.acred_ver')) : null;
  const estado = s.guia_acreditado ? t('guia.acreditado')
    : s.estado === 'pendiente' ? t('guia.pendiente') : s.estado === 'rechazada' ? t('guia.rechazada') : t('guia.no_vigente');
  // Lo que propuso: queda en revisión hasta que administración lo publique o lo rechace (con un motivo).
  const propuestas = el('div', { class: 'propuestas-guia' });
  const cargarPropuestas = async () => {
    if (!s.guia_acreditado) return;
    try {
      const { items } = await api.misPropuestas();
      vaciar(propuestas, items.length ? [el('strong', {}, t('guia.mis_propuestas')), el('ul', { class: 'lista-simple' }, items.map(p => el('li', {},
        el('span', {}, `${p.nombre} · `), el('span', { class: `etiqueta-estado ${p.estado === 'publicado' ? 'verificado' : p.estado === 'rechazado' ? 'demo' : 'revision'}` }, t(`guia.prop_${p.estado}`)),
        p.estado === 'rechazado' && p.motivo_rechazo ? el('p', { class: 'nota' }, t('guia.prop_motivo', { motivo: p.motivo_rechazo })) : null)))] : null);
    } catch (e) { vaciar(propuestas); }
  };
  cargarPropuestas();
  return el('div', { class: 'gestion-carta bloque-guia' },
    el('strong', {}, t('neg.acred')),
    el('p', { class: 'nota' }, icono('candado', 'ico ico-mini'), ` ${t('neg.acred_privada')}`),
    el('p', { class: 'nota' }, estado),
    s.en_prueba ? el('p', { class: 'aviso-plan', role: 'status' }, icono('campana', 'ico ico-mini'), ` ${t('guia.prueba_quedan', { n: diasDePrueba(s) ?? 0 })} `, textoPlanGuia('guia.prueba_pagar')) : null,
    el('div', { class: 'post-pie' }, ver,
      !['rechazada', 'retirada'].includes(s.estado) ? el('button', { class: 'boton boton-borde', type: 'button', onclick: () => ventanaEditarFicha(s, () => { location.reload(); }) }, t('guia.editar_ficha')) : null,
      s.guia_acreditado ? el('button', { class: 'boton boton-principal', type: 'button',
        onclick: () => ventanaProponer(s, () => cargarPropuestas()) }, icono('mas'), t('guia.proponer')) : null),
    propuestas);
}
