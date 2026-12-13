// Piezas de la ficha del negocio: calificación con estrellas y carta en archivo (PDF o imagen) según el rubro.
import { bloqueResenas } from './guia-ficha.js';
import { api } from './api.js';
import { confirmar } from './confirmar.js';
import { avisar, el, icono, vaciar } from './dom.js';
import { estado, pedirAcceso } from './estado.js';
import { idioma, t } from './i18n.js';
import { bloqueGuia } from './guia-turismo.js';
import { carneGuia, esImagenCarta, lecturaCalificacion, problemaArchivoCarta, promedioTexto, tamanoLegible } from './negocio-logica.js';

export const rotuloCarta = rubro => t(`neg.rotulo.${['restaurante', 'hospedaje', 'operador', 'transporte', 'artesania', 'guia', 'otro'].includes(rubro) ? rubro : 'vacio'}`);
const minuscula = texto => texto.charAt(0).toLocaleLowerCase(idioma()) + texto.slice(1);

// ---------------------------------------------------------------- Estrellas
// Lectura: «★ 4,6 (12)» (o «Aún sin calificaciones»). Solo Plus y Premium traen `calificacion`.
export function lecturaEstrellas(cal) {
  if (!cal) return null;
  const texto = lecturaCalificacion(cal, idioma());
  return el('span', { class: 'estrellas-lectura', role: 'img',
    'aria-label': texto ? t('estr.lectura_aria', { promedio: promedioTexto(cal.promedio, idioma()), total: cal.total }) : t('estr.sin') },
  texto || t('estr.sin'));
}

// Las mismas estrellas para todos los servicios. Con `alElegir` (reseñas de guías, que llevan comentario) elegir solo marca la estrella y
// el envío lo hace el formulario de la reseña; sin él, elegir pide confirmación y califica al instante.
export function votoEstrellas(n, alCambiar, { alElegir = null } = {}) {
  let mia = n.mi_calificacion || null;
  const botones = [1, 2, 3, 4, 5].map(v => el('button', { class: 'estrella-btn', type: 'button', role: 'radio',
    'aria-label': v === 1 ? t('estr.aria_1') : t('estr.aria_n', { n: v }), onclick: () => elegir(v) }, icono('estrella')));
  const grupo = el('div', { class: 'estrellas-voto', role: 'radiogroup', 'aria-label': t('estr.grupo') }, botones);
  const quitar = el('button', { class: 'boton boton-texto', type: 'button', onclick: async () => {
    if (!(await confirmar({ titulo: t('estr.quitar'), mensaje: t('estr.quitar_msg', { negocio: n.negocio }), aceptar: t('estr.quitar'), peligro: true }))) return;
    try { alCambiar(await api.quitarCalificacion(n.id)); avisar(t('estr.quitada')); } catch (e) { avisar(e.message); }
  } }, t('estr.quitar'));
  const pintar = () => {
    botones.forEach((b, i) => {
      b.classList.toggle('llena', mia !== null && i < mia);
      b.setAttribute('aria-checked', String(mia === i + 1));
      b.tabIndex = (mia ? mia === i + 1 : i === 0) ? 0 : -1;
    });
    quitar.hidden = mia === null || (!!alElegir && !n.mi_calificacion);
  };
  async function elegir(v) {
    if (alElegir) { mia = v; pintar(); alElegir(v); return; }
    const mensaje = v === 1 ? t('estr.confirmar_1', { negocio: n.negocio }) : t('estr.confirmar', { negocio: n.negocio, n: v });
    if (!(await confirmar({ titulo: t('estr.confirmar_titulo'), mensaje, aceptar: t('estr.aceptar') }))) return;
    try { alCambiar(await api.calificar(n.id, v)); avisar(t('estr.gracias')); } catch (e) { avisar(e.message); }
  }
  grupo.addEventListener('keydown', ev => {
    const i = botones.indexOf(document.activeElement);
    if (i < 0 || !['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp', 'Home', 'End'].includes(ev.key)) return;
    ev.preventDefault();
    const sig = ev.key === 'Home' ? 0 : ev.key === 'End' ? 4 : ['ArrowRight', 'ArrowDown'].includes(ev.key) ? Math.min(4, i + 1) : Math.max(0, i - 1);
    botones.forEach(b => { b.tabIndex = -1; });
    botones[sig].tabIndex = 0; botones[sig].focus();
  });
  pintar();
  return { nodo: el('div', { class: 'estrellas-voto-bloque' }, grupo, quitar), pintar, poner: valor => { mia = valor; pintar(); } };
}

