// Piezas visuales reutilizables: publicaciones, tarjetas de lugar, avatar, foto.
import { compartir as compartirEnlace } from './compartir.js';
import { api } from './api.js';
import { avisar, el, icono, vaciar } from './dom.js';
import { conSesion, estado, pedirAcceso } from './estado.js';
import { dibujoPersona, esFotoSubida, leerAvatar } from './avatarlocal.js';
import { registrarInteres } from './preferencias.js';
import { confirmar, pedirTexto } from './confirmar.js';
import { t } from './i18n.js';
import { TIPOS, conteo, duracionEvento, entradaDelDia, esTituloAutomatico, etiquetaComentarios, etiquetaDia, etiquetaLikes, etiquetaTipo, hrefSeguro, iniciales, nombreRubro, rangoFechas, textosFoto, tiempoRelativo } from './util.js';

// Icono simple de la categoría (cerámica, plato, pirámide…). Si el tipo no existe usa el pin genérico.
export function iconoTipo(tipo, clase = 'ico ico-tipo') {
  return icono(`tipo-${Object.hasOwn(TIPOS, tipo) ? tipo : 'otro'}`, clase);
}

export function etiquetaCategoria(tipo) {
  return el('span', { class: `etiqueta-estado categoria tipo-${tipo}` }, iconoTipo(tipo, 'ico ico-mini'), etiquetaTipo(tipo));
}

// Foto de perfil: la subida vive en el servidor y la ven todos; la de Google o las iniciales son el respaldo.
// En la propia cuenta se usa siempre el dato más reciente de la sesión (las publicaciones viejas guardan la foto de entonces).
// Si la imagen no carga (por ejemplo, ya fue reemplazada), se muestran las iniciales.
export function avatar(persona, clase = 'avatar') {
  const esMio = Boolean(persona && estado.usuario && persona.id && persona.id === estado.usuario.id);
  const iniciales_ = () => el('span', { class: `${clase} avatar-letra`, 'aria-hidden': 'true' }, iniciales(persona && persona.nombre));
  const url = esMio ? estado.usuario.avatar : persona && persona.avatar;
  if (esMio && !esFotoSubida(url)) {
    // Sin foto subida, un personaje elegido en este navegador tiene prioridad sobre la foto de Google.
    const personaje = leerAvatar(persona.id);
    if (personaje) return el('span', { class: `${clase} avatar-persona`, 'aria-hidden': 'true' }, dibujoPersona(personaje.persona));
  }
  if (!url) return iniciales_();
  const img = el('img', { class: clase, src: url, alt: '', width: 36, height: 36, ...(esFotoSubida(url) ? {} : { referrerpolicy: 'no-referrer' }) });
  img.addEventListener('error', () => img.replaceWith(iniciales_()), { once: true });
  return img;
}

export function avatarCatalogo() {
  return el('img', { class: 'avatar avatar-arco', src: 'logo.png', alt: '', width: 36, height: 36 });
}

// Foto con respaldo honesto: si no hay foto libre o no carga, se muestra una ilustración.
// `anchos` (solo para fotos de Wikimedia Commons «Special:FilePath») pide varias resoluciones con srcset; la URL guardada no cambia.
const conAncho = (url, w) => (/width=\d+/.test(url) ? url.replace(/width=\d+/, `width=${w}`) : `${url}${url.includes('?') ? '&' : '?'}width=${w}`);
const esFilePath = url => /^https:\/\/commons\.wikimedia\.org\/wiki\/Special:FilePath\//.test(url);
export function foto(f, tipo, { alt = '', carga = 'lazy', ancho = 1080, anchos = null, sizes = '100vw' } = {}) {
  const respaldo = () => el('div', { class: `sin-foto ${tipo || ''}`, role: 'img', 'aria-label': alt || t('foto.sin_alt') },
    iconoTipo(tipo, 'ico ico-sinfoto'), el('span', {}, t('foto.sin_1'), el('br'), t('foto.sin_2')));
  if (!f) return respaldo();
  const multi = anchos && esFilePath(f.url);
  const img = el('img', { src: multi ? conAncho(f.url, ancho) : f.url.replace(/width=\d+/, `width=${ancho}`), alt: alt || textosFoto(f).alt, loading: carga, decoding: 'async',
    ...(multi ? { srcset: anchos.map(w => `${conAncho(f.url, w)} ${w}w`).join(', '), sizes } : {}) });
  img.addEventListener('error', () => img.replaceWith(respaldo()), { once: true });
  return img;
}

