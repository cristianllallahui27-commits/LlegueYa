// Negocios por nivel: comparación de planes (Básico, Plus, Premium), formulario que se adapta
// al plan elegido y ficha pública que muestra más detalle cuanto mayor es el plan.
import { api } from '../api.js';
import { carruselNegocio } from '../componentes.js';
import { confirmar } from '../confirmar.js';
import { avisar, el, icono, vaciar } from '../dom.js';
import { fechaLima, limpiarOfertas, precioPlan, precioSoles, rucValido } from '../util.js';
import { mensajePreparando, prepararParaSubir } from '../imagen.js';
import { t } from '../i18n.js';
import { botonPagar, pagar } from '../pagoui.js';
import { selectorUbicacion } from './mapa.js';

const SERVICIOS = ['Wifi', 'Desayuno incluido', 'Agua caliente', 'Baño privado', 'Estacionamiento', 'Lavandería',
  'Recojo del hotel', 'Guía bilingüe', 'Atención en quechua', 'Atención en inglés', 'Opciones vegetarianas',
  'Delivery', 'Pago con Yape o Plin', 'Pago con tarjeta', 'Acceso para silla de ruedas', 'Apto para niños'];

const nivelDe = (niveles, plan) => niveles.find(n => n.id === plan.nivel) || niveles[0];

// ---------------------------------------------------------------- Comparación de planes
// `opciones.actual` (el plan vigente del negocio) activa el modo «cambiar de plan»: marca el actual, no ofrece «renovar» el
// Básico y no repite la nota de gratuidad del registro.
function tarjetaPlan(plan, nivel, alElegir, opciones = {}) {
  const { actual } = opciones;
  const esActual = !!actual && actual.id === plan.id;
  const bloqueada = !!actual && actual.nivel === 'basico' && plan.nivel === 'basico';
  const tarjeta = el('div', { class: `plan-tarjeta plan-${nivel.id}${esActual ? ' plan-actual' : ''}${bloqueada ? ' plan-bloqueada' : ''}`,
    role: 'button', tabindex: bloqueada ? '-1' : '0', 'aria-haspopup': 'dialog', 'aria-disabled': bloqueada ? 'true' : null,
    'aria-label': bloqueada ? t('neg.plan_actual_aria', { plan: plan.nombre }) : t('neg.elegir_plan_aria', { plan: plan.nombre }) },
    esActual ? el('span', { class: 'plan-cinta' }, t('neg.tu_plan_actual')) : null,
    nivel.id === 'premium' && !esActual ? el('span', { class: 'plan-cinta' }, t('neg.vitrina')) : null,
    el('span', { class: 'plan-nombre' }, plan.nombre),
    el('span', { class: 'plan-precio' }, precioPlan(plan)),
    el('span', { class: 'plan-lema' }, nivel.lema),
    el('ul', { class: 'plan-beneficios' }, nivel.beneficios.map(b => el('li', {}, icono('check', 'ico ico-mini'), b))),
    plan.gratuidad_inicial && !actual ? el('span', { class: 'nota' }, t('neg.una_vez')) : null,
    el('span', { class: 'plan-elegir', 'aria-hidden': 'true' }, bloqueada ? t('neg.plan_actual') : esActual ? t('neg.renovar') : t('neg.elegir')));
  if (bloqueada) return tarjeta;
  tarjeta.addEventListener('click', () => alElegir(plan));
  tarjeta.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); alElegir(plan); } });
  return tarjeta;
}

export function comparacionPlanes(planes, niveles, alElegir, opciones = {}) {
  const orden = { basico: 0, plus: 1, premium: 2 };
  const lista = [...planes].sort((a, b) => orden[a.nivel] - orden[b.nivel] || Number(a.precio) - Number(b.precio));
  return el('div', { class: 'planes-negocio', role: 'group', 'aria-label': t('neg.planes_aria') },
    lista.map(p => tarjetaPlan(p, nivelDe(niveles, p), alElegir, opciones)));
}

