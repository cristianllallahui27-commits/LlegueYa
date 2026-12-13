// Ficha del guía de turismo: formulario (Prueba Guía o Plan Guía), ventana para editarla, tarjeta pública y reseñas.
// Un solo número de celular sirve para WhatsApp y para llamar. La Prueba Guía muestra lo bloqueado con una etiqueta
// «Disponible con el Plan Guía» y no deja subir ni guardar esos campos. El servidor vuelve a validar todo.
import { api } from './api.js';
import { confirmar } from './confirmar.js';
import { avisar, el, icono, vaciar } from './dom.js';
import { estado, pedirAcceso } from './estado.js';
import { t } from './i18n.js';
import { mensajePreparando, prepararParaSubir } from './imagen.js';
import { LIMITES_FICHA, SERVICIOS_GUIA, carneGuia, comentarioConEnlace, enlacesNumero, problemaFicha, rucGuiaValido } from './negocio-logica.js';
import { lecturaEstrellas, votoEstrellas } from './negocio-extra.js';
import { hrefSeguro, precioPlan } from './util.js';
import { selectorUbicacion } from './vistas/mapa.js';

const L = LIMITES_FICHA;

const campo = (id, etiqueta, control, ayuda) => el('div', { class: 'campo' }, el('label', { class: 'etiqueta', for: id }, etiqueta), control,
  ayuda ? el('p', { class: 'nota' }, ayuda) : null);

// Precio real del Plan Guía (lo que cobra la plataforma hoy): se pide una vez y se escribe en los textos que lo mencionan.
let planGuia = null;
let planGuiaPedido = null;
const precioGuia = () => (planGuia ? ` (${precioPlan(planGuia)})` : '');
export function cargarPlanGuia() {
  planGuiaPedido = planGuiaPedido || api.planes('guia').then(r => { planGuia = (r.planes || []).find(p => p.nivel === 'guia') || null; }).catch(() => { planGuiaPedido = null; });
  return planGuiaPedido;
}
/** Texto con el precio del Plan Guía (clave con {precio}); se completa cuando llega el plan. */
export function textoPlanGuia(clave) {
  const nodo = el('span', {}, t(clave, { precio: precioGuia() }));
  if (!planGuia) cargarPlanGuia().then(() => { nodo.textContent = t(clave, { precio: precioGuia() }); });
  return nodo;
}
const etiquetaBloqueo = () => el('p', { class: 'guia-bloqueo' }, icono('candado', 'ico ico-mini'), ' ', textoPlanGuia('guia.solo_plan'));