export function credito(f) {
  const x = textosFoto(f);
  if (!x.credito) return null;   // sin autor ni licencia no hay nada que acreditar (y nunca se escribe «null»)
  const texto = x.autor ? t('foto.credito', { autor: x.autor }) : t('visor.credito', { credito: x.credito });
  const enlace = f && hrefSeguro(f.fuente_url);
  return enlace
    ? el('a', { class: 'credito', href: enlace, target: '_blank', rel: 'noopener', title: x.credito }, texto)
    : el('span', { class: 'credito', title: x.credito }, texto);
}

function carrusel(fotos, tipo, nombre) {
  const pista = el('div', { class: 'carrusel', tabindex: fotos.length > 1 ? '0' : null, role: 'group', 'aria-roledescription': t('foto.carrusel'),
    'aria-label': t('foto.fotos_de', { nombre }) }, fotos.map((f, i) => foto(f, tipo, { alt: (f && f.descripcion) || nombre, carga: i ? 'lazy' : 'eager' })));
  if (fotos.length < 2) return [pista];
  const puntos = el('div', { class: 'puntos', 'aria-hidden': 'true' }, fotos.map((_, i) => el('i', { class: i ? '' : 'activo' })));
  const contador = el('span', { class: 'contador-fotos', 'aria-hidden': 'true' }, `1 / ${fotos.length}`);
  const ir = delta => {
    const n = fotos.length;
    const actual = Math.round(pista.scrollLeft / pista.clientWidth);
    pista.scrollTo({ left: ((actual + delta + n) % n) * pista.clientWidth, behavior: 'smooth' });
  };
  // Los botones pueden estar dentro de un enlace (muro): no deben abrir la ficha.
  const flecha = (delta, nombreIcono, etiqueta) => el('button', { class: `flecha-foto ${delta < 0 ? 'ant' : 'sig'}`, type: 'button', 'aria-label': etiqueta,
    onclick: ev => { ev.preventDefault(); ev.stopPropagation(); ir(delta); } }, icono(nombreIcono));
  pista.addEventListener('keydown', ev => {
    if (ev.key === 'ArrowLeft') { ev.preventDefault(); ir(-1); }
    if (ev.key === 'ArrowRight') { ev.preventDefault(); ir(1); }
  });
  pista.addEventListener('scroll', () => {
    const i = Math.round(pista.scrollLeft / pista.clientWidth);
    [...puntos.children].forEach((p, j) => p.classList.toggle('activo', i === j));
    contador.textContent = `${i + 1} / ${fotos.length}`;
    pista.dispatchEvent(new CustomEvent('ly:foto', { detail: i, bubbles: true }));
  }, { passive: true });
  pista.irA = i => pista.scrollTo({ left: i * pista.clientWidth, behavior: 'smooth' });
  autoAvanzar(pista, () => ir(1));
  return [pista, flecha(-1, 'anterior', t('foto.anterior')), flecha(1, 'siguiente', t('foto.siguiente')), contador, puntos];
}

// Avance automático del carrusel: se mueve solo cada pocos segundos, con un leve acercamiento a la foto
// visible. Se pausa con el cursor encima, al enfocar, fuera de pantalla, con la pestaña oculta o si la
// persona pidió menos movimiento en su sistema.
const MENOS_MOVIMIENTO = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
function autoAvanzar(pista, siguiente, intervalo = 5500) {
  pista.classList.add('carrusel-vivo');
  let pausa = false, visible = false;
  const marcar = () => {
    const i = Math.round(pista.scrollLeft / Math.max(pista.clientWidth, 1));
    [...pista.children].forEach((f, j) => f.classList.toggle('foto-activa', i === j));
  };
  marcar();
  pista.addEventListener('ly:foto', marcar);
  const parar = () => { pausa = true; }, seguir = () => { pausa = false; };
  const raiz = () => pista.parentElement || pista;
  pista.addEventListener('pointerenter', parar);
  pista.addEventListener('pointerleave', seguir);
  pista.addEventListener('focusin', parar);
  pista.addEventListener('focusout', seguir);
  pista.addEventListener('touchstart', () => { pausa = true; setTimeout(seguir, 8000); }, { passive: true });
  if ('IntersectionObserver' in window) new IntersectionObserver(e => { visible = e[0].isIntersecting; }, { threshold: 0.5 }).observe(pista);
  else visible = true;
  const reloj = setInterval(() => {
    if (!pista.isConnected) { clearInterval(reloj); return; }
    if (raiz().matches(':hover')) return;
    if (!pausa && visible && !document.hidden && !MENOS_MOVIMIENTO.matches) siguiente();
  }, intervalo);
}

// Carrusel para fotos subidas por un negocio (rutas simples, sin autor ni licencia).
export function carruselNegocio(rutas, nombre) {
  if (!rutas || !rutas.length) return null;
  const fotos = rutas.map((url, i) => ({ url, descripcion: t('foto.n_de_nombre', { nombre, n: i + 1 }) }));
  return el('div', { class: 'post-media galeria-negocio' }, carrusel(fotos, 'servicio', nombre));
}