// ---------------------------------------------------------------- Editores de filas
function editorFilas({ max, nombre, campos, agregarTexto }) {
  const lista = el('div', { class: 'ofertas-editor' });
  const agregar = el('button', { class: 'boton boton-borde', type: 'button' }, icono('mas'), agregarTexto);
  const fila = () => {
    const n = lista.children.length + 1;
    const f = el('div', { class: `oferta-fila oferta-fila-${campos.length}` },
      campos.map(c => c.multilinea
        ? el('textarea', { name: `${nombre}_${c.id}`, 'aria-label': `${t(c.etiqueta)} ${n}`, placeholder: t(c.ayuda), maxlength: c.max, rows: 2 })
        : el('input', { name: `${nombre}_${c.id}`, 'aria-label': `${t(c.etiqueta)} ${n}`, placeholder: t(c.ayuda), maxlength: c.max, type: c.tipo || 'text', min: c.tipo === 'number' ? 0 : null, step: c.tipo === 'number' ? '0.01' : null })),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('neg.quitar_fila', { n }), onclick: () => { f.remove(); revisar(); } }, icono('cerrar')));
    lista.append(f);
    revisar();
  };
  const revisar = () => {
    const tope = max();
    while (lista.children.length > tope) lista.lastElementChild.remove();
    agregar.hidden = lista.children.length >= tope;
  };
  agregar.addEventListener('click', fila);
  return { nodo: [lista, agregar], fila, revisar, lista };
}

const CAMPOS_OFERTA = [
  { id: 'nombre', etiqueta: 'neg.of_nombre', ayuda: 'neg.of_nombre_ej', max: 80 },
  { id: 'precio', etiqueta: 'neg.of_precio', ayuda: 'neg.of_precio_ej', tipo: 'number' },
  { id: 'detalle', etiqueta: 'neg.of_detalle', ayuda: 'neg.of_detalle_ej', max: 200 },
];

function leerFilas(fd, nombre, ids) {
  const columnas = ids.map(id => fd.getAll(`${nombre}_${id}`));
  return columnas[0].map((_, i) => Object.fromEntries(ids.map((id, j) => [id, String(columnas[j][i] || '').trim()])));
}

// Sección que solo se habilita desde cierto nivel. Si el plan no la incluye, se ve bloqueada con la invitación a subir.
function seccion(titulo, desde, ...hijos) {
  const aviso = el('p', { class: 'seccion-bloqueada-aviso' }, icono('candado', 'ico ico-mini'), ` ${t('neg.desde_plan', { plan: desde })}`);
  const fs = el('fieldset', { class: 'grupo seccion-plan', dataset: { desde } }, el('legend', { class: 'etiqueta' }, titulo), aviso, ...hijos);
  return fs;
}