// ---------------------------------------------------------------- Formulario de la ficha
// `prueba`: Prueba Guía (todo lo básico es obligatorio; libro, enlace y local bloqueados). `inicial`: ficha ya guardada.
export function campoFichaGuia({ prueba = false, inicial = null, enlace = '' } = {}) {
  let esPrueba = prueba;
  const f = inicial || {};
  const apodo = el('input', { id: 'gf-apodo', name: 'gf_apodo', maxlength: L.apodo, value: f.apodo || '', autocomplete: 'off' });
  const servicios = el('div', { class: 'chips-elegir', role: 'group', 'aria-label': t('guia.servicios') }, SERVICIOS_GUIA.map(id =>
    el('label', { class: 'chip-casilla' }, el('input', { type: 'checkbox', name: 'gf_servicio', value: id, checked: (f.servicios || []).includes(id) || null }), t(`guia.srv.${id}`))));
  servicios.addEventListener('change', ev => {
    if (servicios.querySelectorAll('input:checked').length > L.servicios) { ev.target.checked = false; avisar(t('guia.max_servicios', { n: L.servicios })); }
  });
  const anios = el('input', { id: 'gf-anios', name: 'gf_anios', type: 'number', min: 0, max: 70, inputmode: 'numeric', value: f.anios ?? '' });
  const experiencia = el('textarea', { id: 'gf-exp', name: 'gf_experiencia', rows: 3, maxlength: L.experiencia, placeholder: t('guia.experiencia_ph') }, f.experiencia || '');
  const plus = el('textarea', { id: 'gf-plus', name: 'gf_plus', rows: 2, maxlength: L.plus, placeholder: t('guia.plus_ph') }, f.plus || '');
  const numero = el('input', { id: 'gf-numero', name: 'gf_numero', type: 'tel', inputmode: 'numeric', maxlength: 16, placeholder: '9XX XXX XXX', value: (f.numero || '').replace(/^\+51/, '') });
  const libroTitulo = el('input', { id: 'gf-libro', name: 'gf_libro_titulo', maxlength: L.libro, value: (f.libro && f.libro.titulo) || '' });
  const libroUrl = el('input', { id: 'gf-libro-url', name: 'gf_libro_url', type: 'url', maxlength: 200, placeholder: 'https://', value: (f.libro && f.libro.url) || '' });
  const enlaceServicios = el('input', { id: 'gf-enlace', name: 'gf_enlace', type: 'url', maxlength: 200, placeholder: 'https://', value: enlace || '' });

  // Lugares donde guía: lista de los publicados (se carga una vez); se conservan los ya elegidos aunque no salgan en la lista.
  const elegidos = new Map((f.lugares || []).map(l => (typeof l === 'string' ? [l, l] : [l.slug, l.nombre])));
  const lista = el('div', { class: 'guia-lugares-lista', role: 'group', 'aria-label': t('guia.lugares') });
  const buscar = el('input', { type: 'search', maxlength: 60, placeholder: t('guia.buscar_lugar'), 'aria-label': t('guia.buscar_lugar') });
  const notaLugares = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' });
  let catalogo = [...elegidos].map(([slug, nombre]) => ({ slug, nombre }));
  const pintarLugares = () => {
    const q = buscar.value.trim().toLowerCase();
    vaciar(lista, catalogo.filter(l => !q || l.nombre.toLowerCase().includes(q)).map(l =>
      el('label', { class: 'chip-casilla' }, el('input', { type: 'checkbox', value: l.slug, checked: elegidos.has(l.slug) || null,
        onchange: ev => {
          if (ev.target.checked && elegidos.size >= L.lugares) { ev.target.checked = false; avisar(t('guia.max_lugares', { n: L.lugares })); return; }
          if (ev.target.checked) elegidos.set(l.slug, l.nombre); else elegidos.delete(l.slug);
          notaLugares.textContent = t('guia.lugares_n', { n: elegidos.size, tope: L.lugares });
        } }), l.nombre)));
    notaLugares.textContent = t('guia.lugares_n', { n: elegidos.size, tope: L.lugares });
  };
  buscar.addEventListener('input', pintarLugares);
  // Todos los lugares publicados, de 48 en 48 (tope de seguridad: 480); el buscador filtra sobre lo cargado.
  (async () => {
    for (let desde = 0; desde < 480; desde += 48) {
      const r = await api.lugares({ limite: 48, desde });
      const otros = r.items.filter(l => !catalogo.some(c => c.slug === l.slug)).map(l => ({ slug: l.slug, nombre: l.nombre }));
      catalogo = [...catalogo, ...otros].sort((a, b) => a.nombre.localeCompare(b.nombre));
      pintarLugares();
      if (!r.items.length || desde + 48 >= r.total) break;
    }
  })().catch(() => pintarLugares());
  pintarLugares();

  const bloqueables = el('div', { class: 'guia-bloqueables' },
    campo('gf-libro', t('guia.libro'), libroTitulo), campo('gf-libro-url', t('guia.libro_url'), libroUrl),
    campo('gf-enlace', t('guia.enlace'), enlaceServicios, t('guia.enlace_ayuda')));
  const aviso = etiquetaBloqueo();
  const bloquear = () => {
    for (const c of [libroTitulo, libroUrl, enlaceServicios]) { c.disabled = esPrueba; if (esPrueba) c.value = ''; }
    bloqueables.classList.toggle('seccion-bloqueada', esPrueba);
    aviso.hidden = !esPrueba;
    anios.required = experiencia.required = plus.required = true;   // obligatorios también en el Plan Guía
  };

  const nodo = el('fieldset', { class: 'grupo ficha-guia-form' },
    el('legend', { class: 'etiqueta' }, t('guia.ficha')),
    el('p', { class: 'nota' }, t('guia.ficha_nota')),
    campo('gf-apodo', t('guia.apodo'), apodo),
    el('div', { class: 'campo' }, el('span', { class: 'etiqueta' }, t('guia.servicios')), servicios, el('p', { class: 'nota' }, t('guia.servicios_ayuda', { n: L.servicios }))),
    el('div', { class: 'fila-campos' }, campo('gf-anios', t('guia.anios'), anios), campo('gf-numero', t('guia.numero'), numero, t('guia.numero_ayuda'))),
    campo('gf-exp', t('guia.experiencia'), experiencia),
    el('div', { class: 'campo' }, el('span', { class: 'etiqueta' }, t('guia.lugares')), buscar, lista, notaLugares),
    campo('gf-plus', t('guia.plus'), plus, t('guia.plus_ayuda')),
    aviso, bloqueables);
  bloquear();

  const valor = () => {
    const ficha = {
      apodo: apodo.value.trim(), servicios: [...servicios.querySelectorAll('input:checked')].map(i => i.value),
      anios: anios.value === '' ? '' : Number(anios.value), experiencia: experiencia.value.trim(), plus: plus.value.trim(),
      lugares: [...elegidos.keys()], numero: numero.value.trim(),
    };
    if (!esPrueba && libroTitulo.value.trim()) ficha.libro = { titulo: libroTitulo.value.trim(), ...(libroUrl.value.trim() ? { url: libroUrl.value.trim() } : {}) };
    return { ficha, enlace: esPrueba ? '' : enlaceServicios.value.trim() };
  };
  const problema = () => problemaFicha(valor().ficha, esPrueba) || (!esPrueba && enlaceServicios.value.trim() && !hrefSeguro(enlaceServicios.value.trim()) ? 'enlace' : null);
  return {
    nodo, valor, problema,
    usarPrueba: v => { esPrueba = !!v; bloquear(); },
    limpiar: () => { buscar.value = ''; },
  };
}

