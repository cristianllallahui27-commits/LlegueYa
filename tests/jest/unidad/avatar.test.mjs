// Lógica pura del avatar (apps/web/js/avatarlocal.js): reconocer la foto del servidor y pasar la foto antigua del navegador.
import { afterEach, test } from '@jest/globals';
import assert from 'node:assert/strict';
import { dataUrlABlob, esFotoSubida, fotoAntigua, guardarAvatar, leerAvatar } from '../../../apps/web/js/avatarlocal.js';

const almacen = new Map();
globalThis.localStorage = { getItem: k => (almacen.has(k) ? almacen.get(k) : null), setItem: (k, v) => almacen.set(k, v), removeItem: k => almacen.delete(k) };
globalThis.document = { dispatchEvent: () => true };
globalThis.CustomEvent = class { constructor(tipo) { this.type = tipo; } };
afterEach(() => almacen.clear());

test('Solo es foto subida la ruta propia con clave de 32 hex; la de Google no', () => {
  const clave = 'a1'.repeat(16), id = '00000000-0000-4000-8000-0000000000e2';
  assert.equal(esFotoSubida(`/api/v1/perfil/${id}/foto?v=${clave}.jpg`), true);
  assert.equal(esFotoSubida(`/api/v1/perfil/${id}/foto?v=${clave}.webp`), true);
  for (const no of ['https://lh3.googleusercontent.com/a/x', `/api/v1/perfil/${id}/foto?v=${clave}.gif`, `/api/v1/perfil/../x/foto?v=${clave}.jpg`,
    `//evil.com/api/v1/perfil/${id}/foto?v=${clave}.jpg`, `https://evil.com/api/v1/perfil/${id}/foto?v=${clave}.jpg`, null, undefined, 5]) assert.equal(esFotoSubida(no), false);
});

test('El personaje se lee del navegador; una foto antigua ya no se muestra y se ofrece subirla', () => {
  guardarAvatar('u1', { tipo: 'persona', persona: 'p03' });
  assert.deepEqual(leerAvatar('u1'), { tipo: 'persona', persona: 'p03' });
  assert.equal(fotoAntigua('u1'), null);
  const jpeg = 'data:image/jpeg;base64,/9j/4AAQSkZJRg==';
  guardarAvatar('u2', { tipo: 'foto', data: jpeg });
  assert.equal(leerAvatar('u2'), null);
  assert.equal(fotoAntigua('u2'), jpeg);
  guardarAvatar('u2', null);
  assert.equal(fotoAntigua('u2'), null);
});

test('Una foto antigua con contenido raro (no JPEG en base64) se ignora; sin sesión y JSON roto no fallan', () => {
  guardarAvatar('u3', { tipo: 'foto', data: 'data:text/html;base64,PHNjcmlwdD4=' });
  assert.equal(fotoAntigua('u3'), null);
  guardarAvatar('u3', { tipo: 'foto', data: 'javascript:alert(1)' });
  assert.equal(fotoAntigua('u3'), null);
  almacen.set('ly:avatar:u4', '{no es json');
  assert.equal(leerAvatar('u4'), null);
  assert.equal(leerAvatar(null), null);
  assert.equal(fotoAntigua(undefined), null);
});

test('El data URL se convierte en Blob JPEG con los mismos bytes (sin fetch, por la CSP)', async () => {
  const blob = dataUrlABlob('data:image/jpeg;base64,/9j/4AAQ');
  assert.equal(blob.type, 'image/jpeg');
  assert.deepEqual([...new Uint8Array(await blob.arrayBuffer())], [0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10]);
});