// ---------------------------------------------------------------- Formulario
function construirFormulario(rubros, planes, niveles, planInicial, alEnviar, alCancelar) {
  let nivel = null;
  const requisitos = el('ul', { class: 'requisitos lectura' });
  const rubro = el('select', { id: 'neg-rubro', name: 'rubro', required: true },
    el('option', { value: '' }, t('neg.elige_rubro')), rubros.map(r => el('option', { value: r.id }, r.nombre)));
  rubro.addEventListener('change', () => {
    const r = rubros.find(x => x.id === rubro.value);
    vaciar(requisitos, r ? r.requisitos.map(q => el('li', {}, q)) : []);
  });

  // Descripción con contador según el plan
  const desc = el('textarea', { id: 'neg-desc', name: 'descripcion', rows: 4, required: true, maxlength: 300 });
  const contador = el('span', { class: 'nota contador' });
  const contar = () => { contador.textContent = `${desc.value.length} / ${desc.maxLength}`; };
  desc.addEventListener('input', contar);

  // Fotos: se eligen aquí y se suben al enviar (no quedan fotos sueltas si te arrepientes).
  let archivos = [];
  const miniaturas = el('div', { class: 'fotos-negocio' });
  const notaFotos = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' });
  const elegirFotos = el('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp,image/heic,image/heif', multiple: true, hidden: true });
  const botonFotos = el('button', { class: 'boton boton-borde', type: 'button', onclick: () => elegirFotos.click() }, icono('foto'), t('neg.agregar_fotos'));
  const pintarFotos = () => {
    const tope = nivel ? nivel.limites.fotos : 2;
    archivos = archivos.slice(0, tope);
    vaciar(miniaturas, archivos.map((a, i) => el('figure', { class: 'foto-negocio' },
      el('img', { src: a.url, alt: t('neg.foto_alt', { n: i + 1 }) }),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('neg.quitar_foto', { n: i + 1 }), onclick: () => { URL.revokeObjectURL(a.url); archivos.splice(i, 1); pintarFotos(); } }, icono('cerrar')))));
    notaFotos.textContent = t('neg.fotos_nota', { n: archivos.length, tope });
    botonFotos.hidden = archivos.length >= tope;
  };
  elegirFotos.addEventListener('change', async () => {
    const tope = nivel ? nivel.limites.fotos : 2;
    const elegidas = [...elegirFotos.files];
    elegirFotos.value = '';
    botonFotos.disabled = true;
    try {
      for (const f of elegidas) {
        if (archivos.length >= tope) { avisar(t('neg.fotos_tope', { tope })); break; }
        notaFotos.textContent = mensajePreparando();
        try {
          const lista = await prepararParaSubir(f);
          if (archivos.length >= tope) break;
          archivos.push({ archivo: lista, url: URL.createObjectURL(lista) });
        } catch (e) { avisar(e.message); }
      }
    } finally { botonFotos.disabled = false; pintarFotos(); }
  });

  const ofertas = editorFilas({ max: () => (nivel ? nivel.limites.ofertas : 3), nombre: 'oferta', campos: CAMPOS_OFERTA, agregarTexto: t('neg.agregar_oferta') });
  const carta = editorFilas({ max: () => (nivel ? nivel.limites.carta : 0), nombre: 'carta', agregarTexto: t('neg.agregar_carta'),
    campos: [{ id: 'nombre', etiqueta: 'neg.c_nombre', ayuda: 'neg.c_nombre_ej', max: 80 },
      { id: 'precio', etiqueta: 'neg.c_precio', ayuda: 'neg.c_precio_ej', tipo: 'number' }, { id: 'detalle', etiqueta: 'neg.c_desc', ayuda: 'neg.c_desc_ej', max: 200 }] });
  const testimonios = editorFilas({ max: () => (nivel ? nivel.limites.testimonios : 0), nombre: 'testimonio', agregarTexto: t('neg.agregar_testimonio'),
    campos: [{ id: 'autor', etiqueta: 'neg.t_autor', ayuda: 'neg.t_autor_ej', max: 60 }, { id: 'texto', etiqueta: 'neg.t_texto', ayuda: 'neg.t_texto_ej', max: 300, multilinea: true }] });
  const videos = el('div', { class: 'videos-negocio' });
  const pintarVideos = () => {
    const tope = nivel ? nivel.limites.videos : 0;
    const actuales = [...videos.querySelectorAll('input')].map(i => i.value);
    vaciar(videos, Array.from({ length: Math.max(tope, 1) }, (_, i) =>
      el('input', { name: 'video', type: 'url', placeholder: 'https://www.youtube.com/watch?v=…', maxlength: 260, 'aria-label': t('neg.video_n', { n: i + 1 }), value: actuales[i] || null })));
  };

  const contactoPlus = seccion(t('neg.wa_video'), 'Plus',
    el('label', { class: 'etiqueta', for: 'neg-whatsapp' }, t('neg.wa_numero')),
    el('input', { id: 'neg-whatsapp', name: 'whatsapp', type: 'tel', inputmode: 'numeric', maxlength: 15, placeholder: '9XX XXX XXX' }),
    el('span', { class: 'etiqueta' }, icono('video', 'ico ico-mini'), ` ${t('neg.video_redes')}`), videos);
  const contactoPremium = seccion(t('neg.tel_horario_web'), 'Premium',
    el('p', { class: 'nota' }, t('neg.prem_telefono')),
    el('label', { class: 'etiqueta', for: 'neg-horario' }, t('neg.horario')),
    el('input', { id: 'neg-horario', name: 'horario', maxlength: 120, placeholder: t('neg.horario_ej') }),
    el('label', { class: 'etiqueta', for: 'neg-enlace' }, t('neg.enlace')),
    el('input', { id: 'neg-enlace', name: 'enlace', type: 'url', placeholder: 'https://', maxlength: 200 }));
  const servicios = seccion(t('neg.servicios'), 'Premium',
    el('div', { class: 'chips-elegir' }, SERVICIOS.map((s, i) => el('label', { class: 'chip-casilla' }, el('input', { type: 'checkbox', name: 'servicio', value: s }), t(`neg.srv.${i}`)))));
  const capacidad = seccion(t('neg.capacidad'), 'Premium',
    el('div', { class: 'fila-campos' },
      el('div', {}, el('label', { class: 'etiqueta', for: 'neg-habitaciones' }, t('neg.habitaciones')), el('input', { id: 'neg-habitaciones', name: 'habitaciones', type: 'number', min: 0, max: 5000 })),
      el('div', {}, el('label', { class: 'etiqueta', for: 'neg-capacidad' }, t('neg.aforo')), el('input', { id: 'neg-capacidad', name: 'capacidad', type: 'number', min: 0, max: 5000 }))));
  const seccionCarta = seccion(t('neg.carta'), 'Premium', el('p', { class: 'nota' }, t('neg.carta_nota')), carta.nodo);
  const seccionTestimonios = seccion(t('neg.testimonios'), 'Premium',
    el('p', { class: 'nota' }, t('neg.testimonios_nota')), testimonios.nodo);
  const premium = [contactoPremium, servicios, capacidad, seccionCarta, seccionTestimonios];

  const resumenPlan = el('p', { class: 'plan-elegido', role: 'status', 'aria-live': 'polite' }, t('neg.elige_plan_ver'));
  const detalle = el('div', { class: 'negocio-detalle', hidden: true });

  const aplicarNivel = plan => {
    nivel = nivelDe(niveles, plan);
    const l = nivel.limites;
    resumenPlan.textContent = `${t('neg.resumen', { plan: plan.nombre, fotos: l.fotos, productos: l.ofertas })}${l.videos ? `, ${t('neg.res_videos', { n: l.videos })}` : ''}${l.contacto ? `, ${t('neg.res_wa')}` : ''}${l.completo ? `, ${t('neg.res_completo')}` : ''}.`;
    desc.maxLength = l.descripcion; contar();
    const bloquear = (fs, activo) => { fs.disabled = !activo; fs.classList.toggle('seccion-bloqueada', !activo); };
    bloquear(contactoPlus, l.contacto);
    bloquear(contactoPremium, l.completo);
    bloquear(servicios, l.servicios > 0);
    bloquear(capacidad, l.capacidad);
    bloquear(seccionCarta, l.carta > 0);
    bloquear(seccionTestimonios, l.testimonios > 0);
    pintarVideos(); pintarFotos();
    ofertas.revisar(); carta.revisar(); testimonios.revisar();
    if (!ofertas.lista.children.length) ofertas.fila();
    if (l.carta && !carta.lista.children.length) carta.fila();
    if (l.testimonios && !testimonios.lista.children.length) testimonios.fila();
    detalle.hidden = false;
  };

  vaciar(detalle,
    el('h3', { class: 'subtitulo' }, t('neg.tu_negocio')),
    el('label', { class: 'etiqueta', for: 'neg-nombre' }, t('neg.nombre')), el('input', { id: 'neg-nombre', name: 'negocio', required: true, maxlength: 120 }),
    el('label', { class: 'etiqueta', for: 'neg-rubro' }, t('neg.rubro')), rubro,
    el('p', { class: 'nota' }, t('neg.pediremos')), requisitos,
    el('p', { class: 'nota' }, t('neg.estafas')),
    el('label', { class: 'etiqueta', for: 'neg-ruc' }, t('neg.ruc')),
    el('input', { id: 'neg-ruc', name: 'ruc', required: true, inputmode: 'numeric', maxlength: 14, autocomplete: 'off', placeholder: t('neg.ruc_ph') }),
    el('label', { class: 'etiqueta', for: 'neg-desc' }, t('neg.ofreces')), desc, contador,
    el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('neg.fotos_local')), notaFotos, miniaturas, botonFotos, elegirFotos),
    el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('neg.productos_precio')), ofertas.nodo),
    el('label', { class: 'etiqueta', for: 'neg-direccion' }, t('neg.direccion')), el('input', { id: 'neg-direccion', name: 'direccion', required: true, minlength: 8, maxlength: 160, placeholder: t('neg.direccion_ej') }),
    el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('neg.ubicacion')), selectorUbicacion({ ayuda: t('neg.ubicacion_ayuda') })),
    el('label', { class: 'etiqueta', for: 'neg-contacto' }, t('neg.contacto')),
    el('input', { id: 'neg-contacto', name: 'contacto', required: true, maxlength: 120 }),
    el('p', { class: 'nota' }, t('neg.contacto_nota')),
    el('h3', { class: 'subtitulo' }, t('neg.superiores')),
    contactoPlus, ...premium,
    el('div', { class: 'negocio-acciones' },
      el('button', { class: 'boton boton-borde', type: 'button', onclick: alCancelar }, t('btn.cancelar')),
      el('button', { class: 'boton boton-principal boton-grande', type: 'submit' }, t('neg.enviar'))));

  // Se aceptan espacios y guiones al pegar «20 100 113 610»: se limpian al escribir.
  const ruc = detalle.querySelector('#neg-ruc');
  ruc.addEventListener('input', () => { ruc.value = ruc.value.replace(/[\s-]/g, ''); });

  // Selector de plan: se puede cambiar sin perder lo escrito (los campos no cambian, solo se habilitan o bloquean).
  const orden = { basico: 0, plus: 1, premium: 2 };
  const ordenados = [...planes].sort((a, b) => orden[a.nivel] - orden[b.nivel] || Number(a.precio) - Number(b.precio));
  const selectorPlan = el('select', { id: 'neg-plan', name: 'plan_id', required: true },
    ordenados.map(p => el('option', { value: p.id, selected: p.id === planInicial.id || null }, `${p.nombre} · ${precioPlan(p)}`)));
  selectorPlan.addEventListener('change', () => aplicarNivel(planes.find(p => p.id === selectorPlan.value)));

  const form = el('form', { class: 'form-plan form-negocio', novalidate: true },
    el('label', { class: 'etiqueta', for: 'neg-plan' }, t('neg.tu_plan')), selectorPlan, resumenPlan, detalle);

  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    if (!nivel) { avisar(t('neg.elige_plan_primero')); return; }
    const fd = new FormData(form);
    const d = Object.fromEntries(['negocio', 'rubro', 'ruc', 'descripcion', 'direccion', 'contacto', 'plan_id', 'whatsapp', 'horario', 'enlace']
      .map(k => [k, String(fd.get(k) || '').trim()]));
    if (!d.negocio || !d.rubro || !d.descripcion || !d.contacto) { avisar(t('neg.completa')); return; }
    d.ruc = d.ruc.replace(/[\s-]/g, '');
    if (!rucValido(d.ruc)) { avisar(t('neg.ruc_invalido')); return; }
    if (d.direccion.length < 8) { avisar(t('neg.direccion_completa')); return; }
    if (!fd.get('lat') || !fd.get('lon')) { avisar(t('neg.marca_ubicacion')); return; }
    d.lat = Number(fd.get('lat')); d.lon = Number(fd.get('lon'));
    const filas = (nombre, ids) => limpiarOfertas(leerFilas(fd, nombre, ids).map(f => ({ nombre: f.nombre, precio_desde: f.precio, detalle: f.detalle })), 40);
    d.ofertas = filas('oferta', ['nombre', 'precio', 'detalle']).slice(0, nivel.limites.ofertas);
    d.carta = nivel.limites.carta ? filas('carta', ['nombre', 'precio', 'detalle']) : [];
    d.testimonios = nivel.limites.testimonios ? leerFilas(fd, 'testimonio', ['autor', 'texto']).filter(x => x.autor && x.texto) : [];
    d.videos = fd.getAll('video').map(v => String(v).trim()).filter(Boolean);
    d.servicios = fd.getAll('servicio');
    for (const k of ['habitaciones', 'capacidad']) if (fd.get(k)) d[k] = Number(fd.get(k));
    const plan = planes.find(p => p.id === d.plan_id);
    const cobro = Number(plan.precio) ? ` ${t('neg.costo', { precio: precioPlan(plan) })}` : '';
    if (!(await confirmar({ titulo: t('neg.enviar'), mensaje: `${t('neg.enviar_msg', { negocio: d.negocio, plan: plan.nombre })}${cobro}`, aceptar: t('neg.enviar') }))) return;
    const boton = form.querySelector('button[type="submit"]');
    boton.disabled = true;
    try {
      d.fotos = [];
      for (const [i, a] of archivos.entries()) {
        boton.textContent = t('neg.subiendo_foto', { n: i + 1, total: archivos.length });
        d.fotos.push((await api.subirFotoNegocio(a.archivo)).url);
      }
      boton.textContent = t('neg.enviando');
      const creada = await api.solicitarPromocion(d);
      avisar(t('neg.enviada'));
      alEnviar();
      if (creada && creada.pago === 'pendiente') await pagar(creada.id, plan.nombre);   // ofrece pagar de una vez
    } catch (e) { avisar(e.message); }
    finally { boton.disabled = false; boton.textContent = t('neg.enviar'); }
  });

  aplicarNivel(planInicial);
  // ¿Hay algo escrito que se perdería al cerrar? (el plan elegido no cuenta)
  const sucio = () => archivos.length > 0 || [...form.elements].some(e => e.name && e.name !== 'plan_id' && !e.closest('.mapa-selector') && (
    e.type === 'checkbox' ? e.checked : e.tagName !== 'BUTTON' && String(e.value).trim() !== ''));
  const limpiar = () => { for (const a of archivos) URL.revokeObjectURL(a.url); archivos = []; };
  return { form, sucio, limpiar };
}

