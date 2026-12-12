// Lógica pura de la portada con fiesta y de los avisos nuevos de Chaski (apps/web/js/portada.js).
import { test } from '@jest/globals';
import assert from 'node:assert/strict';
import { hoyLima, diasHasta, eventosDestacados, fiestaVigente, cuentaRegresiva, fechaFiesta, textoPortada, avisoFiesta, avisosNuevos, planChaski, hashTexto, primeraTipografia, siguienteTipografia, siguienteFiesta, TIEMPOS_FIESTA, TIPOGRAFIAS } from '../../../apps/web/js/portada.js';
import { _fijarIdiomaParaPruebas } from '../../../apps/web/js/i18n.js';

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

// 8 dic 2026, 15:00 en Lima = 20:00 UTC. La Batalla (9 dic 00:00 Lima) está a 9 h.
const TARDE = new Date('2026-12-08T20:00:00Z');
const items2 = [
  { id: 'c', titulo: 'Carnaval', inicio: '2027-01-02', fin: '2027-01-05' },
  { id: 'b', titulo: 'Batalla de Ayacucho', inicio: '2026-12-09', fin: '2026-12-09' },
  { id: 'n', titulo: 'Navidad', inicio: '2026-12-24', fin: '2026-12-25', estado: 'cancelado' },
  { id: 'p', titulo: 'Pasada', inicio: '2026-11-01', fin: '2026-11-02' },
  { id: 'e', titulo: 'En curso', inicio: '2026-12-06', fin: '2026-12-10' },
  { id: 'lejos', titulo: 'Lejos', inicio: '2027-03-21' },
];

test('eventosDestacados: solapadas por fecha de inicio; sin pasadas, canceladas ni lejanas', () => {
  const r = eventosDestacados(items2, TARDE);
  assert.deepEqual(r.map(x => x.evento.id), ['e', 'b', 'c']);
  assert.equal(r[0].enCurso, true);
  assert.equal(r[1].dias, 1);
  assert.deepEqual(eventosDestacados(undefined, TARDE), []);
  // cuando termina una, sale sola de la lista
  assert.deepEqual(eventosDestacados(items2, new Date('2026-12-11T20:00:00Z')).map(x => x.evento.id), ['c']);
});

test('eventosDestacados: ventana de 30 días inclusive', () => {
  assert.equal(eventosDestacados([{ id: 'l', inicio: '2027-01-07' }], NOCHE).length, 1);
  assert.equal(eventosDestacados([{ id: 'l', inicio: '2027-01-08' }], NOCHE).length, 0);
  assert.equal(eventosDestacados([{ id: 'l', inicio: '2027-01-08' }], NOCHE, 60)[0].dias, 31);
  assert.equal(fiestaVigente({ evento: { inicio: '2026-12-01', fin: '2026-12-08' } }, NOCHE), true);
  assert.equal(fiestaVigente({ evento: { inicio: '2026-12-01', fin: '2026-12-07' } }, NOCHE), false);
});

test('cuentaRegresiva: días de calendario de Lima, sin horas ni minutos', () => {
  _fijarIdiomaParaPruebas('es');
  const f = (inicio, fin) => ({ evento: { inicio, fin: fin || inicio } });
  assert.equal(cuentaRegresiva(f('2026-12-11'), TARDE), 'Faltan 3 días');
  assert.equal(cuentaRegresiva(f('2027-01-02'), TARDE), 'Faltan 25 días');
  assert.equal(cuentaRegresiva(f('2026-12-09'), TARDE), '¡Mañana!');
  assert.equal(cuentaRegresiva(f('2026-12-09'), new Date('2026-12-09T05:00:00Z')), '¡Hoy!');   // 00:00 en Lima
  assert.equal(cuentaRegresiva(f('2026-12-09'), new Date('2026-12-09T04:59:00Z')), '¡Mañana!');  // 23:59 del día anterior en Lima
  assert.equal(cuentaRegresiva(f('2026-12-09', '2026-12-11'), new Date('2026-12-09T19:00:00Z')), '¡Hoy!');
  assert.equal(cuentaRegresiva(f('2026-12-09', '2026-12-11'), new Date('2026-12-10T19:00:00Z')), 'En curso');
  assert.equal(cuentaRegresiva(f('2026-12-09', '2026-12-11'), new Date('2026-12-12T19:00:00Z')), '');   // ya terminó
  _fijarIdiomaParaPruebas('en');
  assert.equal(cuentaRegresiva(f('2026-12-09'), TARDE), 'Tomorrow!');
  assert.equal(cuentaRegresiva(f('2026-12-11'), TARDE), '3 days to go');
  _fijarIdiomaParaPruebas('es');
});