// ---------------------------------------------------------------- Editar la ficha (dueño o administración)
// `s`: la solicitud tal como la devuelve el servidor (con `ficha`, `fotos`, `enlace`, `en_prueba`). `admin`: usa la ruta de administración.
export function ventanaEditarFicha(s, alGuardar, { admin = false } = {}) {
  const prueba = !!s.en_prueba;
  const campos = campoFichaGuia({ prueba, inicial: s.ficha, enlace: s.enlace });
  const local = s.ficha && s.ficha.local;
  const direccion = el('input', { id: 'gf-dir', name: 'gf_dir', maxlength: L.local, value: (local && local.direccion) || '', placeholder: t('guia.local_dir_ej') });
  const ubic = selectorUbicacion({ lat: local ? local.lat : null, lon: local ? local.lon : null, ayuda: t('guia.local_ayuda') });
  const fotos = (s.fotos || []).slice(0, L.fotos).map(url => ({ url }));
  const miniaturas = el('div', { class: 'fotos-negocio' });
  const notaFotos = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' });
  const elegir = el('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp,image/heic,image/heif', multiple: true, hidden: true });
  const botonFotos = el('button', { class: 'boton boton-borde', type: 'button', onclick: () => elegir.click() }, icono('foto'), t('neg.agregar_fotos'));
  const pintarFotos = () => {
    vaciar(miniaturas, fotos.map((fo, i) => el('figure', { class: 'foto-negocio' }, el('img', { src: fo.url, alt: t('neg.foto_alt', { n: i + 1 }) }),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('neg.quitar_foto', { n: i + 1 }), onclick: () => { fotos.splice(i, 1); pintarFotos(); } }, icono('cerrar')))));
    notaFotos.textContent = t('neg.fotos_nota', { n: fotos.length, tope: L.fotos });
    botonFotos.hidden = fotos.length >= L.fotos;
  };
  elegir.addEventListener('change', async () => {
    const elegidas = [...elegir.files].slice(0, L.fotos - fotos.length);
    elegir.value = ''; botonFotos.disabled = true;
    try {
      for (const a of elegidas) {
        notaFotos.textContent = mensajePreparando();
        fotos.push({ url: (await api.subirFotoNegocio(await prepararParaSubir(a))).url });
      }
    } catch (e) { avisar(e.message); } finally { botonFotos.disabled = false; pintarFotos(); }
  });
  const bloqueFotos = el('fieldset', { class: 'grupo', disabled: prueba || null },
    el('legend', { class: 'etiqueta' }, t('guia.fotos_ficha')), prueba ? etiquetaBloqueo() : null, notaFotos, miniaturas, botonFotos, elegir);
  const bloqueLocal = el('fieldset', { class: 'grupo', disabled: prueba || null },
    el('legend', { class: 'etiqueta' }, t('guia.local')), prueba ? etiquetaBloqueo() : null,
    campo('gf-dir', t('guia.local_dir'), direccion), ubic);
  const nota = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' });
  // Administración también corrige la identificación privada (nombre completo, carné y RUC) al verificar a la persona.
  const ac = s.acreditacion || {};
  const idNombre = el('input', { id: 'gf-id-nombre', maxlength: 80, value: ac.nombre_completo || '' });
  const idCarne = el('input', { id: 'gf-id-carne', maxlength: 24, value: ac.carne || '' });
  const idRuc = el('input', { id: 'gf-id-ruc', maxlength: 11, inputmode: 'numeric', value: s.ruc || '' });
  const bloqueIdentidad = admin ? el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('adm.guia_identidad')),
    campo('gf-id-nombre', t('neg.acred_nombre'), idNombre), campo('gf-id-carne', t('neg.acred_carne'), idCarne), campo('gf-id-ruc', t('neg.ruc'), idRuc)) : null;
  const form = el('form', { class: 'form-plan form-negocio', novalidate: true }, campos.nodo, bloqueFotos, bloqueLocal, bloqueIdentidad, nota,
    el('div', { class: 'negocio-acciones' },
      el('button', { class: 'boton boton-borde', type: 'button', onclick: () => dialogo.close() }, t('btn.cancelar')),
      el('button', { class: 'boton boton-principal', type: 'submit' }, t('guia.guardar_ficha'))));
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const problema = campos.problema();
    if (problema) { avisar(t(`guia.falta_ficha_${problema}`)); return; }
    const { ficha, enlace } = campos.valor();
    if (!prueba) {
      const fd = new FormData(form);
      if (fd.get('lat') && fd.get('lon') && direccion.value.trim().length >= 3) ficha.local = { lat: Number(fd.get('lat')), lon: Number(fd.get('lon')), direccion: direccion.value.trim() };
      else if (fd.get('lat') || direccion.value.trim()) { avisar(t('guia.falta_ficha_local')); return; }
    }
    let identidad = {};
    if (admin) {
      if (idNombre.value.trim().length < 5) { avisar(t('neg.acred_nombre_falta')); return; }
      if (!carneGuia(idCarne.value)) { avisar(t('neg.acred_carne_falta')); return; }
      if (!rucGuiaValido(idRuc.value.trim())) { avisar(t('neg.ruc_invalido_guia')); return; }
      identidad = { nombre_completo: idNombre.value.trim(), carne: carneGuia(idCarne.value), ruc: idRuc.value.trim() };
    }
    if (!(await confirmar({ titulo: t('guia.guardar_ficha'), mensaje: t('guia.guardar_ficha_msg', { guia: s.negocio }), aceptar: t('btn.guardar') }))) return;
    const boton = form.querySelector('button[type="submit"]');
    boton.disabled = true; nota.textContent = t('adm.guardando');
    try {
      const urls = prueba ? undefined : fotos.map(fo => fo.url);
      const nueva = admin ? await api.admin.fichaGuia(s.id, ficha, urls, prueba ? undefined : enlace, identidad) : await api.cambiarFicha(s.id, ficha, urls, prueba ? undefined : enlace);
      avisar(t('guia.ficha_guardada'));
      dialogo.close();
      alGuardar(nueva);
    } catch (e) { nota.textContent = e.message; boton.disabled = false; }
  });
  const dialogo = el('dialog', { class: 'dialogo-negocio', 'aria-labelledby': 'ficha-titulo' },
    el('header', { class: 'negocio-modal-cab' }, el('h2', { id: 'ficha-titulo' }, t('guia.editar_ficha')),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('btn.cerrar'), onclick: () => dialogo.close() }, icono('cerrar'))),
    el('div', { class: 'negocio-modal-cuerpo' }, prueba ? el('p', { class: 'nota' }, t('guia.prueba_nota')) : null, form));
  dialogo.addEventListener('close', () => { document.body.classList.remove('modal-abierto'); dialogo.remove(); });
  document.body.append(dialogo);
  document.body.classList.add('modal-abierto');
  dialogo.showModal();
  pintarFotos();
  const medir = () => window.dispatchEvent(new Event('resize'));
  requestAnimationFrame(() => requestAnimationFrame(medir));
  setTimeout(medir, 300);
}