// ---------------------------------------------------------------- Ventana del formulario (un plan, encima de la página)
function abrirVentana(rubros, planes, niveles, plan, alEnviar) {
  let preguntando = false;
  const { form, sucio, limpiar } = construirFormulario(rubros, planes, niveles, plan, () => { d.close(); alEnviar(); }, () => pedirCierre());
  const pedirCierre = async () => {
    if (preguntando) return;
    if (sucio()) {
      preguntando = true;
      const descartar = await confirmar({ titulo: t('neg.descartar'), mensaje: t('neg.descartar_msg'), aceptar: t('neg.descartar_ok'), cancelar: t('neg.seguir'), peligro: true });
      preguntando = false;
      if (!descartar) return;
    }
    d.close();
  };
  const d = el('dialog', { class: 'dialogo-negocio', 'aria-labelledby': 'negocio-titulo' },
    el('header', { class: 'negocio-modal-cab' },
      el('h2', { id: 'negocio-titulo' }, t('neg.registrar')),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('btn.cerrar'), onclick: pedirCierre }, icono('cerrar'))),
    el('div', { class: 'negocio-modal-cuerpo' },
      el('p', { class: 'nota' }, t('neg.intro')),
      form));
  d.addEventListener('cancel', ev => { ev.preventDefault(); pedirCierre(); });   // Escape
  d.addEventListener('close', () => { document.body.classList.remove('modal-abierto'); limpiar(); d.remove(); });
  document.body.append(d);
  document.body.classList.add('modal-abierto');      // sin scroll de la página de fondo
  d.showModal();
  d.querySelector('#neg-nombre').focus();
  // El mapa (Leaflet) se mide al abrir: se le avisa del tamaño real de la ventana.
  const medir = () => window.dispatchEvent(new Event('resize'));
  requestAnimationFrame(() => requestAnimationFrame(medir));
  setTimeout(medir, 300);
}