// Visor a pantalla completa: flechas del teclado, Esc para cerrar y créditos de cada foto.
function abrirVisor(fotos, inicio, nombre) {
  const lista = fotos.filter(Boolean);
  if (!lista.length) return;
  let i = Math.min(inicio, lista.length - 1);
  const img = el('img', { alt: '' });
  const pie = el('p', { class: 'visor-pie', 'aria-live': 'polite' });
  const dialogo = el('dialog', { class: 'visor', 'aria-label': t('foto.fotos_de', { nombre }) });
  const pintar = () => {
    const f = lista[i];
    const x = textosFoto(f, nombre);
    img.src = String(f.url).replace(/width=\d+/, 'width=1600');
    img.alt = x.alt;
    pie.textContent = [t('visor.pos', { i: i + 1, n: lista.length }), x.credito ? t('visor.credito', { credito: x.credito }) : ''].filter(Boolean).join(' · ');
  };
  const mover = d => { i = (i + d + lista.length) % lista.length; pintar(); };
  dialogo.append(
    el('button', { class: 'visor-cerrar boton-icono', type: 'button', 'aria-label': t('visor.cerrar'), onclick: () => dialogo.close() }, icono('cerrar')),
    lista.length > 1 ? el('button', { class: 'flecha-foto ant', type: 'button', 'aria-label': t('foto.anterior'), onclick: () => mover(-1) }, icono('anterior')) : null,
    img,
    lista.length > 1 ? el('button', { class: 'flecha-foto sig', type: 'button', 'aria-label': t('foto.siguiente'), onclick: () => mover(1) }, icono('siguiente')) : null,
    pie);
  dialogo.addEventListener('keydown', ev => { if (ev.key === 'ArrowLeft') mover(-1); if (ev.key === 'ArrowRight') mover(1); });
  dialogo.addEventListener('click', ev => { if (ev.target === dialogo) dialogo.close(); });
  dialogo.addEventListener('close', () => dialogo.remove());
  document.body.append(dialogo);
  pintar();
  dialogo.showModal();
}

export function galeria(fotos, tipo, nombre, clase = 'post-media') {
  const lista = fotos && fotos.length ? fotos : [null];
  const contenedor = el('div', { class: clase }, carrusel(lista, tipo, nombre));
  const primera = lista[0];
  const c0 = primera ? credito(primera) : null;
  if (c0) contenedor.append(c0);   // append(null) escribiría «null» en pantalla
  const pista = contenedor.querySelector('.carrusel');
  if (lista.length > 1) {
    pista.addEventListener('ly:foto', ev => {
      const f = lista[ev.detail];
      if (!f) return;
      const viejo = contenedor.querySelector('.credito'), nuevo = credito(f);
      if (viejo && nuevo) viejo.replaceWith(nuevo);
      else if (viejo) viejo.remove();
      else if (nuevo) contenedor.append(nuevo);
    });
  }
  if (clase !== 'ficha-portada') return contenedor;
  // Ficha: tocar la foto la abre grande y debajo van las miniaturas para saltar a cualquiera.
  if (primera) {
    pista.classList.add('ampliable');
    pista.addEventListener('click', ev => {
      if (ev.target.closest('.flecha-foto')) return;
      abrirVisor(lista, Math.round(pista.scrollLeft / pista.clientWidth), nombre);
    });
  }
  if (lista.length < 2) return contenedor;
  const miniaturas = el('div', { class: 'miniaturas', role: 'group', 'aria-label': t('foto.todas') }, lista.map((f, i) =>
    el('button', { class: `miniatura${i ? '' : ' activa'}`, type: 'button', 'aria-label': t('foto.ver_n', { i: i + 1, n: lista.length }), onclick: () => pista.irA(i) },
      foto(f, tipo, { alt: '', ancho: 160 }))));
  pista.addEventListener('ly:foto', ev => [...miniaturas.children].forEach((m, j) => m.classList.toggle('activa', j === ev.detail)));
  return el('div', { class: 'galeria-ficha' }, contenedor, miniaturas);
}

// Botón de la fila de acciones con el número al lado del ícono (estilo Instagram). `pintar(n)` fija número y etiqueta accesible.
function botonConteo(nombreIcono, etiquetaDe, n, presionado, alPulsar) {
  const cuenta = el('span', { class: 'cuenta', 'aria-hidden': 'true' });
  const b = el('button', { class: 'accion accion-conteo', type: 'button' }, icono(nombreIcono), cuenta);
  if (presionado !== null) b.setAttribute('aria-pressed', String(Boolean(presionado)));
  b.pintar = valor => { cuenta.textContent = conteo(valor); b.setAttribute('aria-label', etiquetaDe(valor)); };
  b.pintar(n);
  b.addEventListener('click', () => alPulsar(b));
  return b;
}