// ---------------------------------------------------------------- Insignia y tarjeta pública
export function insigniaGuiaVerificado() {
  return el('span', { class: 'etiqueta-estado verificado guia-verificado', title: t('guia.verificado_tip') }, icono('escudo'), t('guia.verificado'));
}

// Bloque de la ficha pública (se agrega a `extrasNegocio`). null si el negocio no es un guía.
export function bloqueFichaGuia(n) {
  const f = n.ficha;
  if (!f) return null;
  const botones = enlacesNumero(f.numero);
  const contacto = botones
    ? el('p', { class: 'negocio-contacto guia-contacto' },
      el('a', { class: 'boton boton-whatsapp', href: botones.whatsapp, target: '_blank', rel: 'noopener noreferrer' }, icono('whatsapp'), 'WhatsApp'),
      el('a', { class: 'boton boton-borde', href: botones.llamar }, t('guia.llamar')))
    : !estado.usuario
      ? el('p', { class: 'negocio-contacto' }, el('button', { class: 'boton boton-texto', type: 'button', onclick: () => pedirAcceso(t('negocio.pedir_contacto')) }, icono('candado'), t('negocio.inicia_contacto')))
      : null;
  const libro = f.libro ? el('p', { class: 'negocio-dato' }, icono('guardar', 'ico ico-mini'), ` ${t('guia.libro_de', { titulo: f.libro.titulo })} `,
    hrefSeguro(f.libro.url) ? el('a', { href: hrefSeguro(f.libro.url), target: '_blank', rel: 'noopener noreferrer' }, t('guia.ver_libro')) : null) : null;
  const exp = [f.anios !== undefined ? t('guia.anios_exp', { n: f.anios }) : null, f.experiencia].filter(Boolean).join(' · ');
  return el('div', { class: 'ficha-guia' },
    el('p', { class: 'guia-apodo' }, el('strong', {}, f.apodo), insigniaGuiaVerificado()),
    el('p', { class: 'nota guia-verificado-linea' }, t('guia.verificado_linea')),
    f.plus ? el('p', { class: 'guia-plus' }, icono('estrella', 'ico ico-mini'), el('span', {}, el('small', {}, t('guia.mi_plus')), f.plus)) : null,
    el('ul', { class: 'chips-servicios' }, (f.servicios || []).map(id => el('li', {}, t(`guia.srv.${id}`)))),
    exp ? el('p', { class: 'negocio-dato' }, icono('check', 'ico ico-mini'), ` ${exp}`) : null,
    libro,
    f.lugares && f.lugares.length ? el('p', { class: 'negocio-dato guia-lugares' }, el('small', {}, t('guia.guia_en')), ' ',
      f.lugares.map(l => el('a', { class: 'chip', href: `#/lugar/${encodeURIComponent(l.slug)}` }, l.nombre))) : null,
    hrefSeguro(n.enlace) ? el('p', {}, el('a', { class: 'boton boton-borde', href: hrefSeguro(n.enlace), target: '_blank', rel: 'noopener noreferrer' }, t('guia.mis_servicios'))) : null,
    contacto);
}

