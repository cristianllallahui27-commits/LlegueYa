// revalidarSesion debe conservar el MISMO objeto de usuario: las vistas que ya lo tienen no deben decidir con datos viejos.
import { test } from '@jest/globals';
import assert from 'node:assert/strict';

const eventos = [];
globalThis.document = { querySelectorAll: () => [], dispatchEvent: e => { eventos.push(e.type); return true; } };
globalThis.CustomEvent = class { constructor(tipo) { this.type = tipo; } };
globalThis.navigator = { onLine: true };
const ID = '00000000-0000-4000-8000-0000000000e2';
let respuesta;
globalThis.fetch = async () => ({ status: 200, ok: true, headers: { get: () => 'application/json' }, json: async () => respuesta });

const { estado } = await import('../../../apps/web/js/estado.js');
const { revalidarSesion } = await import('../../../apps/web/js/guardia.js');
const { tieneFotoSubida } = await import('../../../apps/web/js/avatarlocal.js');

test('Revalidar la sesión actualiza el mismo objeto y avisa si cambió el avatar', async () => {
  const mio = { id: ID, nombre: 'Ana', avatar: null, admin: false };
  estado.usuario = mio;
  assert.equal(tieneFotoSubida(mio), false);
  respuesta = { id: ID, nombre: 'Ana', avatar: `/api/v1/perfil/${ID}/foto?v=${'a1'.repeat(16)}.jpg`, admin: false };
  assert.equal(await revalidarSesion(), true);
  assert.equal(estado.usuario, mio);              // mismo objeto: quien lo guardó ve la foto nueva
  assert.equal(tieneFotoSubida(mio), true);
  assert.deepEqual(eventos, ['ly:avatar']);
  await revalidarSesion();                         // sin cambios: no hay otro aviso
  assert.deepEqual(eventos, ['ly:avatar']);
});

test('tieneFotoSubida tolera la ausencia de sesión', () => {
  assert.equal(tieneFotoSubida(null), false);
  assert.equal(tieneFotoSubida({ avatar: 'https://lh3.googleusercontent.com/a/x' }), false);
});