test('fechaFiesta y textoPortada en varios idiomas', () => {
  _fijarIdiomaParaPruebas('es');
  assert.equal(fechaFiesta({ inicio: '2026-12-09', fin: '2026-12-09' }), '9 de diciembre');
  assert.equal(fechaFiesta({ inicio: '2027-02-06', fin: '2027-02-09' }), '6 al 9 de febrero');
  assert.equal(fechaFiesta({ inicio: '2027-02-27', fin: '2027-03-02' }), '27 de febrero al 2 de marzo');
  const b = eventosDestacados(items2, TARDE)[1];
  assert.equal(textoPortada(b, TARDE), '¡Mañana! · Batalla de Ayacucho · 9 de diciembre');
  _fijarIdiomaParaPruebas('en');
  assert.equal(fechaFiesta({ inicio: '2026-12-09' }), 'December 9');
  assert.equal(fechaFiesta({ inicio: '2026-12-30', fin: '2027-01-02' }), 'December 30 – January 2');
  assert.equal(textoPortada(b, TARDE), 'Tomorrow! · Batalla de Ayacucho · December 9');
  _fijarIdiomaParaPruebas('zh');
  assert.equal(fechaFiesta({ inicio: '2027-02-06', fin: '2027-02-09' }), '2月6日至9日');
  assert.equal(fechaFiesta({ inicio: '2027-02-27', fin: '2027-03-02' }), '2月27日至3月2日');
  _fijarIdiomaParaPruebas('pt');
  assert.equal(fechaFiesta({ inicio: '2026-12-30', fin: '2027-01-02' }), '30 de dezembro – 2 de janeiro');
  _fijarIdiomaParaPruebas('es');
});

test('avisoFiesta: toda fiesta de la rotación (≤ 30 días o en curso), id fi:<id>:<inicio>', () => {
  _fijarIdiomaParaPruebas('es');
  const r = eventosDestacados(items2, TARDE);
  const avisos = r.map(x => avisoFiesta(x, TARDE));
  assert.equal(avisos.length, 3);
  assert.equal(avisos[0].id, 'fi:e:2026-12-06');
  assert.equal(avisos[0].titulo, 'En curso: En curso');
  assert.equal(avisos[1].id, 'fi:b:2026-12-09');
  assert.equal(avisos[1].titulo, '¡Mañana! Batalla de Ayacucho');
  assert.equal(avisos[1].detalle, '9 de diciembre');
  assert.equal(avisos[2].titulo, 'Faltan 25 días: Carnaval');   // antes quedaba fuera por estar a más de 7 días
  assert.equal(avisos[2].detalle, '2 al 5 de enero');
  assert.equal(avisoFiesta(null), null);
  assert.equal(avisoFiesta({ evento: { id: 'x', inicio: '2026-11-01', fin: '2026-11-02' } }, TARDE), null);   // ya terminó
});

test('tipografía del aviso: determinista por id y nunca igual dos apariciones seguidas', () => {
  assert.equal(primeraTipografia('e0000001-0000-4000-8000-000000000001'), primeraTipografia('e0000001-0000-4000-8000-000000000001'));
  assert.equal(hashTexto('a'), hashTexto('a'));
  assert.notEqual(hashTexto('a'), hashTexto('b'));
  for (const id of ['a', 'b', 'carnaval', 'x'.repeat(40), 'ñandú-中文']) {
    const p = primeraTipografia(id);
    assert.ok(p >= 0 && p < TIPOGRAFIAS);
    let t = p;
    const vistas = new Set([t]);
    for (let n = 0; n < 12; n++) { const s2 = siguienteTipografia(t); assert.notEqual(s2, t); assert.ok(s2 >= 0 && s2 < TIPOGRAFIAS); t = s2; vistas.add(t); }
    assert.equal(vistas.size, TIPOGRAFIAS);   // recorre todas antes de repetir
  }
  assert.equal(TIEMPOS_FIESTA.entrada + TIEMPOS_FIESTA.visible + TIEMPOS_FIESTA.salida, 15000);
});

