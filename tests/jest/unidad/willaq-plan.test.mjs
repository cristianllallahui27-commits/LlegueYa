// Rubros traducidos (util.js: nombreRubro) y preguntas guiadas del plan de viaje (willaq-plan.js).
import { test, beforeEach } from '@jest/globals';
import assert from 'node:assert/strict';
import { _fijarIdiomaParaPruebas, IDIOMAS } from '../../../apps/web/js/i18n.js';
import { nombreRubro } from '../../../apps/web/js/util.js';
import {
  IGUAL, OPCIONES_DIAS, OPCIONES_INTERESES, alternarInteres, datosPlan, diasValidos, etiquetaDias, etiquetaInteres, textoPlan,
} from '../../../apps/web/js/willaq-plan.js';

beforeEach(() => _fijarIdiomaParaPruebas('es'));

const RUBROS = ['hospedaje', 'restaurante', 'transporte', 'operador', 'artesania', 'otro', 'guia'];

test('Cada rubro tiene nombre distinto en español, y en los otros idiomas cambia', () => {
  const es = RUBROS.map(r => nombreRubro(r, 'API'));
  assert.equal(new Set(es).size, RUBROS.length);
  assert.equal(nombreRubro('operador', 'API'), 'Agencia y paquetes turísticos');
  for (const { codigo } of IDIOMAS.filter(i => i.codigo !== 'es')) {
    _fijarIdiomaParaPruebas(codigo);
    const otros = RUBROS.map(r => nombreRubro(r, 'API'));
    assert.ok(otros.every(n => n && n !== 'API'), codigo);
    assert.notDeepEqual(otros, es, codigo);
  }
});

test('Un rubro desconocido usa el nombre de la API (o el id si no hay nombre)', () => {
  assert.equal(nombreRubro('buceo', 'Buceo y snorkel'), 'Buceo y snorkel');
  assert.equal(nombreRubro('buceo'), 'buceo');
  assert.equal(nombreRubro('toString', 'Respaldo'), 'Respaldo');
});

test('Días: 1 a 5, con singular y plural traducidos', () => {
  assert.deepEqual(OPCIONES_DIAS, [1, 2, 3, 4, 5]);
  assert.equal(etiquetaDias(1), '1 día');
  assert.equal(etiquetaDias(3), '3 días');
  _fijarIdiomaParaPruebas('en');
  assert.equal(etiquetaDias(1), '1 day');
  assert.equal(etiquetaDias(2), '2 days');
});

test('Hay siete intereses con nombre en cada idioma', () => {
  assert.equal(OPCIONES_INTERESES.length, 7);
  for (const { codigo } of IDIOMAS) {
    _fijarIdiomaParaPruebas(codigo);
    for (const id of [...OPCIONES_INTERESES, IGUAL]) assert.ok(etiquetaInteres(id) && !etiquetaInteres(id).startsWith('willaq.'), `${codigo} ${id}`);
  }
});

test('Selección múltiple: se suma, se quita y «Me da igual» es excluyente', () => {
  let s = [];
  s = alternarInteres(s, 'naturaleza');
  s = alternarInteres(s, 'historia');
  assert.deepEqual(s, ['naturaleza', 'historia']);
  s = alternarInteres(s, 'naturaleza');
  assert.deepEqual(s, ['historia']);
  s = alternarInteres(s, IGUAL);
  assert.deepEqual(s, [IGUAL]);
  s = alternarInteres(s, 'fiestas');
  assert.deepEqual(s, ['fiestas']);
  assert.deepEqual(alternarInteres(['fiestas'], IGUAL), [IGUAL]);
  assert.deepEqual(alternarInteres([IGUAL], IGUAL), []);
  assert.deepEqual(alternarInteres(['fiestas'], 'inventado'), ['fiestas']);
});

test('datosPlan: solo claves válidas, sin «igual», días acotados', () => {
  assert.deepEqual(datosPlan(3, ['naturaleza', IGUAL, 'x', 'naturaleza']), { dias: 3, intereses: ['naturaleza'] });
  assert.deepEqual(datosPlan(4, [IGUAL]), { dias: 4 });
  assert.deepEqual(datosPlan(9, []), { dias: 2 });
  assert.equal(diasValidos('3'), 3);
  assert.equal(diasValidos(0), null);
  assert.equal(diasValidos(2.5), null);
});

test('textoPlan: frase en el idioma actual', () => {
  assert.equal(textoPlan(3, ['naturaleza', 'historia']), 'Arma mi viaje de 3 días: Naturaleza, Historia y cultura');
  assert.equal(textoPlan(1, [IGUAL]), 'Arma mi viaje de 1 día');
  _fijarIdiomaParaPruebas('en');
  assert.equal(textoPlan(2, ['fiestas']), 'Plan my trip for 2 days: Festivals');
});