export function formularioNegocio(rubros, planes, niveles, alEnviar) {
  return el('section', { class: 'tarjeta form-plan form-negocio-planes' },
    el('h3', { class: 'titulo-bloque' }, t('neg.registrar_promocionar')),
    el('p', { class: 'nota' }, t('neg.elige_plan_ventana')),
    comparacionPlanes(planes, niveles, plan => abrirVentana(rubros, planes, niveles, plan, alEnviar)));
}

// ---------------------------------------------------------------- Suscripción del negocio
// Plan vigente, vencimiento y cambio en curso. Lo comparten «Mi negocio» y Administración.
// `pagarCambio` (solo en «Mi negocio», no en Administración): muestra el botón de pago del cambio de plan pendiente.
export function resumenSuscripcion(s, pagarCambio = false) {
  const x = s.suscripcion;
  if (!x || s.estado !== 'aprobada') return null;
  const filas = [];
  if (x.sin_vencimiento) filas.push(el('p', { class: 'nota' }, t('neg.sin_vencimiento', { plan: x.plan.nombre })));
  else {
    const d = x.dias_restantes;
    const cuando = d <= 0 ? t('neg.vence_hoy') : d === 1 ? t('neg.vence_manana') : t('neg.faltan_dias', { n: d });
    filas.push(el('p', { class: 'nota' }, t('neg.vence_el', { plan: x.plan.nombre, fecha: fechaLima(x.fin), cuando })));
    if (x.por_vencer) filas.push(el('p', { class: 'aviso-plan', role: 'status' }, icono('campana', 'ico ico-mini'),
      ` ${t('neg.vence_pronto', { plan: x.plan.nombre })}`));
  }
  if (x.vencio) filas.push(el('p', { class: 'aviso-plan', role: 'status' },
    t('neg.vencio', { plan: x.vencio.plan, fecha: fechaLima(x.vencio.en) })));
  const c = x.cambio;
  if (c) {
    if (c.tipo === 'bajada') filas.push(el('p', { class: 'nota' }, t('neg.pasara', { plan: c.plan.nombre, fecha: fechaLima(c.aplica_desde) }),
      c.pago === 'pendiente' ? ` ${t('neg.falta_pagar', { precio: precioPlan(c.plan).split(' / ')[0] })}` : ''));
    else filas.push(el('p', { class: 'nota' }, t(c.tipo === 'renovacion' ? 'neg.pedido_renovacion' : 'neg.pedido_cambio', { plan: c.plan.nombre, precio: precioPlan(c.plan).split(' / ')[0] })));
    if (pagarCambio && c.pago === 'pendiente') filas.push(el('div', { class: 'post-pie' }, botonPagar(s, c.plan)));
  }
  return filas;
}

