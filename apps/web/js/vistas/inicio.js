import { api } from '../api.js';
import { botonWhatsapp } from './negocio.js';
import { avatar, credito, error, foto, iconoTipo, insigniaConfianza, postViajero, vacio } from '../componentes.js';
import { el, icono, vaciar } from '../dom.js';
import { estado, pedirAcceso } from '../estado.js';
import { TIPOS, hrefSeguro, nombreRubro } from '../util.js';
import { ordenarPorInteres } from '../preferencias.js';
import { t } from '../i18n.js';
import { lecturaEstrellas } from '../negocio-extra.js';
import { DIAS_PORTADA, TIEMPOS_FIESTA, cuentaDetalle, cuentaRegresiva, eventosDestacados, fechaFiesta, primeraTipografia, siguienteFiesta, siguienteTipografia, textoCuentaDetalle, textoPortada } from '../portada.js';
import { elegirLugarFondo, msHastaProximaFranja, partesCreditoLugar } from '../portada-fondo.js';

function historias(destinos) {
  return el('nav', { class: 'historias', 'aria-label': t('inicio.destinos') },
    el('h2', { class: 'titulo-seccion' }, `${t('inicio.destinos')} `, el('span', {}, t('inicio.de_ayacucho'))),
    el('div', { class: 'historias-fila' }, destinos.map(d => el('a', { class: 'historia', href: `#/explorar?destino=${encodeURIComponent(d.nombre)}` },
      el('span', { class: 'historia-arco' }, foto(d.portada, 'natural', { alt: '', ancho: 240 })),
      el('span', {}, d.nombre)))));
}

// Temporizadores de la portada (rotación del fondo, aviso de fiesta y reloj): se anotan aquí para cancelarlos al repintar Inicio o cambiar de vista.
const temporizadores = new Set();
const programar = (fn, ms) => { const id = setTimeout(() => { temporizadores.delete(id); fn(); }, ms); temporizadores.add(id); return id; };
const repetir = (fn, ms) => { const id = setInterval(fn, ms); temporizadores.add(id); return id; };
const detener = id => { clearTimeout(id); clearInterval(id); temporizadores.delete(id); };
function limpiarTemporizadores() { for (const id of temporizadores) { clearTimeout(id); clearInterval(id); } temporizadores.clear(); }
if (typeof window !== 'undefined') window.addEventListener('hashchange', limpiarTemporizadores);