// Bloque de la ficha: lectura del promedio y, con sesión (y si el negocio no es tuyo), las estrellas para calificar.
// null si el negocio no es Plus ni Premium (el Básico no se califica).
export function bloqueCalificacion(n) {
  if (!n.calificacion) return null;
  if (n.ficha) return bloqueResenas(n);        // el guía: estrellas con comentario corto y sus últimas reseñas
  const caja = el('div', { class: 'calificacion-negocio' });
  const pintar = () => {
    const voto = estado.usuario && !n.es_mio ? votoEstrellas(n, r => {
      n.calificacion = { promedio: r.promedio, total: r.total }; n.mi_calificacion = r.mi_calificacion; pintar();
    }) : null;
    vaciar(caja, lecturaEstrellas(n.calificacion),
      voto ? [voto.nodo, n.mi_calificacion ? el('span', { class: 'nota' }, t('estr.mia', { n: n.mi_calificacion })) : null]
        : !estado.usuario ? el('button', { class: 'boton boton-texto', type: 'button', onclick: () => pedirAcceso(t('estr.inicia')) }, t('estr.grupo')) : null);
    if (voto) voto.pintar();
  };
  pintar();
  return caja;
}

// ---------------------------------------------------------------- Carta en archivo
export function botonVerCarta(n) {
  const c = n.carta_archivo;
  if (!c || !/^\/api\/v1\/publicidad\/cartas\/[\w.-]+$/.test(c.url || '')) return null;
  return el('p', { class: 'negocio-carta-archivo' }, el('a', { class: 'boton boton-borde', href: c.url, target: '_blank', rel: 'noopener noreferrer' },
    icono('ojo'), t('neg.ver_carta_arch', { rotulo: minuscula(rotuloCarta(n.rubro)) })));
}

// Sección «Carta» del formulario de registro: sube PDF o imagen, con vista previa y para quitar. El rótulo sigue al rubro.
export function campoCartaArchivo() {
  let archivo = null, urlVista = null, rubro = '';
  const rotulo = el('legend', { class: 'etiqueta' });
  const nota = el('p', { class: 'nota' });
  const vista = el('div', { class: 'carta-vista' });
  const entrada = el('input', { type: 'file', accept: 'application/pdf,image/jpeg,image/png,image/webp', hidden: true });
  const subir = el('button', { class: 'boton boton-borde', type: 'button', onclick: () => entrada.click() }, icono('subir'), t('neg.carta_subir'));
  const pintar = () => {
    const r = rotuloCarta(rubro);
    rotulo.textContent = r;
    nota.textContent = t('neg.carta_arch_nota', { rotulo: r });
    if (urlVista) { URL.revokeObjectURL(urlVista); urlVista = null; }
    if (archivo && esImagenCarta(archivo.type)) urlVista = URL.createObjectURL(archivo);
    vaciar(vista, archivo ? el('div', { class: 'carta-archivo-fila' },
      urlVista ? el('img', { class: 'carta-miniatura', src: urlVista, alt: t('neg.carta_vista_alt', { archivo: archivo.name }) }) : icono('guardar', 'ico ico-grande'),
      el('span', { class: 'crece' }, el('strong', {}, archivo.name), el('small', {}, tamanoLegible(archivo.size, idioma()))),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('neg.carta_quitar_aria', { archivo: archivo.name }),
        onclick: () => { archivo = null; pintar(); } }, icono('cerrar'))) : null);
    subir.hidden = !!archivo;
  };
  entrada.addEventListener('change', () => {
    const f = entrada.files[0];
    entrada.value = '';
    if (!f) return;
    const problema = problemaArchivoCarta(f);
    if (problema) { avisar(problema === 'grande' ? t('neg.carta_grande') : t('neg.carta_tipo')); return; }
    archivo = f; pintar();
  });
  const nodo = el('fieldset', { class: 'grupo seccion-plan', dataset: { desde: 'Plus' } }, rotulo,
    el('p', { class: 'seccion-bloqueada-aviso' }, icono('candado', 'ico ico-mini'), ` ${t('neg.desde_plan', { plan: 'Plus' })}`),
    nota, vista, subir, entrada);
  pintar();
  return {
    nodo,
    cambiarRubro: id => { rubro = id || ''; pintar(); },
    // Sube el archivo elegido y devuelve lo que espera la solicitud, o null si no eligió ninguno.
    async subirSiHay() {
      if (!archivo) return null;
      const r = await api.subirCarta(archivo);
      return { url: r.url, nombre: archivo.name };
    },
    hayArchivo: () => !!archivo,
    limpiar: () => { archivo = null; pintar(); },
  };
}