// ---------------------------------------------------------------- Reseñas (estrellas + comentario corto)
const fechaCorta = iso => { try { return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }); } catch { return ''; } };
const estrellasTexto = n => '★'.repeat(n) + '☆'.repeat(5 - n);

export function bloqueResenas(n) {
  const caja = el('section', { class: 'resenas-guia', 'aria-label': t('guia.resenas') });
  const cuerpo = el('div', { class: 'resenas-lista' }, el('p', { class: 'cargando' }, t('serv.cargando')));
  let estrellas = n.mi_calificacion || 0;
  // Mismo componente de estrellas y mismo promedio que los demás servicios; aquí además va el comentario corto.
  const lectura = el('div', { class: 'calificacion-negocio' });
  const pintarLectura = () => vaciar(lectura, lecturaEstrellas(n.calificacion));
  const voto = estado.usuario && !n.es_mio ? votoEstrellas(n, r => {
    n.calificacion = { promedio: r.promedio, total: r.total }; n.mi_calificacion = r.mi_calificacion; estrellas = r.mi_calificacion || 0;
    voto.poner(r.mi_calificacion); pintarLectura(); cargar();
  }, { alElegir: v => { estrellas = v; } }) : null;
  const comentario = el('textarea', { rows: 2, maxlength: L.comentario, placeholder: t('guia.comentario_ph'), 'aria-label': t('guia.comentario') });
  const contador = el('span', { class: 'nota contador' }, `0 / ${L.comentario}`);
  comentario.addEventListener('input', () => { contador.textContent = `${comentario.value.length} / ${L.comentario}`; });
  const cargar = async () => {
    try {
      const r = await api.resenas(n.id);
      vaciar(cuerpo, el('p', { class: 'resenas-promedio' }, r.total ? t('guia.resenas_resumen', { promedio: r.promedio, n: r.total }) : t('guia.sin_resenas')),
        r.items.length ? el('ul', { class: 'resenas' }, r.items.map(i => el('li', {},
          el('span', { class: 'resena-estrellas', 'aria-label': t('guia.estrellas_de', { n: i.estrellas }) }, estrellasTexto(i.estrellas)),
          el('strong', {}, ` ${i.autor}`), el('small', {}, ` · ${fechaCorta(i.fecha)}`),
          i.comentario ? el('p', {}, i.comentario) : null))) : null);
    } catch (e) { vaciar(cuerpo, el('p', { class: 'nota' }, e.message)); }
  };
  const form = estado.usuario && !n.es_mio
    ? el('form', { class: 'resena-form', novalidate: true },
      voto.nodo, comentario, contador,
      el('button', { class: 'boton boton-secundario', type: 'submit' }, t('guia.publicar_resena')))
    : !estado.usuario ? el('button', { class: 'boton boton-texto', type: 'button', onclick: () => pedirAcceso(t('estr.inicia')) }, t('guia.dejar_resena')) : null;
  if (form) {
    form.addEventListener('submit', async ev => {
      ev.preventDefault();
      if (!estrellas) { avisar(t('guia.elige_estrellas')); return; }
      const texto = comentario.value.trim();
      if (comentarioConEnlace(texto)) { avisar(t('guia.sin_enlaces')); return; }
      if (!(await confirmar({ titulo: t('guia.publicar_resena'), mensaje: t('guia.publicar_resena_msg', { guia: n.negocio, n: estrellas }), aceptar: t('guia.publicar_resena') }))) return;
      try {
        const r = await api.calificar(n.id, estrellas, texto);
        n.mi_calificacion = r.mi_calificacion; n.calificacion = { promedio: r.promedio, total: r.total }; voto.poner(r.mi_calificacion);
        avisar(t('estr.gracias')); comentario.value = ''; contador.textContent = `0 / ${L.comentario}`; pintarLectura(); cargar();
      } catch (e) { avisar(e.message); }
    });
    voto.poner(n.mi_calificacion || null);
  }
  pintarLectura();
  vaciar(caja, el('h3', { class: 'subtitulo' }, t('guia.resenas')), lectura, cuerpo, form);
  cargar();
  return caja;
}