// Ventana para cambiar de plan (o renovar): reutiliza la comparación de planes y el estilo de la ventana del formulario.
export function ventanaCambioPlan(s, planes, niveles, alTerminar) {
  const elegir = async plan => {
    const actual = s.suscripcion.plan;
    const rango = { basico: 0, plus: 1, premium: 2 };
    const dif = rango[plan.nivel] - rango[actual.nivel];
    const mensaje = dif === 0 ? t('neg.msg_renovar', { plan: plan.nombre })
      : dif < 0 ? t(plan.nivel === 'basico' ? 'neg.msg_bajar_basico' : 'neg.msg_bajar', { plan: plan.nombre, precio: precioPlan(plan).split(' / ')[0] })
        : t('neg.msg_subir', { plan: plan.nombre, precio: precioPlan(plan) });
    if (!(await confirmar({ titulo: t('negocio.cambiar_plan'), mensaje, aceptar: t('neg.pedir_cambio') }))) return;
    let r;
    try { r = await api.cambioPlan(s.id, plan.id); d.close(); avisar(t('neg.cambio_registrado')); alTerminar(); } catch (e) { avisar(e.message); return; }
    const cambio = r && r.suscripcion && r.suscripcion.cambio;
    if (cambio && cambio.pago === 'pendiente') await pagar(s.id, plan.nombre);   // ofrece pagar de una vez
  };
  const d = el('dialog', { class: 'dialogo-negocio', 'aria-labelledby': 'cambio-titulo' },
    el('header', { class: 'negocio-modal-cab' }, el('h2', { id: 'cambio-titulo' }, t('negocio.cambiar_plan')),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('btn.cerrar'), onclick: () => d.close() }, icono('cerrar'))),
    el('div', { class: 'negocio-modal-cuerpo' },
      el('p', { class: 'nota' }, t('neg.cambio_intro', { negocio: s.negocio, plan: s.suscripcion.plan.nombre })),
      comparacionPlanes(planes, niveles, elegir, { actual: s.suscripcion.plan })));
  d.addEventListener('close', () => { document.body.classList.remove('modal-abierto'); d.remove(); });
  document.body.append(d);
  document.body.classList.add('modal-abierto');
  d.showModal();
}

