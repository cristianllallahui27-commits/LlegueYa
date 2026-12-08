// Lógica pura de la portada con fiesta y de los avisos nuevos de Chaski (apps/web/js/portada.js).
import { test } from '@jest/globals';
import assert from 'node:assert/strict';
import { hoyLima, diasHasta, eventoDestacado, avisosNuevos } from '../../../apps/web/js/portada.js';

// 8 dic 2026, 22:00 en Lima = 9 dic 03:00 UTC: «hoy» sigue siendo el 8 en Lima.
const NOCHE = new Date('2026-12-09T03:00:00Z');
const MANANA = new Date('2026-12-08T15:00:00Z');

test('hoyLima usa la zona de Lima, no la UTC', () => {
  assert.equal(hoyLima(NOCHE), '2026-12-08');
  assert.equal(hoyLima(new Date('2026-12-09T05:00:00Z')), '2026-12-09');
  assert.match(hoyLima(), /^\d{4}-\d{2}-\d{2}$/);
});

test('diasHasta cuenta días enteros desde hoy en Lima', () => {
  assert.equal(diasHasta('2026-12-09', NOCHE), 1);
  assert.equal(diasHasta('2026-12-08', NOCHE), 0);
  assert.equal(diasHasta('2026-12-01', NOCHE), -7);
  assert.equal(diasHasta('2027-01-01', MANANA), 24);
  assert.equal(typeof diasHasta('2030-01-01'), 'number');
});

test('eventoDestacado elige el más próximo dentro de 45 días', () => {
  const items = [
    { id: 'a', titulo: 'Lejos', inicio: '2027-03-01', fin: '2027-03-02' },
    { id: 'b', titulo: 'Batalla', inicio: '2026-12-09', fin: '2026-12-09', foto_url: 'x.jpg' },
    { id: 'c', titulo: 'Navidad', inicio: '2026-12-24', fin: '2026-12-25' },
  ];
  const r = eventoDestacado(items, NOCHE);
  assert.equal(r.evento.id, 'b');
  assert.equal(r.dias, 1);
  assert.equal(r.enCurso, false);
});

test('eventoDestacado: en curso gana, cancelados y pasados se ignoran, y sin cercano da null', () => {
  const items = [
    { id: 'p', inicio: '2026-12-01', fin: '2026-12-05' },
    { id: 'x', inicio: '2026-12-08', fin: '2026-12-08', estado: 'cancelado' },
    { id: 'n', inicio: '2026-12-09', fin: '2026-12-09' },
    { id: 'curso', inicio: '2026-12-06', fin: '2026-12-10' },
    { id: 'sinfin', inicio: '2026-12-20' },
    null, {},
  ];
  const r = eventoDestacado(items, NOCHE);
  assert.equal(r.evento.id, 'curso');
  assert.equal(r.enCurso, true);
  assert.equal(r.dias, 0);
  assert.equal(eventoDestacado([{ id: 'a', inicio: '2026-12-01' }, { id: 'b', inicio: '2027-02-01' }], NOCHE), null);
  assert.equal(eventoDestacado(undefined, NOCHE), null);
  // el límite es inclusivo y se puede cambiar
  assert.equal(eventoDestacado([{ id: 'l', inicio: '2027-01-22' }], NOCHE).dias, 45);
  assert.equal(eventoDestacado([{ id: 'l', inicio: '2027-01-23' }], NOCHE), null);
  assert.equal(eventoDestacado([{ id: 'l', inicio: '2027-01-23' }], NOCHE, 60).dias, 46);
  // hoy mismo y un evento que empieza hoy compite con uno de mañana
  assert.equal(eventoDestacado([{ id: 'm', inicio: '2026-12-09' }, { id: 'h', inicio: '2026-12-08' }], NOCHE).evento.id, 'h');
  // un evento en curso no es desplazado por uno futuro, sea cual sea el orden
  assert.equal(eventoDestacado([{ id: 'h', inicio: '2026-12-08' }, { id: 'curso', inicio: '2026-12-07', fin: '2026-12-08' }], NOCHE).evento.id, 'curso');
});

test('avisosNuevos: la primera carga no suena; luego solo los no leídos y no vistos', () => {
  const a = [{ id: 'sv:1' }, { id: 'ev:1:x' }];
  const primera = avisosNuevos(a, null);
  assert.deepEqual(primera.nuevos, []);
  assert.deepEqual([...primera.vistos], ['sv:1', 'ev:1:x']);
  const igual = avisosNuevos(a, primera.vistos);
  assert.deepEqual(igual.nuevos, []);
  const mas = [...a, { id: 'sv:2' }, { id: 'sv:3', leida: true }];
  const r = avisosNuevos(mas, primera.vistos, x => Boolean(x.leida));
  assert.deepEqual(r.nuevos.map(x => x.id), ['sv:2']);
  assert.equal(r.vistos.size, 4);
  assert.deepEqual(avisosNuevos(mas, undefined).nuevos, []);
  // un aviso que desaparece y vuelve ya no es «nuevo»
  assert.deepEqual(avisosNuevos(a, r.vistos).nuevos, []);
});

test('elegirVoz prefiere es-PE, luego es-* con voz natural y masculina; sin español da null', async () => {
  const { elegirVoz } = await import('../../../apps/web/js/sonido.js');
  const v = (name, lang) => ({ name, lang });
  assert.equal(elegirVoz([v('Alex', 'en-US'), v('Paulina', 'es-MX'), v('Microsoft Alonso Online (Natural)', 'es-PE')]).lang, 'es-PE');
  assert.equal(elegirVoz([v('Paulina', 'es-MX'), v('Google español', 'es-ES')]).name, 'Google español');
  assert.equal(elegirVoz([v('Monica', 'es_ES'), v('Jorge', 'es-ES')]).name, 'Jorge');
  assert.equal(elegirVoz([v('Alex', 'en-US')]), null);
  assert.equal(elegirVoz(undefined), null);
});