function botonAccion(nombreIcono, etiqueta, presionado, alPulsar) {
  const b = el('button', { class: 'accion', type: 'button', 'aria-label': etiqueta, 'aria-pressed': String(Boolean(presionado)) },
    icono(nombreIcono));
  b.addEventListener('click', () => alPulsar(b));
  return b;
}

async function compartir(url, titulo) {
  const enlace = new URL(url, location.origin).href;
  try {
    if (navigator.share) await navigator.share({ title: titulo, url: enlace });
    else { await navigator.clipboard.writeText(enlace); avisar(t('compartir.copiado')); }
  } catch { /* el usuario canceló */ }
}

// ---------------------------------------------------------------- Lugar en el muro
export function postLugar(l, { favoritos = new Set() } = {}) {
  const guardado = favoritos.has(l.slug);
  const fotos = l.fotos || (l.portada ? [l.portada] : []);
  const media = el('a', { href: `#/lugar/${l.slug}`, 'aria-label': t('lugar.abrir', { nombre: l.nombre }) }, galeria(fotos, l.tipo, l.nombre));
  // Nombre y categoría en una sola fila sobre un degradado suave al pie de la foto (la imagen manda).
  const placa = el('div', { class: 'placa-foto' }, el('strong', {}, l.nombre), etiquetaCategoria(l.tipo));
  const guardar = botonAccion('guardar', guardado ? t('lugar.quitar_mis') : t('lugar.guardar'), guardado,
    conSesion(t('lugar.pedir_guardar'), async b => {
      const activo = b.getAttribute('aria-pressed') !== 'true';
      b.setAttribute('aria-pressed', String(activo));
      try {
        await api.favorito(l.slug, activo);
        activo ? favoritos.add(l.slug) : favoritos.delete(l.slug);
        avisar(activo ? t('lugar.guardado_aviso') : t('lugar.quitado_aviso'));
      } catch (e) { b.setAttribute('aria-pressed', String(!activo)); avisar(e.message); }
    }));
  return el('article', { class: 'post lugar' },
    el('header', { class: 'post-cabecera' }, avatarCatalogo(),
      el('div', { class: 'post-autor' },
        el('strong', {}, t('lugar.catalogo')),
        el('span', { class: 'post-meta' }, icono('pin', 'ico ico-mini'), el('a', { href: `#/explorar?destino=${encodeURIComponent(l.destino)}` }, l.zona))),
      l.demostracion ? el('span', { class: 'etiqueta-estado demo', title: t('lugar.demo_titulo') }, t('lugar.demo')) : null),
    el('div', { class: 'post-foto' }, media, placa),
    el('div', { class: 'post-acciones' },
      el('a', { class: 'accion', href: `#/lugar/${l.slug}`, 'aria-label': t('lugar.ver_ficha') }, icono('explorar')),
      botonAccion('chat', t('lugar.preguntar_willaq', { nombre: l.nombre }), false, () => {
        document.dispatchEvent(new CustomEvent('willaq:preguntar', { detail: t('willaq.cuentame_sobre', { nombre: l.nombre }) }));
      }),
      botonAccion('compartir', t('compartir.titulo'), false, () => compartirEnlace({ tipo: 'lugar', ref: l.slug, etiqueta: l.nombre })),
      el('span', { class: 'derecha' }, guardar)),
    el('div', { class: 'post-cuerpo' },
      el('p', { class: 'post-texto' }, l.resumen),
      el('div', { class: 'post-cta' },
        el('button', { class: 'boton boton-principal boton-ancho', type: 'button',
          onclick: () => document.dispatchEvent(new CustomEvent('ly:crear', { detail: { lugar: l.slug } })) },
        icono('foto'), t('lugar.sube_foto', { nombre: l.nombre })),
        el('a', { class: 'enlace-suave', href: `#/lugar/${l.slug}` }, t('lugar.ver_ficha')))));
}

// ---------------------------------------------------------------- Publicación de viajero
// Nombre del nivel de reputación en el idioma de la interfaz (el servidor manda solo el código y la etiqueta en español).
export const etiquetaNivel = rep => {
  const clave = `rep.nivel.${rep.nivel}`;
  const texto = t(clave);
  return texto === clave ? rep.etiqueta : texto;
};

// Insignia de reputación: depende de los me gusta que recibió el autor en sus publicaciones.
export function insigniaConfianza(rep, clase = 'insignia-confianza') {
  if (!rep || !rep.nivel) return null;
  const etiqueta = etiquetaNivel(rep);
  return el('span', { class: `${clase} nivel-${rep.nivel}`, title: t('rep.insignia_titulo', { etiqueta, n: rep.likes }) },
    icono('escudo', 'ico ico-mini'), etiqueta);
}

