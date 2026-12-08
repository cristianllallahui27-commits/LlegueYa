import { api } from '../api.js';
import { botonWhatsapp } from './negocio.js';
import { avatar, error, foto, iconoTipo, insigniaConfianza, postViajero, vacio } from '../componentes.js';
import { el, icono, vaciar } from '../dom.js';
import { estado, pedirAcceso } from '../estado.js';
import { TIPOS, hrefSeguro } from '../util.js';
import { ordenarPorInteres } from '../preferencias.js';
import { t, tp } from '../i18n.js';
import { eventoDestacado } from '../portada.js';

function historias(destinos) {
  return el('nav', { class: 'historias', 'aria-label': t('inicio.destinos') },
    el('h2', { class: 'titulo-seccion' }, `${t('inicio.destinos')} `, el('span', {}, t('inicio.de_ayacucho'))),
    el('div', { class: 'historias-fila' }, destinos.map(d => el('a', { class: 'historia', href: `#/explorar?destino=${encodeURIComponent(d.nombre)}` },
      el('span', { class: 'historia-arco' }, foto(d.portada, 'natural', { alt: '', ancho: 240 })),
      el('span', {}, d.nombre)))));
}

// Portada: una foto real del destino al fondo, titular grande y dos acciones claras.
function etiquetaFiesta({ evento, dias, enCurso }) {
  const nombre = evento.titulo || evento.nombre || '';
  if (enCurso) return t('inicio.fiesta_curso', { nombre });
  if (dias === 0) return t('inicio.fiesta_hoy', { nombre });
  if (dias === 1) return t('inicio.fiesta_manana', { nombre });
  return tp('inicio.fiesta_dias', dias, { nombre });
}

// Si hay una fiesta cerca, la portada usa su foto y la anuncia sobre el título.
function portada(fondoLugar, fiesta) {
  const fondo = fiesta && fiesta.evento.foto_url ? { url: fiesta.evento.foto_url, descripcion: fiesta.evento.titulo || '' } : fondoLugar;
  const categorias = ['arqueologico', 'natural', 'cultural', 'gastronomia', 'artesania', 'aventura'];
  return el('section', { class: `portada-turistica con-fondo${fiesta ? ' con-fiesta' : ''}`, 'aria-label': t('guia.1.titulo') },
    fondo ? el('div', { class: 'portada-fondo', 'aria-hidden': 'true' }, foto(fondo, 'natural', { alt: '', ancho: 1200, carga: 'eager' })) : null,
    el('div', { class: 'portada-contenido' },
      fiesta ? el('a', { class: 'portada-fiesta', href: '#/calendario' },
        el('strong', {}, etiquetaFiesta(fiesta)), el('span', {}, t('inicio.fiesta_ver'), ' →')) : null,
      el('p', { class: 'portada-etiqueta' }, el('span', { 'aria-hidden': 'true' }), t('inicio.etiqueta')),
      el('h1', {}, `${t('inicio.h1a')} `, el('mark', {}, t('inicio.h1b')), ',', el('br'), t('inicio.h1c')),
      el('p', {}, t('inicio.bajada')),
      el('nav', { class: 'categorias', 'aria-label': t('inicio.categorias') }, categorias.map(cat =>
        el('a', { class: `categoria tipo-${cat}`, href: `#/explorar?tipo=${cat}` }, iconoTipo(cat, 'ico ico-categoria'), el('span', {}, TIPOS[cat]))))));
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
      el('div', { class: 'post-autor' }, el('strong', {}, a.negocio), el('span', { class: 'post-meta' }, a.rubro, a.direccion ? ` · ${a.direccion}` : '')),
      el('span', { class: 'etiqueta-estado patrocinio' }, nivel === 'premium' ? t('negocio.destacado') : t('negocio.patrocinado'))),
    a.foto ? el('div', { class: 'post-media' }, el('img', { src: a.foto, alt: a.negocio, loading: 'lazy', class: 'foto-anuncio' })) : null,
    el('div', { class: 'post-cuerpo' },
      el('p', { class: 'post-texto' }, a.descripcion),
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
  vaciar(vista, el('p', { class: 'cargando' }, t('inicio.cargando')));
  let destinos, lugares, destacados = [], anuncios = [], fiesta = null;
  let soloFotos = true;
  try {
    [destinos, lugares] = await Promise.all([api.destinos(), api.lugares({ limite: 12 })]);
    try { destacados = (await api.destacados()).viajeros; } catch { destacados = []; }
    try { anuncios = (await api.anuncios()).anuncios; } catch { anuncios = []; }
    try { fiesta = eventoDestacado((await api.eventos()).items); } catch { fiesta = null; }
  } catch (e) {
    vaciar(vista, error(e.message, () => render(vista, ruta, ctx)));
    return;
  }
  const fondo = (lugares.items.find(l => l.portada) || {}).portada || null;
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
    if (soloFotos) params.con_foto = 'true';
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
      // Si aún no hay fotos pero sí experiencias escritas, mostramos todo para que nada parezca perdido.
      if (!r.items.length && soloFotos && !recargar.probado) {
        recargar.probado = true;
        soloFotos = false; pintarFiltro();
        await recargar();
        if (lista.children.length) zonaVacia.prepend(el('p', { class: 'nota' }, t('inicio.sin_fotos_todas')));
        return;
      }
      if (!r.items.length) {
        vaciar(zonaVacia, vacio(soloFotos ? t('inicio.vacio_fotos') : t('inicio.vacio_exp'),
          t('inicio.vacio_texto'),
          el('button', { class: 'boton boton-principal', type: 'button',
            onclick: () => (estado.usuario ? document.dispatchEvent(new CustomEvent('ly:crear')) : pedirAcceso(t('inicio.pedir_primera'))) },
          t('inicio.compartir_primera'))));
      }
      colocarAnuncios();
    } catch (e) { vaciar(zonaVacia, error(e.message, recargar)); }
  };

  const filtro = el('div', { class: 'filtros filtro-muro', role: 'group', 'aria-label': t('inicio.que_ver') });
  const pintarFiltro = () => vaciar(filtro, [[true, t('inicio.fotos')], [false, t('inicio.todo')]].map(([valor, nombre]) =>
    el('button', { class: 'chip', type: 'button', 'aria-pressed': String(soloFotos === valor),
      onclick: () => { soloFotos = valor; pintarFiltro(); recargar(); } }, nombre)));
  pintarFiltro();

  vaciar(vista, el('div', {}, portada(fondo, fiesta), historias(destinos.destinos), viajerosDestacados(destacados), compositor(),
    filtro, zonaVacia, lista, zonaMas));
  zonaMas.append(masBoton);
  masBoton.hidden = true;
  await recargar();
}
