// Avisos antes de actuar: ventana propia (no la del navegador) que explica qué va a pasar.
// confirmar() devuelve true/false; pedirTexto() devuelve el texto escrito o null si se cancela.
import { el, icono } from './dom.js';
import { t } from './i18n.js';

function ventana({ titulo, mensaje, aceptar, cancelar, peligro, campo }) {
  return new Promise(resolver => {
    const d = el('dialog', { class: `dialogo confirmar${peligro ? ' confirmar-peligro' : ''}`, 'aria-labelledby': 'confirmar-titulo', 'aria-describedby': 'confirmar-mensaje' });
    let entrada = null;
    if (campo) {
      const atributos = { class: 'confirmar-campo', maxlength: campo.max || 200, placeholder: campo.ayuda || '', 'aria-label': campo.etiqueta || titulo };
      entrada = campo.multilinea ? el('textarea', { ...atributos, class: 'confirmar-campo confirmar-campo-largo', rows: 6 }) : el('input', { ...atributos, type: 'text' });
      if (campo.valor) entrada.value = campo.valor;
    }
    const nota = el('p', { class: 'nota confirmar-nota', role: 'alert' });
    const btnAceptar = el('button', { class: `boton ${peligro ? 'boton-peligro' : 'boton-principal'}`, type: 'button' }, aceptar);
    const btnCancelar = el('button', { class: 'boton boton-borde', type: 'button' }, cancelar);
    const cierre = valor => { d.close(); d.remove(); resolver(valor); };
    btnCancelar.addEventListener('click', () => cierre(campo ? null : false));
    btnAceptar.addEventListener('click', () => {
      if (campo) {
        const valor = entrada.value.trim();
        if (!valor && !campo.puedeVacio) { nota.textContent = campo.vacio || t('confirmar.escribe_algo'); entrada.focus(); return; }
        cierre(valor); return;
      }
      cierre(true);
    });
    d.addEventListener('cancel', ev => { ev.preventDefault(); cierre(campo ? null : false); });
    d.addEventListener('click', ev => { if (ev.target === d) cierre(campo ? null : false); });
    d.addEventListener('keydown', ev => { if (ev.key === 'Enter' && entrada && ev.target === entrada && !campo.multilinea) { ev.preventDefault(); btnAceptar.click(); } });
    d.append(el('div', { class: 'confirmar-cuerpo' },
      el('span', { class: 'confirmar-icono', 'aria-hidden': 'true' }, icono(peligro ? 'papelera' : 'escudo')),
      el('h2', { id: 'confirmar-titulo' }, titulo),
      el('p', { id: 'confirmar-mensaje' }, mensaje), entrada, nota,
      el('div', { class: 'confirmar-acciones' }, btnCancelar, btnAceptar)));
    document.body.append(d);
    d.showModal();
    (entrada || (peligro ? btnCancelar : btnAceptar)).focus();
  });
}

export const confirmar = ({ titulo = t('confirmar.continuar'), mensaje = '', aceptar = t('btn.aceptar'), cancelar = t('btn.cancelar'), peligro = false } = {}) =>
  ventana({ titulo, mensaje, aceptar, cancelar, peligro });

// `valor` precarga el campo; `multilinea` usa un cuadro de texto grande (para editar textos largos, con `max` caracteres).
export const pedirTexto = ({ titulo, mensaje = '', aceptar = t('btn.continuar'), cancelar = t('btn.cancelar'), peligro = false, ayuda = '', vacio = '', valor = '', multilinea = false, max = 300, puedeVacio = false } = {}) =>
  ventana({ titulo, mensaje, aceptar, cancelar, peligro, campo: { ayuda, vacio, max, valor, multilinea, puedeVacio } });