// Portada: una foto real del destino al fondo, titular grande y dos acciones claras.
// Prioridad: fiesta en curso o a ≤ 60 días → su foto y su cuenta regresiva; si no hay (o sin foto propia) → foto de un lugar publicado,
// que rota por franjas de 2,5 h (todos ven la misma y cambia sola). Sin lugares con foto queda el fondo verde liso.
// Cada fiesta cercana pone su foto de fondo y su aviso (insignia con la cuenta + nombre grande).
// Cada aparición dura ~15 s con una tipografía distinta; con varias fiestas rotan y las que ya pasaron salen solas. También llega a la campana.
function portada(lugaresFondo, fiestas) {
  const categorias = ['arqueologico', 'natural', 'cultural', 'gastronomia', 'artesania', 'aventura'];
  const quieto = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  // Una capa por fiesta con foto propia (precargadas, con fundido) y al final la capa del lugar rotativo; sin foto no se crea capa (nada de «Sin foto»).
  const imagen = f => foto(f, 'natural', { alt: '', ancho: 1920, anchos: [1280, 1920, 2560], sizes: '(min-width: 1200px) 1180px, 100vw', carga: 'eager' });
  const creditoPor = f => { const c = f ? credito(f) : null; return el('span', { class: 'portada-credito' }, c); };
  let lugar = elegirLugarFondo(lugaresFondo);
  // Crédito del lugar: «Foto: Nombre del lugar · autor», enlazado a su ficha.
  const creditoLugar = l => {
    if (!l) return null;
    const { nombre, autor, href } = partesCreditoLugar(l);
    return el('a', { class: 'credito', href, title: autor || nombre }, t('foto.credito', { autor: nombre }) + (autor ? ` · ${autor}` : ''));
  };
  const capaLugar = lugar ? el('div', { class: 'portada-capa portada-capa-lugar' }, imagen(lugar.portada)) : null;
  const creditoNodoLugar = el('span', { class: 'portada-credito' }, creditoLugar(lugar));
  const propias = fiestas.map(f => f.foto || null);
  const nodosFondo = [...propias.map(f => (f ? el('div', { class: 'portada-capa' }, imagen(f)) : null)), capaLugar];
  const nodosCredito = [...propias.map(creditoPor), creditoNodoLugar];
  const ultimo = nodosFondo.length - 1;
  const activar = k => {
    const n = nodosFondo[k] ? k : ultimo;   // fiesta sin foto propia: se ve el lugar del momento
    nodosFondo.forEach((x, j) => x && x.classList.toggle('activa', j === n));
    nodosCredito.forEach((x, j) => x.classList.toggle('activa', j === n));
  };
  // Cambio de franja: precarga la foto del nuevo lugar fuera de pantalla y solo entonces la cruza con la actual (sin parpadeo).
  const rotar = () => {
    if (!capaLugar) return;
    const siguiente = () => programar(rotar, msHastaProximaFranja());
    if (!capaLugar.isConnected) return;   // la vista cambió: no dejar temporizadores vivos
    const nuevo = elegirLugarFondo(lugaresFondo);
    if (!nuevo || nuevo.slug === lugar.slug) { siguiente(); return; }
    const img = imagen(nuevo.portada);
    const poner = () => {
      img.classList.add('nueva');
      capaLugar.append(img);
      const viejas = [...capaLugar.children].filter(x => x !== img);
      const listo = () => { viejas.forEach(x => x.remove()); img.classList.remove('nueva'); };
      if (quieto) { listo(); } else { requestAnimationFrame(() => requestAnimationFrame(() => { img.classList.remove('nueva'); programar(() => viejas.forEach(x => x.remove()), 1200); })); }
      lugar = nuevo;
      creditoNodoLugar.replaceChildren(creditoLugar(nuevo));
    };
    const fallo = () => siguiente();
    const cargada = () => (img.decode ? img.decode().catch(() => {}) : Promise.resolve()).then(poner).then(siguiente);
    if (img.complete && img.naturalWidth) cargada();
    else { img.addEventListener('load', cargada, { once: true }); img.addEventListener('error', fallo, { once: true }); }
  };
  if (capaLugar) programar(rotar, msHastaProximaFranja());
  activar(0);
  let enlace = null;
  if (fiestas.length) {
    enlace = el('a', { class: 'portada-aviso fase-entra', href: '#/calendario' });
    let i = 0, tipo = primeraTipografia(fiestas[0].fiesta.evento.id);
    // Arma el aviso de la fiesta `i` con la tipografía `tipo`. El retraso por palabra va con CSSOM (--i): la CSP no permite style en el HTML.
    const pintar = () => {
      const { fiesta } = fiestas[i], cuenta = cuentaRegresiva(fiesta), titulo = fiesta.evento.titulo || fiesta.evento.nombre || '';
      const llama = cuenta === t('inicio.cuenta_manana') || cuenta === t('inicio.cuenta_hoy');
      const palabras = titulo.split(/(\s+)/).filter(Boolean).map((p, n) => {
        const w = el('span', { class: 'palabra' }, p);
        w.style.setProperty('--i', String(Math.floor(n / 2)));
        return w;
      });
      enlace.className = `portada-aviso tipo-${tipo + 1} ${quieto ? 'fase-quieta' : 'fase-entra'}`;
      enlace.setAttribute('aria-label', `${textoPortada(fiesta)}. ${t('inicio.fiesta_ver')}`);
      enlace.replaceChildren(
        el('span', { class: 'fiesta-insignia' + (llama ? ' destaca' : '') }, el('b', {}, cuenta), el('span', { class: 'fiesta-reloj', 'aria-hidden': 'true' }), el('span', { class: 'fiesta-fecha' }, fechaFiesta(fiesta.evento))),
        el('span', { class: 'fiesta-titulo', 'aria-hidden': 'true' }, el('span', { class: 'fiesta-titulo-texto' }, palabras)));
      relojear();
    };
    // Reloj fino (días, horas, minutos): se refresca solo cada 20 s mientras el aviso esté montado; hoy/en curso no lleva reloj.
    const relojear = () => {
      const r = enlace.querySelector('.fiesta-reloj'), d = cuentaDetalle(fiestas[i].fiesta.evento);
      // Para no contradecirse: a 7 días o más solo la cuenta en días de calendario; a menos de 7, solo el reloj (sin «Faltan N días»).
      const solo = Boolean(d) && d.dias < 7, ins = enlace.querySelector('.fiesta-insignia');
      if (r) r.textContent = solo ? textoCuentaDetalle(d) : '';
      if (ins) ins.classList.toggle('solo-reloj', solo);
      const b = enlace.querySelector('.fiesta-insignia b');
      if (b) b.textContent = cuentaRegresiva(fiestas[i].fiesta);   // al pasar la medianoche pasa a «¡Hoy!» / «En curso»
    };
    const reloj = repetir(() => { if (enlace.isConnected) relojear(); else detener(reloj); }, 20000);
    const esperar = (ms, fn) => programar(fn, ms);
    const detenida = () => !enlace.isConnected;   // la vista cambió: no dejar temporizadores vivos
    const aparecer = () => {
      if (detenida()) return;
      pintar(); activar(i);
      esperar(TIEMPOS_FIESTA.entrada, () => {
        if (detenida()) return;
        enlace.classList.replace('fase-entra', 'fase-quieta');
        esperar(TIEMPOS_FIESTA.visible, salir);
      });
    };
    const salir = () => {
      if (detenida()) return;
      // Pausa con el cursor o el foco encima, o con la pestaña oculta.
      if (document.hidden || enlace.matches(':hover, :focus-within')) { esperar(300, salir); return; }
      enlace.classList.replace('fase-quieta', 'fase-sale');
      esperar(TIEMPOS_FIESTA.salida, () => {
        if (detenida()) return;
        const k = siguienteFiesta(i, fiestas.map(f => f.fiesta));
        if (k < 0) { enlace.hidden = true; activar(ultimo); return; }   // ninguna vigente: vuelve el fondo de siempre
        i = k; tipo = siguienteTipografia(tipo);
        aparecer();
      });
    };
    if (quieto) pintar(); else queueMicrotask(aparecer);   // render() monta la sección en esta misma tarea síncrona
  }
  return el('section', { class: `portada-turistica con-fondo${fiestas.length ? ' con-fiesta' : ''}`, 'aria-label': t('guia.1.titulo') },
    nodosFondo.some(Boolean) ? el('div', { class: 'portada-fondo', 'aria-hidden': 'true' }, nodosFondo) : null,
    el('div', { class: 'portada-creditos' }, nodosCredito),
    el('div', { class: 'portada-contenido' },
      enlace,
      el('p', { class: 'portada-etiqueta' }, el('span', { 'aria-hidden': 'true' }), t('inicio.etiqueta')),
      el('h1', {}, `${t('inicio.h1a')} `, el('mark', {}, t('inicio.h1b')), ',', el('br'), t('inicio.h1c')),
      el('p', {}, t('inicio.bajada')),
      el('nav', { class: 'categorias', 'aria-label': t('inicio.categorias') }, categorias.map(cat =>
        el('a', { class: `categoria tipo-${cat}`, href: `#/explorar?tipo=${cat}` }, iconoTipo(cat, 'ico ico-categoria'), el('span', {}, TIPOS[cat]))))));
}

