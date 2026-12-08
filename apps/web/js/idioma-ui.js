// Selector de idioma: ventana de la primera visita y botones «Idioma» (puerta, cabecera y menú de perfil).
// Cada idioma se escribe en su propia lengua. Al elegir, i18n.js lo guarda en este navegador (ly:idioma).
import { el, icono, vaciar } from './dom.js';
import { confirmar } from './confirmar.js';
import { IDIOMAS, cambiarIdioma, idioma, infoIdioma, t } from './i18n.js';

let abierto = null;

// ¿Hay algo escrito o elegido sin guardar? Compara cada campo con su valor inicial (formularios de la vista y ventanas abiertas).
// Se ignoran buscadores, la caja de Willaq, los campos ocultos y los de archivo.
export function haySinGuardar(raiz = document) {
  const zonas = [...raiz.querySelectorAll('#vista, dialog[open]')].filter(z => !z.matches('.dialogo-idioma, .confirmar, #dialogo-acceso'));
  return zonas.some(z => [...z.querySelectorAll('input, textarea, select')].some(c => {
    if (c.type === 'hidden' || c.type === 'file' || c.type === 'search' || c.type === 'submit' || c.id === 'willaq-texto') return false;
    if (c.type === 'checkbox' || c.type === 'radio') return c.checked !== c.defaultChecked;
    if (c.tagName === 'SELECT') return [...c.options].some(o => o.selected !== o.defaultSelected);
    return c.value !== c.defaultValue;
  }));
}

// Devuelve una promesa con el código elegido. En la primera visita no se puede cerrar sin elegir
// (Esc o tocar fuera aceptan el idioma preseleccionado según el navegador).
export function elegirIdioma({ primera = false } = {}) {
  if (abierto) return abierto;
  abierto = new Promise(resolver => {
    const d = el('dialog', { class: 'dialogo dialogo-idioma', 'aria-labelledby': 'idioma-titulo' });
    const preseleccion = idioma();
    const titulo = el('h2', { id: 'idioma-titulo' }, t('idioma.titulo'));
    const sub = el('p', { class: 'nota' }, t('idioma.subtitulo'));
    const opciones = IDIOMAS.map(i => el('button', { class: 'idioma-opcion', type: 'button', lang: i.html,
      'aria-pressed': String(i.codigo === preseleccion), dataset: { idioma: i.codigo } },
      el('span', { class: 'idioma-opcion-nombre' }, i.nombre), icono('check', 'ico idioma-marca')));
    const cierre = codigo => {
      if (codigo) cambiarIdioma(codigo, { guardar: true });
      d.close(); d.remove(); abierto = null; resolver(codigo || idioma());
    };
    opciones.forEach(b => b.addEventListener('click', async () => {
      const codigo = b.dataset.idioma;
      // Repintar borra lo escrito sin guardar: se avisa antes y, si cancela, el idioma no cambia.
      const seguir = primera || codigo === idioma() || !haySinGuardar()
        || await confirmar({ titulo: t('idioma.sin_guardar'), mensaje: t('idioma.sin_guardar_msg'), aceptar: t('idioma.cambiar_igual'), cancelar: t('btn.cancelar') });
      cierre(seguir ? codigo : null);
    }));
    d.addEventListener('cancel', ev => { ev.preventDefault(); cierre(primera ? preseleccion : null); });
    d.addEventListener('click', ev => { if (ev.target === d) cierre(primera ? preseleccion : null); });
    vaciar(d, el('div', { class: 'idioma-cuerpo' },
      el('span', { class: 'idioma-icono', 'aria-hidden': 'true' }, icono('idioma')), titulo, sub,
      el('div', { class: 'idioma-lista', role: 'group', 'aria-labelledby': 'idioma-titulo' }, opciones)));
    document.body.append(d);
    d.showModal();
    (opciones.find(b => b.getAttribute('aria-pressed') === 'true') || opciones[0]).focus();
  });
  return abierto;
}

// Muestra el idioma actual en los botones (código corto en la cabecera, nombre en la puerta).
export function pintarBotonesIdioma() {
  const i = infoIdioma();
  document.querySelectorAll('.idioma-codigo').forEach(n => { n.textContent = i.codigo.toUpperCase(); });
  document.querySelectorAll('.idioma-nombre').forEach(n => { n.textContent = i.nombre; });
}

// Un solo oyente para todos los botones con data-idioma-abrir (incluidos los que se crean después).
export function iniciarSelectorIdioma() {
  document.addEventListener('click', ev => {
    if (ev.target.closest('[data-idioma-abrir]')) elegirIdioma();
  });
  document.addEventListener('ly:idioma', pintarBotonesIdioma);
  pintarBotonesIdioma();
}
