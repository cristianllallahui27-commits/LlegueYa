// Terminales y paraderos de autos y buses para viajar por cuenta propia a los lugares de fuera de la ciudad.
// Solo referencia: LlegueYa no vende pasajes ni presta el servicio. Administración los corrige desde su panel.
import { api } from '../api.js';
import { error, foto, vacio } from '../componentes.js';
import { el, icono, vaciar } from '../dom.js';
import { enlaceGoogleMaps } from '../rutas.js';
import { pedirUbicacion, ubicacion, ubicacionVigente } from '../ubicacion.js';
import { formatoNumero, t } from '../i18n.js';

function distancia(a, b) {   // metros en línea recta
  const r = Math.PI / 180, dLat = (b[0] - a[0]) * r, dLon = (b[1] - a[1]) * r;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dLon / 2) ** 2;
  return 12742000 * Math.asin(Math.sqrt(h));
}
const fmt = m => (m >= 1000 ? `${formatoNumero(m / 1000, { maximumFractionDigits: 1, minimumFractionDigits: 1 })} km` : `${Math.round(m)} m`);

function enlaceTerminal(term) {
  // Sin origen: Google parte de la ubicación del dispositivo, en cualquier país.
  return enlaceGoogleMaps(term.lat, term.lon);
}

export async function render(vista, ruta, ctx) {
  vaciar(vista, el('p', { class: 'cargando' }, t('term.cargando')));
  let datos;
  try { datos = await api.terminales(); } catch (e) { vaciar(vista, error(e.message, () => render(vista, ruta, ctx))); return; }
  const lugar = slug => ctx.lugares.get(slug);
  const portadaDe = term => (term.foto_url ? { url: term.foto_url } : (term.destinos.map(d => lugar(d.slug)).find(l => l && l.portada) || {}).portada);

  const rejilla = el('div', { class: 'terminales-rejilla' });
  const estadoCercano = el('p', { class: 'nota terminales-estado', role: 'status', 'aria-live': 'polite' });
  let cercano = null;

  const tarjeta = term => {
    const portada = portadaDe(term);
    const lejos = ubicacionVigente() ? fmt(distancia(ubicacion.posicion, [term.lat, term.lon])) : null;
    return el('article', { class: `terminal-tarjeta${cercano === term.id ? ' es-cercano' : ''}`, id: `terminal-${term.id}` },
      el('div', { class: 'terminal-foto' },
        portada ? foto(portada, 'otro', { alt: '', ancho: 640, carga: 'eager' }) : el('div', { class: 'sin-foto' }, icono('bus')),
        el('span', { class: 'terminal-insignia' }, cercano === term.id ? t('term.mas_cercano', { dist: lejos }) : (term.horario || term.frecuencia || term.tipo_nombre)),
        term.pasaje ? el('span', { class: 'terminal-pasaje' }, t('term.pasaje_ref', { pasaje: term.pasaje })) : null),
      el('div', { class: 'terminal-cuerpo-tarjeta' },
        el('span', { class: 'terminal-tipo' }, term.tipo_nombre, lejos && cercano !== term.id ? ` · ${t('term.a_dist', { dist: lejos })}` : ''),
        el('h2', {}, term.nombre),
        el('p', { class: 'terminal-desc' }, term.descripcion || term.referencia),
        term.destinos.length ? el('details', { class: 'terminal-mas' },
          el('summary', {}, t('term.destinos', { n: term.destinos.length })),
          el('ul', {}, term.destinos.map(d => {
            const l = lugar(d.slug);
            return el('li', {},
              el('a', { class: 'terminal-mas-foto', href: `#/lugar/${d.slug}` }, l && l.portada ? foto(l.portada, l.tipo, { alt: '', ancho: 200 }) : el('div', { class: 'sin-foto' }, icono('foto'))),
              el('div', {}, el('a', { href: `#/lugar/${d.slug}` }, el('strong', {}, l ? l.nombre : d.slug)),
                d.tiempo ? el('span', {}, icono('reloj', 'ico ico-mini'), d.tiempo) : null,
                d.tarifa ? el('span', {}, icono('tienda', 'ico ico-mini'), d.tarifa) : null,
                d.nota ? el('small', {}, d.nota) : null));
          })),
          el('p', { class: 'nota' }, `${t('term.referencia')} `, term.referencia)) : null,
        el('div', { class: 'terminal-botones' },
          el('a', { class: 'boton boton-terminal', href: enlaceTerminal(term), target: '_blank', rel: 'noopener noreferrer' }, icono('mapa'), t('lugar.como_llegar')),
          el('a', { class: 'boton-icono', href: `#/mapa?terminal=${term.id}`, 'aria-label': t('term.ver_en_mapa', { nombre: term.nombre }), title: t('transp.ver_mapa') }, icono('pin')))));
  };
  const pintar = () => {
    const items = [...datos.items];
    if (cercano) items.sort((a, b) => (a.id === cercano ? -1 : b.id === cercano ? 1 : 0));
    vaciar(rejilla, items.length ? items.map(tarjeta) : vacio(t('term.vacio'), t('term.vacio_texto')));
  };

  // «Ubicar paradero cercano»: pide permiso al dispositivo y resalta el más cercano.
  const botonCercano = el('button', { class: 'boton boton-terminal', type: 'button' }, icono('pin'), t('term.ubicar'));
  botonCercano.addEventListener('click', async () => {
    botonCercano.disabled = true; estadoCercano.textContent = t('ubic.buscando');
    try {
      await pedirUbicacion();
      const ordenados = [...datos.items].sort((a, b) => distancia(ubicacion.posicion, [a.lat, a.lon]) - distancia(ubicacion.posicion, [b.lat, b.lon]));
      if (ordenados.length) {
        cercano = ordenados[0].id;
        estadoCercano.textContent = t('term.mas_cercano_es', { nombre: ordenados[0].nombre, dist: fmt(distancia(ubicacion.posicion, [ordenados[0].lat, ordenados[0].lon])) });
      }
      pintar();
      document.getElementById(`terminal-${cercano}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } catch (e) { estadoCercano.textContent = e.message; }
    finally { botonCercano.disabled = false; }
  });

  vaciar(vista, el('section', { class: 'ancho terminales-vista' },
    el('header', { class: 'terminales-cabecera' },
      el('div', {}, el('h1', { class: 'titulo-vista' }, t('term.titulo')),
        el('p', { class: 'bajada' }, t('term.bajada'))),
      botonCercano),
    estadoCercano,
    el('p', { class: 'aviso-terminales' }, icono('escudo', 'ico ico-mini'), ` ${datos.por_tu_cuenta}`),
    rejilla,
    el('p', { class: 'nota' }, datos.aviso)));
  pintar();
}