// Foto de una fiesta: la suya; si no, la portada de su lugar; si no, null (fondo por defecto).
async function fotoFiesta(evento, lugares) {
  if (evento.foto_url) return { url: evento.foto_url, descripcion: evento.titulo || '' };
  if (!evento.lugar_slug) return null;
  const l = lugares.find(x => x.slug === evento.lugar_slug && x.portada) || await api.lugar(evento.lugar_slug).catch(() => null);
  return (l && l.portada) || null;
}

// Viajeros con más me gusta recibidos: se muestran solo cuando ya existen.
function viajerosDestacados(lista) {
  if (!lista.length) return null;
  return el('section', { class: 'tarjeta destacados', 'aria-label': t('inicio.destacados') },
    el('h2', {}, t('inicio.confian')),
    el('ul', {}, lista.map(({ autor, reputacion }) => el('li', {},
      avatar(autor), el('span', { class: 'destacado-datos' }, el('strong', {}, autor.nombre), insigniaConfianza(reputacion),
        el('small', {}, t('inicio.likes_recibidos', { n: reputacion.likes })))))));
}

const SOLES = n => (n === null || n === undefined ? '' : t('precio.desde', { monto: `S/ ${Number(n).toFixed(2).replace(/\.00$/, '')}` }));

// Publicidad identificada. Cuanto mayor el plan del negocio, más detalle y más presencia.
function patrocinado(a) {
  const nivel = a.nivel || 'basico';
  const ofertas = (a.ofertas || []).slice(0, nivel === 'premium' ? 4 : 2);
  return el('article', { class: `post patrocinado nivel-${nivel}` },
    el('header', { class: 'post-cabecera' }, el('span', { class: 'avatar avatar-letra' }, icono('tienda', 'ico ico-mini')),
      el('div', { class: 'post-autor' }, el('strong', {}, a.negocio), el('span', { class: 'post-meta' }, nombreRubro(a.rubro_id, a.rubro), a.direccion ? ` · ${a.direccion}` : '')),
      el('span', { class: 'etiqueta-estado patrocinio' }, nivel === 'premium' ? t('negocio.destacado') : t('negocio.patrocinado'))),
    a.foto ? el('div', { class: 'post-media' }, el('img', { src: a.foto, alt: a.negocio, loading: 'lazy', class: 'foto-anuncio' })) : null,
    el('div', { class: 'post-cuerpo' },
      el('p', { class: 'post-texto' }, a.descripcion),
      lecturaEstrellas(a.calificacion),
      ofertas.length ? el('ul', { class: 'ofertas' }, ofertas.map(o =>
        el('li', {}, el('span', {}, o.nombre), o.precio_desde ? el('b', {}, SOLES(o.precio_desde)) : null))) : null,
      el('div', { class: 'post-pie' },
        el('span', { class: 'etiqueta-estado' }, icono('escudo', 'ico ico-mini'), ` ${t('negocio.verificado')}`),
        a.whatsapp ? botonWhatsapp(a.whatsapp, a.negocio) : null,
        a.contacto ? el('span', { class: 'nota' }, t('negocio.contacto', { contacto: a.contacto })) : null,
        a.lat !== null && a.lat !== undefined
          ? el('a', { class: 'enlace-suave', href: `https://www.google.com/maps/search/?api=1&query=${a.lat},${a.lon}`, target: '_blank', rel: 'noopener' }, t('lugar.como_llegar')) : null,
        hrefSeguro(a.enlace) ? el('a', { class: 'enlace-suave', href: hrefSeguro(a.enlace), target: '_blank', rel: 'noopener sponsored' }, t('btn.ver_mas')) : null)));
}