export function postViajero(p, { alComentar, alReportar, lugares = new Map() } = {}) {
  const lugar = p.lugar_slug ? lugares.get(p.lugar_slug) : null;
  let total = p.likes || 0;

  const meGusta = botonConteo('corazon', etiquetaLikes, total, p.me_gusta,
    conSesion(t('com.pedir_like'), async b => {
      const activo = b.getAttribute('aria-pressed') !== 'true';
      // Respuesta optimista y reversible (SDD 7.5): si falla, se deshace y se avisa.
      b.setAttribute('aria-pressed', String(activo));
      b.classList.toggle('latido', activo);
      total = Math.max(0, total + (activo ? 1 : -1));
      b.pintar(total);
      try {
        const r = await api.like('publicacion', p.id, activo);
        total = r.likes; b.pintar(total);
        if (activo && lugar) registrarInteres({ lugar: lugar.slug, tipo: lugar.tipo, destino: lugar.destino }, 2);
      } catch (e) {
        b.setAttribute('aria-pressed', String(!activo));
        total = Math.max(0, total + (activo ? -1 : 1)); b.pintar(total);
        avisar(e.message);
      }
    }));

  const guardar = botonAccion('guardar', t('post.guardar'), p.guardada,
    conSesion(t('post.pedir_guardar'), async b => {
      const activo = b.getAttribute('aria-pressed') !== 'true';
      b.setAttribute('aria-pressed', String(activo));
      try { await api.guardar(p.id, activo); avisar(activo ? t('post.guardado') : t('post.quitado')); }
      catch (e) { b.setAttribute('aria-pressed', String(!activo)); avisar(e.message); }
    }));

  // Los comentarios solo se ven al pulsar el ícono: en la tarjeta va únicamente el número.
  const comentar = botonConteo('comentario', etiquetaComentarios, p.comentarios || 0, null, () => abrir());
  const abrir = () => alComentar && alComentar(p, n => comentar.pintar(n));

  // Solo su autor edita o elimina su publicación (el servidor lo vuelve a comprobar). Se actualiza la tarjeta sin recargar.
  const esMia = !!(estado.usuario && estado.usuario.id === p.autor.id);
  const textoNodo = el('p', { class: 'post-texto' }, el('strong', {}, p.autor.nombre), p.texto || '');
  const editado = el('span', { class: 'post-editado', hidden: !p.editado_en || null }, ` · ${t('post.editado')}`);
  const cuerpo = el('div', { class: 'post-cuerpo', hidden: !p.texto || null }, textoNodo);
  const pintarTexto = () => { vaciar(textoNodo, [el('strong', {}, p.autor.nombre), p.texto || '']); cuerpo.hidden = !p.texto; editado.hidden = !p.editado_en; };
  const articulo = () => document.querySelector(`.post[data-id="${CSS.escape(p.id)}"]`);
  const editar = async () => {
    const nuevo = await pedirTexto({ titulo: t('post.editar_titulo'), mensaje: t('post.editar_msg'), aceptar: t('btn.guardar_cambios'), multilinea: true, max: 2000, valor: p.texto || '', vacio: t('crear.escribe_algo'), puedeVacio: !!p.foto_url });
    if (nuevo === null || nuevo === (p.texto || '')) return;   // null: canceló
    if (!(await confirmar({ titulo: t('post.editar_conf_titulo'), mensaje: t('post.editar_conf_msg'), aceptar: t('btn.guardar_cambios') }))) return;
    try {
      const r = await api.editarPublicacion(p.id, nuevo);
      p.texto = r.texto; p.editado_en = r.editado_en; pintarTexto(); avisar(t('post.editada'));
    } catch (e) { avisar(e.message); }
  };
  const eliminar = async () => {
    if (!(await confirmar({ titulo: t('post.eliminar_titulo'), mensaje: t('post.eliminar_msg'), aceptar: t('post.eliminar'), peligro: true }))) return;
    try { await api.eliminarPublicacion(p.id); articulo()?.remove(); avisar(t('post.eliminada')); }
    catch (e) { avisar(e.message); }
  };

  const rep = p.autor_reputacion;
  return el('article', { class: `post${rep && rep.nivel ? ` post-${rep.nivel}` : ''}`, dataset: { id: p.id } },
    el('header', { class: 'post-cabecera' }, avatar(p.autor),
      el('div', { class: 'post-autor' },
        el('strong', {}, p.autor.nombre), insigniaConfianza(rep),
        el('span', { class: 'post-meta' },
          el('time', { datetime: p.creado_en }, tiempoRelativo(p.creado_en)), editado,
          lugar ? [' · ', el('a', { href: `#/lugar/${lugar.slug}` }, lugar.nombre)] : null)),
      p.estado === 'en_revision' ? el('span', { class: 'etiqueta-estado revision', title: t('post.solo_tu') }, t('com.en_revision')) : null,
      esMia ? el('div', { class: 'post-gestion' },
        el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('post.editar'), title: t('post.editar'), onclick: editar }, icono('editar')),
        el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('post.eliminar'), title: t('post.eliminar'), onclick: eliminar }, icono('papelera'))) : null,
      alReportar && !esMia
        ? el('button', { class: 'boton-icono post-reportar', type: 'button', 'aria-label': t('post.reportar_de', { nombre: p.autor.nombre }), title: t('post.reportar'), onclick: () => alReportar(p) }, icono('bandera'))
        : null),
    p.foto_url ? el('div', { class: 'post-media' }, el('img', { src: p.foto_url, alt: t('post.foto_de', { nombre: p.autor.nombre }), loading: 'lazy' })) : null,
    el('div', { class: 'post-acciones post-acciones-ig' }, meGusta, comentar,
      botonAccion('compartir', t('compartir.titulo'), false, () => compartirEnlace({ tipo: 'publicacion', ref: p.id, etiqueta: t('post.de', { nombre: p.autor.nombre }) })),
      guardar),
    cuerpo);
}