// ---------------------------------------------------------------- Ficha pública (Servicios)
function listaPrecios(items) {
  const precio = o => (o.precio_desde === null ? t('neg.consultar') : t('precio.desde', { monto: precioSoles(o.precio_desde) }));
  return el('ul', { class: 'ofertas' }, items.map(o => el('li', {},
    el('span', {}, el('strong', {}, o.nombre), o.detalle ? el('small', {}, o.detalle) : null),
    el('span', { class: 'oferta-precio' }, precio(o)))));
}

export function galeria(fotos, nombre) {
  return carruselNegocio(fotos, nombre);
}

export function extrasNegocio(n) {
  const partes = [];
  if (n.videos && n.videos.length) {
    partes.push(el('p', { class: 'negocio-videos' }, n.videos.map((v, i) =>
      el('a', { class: 'boton boton-borde', href: v, target: '_blank', rel: 'noopener noreferrer' }, icono('video'), n.videos.length > 1 ? t('neg.ver_video_n', { n: i + 1 }) : t('neg.ver_video')))));
  }
  if (n.horario) partes.push(el('p', { class: 'negocio-dato' }, icono('reloj', 'ico ico-mini'), ' ', n.horario));
  if (n.habitaciones || n.capacidad) {
    partes.push(el('p', { class: 'negocio-dato' }, [n.habitaciones ? t('neg.n_habitaciones', { n: n.habitaciones }) : null, n.capacidad ? t('neg.aforo_para', { n: n.capacidad }) : null].filter(Boolean).join(' · ')));
  }
  if (n.servicios && n.servicios.length) partes.push(el('ul', { class: 'chips-servicios' }, n.servicios.map(s => el('li', {}, icono('check', 'ico ico-mini'), s))));
  if (n.carta && n.carta.length) partes.push(el('details', { class: 'negocio-carta' }, el('summary', {}, t('neg.ver_carta')), listaPrecios(n.carta)));
  if (n.testimonios && n.testimonios.length) {
    partes.push(el('section', { class: 'testimonios' }, el('h3', {}, t('neg.testimonios')),
      n.testimonios.map(x => el('blockquote', {}, el('p', {}, `“${x.texto}”`), el('cite', {}, x.autor))),
      el('p', { class: 'nota' }, t('neg.testimonios_pie'))));
  }
  return partes;
}

export function botonWhatsapp(numero, negocio) {
  if (!numero) return null;
  const texto = encodeURIComponent(t('neg.wa_texto', { negocio }));
  return el('a', { class: 'boton boton-whatsapp', href: `https://wa.me/${numero}?text=${texto}`, target: '_blank', rel: 'noopener noreferrer' }, icono('whatsapp'), 'WhatsApp');
}

export { listaPrecios };
