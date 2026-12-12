// Sonido y vibración de las notificaciones (Chaski): decisiones puras, URL de respaldo y preferencias separadas.
import { test, beforeEach } from '@jest/globals';
import assert from 'node:assert/strict';
import { debeVibrar, soportaVibracion, vibrar, PATRON_VIBRACION } from '../../../apps/web/js/avisos-dispositivo.js';
import { URL_AVISO_ORIGINAL, reproducirConRespaldo, EVENTO_PREFERENCIAS, urlAvisoSegura, sonidoAvisoActivo, cambiarSonidoAviso, vibracionActiva, cambiarVibracion, cambiarSonido, sonidoActivo, vibrarAviso }
  from '../../../apps/web/js/sonido.js';

const almacen = new Map();
beforeEach(() => {
  almacen.clear();
  globalThis.localStorage = { getItem: k => (almacen.has(k) ? almacen.get(k) : null), setItem: (k, v) => almacen.set(k, String(v)), removeItem: k => almacen.delete(k) };
  delete globalThis.navigator.vibrate;
});

test('vibrar solo con preferencia activa, soporte del dispositivo y pestaña visible', () => {
  assert.equal(debeVibrar({ activa: true, soporta: true, visible: true }), true);
  assert.equal(debeVibrar({ activa: false, soporta: true, visible: true }), false);
  assert.equal(debeVibrar({ activa: true, soporta: false, visible: true }), false);   // iOS Safari
  assert.equal(debeVibrar({ activa: true, soporta: true, visible: false }), false);   // pestaña oculta
  assert.deepEqual(PATRON_VIBRACION, [120, 80, 120]);
});

test('sin navigator.vibrate (iOS, escritorio) no da error; con él usa el patrón', () => {
  assert.equal(soportaVibracion(), false);
  assert.equal(vibrar(), false);
  assert.equal(vibrarAviso(), false);
  const llamadas = [];
  globalThis.navigator.vibrate = p => { llamadas.push(p); return true; };
  assert.equal(soportaVibracion(), true);
  assert.equal(vibrarAviso(), true);
  assert.deepEqual(llamadas, [[120, 80, 120]]);
  cambiarVibracion(false);
  assert.equal(vibrarAviso(), false);                     // apagada: no vibra
  assert.equal(vibrarAviso({ forzar: true }), true);      // el botón «Probar» sí
  assert.equal(llamadas.length, 2);
  globalThis.navigator.vibrate = () => { throw new Error('bloqueada'); };
  assert.equal(vibrar(), false);                          // el navegador la rechaza: sin error
});

test('URL del sonido de aviso: solo del propio sitio; si no, la original', () => {
  const buena = '/api/v1/catalogo/musica/' + 'a'.repeat(32) + '.mp3';
  assert.equal(urlAvisoSegura({ url: buena }), buena);
  assert.equal(urlAvisoSegura({ url: URL_AVISO_ORIGINAL }), URL_AVISO_ORIGINAL);
  for (const mala of [null, undefined, {}, { url: 5 }, { url: 'https://otro.sitio/x.mp3' }, { url: '//otro.sitio/x.mp3' }, { url: '/api/v1/catalogo/musica/../x' }]) {
    assert.equal(urlAvisoSegura(mala), URL_AVISO_ORIGINAL);
  }
});

test('el sonido de avisos es una preferencia propia: hereda el valor antiguo y luego se separa', () => {
  assert.equal(sonidoAvisoActivo(), true);                // por defecto suena
  cambiarSonido(false);                                   // el interruptor antiguo (notas de navegación)
  assert.equal(sonidoAvisoActivo(), true);                // la herencia es de una sola vez: apagar las notas de navegación ya no silencia Chaski
  cambiarSonidoAviso(true);
  assert.equal(sonidoAvisoActivo(), true);
  assert.equal(sonidoActivo(), false);                    // las notas de navegación siguen apagadas
  cambiarSonido(true); cambiarSonidoAviso(false);
  assert.equal(sonidoActivo(), true);
  assert.equal(sonidoAvisoActivo(), false);
  assert.equal(vibracionActiva(), true);
});

test('si el archivo configurado falla (no es falta de gesto) se olvida y se prueba una vez con el original', async () => {
  const rota = '/api/v1/catalogo/musica/' + 'b'.repeat(32) + '.mp3';
  let olvidos = 0; const vistas = [];
  const olvidar = () => { olvidos += 1; };
  // 404 o formato roto: 'error' → reintento con la original
  const rotaLuegoOk = async u => { vistas.push(u); return u === rota ? 'error' : true; };
  assert.equal(await reproducirConRespaldo(rota, rotaLuegoOk, olvidar), true);
  assert.deepEqual(vistas, [rota, URL_AVISO_ORIGINAL]);
  assert.equal(olvidos, 1);
  // falta de gesto (false): no se cambia de archivo ni se olvida nada
  vistas.length = 0;
  assert.equal(await reproducirConRespaldo(rota, async u => { vistas.push(u); return false; }, olvidar), false);
  assert.deepEqual(vistas, [rota]); assert.equal(olvidos, 1);
  // la original también falla: se da por vencido (sin bucle)
  assert.equal(await reproducirConRespaldo(URL_AVISO_ORIGINAL, async () => 'error', olvidar), false);
  assert.equal(await reproducirConRespaldo(rota, async () => 'error', olvidar), false);
});

test('cambiar las preferencias de aviso emite un evento para sincronizar la campana y Mi cuenta', () => {
  const eventos = [];
  globalThis.document = { dispatchEvent: e => eventos.push(e.type), hidden: false };
  try { cambiarSonidoAviso(false); cambiarVibracion(false); } finally { delete globalThis.document; }
  assert.deepEqual(eventos, [EVENTO_PREFERENCIAS, EVENTO_PREFERENCIAS]);
});