export function vacio(titulo, texto, accion) {
  return el('div', { class: 'vacio' }, el('h3', {}, titulo), el('p', {}, texto), accion || null);
}

export function error(mensaje, reintentar) {
  return el('div', { class: 'error', role: 'alert' }, mensaje, ' ',
    reintentar ? el('button', { class: 'boton boton-texto', type: 'button', onclick: reintentar }, t('reintentar')) : null);
}

export { pedirAcceso };

// «Cómo llegar en transporte público»: paraderos de colectivos o terminal, pasaje y tiempo aproximados.
// «Cómo llegar» en un solo bloque: pasaje, tiempo y terminales; cada terminal abre la ruta en Google Maps.
export function bloqueTransporte(tr, aviso, destino, porTuCuenta = '') {
  const q = encodeURIComponent;
  const ruta = p => (destino && destino.lat != null
    ? `https://www.google.com/maps/dir/?api=1&origin=${q(p.mapa)}&destination=${destino.nombre ? q(`${destino.nombre}, Ayacucho, Perú`) : `${destino.lat},${destino.lon}`}&travelmode=driving`
    : `https://www.google.com/maps/search/?api=1&query=${q(p.mapa)}`);
  return el('div', { class: 'transporte' },
    el('div', { class: 'transporte-datos' },
      el('div', {}, el('dt', {}, t('transp.pasaje')), el('dd', {}, tr.tarifa)),
      el('div', {}, el('dt', {}, t('transp.tiempo')), el('dd', {}, tr.tiempo))),
    porTuCuenta ? el('p', { class: 'aviso-terminales' }, icono('escudo', 'ico ico-mini'), ` ${porTuCuenta}`) : null,
    el('ul', { class: 'paraderos' }, tr.paraderos.map(p => el('li', {},
      el('a', { class: 'paradero', href: ruta(p), target: '_blank', rel: 'noopener noreferrer' },
        icono('bus', 'ico'), el('span', {}, el('strong', {}, p.nombre), el('small', {}, `${p.tipo || t('transp.paradero')} · ${p.referencia}`)), icono('siguiente', 'ico ico-mini')),
      p.id ? el('a', { class: 'paradero-mapa', href: `#/mapa?terminal=${p.id}` }, icono('mapa', 'ico ico-mini'), t('transp.ver_mapa')) : null))),
    tr.nota ? el('p', {}, tr.nota) : null,
    el('p', { class: 'nota' }, aviso, ` ${t('transp.fuentes')} `,
      tr.fuentes.map((f, i) => [i ? ', ' : '', el('a', { href: f.url, target: '_blank', rel: 'noopener noreferrer' }, f.nombre)])));
}

// Paquetes y agencias verificadas que llevan a un lugar.
export function tarjetaPaquete(n) {
  const soles = v => t('precio.desde', { monto: `S/ ${Number(v).toFixed(2).replace(/\.00$/, '')}` });
  return el('article', { class: 'paquete' },
    el('header', {}, el('strong', {}, n.negocio), n.patrocinado ? el('span', { class: 'etiqueta-estado patrocinio' }, t('negocio.patrocinado')) : null),
    el('p', { class: 'post-meta' }, nombreRubro(n.rubro, n.rubro_nombre), n.direccion ? ` · ${n.direccion}` : ''),
    n.descripcion ? el('p', {}, n.descripcion) : null,
    n.ofertas && n.ofertas.length ? el('ul', { class: 'ofertas' }, n.ofertas.slice(0, 4).map(o =>
      el('li', {}, el('span', {}, o.nombre), o.precio_desde ? el('b', {}, soles(o.precio_desde)) : null))) : null,
    el('p', { class: 'nota' }, icono('escudo', 'ico ico-mini'), ` ${t('negocio.verificado')}`,
      n.contacto ? ` · ${t('negocio.contacto', { contacto: n.contacto })}` : ` · ${t('negocio.inicia_contacto')}`));
}

