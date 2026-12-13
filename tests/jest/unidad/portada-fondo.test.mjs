// Fondo rotativo de la portada (apps/web/js/portada-fondo.js) y reloj fino de la fiesta (portada.js).
import { test } from '@jest/globals';
import assert from 'node:assert/strict';
import { FRANJA_MS, franjaActual, msHastaProximaFranja, lugaresConFoto, elegirLugarFondo, partesCreditoLugar } from '../../../apps/web/js/portada-fondo.js';
import { DIAS_PORTADA, eventosDestacados, cuentaDetalle, textoCuentaDetalle, cuentaRegresiva } from '../../../apps/web/js/portada.js';
import { _fijarIdiomaParaPruebas } from '../../../apps/web/js/i18n.js';

const L = (slug, url = `/f/${slug}.jpg`, extra = {}) => ({ slug, nombre: slug.toUpperCase(), portada: url ? { url, autor: 'Ana' } : null, ...extra });
const ITEMS = [L('c'), L('a'), L('sin-foto', null), L('demo', '/f/d.jpg', { demostracion: true }), L('b')];

test('la franja dura 2,5 h y el aviso del siguiente cambio llega al límite', () => {
  assert.equal(FRANJA_MS, 9000000);
  const t0 = new Date(FRANJA_MS * 100);
  assert.equal(franjaActual(t0), 100);
  assert.equal(franjaActual(new Date(FRANJA_MS * 101 - 1)), 100);
  assert.equal(msHastaProximaFranja(t0), FRANJA_MS);
  assert.equal(msHastaProximaFranja(new Date(FRANJA_MS * 101 - 5000)), 5000);
  assert.equal(msHastaProximaFranja(new Date(FRANJA_MS * 101 - 1)), 1000);   // mínimo 1 s
});

test('lugaresConFoto: solo con foto, sin demostración y en orden estable por slug', () => {
  assert.deepEqual(lugaresConFoto(ITEMS).map(l => l.slug), ['a', 'b', 'c']);
  assert.deepEqual(lugaresConFoto(null), []);
  assert.deepEqual(lugaresConFoto([{ slug: 'x', portada: { url: '  ' } }]), []);
});

test('elegirLugarFondo: determinista por franja, rota con el tiempo y es igual con otro orden de la API', () => {
  const en = n => new Date(FRANJA_MS * n + 1234);
  assert.deepEqual([0, 1, 2, 3, 4].map(n => elegirLugarFondo(ITEMS, en(n)).slug), ['a', 'b', 'c', 'a', 'b']);
  assert.equal(elegirLugarFondo(ITEMS, en(7)).slug, elegirLugarFondo([...ITEMS].reverse(), en(7)).slug);
  assert.equal(elegirLugarFondo(ITEMS, en(5)).slug, elegirLugarFondo(ITEMS, new Date(FRANJA_MS * 6 - 1)).slug);
});

test('elegirLugarFondo: sin lugares con foto devuelve null (queda el fondo de respaldo)', () => {
  assert.equal(elegirLugarFondo([], new Date()), null);
  assert.equal(elegirLugarFondo([L('x', null)], new Date()), null);
});

test('partesCreditoLugar: nombre, autor y enlace a la ficha', () => {
  assert.deepEqual(partesCreditoLugar(L('catedral-de-ayacucho')), { nombre: 'CATEDRAL-DE-AYACUCHO', autor: 'Ana', href: '#/lugar/catedral-de-ayacucho' });
  assert.equal(partesCreditoLugar({ slug: 'z', nombre: 'Z', portada: { url: 'u', autor: null } }).autor, '');
});

// 13 dic 2026, 12:00 Lima = 17:00 UTC.
const HOY = new Date('2026-12-13T17:00:00Z');

test('la portada anticipa 60 días: el Carnaval del 6 feb (55 días) entra; la ventana de 30 lo dejaba fuera', () => {
  const items = [
    { id: '1', titulo: 'Carnaval', inicio: '2027-02-06', fin: '2027-02-09', estado: 'confirmado' },
    { id: '2', titulo: 'Semana Santa', inicio: '2027-03-21', fin: '2027-03-28', estado: 'confirmado' }];
  assert.equal(DIAS_PORTADA, 60);
  assert.deepEqual(eventosDestacados(items, HOY).map(f => f.evento.id), []);
  const l = eventosDestacados(items, HOY, DIAS_PORTADA);
  assert.deepEqual(l.map(f => f.evento.id), ['1']);
  assert.equal(l[0].dias, 55);
});

test('cuentaDetalle: días, horas y minutos hasta las 00:00 de Lima del día de inicio', () => {
  // Faltan 10 h 30 min para el 14 dic 00:00 Lima (= 05:00 UTC).
  assert.deepEqual(cuentaDetalle({ inicio: '2026-12-14' }, new Date('2026-12-13T18:30:00Z')), { dias: 0, horas: 10, minutos: 30 });
  assert.deepEqual(cuentaDetalle({ inicio: '2027-02-06' }, HOY), { dias: 54, horas: 12, minutos: 0 });
  assert.equal(cuentaDetalle({ inicio: '2026-12-13' }, HOY), null);   // ya empezó (hoy)
  assert.equal(cuentaDetalle({ inicio: '2026-12-01' }, HOY), null);
  assert.equal(textoCuentaDetalle({ dias: 54, horas: 2, minutos: 5 }), '54 d 02 h 05 min');
  assert.equal(textoCuentaDetalle({ dias: 0, horas: 10, minutos: 30 }), '10 h 30 min');
});

test('cuenta regresiva: «¡Hoy!» el día de inicio y «En curso» en los días siguientes (Lima)', () => {
  _fijarIdiomaParaPruebas('es');
  const e = { evento: { inicio: '2026-12-13', fin: '2026-12-15' } };
  assert.equal(cuentaRegresiva(e, HOY), '¡Hoy!');
  assert.equal(cuentaRegresiva(e, new Date('2026-12-14T17:00:00Z')), 'En curso');
  assert.equal(cuentaRegresiva(e, new Date('2026-12-16T17:00:00Z')), '');
  assert.equal(cuentaRegresiva({ evento: { inicio: '2027-02-06' } }, HOY), 'Faltan 55 días');
});