test('siguienteFiesta: orden de rotación, una sola vuelve a ella, las terminadas salen y sin ninguna da -1', () => {
  const f = (id, inicio, fin) => ({ evento: { id, inicio, fin: fin || inicio } });
  const lista = [f('e', '2026-12-06', '2026-12-10'), f('b', '2026-12-09'), f('c', '2027-01-02')];
  assert.equal(siguienteFiesta(0, lista, TARDE), 1);
  assert.equal(siguienteFiesta(1, lista, TARDE), 2);
  assert.equal(siguienteFiesta(2, lista, TARDE), 0);
  assert.equal(siguienteFiesta(0, [lista[0]], TARDE), 0);   // una sola: vuelve a entrar la misma
  const despues = new Date('2026-12-11T20:00:00Z');       // 'e' y 'b' ya terminaron
  assert.equal(siguienteFiesta(2, lista, despues), 2);
  assert.equal(siguienteFiesta(0, lista, despues), 2);
  assert.equal(siguienteFiesta(0, lista, new Date('2027-02-01T20:00:00Z')), -1);
});

test('planChaski: con interacción suena y anota; sin ella espera el gesto y no anota los pendientes', () => {
  const fi = [{ id: 'fi:a:1' }, { id: 'fi:b:2', leida: true }];
  const leida = a => Boolean(a.leida);
  assert.deepEqual(planChaski({ fiNuevos: fi, leida, activo: true }), { sonar: true, esperar: false, guardar: ['fi:a:1', 'fi:b:2'] });
  assert.deepEqual(planChaski({ fiNuevos: fi, leida, activo: false }), { sonar: false, esperar: true, guardar: ['fi:b:2'] });
  // solo avisos ya leídos: no suena ni espera, pero se anotan
  assert.deepEqual(planChaski({ fiNuevos: [fi[1]], leida, activo: false }), { sonar: false, esperar: false, guardar: ['fi:b:2'] });
  // otros avisos nuevos también esperan el gesto
  assert.equal(planChaski({ otros: [{ id: 'sv:1' }], activo: false }).esperar, true);
  assert.deepEqual(planChaski({ activo: true }), { sonar: false, esperar: false, guardar: [] });
});

test('música de la puerta: solo suena en la puerta, sin silencio y sin sesión; solo URLs propias', async () => {
  const { debeSonar, urlSegura, PISTA_ORIGINAL, VOLUMEN } = await import('../../../apps/web/js/musicapuerta.js');
  assert.equal(debeSonar({ enPuerta: true, silenciada: false, hayUsuario: false }), true);
  assert.equal(debeSonar({ enPuerta: true, silenciada: true, hayUsuario: false }), false);     // el botón la silenció
  assert.equal(debeSonar({ enPuerta: true, silenciada: false, hayUsuario: true }), false);     // ya inició sesión
  assert.equal(debeSonar({ enPuerta: false, silenciada: false, hayUsuario: false }), false);   // dentro de la app
  assert.equal(urlSegura(PISTA_ORIGINAL), true);
  assert.equal(urlSegura('/api/v1/catalogo/musica/' + 'a'.repeat(32) + '.mp3'), true);
  assert.equal(urlSegura('https://otro.sitio/x.mp3'), false);
  assert.equal(urlSegura('//otro.sitio/x.mp3'), false);
  assert.equal(urlSegura('/api/v1/catalogo/musica/../../secreto'), false);
  assert.ok(VOLUMEN > 0 && VOLUMEN <= 0.5);
});

test('administración: revisa tamaño y formato de la música antes de subirla', async () => {
  const { problemaMusica, MUSICA_MAX_BYTES } = await import('../../../apps/web/js/vistas/admin-musica.js');
  assert.equal(problemaMusica({ name: 'a.mp3', type: 'audio/mpeg', size: 1000 }), null);
  assert.equal(problemaMusica({ name: 'v.mp4', type: 'video/mp4', size: 1000 }), null);
  assert.equal(problemaMusica({ name: 'raro', type: '', size: 1000 }) !== null, true);
  assert.equal(problemaMusica({ name: 'a.mp3', type: 'audio/mpeg', size: MUSICA_MAX_BYTES + 1 }) !== null, true);
  assert.equal(problemaMusica({ name: 'x.exe', type: 'application/octet-stream', size: 10 }) !== null, true);
  assert.equal(problemaMusica(null) !== null, true);
});