// ---------------------------------------------------------------- Información de eventos
// Dos formas de ver el detalle de una fiesta, ambas con solo los datos que existen:
//  - Día de la hoja: «tooltip» de solo texto al pasar el cursor o con foco; al tocar en móvil se abre como diálogo
//    no modal (con el enlace de la fuente, foco dentro, cerrar y Escape).
//  - Tarjeta: panel desplegable «Ver detalles» (botón con aria-expanded) con la fuente enlazada.
// Historia y programa por día: solo si existen (nunca se inventan). Sin estilos en línea ni innerHTML.
export function historiaYPrograma(e) {
  const programa = e.programa || [];
  if (!e.historia && !programa.length) return null;
  return el('div', { class: 'evento-extra' },
    e.historia ? el('section', { class: 'evento-historia' }, el('h4', {}, t('evento.historia')), el('p', {}, e.historia)) : null,
    programa.length ? el('section', { class: 'evento-programa' }, el('h4', {}, t('evento.programa')),
      el('ol', { class: 'programa-lista' }, programa.map(d => el('li', {},
        el('span', { class: 'programa-fecha' }, `${t('dia.n', { n: entradaDelDia(e, d.dia)?.numero ?? '' })} · ${etiquetaDia(d.dia)}`),
        esTituloAutomatico(d.titulo, entradaDelDia(e, d.dia)?.numero) ? null : el('strong', {}, d.titulo),
        d.detalle ? el('p', {}, d.detalle) : null)))) : null);
}

// «dia»: día enfocado en la hoja. Si tiene entrada en el programa, el tooltip muestra ese día; si no, el resumen.
function datosEvento(e, { enlace = false, resumido = false, dia = null, completo = false } = {}) {
  const url = enlace ? hrefSeguro(e.fuente_url) : null;
  const delDia = dia && !completo ? entradaDelDia(e, dia) : null;
  return el('div', { class: 'ficha-evento-item' },
    el('strong', { class: 'ficha-evento-titulo' }, e.titulo),
    el('span', { class: 'ficha-evento-dato' }, rangoFechas(e.inicio, e.fin)),
    e.inicio !== e.fin ? el('span', { class: 'ficha-evento-dato ficha-evento-duracion' }, duracionEvento(e.inicio, e.fin)) : null,
    e.lugar ? el('span', { class: 'ficha-evento-dato' }, icono('pin', 'ico ico-mini'), e.lugar) : null,
    delDia ? el('p', { class: 'ficha-evento-texto' }, el('b', {}, esTituloAutomatico(delDia.titulo, delDia.numero) ? t('dia.n', { n: delDia.numero }) : `${t('dia.n', { n: delDia.numero })} · ${delDia.titulo}`), delDia.detalle ? ` — ${delDia.detalle}` : '')
      : (e.descripcion ? el('p', { class: `ficha-evento-texto${resumido ? ' resumido' : ''}` }, e.descripcion) : null),
    completo ? historiaYPrograma(e) : null,
    e.fecha_referencial ? el('span', { class: 'ficha-evento-aviso' }, t('evento.fecha_ref')) : null,
    e.fuente ? el('span', { class: 'ficha-evento-fuente' }, `${t('evento.fuente')} `, url
      ? el('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, e.fuente) : e.fuente) : null);
}

// Panel para el desplegable de una tarjeta (con enlace a la fuente).
export function detalleEvento(e) {
  return el('div', { class: 'evento-detalle' }, datosEvento(e, { enlace: true, completo: true }));
}

let fichaViva = null;

function crearFicha() {
  const caja = el('div', { class: 'ficha-evento', id: 'ficha-evento', hidden: true });
  document.body.append(caja);
  const f = { caja, origen: null, temporizador: 0, fijada: false, ignorarFoco: false };
  f.ocultar = () => {
    clearTimeout(f.temporizador);
    caja.hidden = true;
    f.fijada = false;
    f.origen?.removeAttribute('aria-describedby');
    f.origen?.removeAttribute('aria-expanded');
    f.origen = null;
  };
  f.ocultarPronto = () => { clearTimeout(f.temporizador); f.temporizador = setTimeout(f.ocultar, 180); };
  f.cerrarYDevolverFoco = () => {
    const o = f.origen, estabaDentro = caja.contains(document.activeElement);
    f.ocultar();
    if (o && estabaDentro) { f.ignorarFoco = true; o.focus(); f.ignorarFoco = false; }
  };
  caja.addEventListener('pointerenter', () => clearTimeout(f.temporizador));
  caja.addEventListener('pointerleave', () => { if (!f.fijada) f.ocultarPronto(); });
  caja.addEventListener('focusout', ev => { if (f.fijada && ev.relatedTarget && !caja.contains(ev.relatedTarget) && ev.relatedTarget !== f.origen) f.ocultar(); });
  document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && !caja.hidden) f.cerrarYDevolverFoco(); });
  document.addEventListener('pointerdown', ev => {
    if (!caja.hidden && !caja.contains(ev.target) && !(f.origen && f.origen.contains(ev.target))) f.ocultar();
  });
  window.addEventListener('scroll', () => { if (!caja.hidden && !f.fijada) f.ocultar(); }, { passive: true });
  window.addEventListener('resize', () => { if (!caja.hidden) f.ocultar(); });
  window.addEventListener('hashchange', f.ocultar);
  return f;
}

