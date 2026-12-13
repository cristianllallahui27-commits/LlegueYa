import { api } from '../api.js';
import { bloqueTransporte, error, etiquetaCategoria, galeria, postViajero, tarjetaPaquete, vacio } from '../componentes.js';
import { avisar, el, icono, vaciar } from '../dom.js';
import { conSesion, estado, pedirAcceso } from '../estado.js';
import { TIPOS, sinRepetir } from '../util.js';
import { enlaceGoogleMaps } from '../rutas.js';
import { compartir } from '../compartir.js';
import { crearMapa, marcar } from './mapa.js';
import { registrarInteres } from '../preferencias.js';
import { formatoNumero, locale, t } from '../i18n.js';
import { rangoFechas } from '../util.js';

// Solo datos que aportan: nada que ya diga el nombre del lugar (p. ej. «Destino: Vilcashuamán» bajo «Vilcashuamán»).
function datosClave(l) {
  const norm = s => String(s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const repetido = s => !s || norm(l.nombre).includes(norm(s)) || norm(s).includes(norm(l.nombre));
  const datos = [];
  if (l.altitud_m) datos.push(metrica(t('lugar.altitud'), `${formatoNumero(l.altitud_m)} m`));
  datos.push(metrica(t('lugar.tipo'), TIPOS[l.tipo] || t('compartir.lugar')));
  if (!repetido(l.zona)) datos.push(metrica(t('lugar.zona'), l.zona));
  else if (!repetido(l.destino) && l.destino !== l.zona) datos.push(metrica(t('lugar.destino'), l.destino));
  return datos;
}

function metrica(nombre, valor) {
  return el('div', {}, el('dd', {}, valor), el('dt', {}, nombre));
}

// Historia: primera frase como entrada destacada y el resto en párrafos cortos, sin repetir el resumen.
function historia(l) {
  const frases = sinRepetir(l.descripcion, l.resumen);
  if (!frases.length) return null;
  const [entrada, ...resto] = frases;
  const primero = resto.slice(0, 2).join(' ');
  const mas = resto.slice(2).join(' ');
  return el('section', { class: 'ficha-seccion relato' },
    el('h2', {}, t('lugar.historia')),
    el('p', { class: 'historia-entrada' }, entrada),
    primero ? el('p', { class: 'historia-texto' }, primero) : null,
    mas ? el('details', { class: 'historia-mas' }, el('summary', {}, t('lugar.leer_completa')), el('p', { class: 'historia-texto' }, mas)) : null);
}

// Cuadro de entrada: si es libre o se paga, cuánto y dónde comprarla (con enlace si se vende por internet).
function cuadroEntrada(e) {
  if (!e || !e.costo) return null;
  const libre = /^libre/i.test(e.costo);
  const donde = { lugar: t('lugar.pago_lugar'), web: t('lugar.pago_web'), ambos: t('lugar.pago_ambos') }[e.compra];
  return el('section', { class: `cuadro-entrada ${libre ? 'entrada-libre' : 'entrada-pagada'}`, 'aria-label': t('lugar.entrada') },
    el('span', { class: 'cuadro-entrada-icono', 'aria-hidden': 'true' }, icono(libre ? 'check' : 'tienda')),
    el('div', { class: 'crece' },
      el('h2', {}, libre ? t('lugar.entrada_libre') : t('lugar.entrada_boleto')),
      el('p', { class: 'cuadro-entrada-costo' }, e.costo),
      donde ? el('p', {}, donde) : null,
      e.url ? el('a', { class: 'boton boton-secundario', href: e.url, target: '_blank', rel: 'noopener noreferrer' }, icono('compartir'), t('lugar.comprar')) : null,
      libre ? null : el('p', { class: 'nota' }, t('lugar.precio_ref'))));
}

function consejos(l) {
  if (!l.recomendaciones || !l.recomendaciones.length) return null;
  return el('section', { class: 'ficha-seccion' }, el('h2', {}, t('lugar.antes_de_ir')),
    el('ul', { class: 'consejos-tarjetas' }, l.recomendaciones.map(r => el('li', {}, icono('escudo', 'ico'), el('span', {}, r)))));
}

export async function render(vista, ruta, ctx) {
  vaciar(vista, el('p', { class: 'cargando' }, t('lugar.abriendo')));
  let l, muro, transporte = null, directorio = { items: [] };
  try {
    [l, muro, transporte, directorio] = await Promise.all([api.lugar(ruta.parametro), api.muro({ lugar: ruta.parametro, limite: 10 }),
      api.transporte().catch(() => null), api.directorio().catch(() => ({ items: [] }))]);
  } catch (e) {
    vaciar(vista, e.estado === 404
      ? vacio(t('lugar.no_disponible'), t('lugar.retirado'), el('a', { class: 'boton boton-secundario', href: '#/explorar' }, t('lugar.explorar_otros')))
      : error(e.message, () => render(vista, ruta, ctx)));
    return;
  }
  registrarInteres({ lugar: l.slug, tipo: l.tipo, destino: l.destino }, 3);   // solo en este navegador
  const fotos = l.fotos || (l.portada ? [l.portada] : []);
  const guardado = ctx.favoritos.has(l.slug);
  const guardar = el('button', { class: 'boton boton-secundario', type: 'button', 'aria-pressed': String(guardado) },
    icono('guardar'), guardado ? t('lugar.guardado') : t('lugar.guardar'));
  guardar.addEventListener('click', conSesion(t('lugar.pedir_guardar2'), async () => {
    const activo = guardar.getAttribute('aria-pressed') !== 'true';
    try {
      await api.favorito(l.slug, activo);
      activo ? ctx.favoritos.add(l.slug) : ctx.favoritos.delete(l.slug);
      guardar.setAttribute('aria-pressed', String(activo));
      guardar.lastChild.textContent = activo ? t('lugar.guardado') : t('lugar.guardar');
    } catch (e) { avisar(e.message); }
  }));

  const detalle = l.requiere_sesion
    ? el('section', { class: 'bloqueo' }, icono('candado'),
        el('div', {}, el('h2', {}, t('lugar.bloqueo_titulo')),
          el('p', {}, t('lugar.bloqueo_texto')),
          el('button', { class: 'boton boton-principal', type: 'button', onclick: () => pedirAcceso(t('lugar.pedir_ficha')) }, t('btn.iniciar_sesion'))))
    : [historia(l), consejos(l)];

  const mapa = l.lat !== null ? el('div', { class: 'miniatura-mapa', role: 'region', 'aria-label': t('lugar.ubicacion_de', { nombre: l.nombre }) }) : null;
  const creditos = fotos.filter(Boolean).length ? el('details', { class: 'ficha-seccion creditos-plegables' }, el('summary', {}, t('lugar.fotos_fuentes')),
    el('ul', { class: 'creditos' },
      fotos.filter(Boolean).map(f => el('li', {}, el('a', { href: f.fuente_url, target: '_blank', rel: 'noopener' }, f.descripcion || t('lugar.foto')), ` — ${f.autor}, ${f.licencia}`)),
      l.fuente_url ? el('li', {}, `${t('lugar.informacion')} `, el('a', { href: l.fuente_url, target: '_blank', rel: 'noopener' }, l.fuente),
        l.revisado_en ? ` (${t('lugar.revisado', { fecha: new Date(l.revisado_en + 'T12:00').toLocaleDateString(locale()) })})` : '') : null)) : null;

  // «Cómo llegar» en un único bloque: terminales (abren Maps), pasaje y ruta desde donde estás.
  const tr = transporte && transporte.items[l.slug];
  const tieneCoord = l.lat !== null && l.lat !== undefined;
  const opcion = (abierta, icn, titulo, sub, ...cuerpo) => el('details', { class: 'opcion-llegar', open: abierta || null },
    el('summary', {}, el('span', { class: 'opcion-icono', 'aria-hidden': 'true' }, icono(icn)),
      el('span', { class: 'crece' }, el('strong', {}, titulo), el('small', {}, sub)), icono('siguiente', 'ico opcion-flecha')),
    el('div', { class: 'opcion-cuerpo' }, ...cuerpo));
  const comoLlegar = el('section', { class: 'ficha-seccion', id: 'como-llegar' },
    el('h2', {}, t('lugar.como_llegar')),
    tieneCoord ? opcion(!tr, 'pin', t('lugar.en_auto'), t('lugar.ruta_desde'),
      l.como_llegar && !tr ? el('p', {}, l.como_llegar) : null,
      mapa,
      el('a', { class: 'boton boton-secundario', href: enlaceGoogleMaps(l.lat, l.lon), target: '_blank', rel: 'noopener noreferrer' },
        icono('pin'), t('lugar.abrir_ruta')),
      el('p', { class: 'nota' }, t('lugar.otro_pais'))) : (l.como_llegar && !tr ? el('p', {}, l.como_llegar) : null),
    tr ? opcion(true, 'bus', t('lugar.en_publico'), t('lugar.desde_donde'),
      bloqueTransporte(tr, transporte.aviso, l, transporte.por_tu_cuenta)) : null);

  // Paquetes y agencias: solo negocios verificados que están publicados en LlegueYa.
  const ofrecen = directorio.items.filter(n => ['operador', 'transporte'].includes(n.rubro) && (n.lugar_slug === l.slug || !n.lugar_slug));
  const paquetes = el('section', { class: 'ficha-seccion' }, el('h2', {}, t('lugar.paquetes')),
    ofrecen.length ? el('div', { class: 'paquetes' }, ofrecen.map(tarjetaPaquete))
      : el('p', { class: 'nota' }, `${t('lugar.sin_agencias')} `,
          el('a', { href: '#/servicios' }, t('lugar.ver_servicios'))));

  const experiencias = el('section', { class: 'ficha-seccion' }, el('h2', {}, t('lugar.experiencias')),
    muro.items.length
      ? el('div', { class: 'muro' }, muro.items.map(p => postViajero(p, { alComentar: ctx.abrirComentarios, alReportar: ctx.abrirReporte, lugares: ctx.lugares })))
      : vacio(t('lugar.nadie'), t('lugar.nadie_texto'),
          el('button', { class: 'boton boton-principal', type: 'button', onclick: () => document.dispatchEvent(new CustomEvent('ly:crear', { detail: { lugar: l.slug } })) }, t('lugar.compartir_mi'))));

  vaciar(vista, el('article', {},
    el('a', { class: 'volver', href: '#/explorar' }, icono('flecha'), t('nav.explorar')),
    galeria(fotos, l.tipo, l.nombre, 'ficha-portada'),
    el('div', { class: 'post-pie' }, etiquetaCategoria(l.tipo),
      l.demostracion ? el('span', { class: 'etiqueta-estado demo' }, t('lugar.datos_demo')) : null),
    el('h1', { class: 'ficha-titulo' }, l.nombre),
    l.aportado_por_guia ? el('p', { class: 'aporte-guia' }, icono('escudo', 'ico ico-mini'), ` ${t('lugar.aportado_guia', { nombre: l.aportado_por_guia })}`) : null,
    el('dl', { class: 'metricas' }, datosClave(l)),
    el('p', { class: 'bajada' }, l.resumen),
    cuadroEntrada(l.entrada),
    el('div', { class: 'ficha-acciones barra-pulgar' },
      el('button', { class: 'boton boton-principal', type: 'button',
        onclick: () => document.dispatchEvent(new CustomEvent('ly:crear', { detail: { lugar: l.slug } })) }, icono('foto'), t('lugar.sube_tu_foto')),
      guardar,
      el('button', { class: 'boton boton-borde', type: 'button', onclick: () => compartir({ tipo: 'lugar', ref: l.slug, etiqueta: l.nombre }) }, icono('compartir'), t('compartir.titulo')),
      el('button', { class: 'boton boton-borde', type: 'button', onclick: () => document.dispatchEvent(new CustomEvent('willaq:preguntar', { detail: t('willaq.como_llego', { nombre: l.nombre }) })) },
        icono('chat'), t('lugar.preguntar_willaq_corto'))),
    detalle, comoLlegar, paquetes, experiencias, creditos));

  // El mapa está dentro de un desplegable: se dibuja cuando se ve (Leaflet necesita medir el contenedor).
  if (mapa) {
    let m = null;
    const dibujar = () => {
      if (!mapa.offsetParent) return;
      if (!m) { m = crearMapa(mapa, [l.lat, l.lon], 14); if (m) marcar(m, { ...l, portada: null }).openPopup(); }
      else m.invalidateSize();
    };
    mapa.closest('details')?.addEventListener('toggle', dibujar);
    requestAnimationFrame(dibujar);
  }
  if (!estado.usuario) return;
}
