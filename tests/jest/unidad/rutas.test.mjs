// Enlace de navegación de Google Maps (apps/web/js/rutas.js): sin origen, para que parta del dispositivo en cualquier país.
import { test } from '@jest/globals';
import assert from 'node:assert/strict';
import { enlaceGoogleMaps } from '../../../apps/web/js/rutas.js';

test('Enlace oficial de Maps: destino por coordenadas, en vehículo y sin origen', () => {
  const url = new URL(enlaceGoogleMaps(-13.1588, -74.2239));
  assert.equal(url.origin + url.pathname, 'https://www.google.com/maps/dir/');
  assert.equal(url.searchParams.get('api'), '1');
  assert.equal(url.searchParams.get('destination'), '-13.158800,-74.223900');
  assert.equal(url.searchParams.get('travelmode'), 'driving');
  assert.equal(url.searchParams.has('origin'), false);
});

test('Modo válido se respeta y uno inventado vuelve a vehículo', () => {
  assert.match(enlaceGoogleMaps('-13.1', '-74.2', 'walking'), /travelmode=walking$/);
  assert.match(enlaceGoogleMaps(-13.1, -74.2, 'x&origin=1'), /travelmode=driving$/);
});

import { decidirUbicacion } from '../../../apps/web/js/rutas.js';

test('Ubicación antes de dar indicaciones: permiso concedido, sin preguntar, bloqueado o punto marcado', () => {
  assert.equal(decidirUbicacion({ permiso: 'granted', vigente: true }), 'seguir');
  assert.equal(decidirUbicacion({ permiso: 'granted', vigente: false }), 'leer');
  assert.equal(decidirUbicacion({ permiso: 'prompt' }), 'explicar');
  assert.equal(decidirUbicacion({}), 'explicar');
  assert.equal(decidirUbicacion({ permiso: 'denied' }), 'bloqueada');
  assert.equal(decidirUbicacion({ soporte: false, permiso: 'prompt' }), 'bloqueada');
});

test('Un punto marcado a mano cuenta como ubicación aunque el permiso esté denegado', () => {
  assert.equal(decidirUbicacion({ permiso: 'denied', marcada: true }), 'seguir');
  assert.equal(decidirUbicacion({ permiso: 'prompt', marcada: true }), 'seguir');
});
