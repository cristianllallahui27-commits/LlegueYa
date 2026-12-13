// Servicios y artesanía: negocios turísticos verificados por LlegueYa, con su ubicación
// en el mapa y lo que ofrecen. El mapa muestra negocios, nunca la ubicación del viajero.
import { api } from '../api.js';
import { error, vacio } from '../componentes.js';
import { el, icono, vaciar } from '../dom.js';
import { estado, pedirAcceso } from '../estado.js';
import { enlaceComoLlegar, hrefSeguro, nombreRubro, precioSoles } from '../util.js';
import { crearMapa, marcarNegocio } from './mapa.js';
import { t } from '../i18n.js';
import { botonWhatsapp, extrasNegocio, galeria } from './negocio.js';
import { bloqueCalificacion } from '../negocio-extra.js';

const ORDEN = ['artesania', 'operador', 'transporte', 'hospedaje', 'restaurante', 'otro'];

function precio(o) {
  return o.precio_desde === null ? t('negocio.consultar') : t('precio.desde', { monto: precioSoles(o.precio_desde) });
}

function contacto(n) {
  if (n.requiere_sesion) {
    return el('button', { class: 'boton boton-texto', type: 'button', onclick: () => pedirAcceso(t('negocio.pedir_contacto')) },
      icono('candado'), t('negocio.inicia_contacto'));
  }
  // Básico: solo dirección y mapa. Plus: botón de WhatsApp. Premium: además teléfono y página.
  if (!n.whatsapp && !n.contacto) return null;
  return el('p', { class: 'negocio-contacto' }, botonWhatsapp(n.whatsapp, n.negocio),
    n.contacto ? [el('strong', {}, ` ${t('negocio.telefono')} `), n.contacto] : null,
    hrefSeguro(n.enlace) ? [' · ', el('a', { href: hrefSeguro(n.enlace), target: '_blank', rel: 'noopener noreferrer' }, t('negocio.pagina'))] : null);
}

export function fichaNegocio(n, alUbicar) {
  const nivel = n.nivel || 'basico';
  return el('article', { class: `tarjeta negocio negocio-${nivel}`, id: `negocio-${n.id}` },
    galeria(n.fotos, n.negocio),
    el('header', { class: 'negocio-cabecera' },
      el('span', { class: 'negocio-icono', 'aria-hidden': 'true' }, icono('tienda')),
      el('div', { class: 'crece' }, el('h2', {}, n.negocio),
        el('span', { class: 'post-meta' }, nombreRubro(n.rubro, n.rubro_nombre), n.direccion ? ` · ${n.direccion}` : '', n.ruc ? ` · RUC: ${n.ruc}` : '')),
      nivel !== 'basico' ? el('span', { class: `etiqueta-estado nivel-plan nivel-${nivel}` }, icono('estrella', 'ico ico-mini'), n.nivel_nombre) : null,
      el('span', { class: 'etiqueta-estado verificado' }, icono('escudo'), t('negocio.verificado_corto'))),
    el('p', {}, n.descripcion),
    bloqueCalificacion(n),
    extrasNegocio(n),
    n.ofertas.length ? el('ul', { class: 'ofertas' }, n.ofertas.map(o => el('li', {},
      el('span', {}, el('strong', {}, o.nombre), o.detalle ? el('small', {}, o.detalle) : null),
      el('span', { class: 'oferta-precio' }, precio(o))))) : null,
    el('div', { class: 'negocio-pie' }, contacto(n),
      n.lat !== null && alUbicar ? el('button', { class: 'boton boton-borde', type: 'button', onclick: () => alUbicar(n) }, icono('pin'), t('transp.ver_mapa')) : null,
      n.lat !== null ? el('a', { class: 'boton boton-texto', href: enlaceComoLlegar(n.lat, n.lon), target: '_blank', rel: 'noopener noreferrer' }, t('lugar.como_llegar')) : null,
      n.lugar_slug ? el('a', { class: 'boton boton-texto', href: `#/lugar/${n.lugar_slug}` }, t('negocio.lugar_cercano')) : null));
}

export async function render(vista, ruta) {
  let rubros = [];
  try { rubros = (await api.rubros()).rubros; } catch { /* filtros mínimos */ }
  const actual = rubros.some(r => r.id === ruta.filtros.rubro) ? ruta.filtros.rubro : '';
  rubros.sort((a, b) => ORDEN.indexOf(a.id) - ORDEN.indexOf(b.id));

  const nodoMapa = el('div', { class: 'mapa-servicios', role: 'region', 'aria-label': t('serv.mapa') });
  const lista = el('div', { class: 'lista-negocios' }, el('p', { class: 'cargando' }, t('serv.cargando')));
  vaciar(vista, el('section', { class: 'ancho' },
    el('h1', { class: 'titulo-vista' }, t('serv.titulo')),
    el('p', { class: 'bajada' }, t('serv.bajada')),
    el('nav', { class: 'chips', 'aria-label': t('serv.filtrar') },
      el('a', { class: 'chip', href: '#/servicios', 'aria-current': actual ? null : 'page' }, t('serv.todos')),
      rubros.map(r => el('a', { class: 'chip', href: `#/servicios?rubro=${r.id}`, 'aria-current': r.id === actual ? 'page' : null }, nombreRubro(r.id, r.nombre)))),
    el('div', { class: 'servicios-cuerpo' }, nodoMapa, lista),
    el('aside', { class: 'tarjeta invitacion-negocio' },
      el('div', {}, el('strong', {}, t('serv.tienes')),
        el('p', { class: 'nota' }, t('serv.registralo'))),
      el('a', { class: 'boton boton-secundario', href: '#/mi-espacio?pestana=negocio',
        onclick: ev => { if (!estado.usuario) { ev.preventDefault(); pedirAcceso(t('serv.pedir_registrar')); } } }, t('serv.registrar')))));

  let items;
  try { items = (await api.directorio(actual)).items; }
  catch (e) { vaciar(lista, error(e.message, () => render(vista, ruta))); nodoMapa.remove(); return; }

  const conUbicacion = items.filter(n => n.lat !== null && n.lon !== null);
  const mapa = conUbicacion.length ? crearMapa(nodoMapa, [-13.16, -74.22], 13) : null;
  if (!mapa) nodoMapa.hidden = true;
  const marcadores = new Map();
  const verFicha = n => document.getElementById(`negocio-${n.id}`).scrollIntoView({ behavior: 'smooth', block: 'center' });
  for (const n of conUbicacion) {
    if (!mapa) break;
    marcadores.set(n.id, marcarNegocio(mapa, n, verFicha));
  }
  if (mapa) {
    if (conUbicacion.length > 1) mapa.fitBounds(conUbicacion.map(n => [n.lat, n.lon]), { padding: [30, 30], maxZoom: 15 });
    else mapa.setView([conUbicacion[0].lat, conUbicacion[0].lon], 15);
  }
  const ubicar = n => {
    nodoMapa.scrollIntoView({ behavior: 'smooth', block: 'center' });
    mapa.setView([n.lat, n.lon], 16);
    marcadores.get(n.id).openPopup();
  };
  vaciar(lista, items.length ? items.map(n => fichaNegocio(n, mapa ? ubicar : null))
    : vacio(actual ? t('serv.vacio_rubro') : t('serv.vacio'),
      t('serv.vacio_texto')));
}