// Acreditación del guía de turismo (carné o credencial en PDF o imagen). Solo se muestra con el rubro «guia», donde es obligatoria.
// El archivo es privado: lo ven el dueño y administración, nunca el público.
export function campoAcreditacion() {
  let archivo = null;
  const entrada = el('input', { type: 'file', accept: 'application/pdf,image/jpeg,image/png,image/webp', hidden: true });
  const vista = el('div', { class: 'carta-vista' });
  const subir = el('button', { class: 'boton boton-borde', type: 'button', onclick: () => entrada.click() }, icono('subir'), t('neg.acred_subir'));
  const pintar = () => {
    vaciar(vista, archivo ? el('div', { class: 'carta-archivo-fila' }, icono('guardar', 'ico ico-grande'),
      el('span', { class: 'crece' }, el('strong', {}, archivo.name), el('small', {}, tamanoLegible(archivo.size, idioma()))),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('neg.carta_quitar_aria', { archivo: archivo.name }),
        onclick: () => { archivo = null; pintar(); } }, icono('cerrar'))) : null);
    subir.hidden = !!archivo;
  };
  entrada.addEventListener('change', () => {
    const f = entrada.files[0];
    entrada.value = '';
    if (!f) return;
    const problema = problemaArchivoCarta(f);
    if (problema) { avisar(problema === 'grande' ? t('neg.carta_grande') : t('neg.carta_tipo')); return; }
    archivo = f; pintar();
  });
  // Identificación obligatoria desde el inicio (también en la prueba gratuita): nombre completo como figura en el carné y número de carné.
  const nombreCompleto = el('input', { id: 'acred-nombre', name: 'acred_nombre', maxlength: 80, autocomplete: 'off', placeholder: t('neg.acred_nombre_ph') });
  const carne = el('input', { id: 'acred-carne', name: 'acred_carne', maxlength: 24, autocomplete: 'off', placeholder: t('neg.acred_carne_ph') });
  const identidad = el('div', { class: 'fila-campos' },
    el('div', { class: 'campo' }, el('label', { class: 'etiqueta', for: 'acred-nombre' }, t('neg.acred_nombre')), nombreCompleto),
    el('div', { class: 'campo' }, el('label', { class: 'etiqueta', for: 'acred-carne' }, t('neg.acred_carne')), carne,
      el('p', { class: 'nota' }, t('neg.acred_carne_ayuda'))));
  const nodo = el('fieldset', { class: 'grupo', hidden: true, disabled: true }, el('legend', { class: 'etiqueta' }, t('neg.acred')),
    el('p', { class: 'nota' }, t('neg.acred_nota')), identidad, el('p', { class: 'nota nota-estafas' }, icono('escudo', 'ico ico-mini'), ` ${t('neg.acred_estafas')}`), el('p', { class: 'nota' }, icono('candado', 'ico ico-mini'), ` ${t('neg.acred_privada')}`),
    vista, subir, entrada);
  pintar();
  return {
    nodo,
    cambiarRubro: id => { nodo.hidden = nodo.disabled = id !== 'guia'; },
    requerida: () => !nodo.hidden,
    hayArchivo: () => !!archivo,
    // Sube el archivo elegido y devuelve lo que espera la solicitud ({ url, nombre }).
    async subirSiHay() {
      if (!archivo) return null;
      const r = await api.subirAcreditacion(archivo);
      return { url: r.url, nombre: archivo.name, carne: carneGuia(carne.value), nombre_completo: nombreCompleto.value.trim() };
    },
    // 'nombre' | 'carne' | 'archivo' | null: lo primero que falta de la identificación del guía.
    problema: () => (nombreCompleto.value.trim().length < 5 ? 'nombre' : !carneGuia(carne.value) ? 'carne' : !archivo ? 'archivo' : null),
    limpiar: () => { archivo = null; nombreCompleto.value = carne.value = ''; pintar(); },
  };
}