function colocar(f, origen) {
  const caja = f.caja, vista = document.documentElement;
  const r = origen.getBoundingClientRect();
  const ancho = caja.offsetWidth, alto = caja.offsetHeight, margen = 12;
  const izquierda = Math.min(Math.max(margen, r.left + r.width / 2 - ancho / 2), vista.clientWidth - ancho - margen);
  const abajo = r.bottom + 8, arriba = r.top - alto - 8;
  const y = abajo + alto <= vista.clientHeight - margen || arriba < margen ? abajo : arriba;
  caja.style.left = `${Math.round(izquierda)}px`;
  caja.style.top = `${Math.round(Math.max(margen, Math.min(y, vista.clientHeight - alto - margen)))}px`;
}

function mostrarFicha(origen, eventos, fijar, dia) {
  fichaViva ||= crearFicha();
  const f = fichaViva, caja = f.caja;
  clearTimeout(f.temporizador);
  if (f.origen && f.origen !== origen) { f.origen.removeAttribute('aria-describedby'); f.origen.removeAttribute('aria-expanded'); }
  f.origen = origen;
  f.fijada = fijar;
  const varios = eventos.length > 1;
  const items = eventos.map(e => datosEvento(e, { enlace: fijar, resumido: varios && !fijar, dia, completo: fijar }));
  if (fijar) {
    caja.setAttribute('role', 'dialog');
    caja.setAttribute('aria-label', varios ? t('evento.fiestas_dia') : eventos[0].titulo);
    caja.setAttribute('tabindex', '-1');
    origen.removeAttribute('aria-describedby');
    origen.setAttribute('aria-expanded', 'true');
    const cerrar = el('button', { class: 'ficha-evento-cerrar', type: 'button', 'aria-label': t('btn.cerrar'), onclick: () => f.cerrarYDevolverFoco() }, icono('cerrar'));
    caja.replaceChildren(cerrar, ...items);
  } else {
    caja.setAttribute('role', 'tooltip');
    caja.removeAttribute('aria-label');
    caja.removeAttribute('tabindex');
    origen.removeAttribute('aria-expanded');
    origen.setAttribute('aria-describedby', 'ficha-evento');
    caja.replaceChildren(...items);
  }
  caja.hidden = false;
  colocar(f, origen);
  if (fijar) caja.focus({ preventScroll: true });
}

// Conecta un día de la hoja con su ficha (todas las fiestas de ese día).
// Devuelve una función para el toque en móvil: abre o cierra el diálogo con los enlaces.
export function fichaDia(origen, eventos, dia) {
  origen.addEventListener('pointerenter', ev => { if (ev.pointerType === 'mouse' && !fichaViva?.fijada) mostrarFicha(origen, eventos, false, dia); });
  origen.addEventListener('pointerleave', ev => { if (ev.pointerType === 'mouse' && fichaViva && !fichaViva.fijada) fichaViva.ocultarPronto(); });
  origen.addEventListener('focus', () => { if (!fichaViva?.ignorarFoco && !fichaViva?.fijada) mostrarFicha(origen, eventos, false, dia); });
  origen.addEventListener('blur', () => { if (fichaViva && !fichaViva.fijada) fichaViva.ocultarPronto(); });
  return () => {
    if (fichaViva && !fichaViva.caja.hidden && fichaViva.origen === origen && fichaViva.fijada) { fichaViva.cerrarYDevolverFoco(); return false; }
    mostrarFicha(origen, eventos, true, dia);
    return true;
  };
}