function compositor() {
  const abrir = () => document.dispatchEvent(new CustomEvent('ly:crear'));
  return el('div', { class: 'tarjeta compositor' },
    avatar(estado.usuario),
    el('button', { class: 'campo', type: 'button', onclick: abrir },
      estado.usuario ? t('inicio.que_descubriste_hoy', { nombre: estado.usuario.nombre.split(' ')[0] }) : t('inicio.que_descubriste')),
    el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('inicio.agregar_foto'), onclick: abrir }, icono('foto')));
}

export async function render(vista, ruta, ctx) {
  limpiarTemporizadores();
  vaciar(vista, el('p', { class: 'cargando' }, t('inicio.cargando')));
  let destinos, lugares, destacados = [], anuncios = [], fiestas = [];
  try {
    [destinos, lugares] = await Promise.all([api.destinos(), api.lugares({ limite: 48 })]);
    try { destacados = (await api.destacados()).viajeros; } catch { destacados = []; }
    try { anuncios = (await api.anuncios()).anuncios; } catch { anuncios = []; }
    try {
      const lista = eventosDestacados((await api.eventos()).items, new Date(), DIAS_PORTADA);
      fiestas = await Promise.all(lista.map(async fiesta => ({ fiesta, foto: await fotoFiesta(fiesta.evento, lugares.items) })));
    } catch { fiestas = []; }
  } catch (e) {
    vaciar(vista, error(e.message, () => render(vista, ruta, ctx)));
    return;
  }
  // Más lugares para el fondo rotativo: el resto del catálogo (hasta 200) llega en segundo plano sin frenar la portada.
  // lugares.items es la misma lista que lee la portada en cada cambio de franja.
  (async () => {
    try {
      let desde = lugares.items.length;
      const total = Math.min(Number(lugares.total) || 0, 200);
      while (desde < total) {
        const mas = await api.lugares({ limite: 48, desde });
        if (!mas.items || !mas.items.length) break;
        lugares.items.push(...mas.items.filter(x => !lugares.items.some(y => y.slug === x.slug)));
        desde += mas.items.length;
      }
    } catch { /* con la primera página alcanza */ }
  })();
  const lista = el('div', { class: 'muro' });
  const zonaMas = el('p', {});
  const zonaVacia = el('div', {});
  let siguiente = null;

  const pintar = items => {
    for (const dato of ordenarPorInteres(items, ctx.lugares)) lista.append(postViajero(dato, { alComentar: ctx.abrirComentarios, alReportar: ctx.abrirReporte, lugares: ctx.lugares }));
  };
  const colocarAnuncios = () => {
    // Los de mayor plan salen primero y más arriba; el resto se reparte cada 3 publicaciones.
    anuncios.forEach((a, i) => {
      const posts = [...lista.children].filter(n => !n.classList.contains('patrocinado'));
      const tarjeta = patrocinado(a);
      const ancla = posts[Math.min(i === 0 ? 0 : i * 3, posts.length - 1)];
      ancla ? ancla.after(tarjeta) : lista.append(tarjeta);
    });
  };

  const masBoton = el('button', { class: 'boton boton-borde', type: 'button' }, t('inicio.cargar_mas'));
  const cargar = async desde => {
    const params = { limite: desde ? 10 : 20 };   // primera tanda más grande para mezclar mejor
    if (desde) params.desde = desde;
    const r = await api.muro(params);
    siguiente = r.siguiente;
    pintar(r.items);
    masBoton.hidden = siguiente === null;
    return r;
  };
  masBoton.addEventListener('click', async () => {
    masBoton.disabled = true;
    try { await cargar(siguiente); } catch (e) { masBoton.after(error(e.message)); }
    masBoton.disabled = false;
  });

  const recargar = async () => {
    vaciar(lista); vaciar(zonaVacia);
    try {
      const r = await cargar(0);
      if (!r.items.length) {
        vaciar(zonaVacia, vacio(t('inicio.vacio_exp'),
          t('inicio.vacio_texto'),
          el('button', { class: 'boton boton-principal', type: 'button',
            onclick: () => (estado.usuario ? document.dispatchEvent(new CustomEvent('ly:crear')) : pedirAcceso(t('inicio.pedir_primera'))) },
          t('inicio.compartir_primera'))));
      }
      colocarAnuncios();
    } catch (e) { vaciar(zonaVacia, error(e.message, recargar)); }
  };

  vaciar(vista, el('div', {}, portada(lugares.items, fiestas), historias(destinos.destinos), viajerosDestacados(destacados), compositor(),
    zonaVacia, lista, zonaMas));
  zonaMas.append(masBoton);
  masBoton.hidden = true;
  await recargar();
}
