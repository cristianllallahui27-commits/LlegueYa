// Idiomas de la interfaz (apps/web/js/i18n.js): t() con variables, caída a español, diccionarios completos y detección.
import { test, beforeEach } from '@jest/globals';
import assert from 'node:assert/strict';
import {
  IDIOMAS, DICCIONARIOS, detectarIdioma, t, tp, _fijarIdiomaParaPruebas, idioma, formatoNumero,
  nombreMes, nombreDiaSemana, fechaLarga, rangoLargo, rangoCorto, diaMesCorto, etiquetaDiaSemana, fechaLimaLarga, fechaHoraLima,
  idiomaGuardado, hayIdiomaGuardado, idiomaDelNavegador, cambiarIdioma, iniciarIdioma, locale,
} from '../../../apps/web/js/i18n.js';
import es from '../../../apps/web/js/i18n/es.js';

beforeEach(() => _fijarIdiomaParaPruebas('es'));

test('Hay cinco idiomas, cada uno con su nombre en su lengua', () => {
  assert.deepEqual(IDIOMAS.map(i => i.nombre), ['Español', 'English', '中文', 'Português', 'Runasimi']);
  assert.deepEqual(IDIOMAS.map(i => i.codigo), ['es', 'en', 'zh', 'pt', 'qu']);
});

test('Los cinco diccionarios tienen las mismas claves que es.js y ningún valor vacío', () => {
  const claves = Object.keys(es).sort();
  assert.ok(claves.length > 200);
  for (const { codigo } of IDIOMAS) {
    const d = DICCIONARIOS[codigo];
    assert.deepEqual(Object.keys(d).sort(), claves, `claves distintas en ${codigo}`);
    for (const k of claves) {
      assert.equal(typeof d[k], 'string', `${codigo}:${k} no es texto`);
      assert.ok(d[k].trim().length > 0, `${codigo}:${k} está vacío`);
    }
  }
});

test('Cada traducción conserva las mismas {variables} que el español', () => {
  const vars = s => (s.match(/\{\w+\}/g) || []).sort().join(',');
  for (const { codigo } of IDIOMAS) {
    for (const k of Object.keys(es)) assert.equal(vars(DICCIONARIOS[codigo][k]), vars(es[k]), `${codigo}:${k}`);
  }
});

test('t() sustituye variables, deja intacta la que falta y devuelve la clave si no existe', () => {
  const k = Object.keys(es).find(x => /\{\w+\}/.test(es[x]));
  const nombre = es[k].match(/\{(\w+)\}/)[1];
  assert.ok(!t(k, { [nombre]: 'Ana' }).includes(`{${nombre}}`));
  assert.ok(t(k, { [nombre]: 'Ana' }).includes('Ana'));
  assert.ok(t(k).includes(`{${nombre}}`));
  assert.ok(t(k, { [nombre]: null }).includes(`{${nombre}}`));
  assert.equal(t('clave.que.no.existe'), 'clave.que.no.existe');
});

test('t() usa el idioma activo y cae a español si falta la clave', () => {
  const k = 'idioma.titulo';
  _fijarIdiomaParaPruebas('en');
  assert.equal(idioma(), 'en');
  assert.equal(t(k), DICCIONARIOS.en[k]);
  const original = DICCIONARIOS.en[k];
  delete DICCIONARIOS.en[k];
  assert.equal(t(k), es[k]);
  DICCIONARIOS.en[k] = original;
  _fijarIdiomaParaPruebas('xx');
  assert.equal(idioma(), 'es');
});

test('Detección por navigator.language: base del código, quechua y respaldo en español', () => {
  assert.equal(detectarIdioma('en-US'), 'en');
  assert.equal(detectarIdioma('pt-BR'), 'pt');
  assert.equal(detectarIdioma('zh-CN'), 'zh');
  assert.equal(detectarIdioma('es-PE'), 'es');
  assert.equal(detectarIdioma('quz-PE'), 'qu');
  assert.equal(detectarIdioma('qu'), 'qu');
  assert.equal(detectarIdioma('fr-FR'), 'es');
  assert.equal(detectarIdioma(['fr-FR', 'pt-PT', 'en']), 'pt');
  assert.equal(detectarIdioma([]), 'es');
  assert.equal(detectarIdioma(undefined), 'es');
});

test('idiomaDelNavegador lee navigator.languages o navigator.language', () => {
  const previo = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  const poner = v => Object.defineProperty(globalThis, 'navigator', { value: v, configurable: true });
  try {
    poner({ languages: ['zh-CN', 'en'], language: 'zh-CN' });
    assert.equal(idiomaDelNavegador(), 'zh');
    poner({ languages: [], language: 'pt-BR' });
    assert.equal(idiomaDelNavegador(), 'pt');
    poner(undefined);
    assert.equal(idiomaDelNavegador(), 'es');
  } finally {
    if (previo) Object.defineProperty(globalThis, 'navigator', previo); else delete globalThis.navigator;
  }
});

