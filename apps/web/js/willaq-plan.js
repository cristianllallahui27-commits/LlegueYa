// Lógica pura de la conversación guiada «arma mi viaje» de Willaq Uma (sin DOM): se prueba con Jest.
// Willaq pregunta primero los días y los gustos; luego envía `dias` e `intereses` al asistente (claves, no texto traducido).
import { t } from './i18n.js';

export const OPCIONES_DIAS = [1, 2, 3, 4, 5];
export const IGUAL = 'igual';
// Claves que acepta el backend en `intereses` (GUSTOS / tipos de lugar de services/asistente/dominio.py).
export const OPCIONES_INTERESES = ['arqueologia', 'naturaleza', 'historia', 'gastronomia', 'artesania', 'aventura', 'fiestas'];

export const etiquetaDias = n => t(n === 1 ? 'willaq.plan.dia' : 'willaq.plan.dias', { n });
export const etiquetaInteres = id => (id === IGUAL ? t('willaq.plan.igual') : t(`willaq.plan.i.${id}`));

// «Me da igual» limpia el resto; cualquier otro interés quita «Me da igual». Devuelve una lista nueva.
export function alternarInteres(seleccion, id) {
  const actual = Array.isArray(seleccion) ? seleccion : [];
  if (id === IGUAL) return actual.includes(IGUAL) ? [] : [IGUAL];
  if (!OPCIONES_INTERESES.includes(id)) return actual.slice();
  const sin = actual.filter(x => x !== IGUAL);
  return sin.includes(id) ? sin.filter(x => x !== id) : [...sin, id];
}

export function diasValidos(n) {
  const v = Number(n);
  return Number.isInteger(v) && v >= 1 && v <= 5 ? v : null;
}

// Campos extra del POST: solo claves válidas, sin «Me da igual», sin repetidos.
export function datosPlan(dias, seleccion) {
  const d = diasValidos(dias) ?? 2;
  const intereses = [...new Set((seleccion || []).filter(x => OPCIONES_INTERESES.includes(x)))].slice(0, 7);
  return intereses.length ? { dias: d, intereses } : { dias: d };
}

// Texto visible de lo que la persona «pidió» (en su idioma); el servidor se guía por los campos, no por este texto.
export function textoPlan(dias, seleccion) {
  const d = datosPlan(dias, seleccion);
  return d.intereses
    ? t('willaq.plan.pedido', { dias: etiquetaDias(d.dias), intereses: d.intereses.map(etiquetaInteres).join(', ') })
    : t('willaq.plan.pedido_igual', { dias: etiquetaDias(d.dias) });
}