// «Mi negocio»: carta del negocio y, si es un guía de turismo, su acreditación y «Proponer un lugar».
export function gestionCarta(s, niveles, recargar) {
  const carta = gestionCartaArchivo(s, niveles, recargar);
  const guia = bloqueGuia(s);
  return carta && guia ? el('div', {}, carta, guia) : carta || guia;
}

// Cambiar o quitar la carta de un negocio ya creado (solo si su plan vigente la incluye).
function gestionCartaArchivo(s, niveles, recargar) {
  const nivel = niveles.find(x => x.id === s.nivel);
  if (s.estado === 'rechazada') return null;
  const r = rotuloCarta(s.rubro);
  if (!nivel || !nivel.limites.carta_archivo) return el('p', { class: 'nota' }, icono('candado', 'ico ico-mini'), ` ${t('neg.carta_plan')}`);
  const c = s.carta_archivo;
  const entrada = el('input', { type: 'file', accept: 'application/pdf,image/jpeg,image/png,image/webp', hidden: true });
  entrada.addEventListener('change', async () => {
    const f = entrada.files[0];
    entrada.value = '';
    if (!f) return;
    const problema = problemaArchivoCarta(f);
    if (problema) { avisar(problema === 'grande' ? t('neg.carta_grande') : t('neg.carta_tipo')); return; }
    if (!(await confirmar({ titulo: t('neg.carta_cambiar_titulo'), mensaje: t('neg.carta_cambiar_msg', { archivo: f.name, rotulo: r, negocio: s.negocio }), aceptar: t('btn.guardar_cambios') }))) return;
    try {
      const subida = await api.subirCarta(f);
      await api.cambiarCarta(s.id, { url: subida.url, nombre: f.name });
      avisar(t('neg.carta_guardada', { rotulo: r })); recargar();
    } catch (e) { avisar(e.message); }
  });
  return el('div', { class: 'gestion-carta' },
    el('strong', {}, r),
    el('p', { class: 'nota' }, c ? t('neg.carta_actual', { archivo: c.nombre, tamano: tamanoLegible(c.bytes, idioma()) }) : t('neg.carta_ninguna', { rotulo: r })),
    el('div', { class: 'post-pie' },
      c ? el('a', { class: 'boton boton-texto', href: c.url, target: '_blank', rel: 'noopener noreferrer' }, icono('ojo'), t('neg.ver_carta_arch', { rotulo: minuscula(r) })) : null,
      el('button', { class: 'boton boton-borde', type: 'button', onclick: () => entrada.click() }, icono('subir'),
        c ? t('neg.carta_cambiar_btn', { rotulo: r }) : t('neg.carta_subir_btn', { rotulo: r })),
      c ? el('button', { class: 'boton boton-texto', type: 'button', onclick: async () => {
        if (!(await confirmar({ titulo: t('neg.carta_quitar_titulo'), mensaje: t('neg.carta_quitar_msg', { rotulo: r, negocio: s.negocio }), aceptar: t('neg.carta_quitar_btn'), peligro: true }))) return;
        try { await api.cambiarCarta(s.id, null); avisar(t('neg.carta_quitada', { rotulo: r })); recargar(); } catch (e) { avisar(e.message); }
      } }, t('neg.carta_quitar_btn')) : null,
      entrada));
}