test('Plurales y números según el idioma', () => {
  const clave = Object.keys(es).find(k => k.endsWith('.uno'));
  assert.ok(clave, 'hay al menos un plural');
  const base = clave.replace(/\.uno$/, '');
  assert.ok(tp(base, 1).includes('1'));
  assert.ok(tp(base, 3).includes('3'));
  _fijarIdiomaParaPruebas('en');
  assert.equal(formatoNumero(1234.5), '1,234.5');
  _fijarIdiomaParaPruebas('pt');
  assert.equal(formatoNumero(1234.5), '1.234,5');
});

test('Fechas: español, quechua e Intl, siempre con zona de Lima o UTC', () => {
  assert.equal(nombreMes(3), 'abril');
  assert.equal(nombreMes(3, false), 'abr');
  assert.equal(nombreDiaSemana(6), 'sáb');
  assert.equal(fechaLarga(2026, 3, 15), '15 de abril de 2026');
  assert.equal(rangoLargo({ anio: 2026, mes: 3, dia: 12 }, { anio: 2026, mes: 3, dia: 15 }), '12 al 15 de abril de 2026');
  assert.equal(rangoLargo({ anio: 2026, mes: 3, dia: 12 }, { anio: 2026, mes: 3, dia: 12 }), '12 de abril de 2026');
  assert.equal(rangoCorto({ anio: 2026, mes: 3, dia: 28 }, { anio: 2026, mes: 4, dia: 5 }), '28 abr–5 may');
  assert.equal(diaMesCorto(2, 14), '14 mar');
  assert.equal(etiquetaDiaSemana(2026, 2, 14), 'sáb 14 mar');
  // 3 de diciembre 02:00 UTC sigue siendo 2 de diciembre en Lima (UTC-5)
  assert.equal(fechaLimaLarga('2027-12-03T02:00:00Z'), '2 de diciembre de 2027');
  _fijarIdiomaParaPruebas('qu');
  assert.equal(nombreMes(0), 'Hiniru');
  assert.equal(nombreDiaSemana(0), 'Inti');
  assert.equal(fechaLarga(2026, 3, 15), '15 Awril 2026');
  assert.equal(rangoLargo({ anio: 2026, mes: 3, dia: 12 }, { anio: 2026, mes: 3, dia: 15 }), '12–15 Awril 2026');
  assert.equal(rangoLargo({ anio: 2026, mes: 3, dia: 28 }, { anio: 2026, mes: 4, dia: 5 }), '28 Awril – 5 Mayu 2026');
  assert.equal(rangoCorto({ anio: 2026, mes: 3, dia: 12 }, { anio: 2026, mes: 3, dia: 15 }), '12–15 Awr');
  assert.equal(fechaLimaLarga('2027-12-03T02:00:00Z'), '2 Tisimri 2027');
  assert.equal(locale(), 'es-PE');
  _fijarIdiomaParaPruebas('en');
  assert.equal(nombreMes(3), 'April');
  assert.equal(nombreDiaSemana(6), 'Sat');
  assert.match(fechaLarga(2026, 3, 15), /April 15, 2026/);
  assert.match(rangoLargo({ anio: 2026, mes: 3, dia: 12 }, { anio: 2026, mes: 3, dia: 15 }), /April 12\s*[–-]\s*15, 2026/);
  assert.match(rangoCorto({ anio: 2026, mes: 3, dia: 12 }, { anio: 2026, mes: 3, dia: 15 }), /Apr 12\s*[–-]\s*15/);
  assert.match(diaMesCorto(2, 14), /Mar 14/);
  assert.match(etiquetaDiaSemana(2026, 2, 14), /Sat/);
  assert.match(fechaHoraLima('2027-12-03T02:00:00Z'), /Dec 2, 2027/);
  _fijarIdiomaParaPruebas('zh');
  assert.match(fechaLarga(2026, 3, 15), /2026年4月15日/);
});

test('Guardar y leer el idioma en localStorage; sin guardado, el del navegador', () => {
  const memoria = {};
  const previo = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: k => (k in memoria ? memoria[k] : null), setItem: (k, v) => { memoria[k] = String(v); } } });
  try {
    assert.equal(idiomaGuardado(), null);
    assert.equal(hayIdiomaGuardado(), false);
    assert.equal(iniciarIdioma().guardado, false);
    assert.equal(cambiarIdioma('xx'), false);
    assert.equal(cambiarIdioma('pt'), true);
    assert.equal(memoria['ly:idioma'], 'pt');
    assert.equal(idiomaGuardado(), 'pt');
    assert.equal(hayIdiomaGuardado(), true);
    _fijarIdiomaParaPruebas('es');
    const r = iniciarIdioma();
    assert.deepEqual(r, { codigo: 'pt', guardado: true });
    assert.equal(cambiarIdioma('en', { guardar: false }), true);
    assert.equal(memoria['ly:idioma'], 'pt');
  } finally {
    if (previo) Object.defineProperty(globalThis, 'localStorage', previo); else delete globalThis.localStorage;
  }
});
