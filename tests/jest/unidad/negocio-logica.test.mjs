// Carta en archivo, estrellas y cobro con el link de Izipay: lógica pura de la web (apps/web/js/negocio-logica.js).
import { test } from '@jest/globals';
import assert from 'node:assert/strict';
import {
  CARTA_MAX_BYTES, codigoSolicitudValido, esImagenCarta, linkIzipayValido, lecturaCalificacion, operacionValida,
  problemaArchivoCarta, promedioTexto, tamanoLegible,
} from '../../../apps/web/js/negocio-logica.js';

test('Archivo de carta: PDF o imagen JPG, PNG, WebP de hasta 8 MB', () => {
  const f = (type, size, name = 'x') => ({ type, size, name });
  assert.equal(problemaArchivoCarta(f('application/pdf', 1000)), null);
  assert.equal(problemaArchivoCarta(f('image/webp', CARTA_MAX_BYTES)), null);
  assert.equal(problemaArchivoCarta(f('image/png', CARTA_MAX_BYTES + 1)), 'grande');
  assert.equal(problemaArchivoCarta(f('image/gif', 10)), 'tipo');
  assert.equal(problemaArchivoCarta(f('', 10, 'carta.PDF')), null);        // algunos navegadores no informan el tipo
  assert.equal(problemaArchivoCarta(f('', 10, 'carta.exe')), 'tipo');
  assert.equal(problemaArchivoCarta(f('application/pdf', 0)), 'vacio');
  assert.equal(problemaArchivoCarta(null), 'vacio');
  assert.ok(esImagenCarta('image/jpeg') && !esImagenCarta('application/pdf'));
  assert.equal(tamanoLegible(2.5 * 1024 * 1024, 'es'), '2,5 MB');
  assert.equal(tamanoLegible(2.5 * 1024 * 1024, 'en'), '2.5 MB');
  assert.equal(tamanoLegible(51200), '50 KB');
});

test('Calificación: «★ 4,6 (12)» con coma en español y punto en inglés', () => {
  assert.equal(lecturaCalificacion({ promedio: 4.6, total: 12 }, 'es'), '★ 4,6 (12)');
  assert.equal(lecturaCalificacion({ promedio: 4.6, total: 12 }, 'en'), '★ 4.6 (12)');
  assert.equal(lecturaCalificacion({ promedio: 5, total: 1 }, 'pt'), '★ 5,0 (1)');
  assert.equal(lecturaCalificacion({ promedio: null, total: 0 }), null);
  assert.equal(lecturaCalificacion(null), null);
  assert.equal(promedioTexto(null), '');
});

test('Número de operación de Izipay: 4 a 30 letras o números', () => {
  for (const ok of ['ABC1', 'a1b2c3d4', ' 12345678 ', 'x'.repeat(30)]) assert.ok(operacionValida(ok), ok);
  for (const mal of ['', 'abc', 'a b c d', 'x'.repeat(31), 'ab-1234', null, undefined]) assert.ok(!operacionValida(mal), String(mal));
});

test('Link de pago: solo checkout.izipay.pe/link/<código> o vacío', () => {
  assert.ok(linkIzipayValido('') && linkIzipayValido('https://checkout.izipay.pe/link/2b3fe0rw4wqium'));
  for (const mal of ['http://checkout.izipay.pe/link/abc', 'https://checkout.izipay.pe/link/', 'https://evil.com/link/abc',
    'https://checkout.izipay.pe.evil.com/link/abc', 'https://checkout.izipay.pe/link/a/b', 'javascript:alert(1)']) assert.ok(!linkIzipayValido(mal), mal);
});

test('Código de solicitud: LY- y 6 caracteres sin 0, 1, I, L ni O', () => {
  assert.ok(codigoSolicitudValido('LY-K7M2QX'));
  for (const mal of ['LY-K7M2Q', 'LY-K7M2QXX', 'ly-k7m2qx', 'LY-K0M2QX', 'LY-KIM2QX', 'XX-K7M2QX']) assert.ok(!codigoSolicitudValido(mal), mal);
});
