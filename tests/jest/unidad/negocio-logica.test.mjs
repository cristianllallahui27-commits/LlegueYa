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

test('Plan Básico sin fecha límite y propuesta de lugar del guía acreditado', async () => {
  const { sinFechaLimite, TIPOS_PROPUESTA, problemaPropuesta } = await import('../../../apps/web/js/negocio-logica.js');
  assert.ok(sinFechaLimite({ nivel: 'basico', duracion_dias: 0 }) && sinFechaLimite({ nivel: 'basico', duracion_dias: 30 }) && sinFechaLimite({ nivel: 'plus' }));
  assert.ok(!sinFechaLimite({ nivel: 'plus', duracion_dias: 30 }) && !sinFechaLimite({ nivel: 'premium', duracion_dias: 365 }) && !sinFechaLimite(null));
  assert.deepEqual(TIPOS_PROPUESTA, ['arqueologico', 'natural']);
  const ok = { nombre: 'Laguna Tres Cruces', tipo: 'natural', destino: 'Huanta', descripcion: 'Laguna de altura rodeada de pajonales.', lat: -12.9, lon: -74.2, fotos: ['/api/v1/catalogo/fotos/a.jpg'] };
  assert.equal(problemaPropuesta(ok), null);
  assert.equal(problemaPropuesta({ ...ok, nombre: 'ab' }), 'nombre');
  for (const tipo of ['cultural', 'camping', 'artesania', '']) assert.equal(problemaPropuesta({ ...ok, tipo }), 'tipo');
  assert.equal(problemaPropuesta({ ...ok, destino: ' ' }), 'destino');
  assert.equal(problemaPropuesta({ ...ok, descripcion: 'muy corta' }), 'descripcion');
  assert.equal(problemaPropuesta({ ...ok, lat: null }), 'ubicacion');
  assert.equal(problemaPropuesta({ ...ok, fotos: [] }), 'foto');
  assert.equal(problemaPropuesta({ ...ok, fuente_url: 'http://sin-https' }), 'fuente');
  assert.equal(problemaPropuesta({ ...ok, fuente_url: 'https://www.gob.pe/cultura' }), null);
  assert.equal(problemaPropuesta(null), 'nombre');
});

test('Ficha del guía: un solo número (WhatsApp y llamar), límites y Prueba Guía con todo lo básico obligatorio', async () => {
  const L = await import('../../../apps/web/js/negocio-logica.js');
  assert.equal(L.normalizarNumero('966 000 111'), '+51966000111');
  assert.equal(L.normalizarNumero('+51 966-000-111'), '+51966000111');
  for (const malo of ['866000111', '96600011', '', 'abc', '9660001112']) assert.equal(L.normalizarNumero(malo), null);
  assert.deepEqual(L.enlacesNumero('966000111'), { whatsapp: 'https://wa.me/51966000111', llamar: 'tel:+51966000111' });
  assert.equal(L.enlacesNumero('123'), null);
  const f = { apodo: 'Wilber', servicios: ['caminatas', 'arqueologia'], anios: 8, experiencia: 'Guío en Wari.', plus: 'Hablo quechua', lugares: ['wari'], numero: '966000111' };
  assert.equal(L.problemaFicha(f), null);
  assert.equal(L.problemaFicha(f, true), null);
  assert.equal(L.problemaFicha({ ...f, apodo: 'x'.repeat(41) }), 'apodo');
  assert.equal(L.problemaFicha({ ...f, servicios: [] }), 'servicios');
  assert.equal(L.problemaFicha({ ...f, servicios: ['volar'] }), 'servicios');
  assert.equal(L.problemaFicha({ ...f, servicios: L.SERVICIOS_GUIA.slice(0, 7) }), 'servicios');
  assert.equal(L.problemaFicha({ ...f, experiencia: 'x'.repeat(401) }), 'experiencia');
  assert.equal(L.problemaFicha({ ...f, plus: 'x'.repeat(201) }), 'plus');
  assert.equal(L.problemaFicha({ ...f, lugares: Array.from({ length: 11 }, (_, i) => `l${i}`) }), 'lugares');
  assert.equal(L.problemaFicha({ ...f, numero: '12' }), 'numero');
  // Todo lo básico es obligatorio, en la prueba y también en el Plan Guía
  for (const campo of ['experiencia', 'plus', 'lugares', 'anios']) {
    const sin = { ...f, [campo]: campo === 'lugares' ? [] : '' };
    assert.equal(L.problemaFicha(sin, true), campo);
    assert.equal(L.problemaFicha(sin, false), campo);
  }
  // Bloqueado en la prueba: libro y local
  assert.equal(L.problemaFicha({ ...f, libro: { titulo: 'Wari' } }, true), 'libro');
  assert.equal(L.problemaFicha({ ...f, local: { lat: -13, lon: -74, direccion: 'Jr. Lima' } }, true), 'local');
  assert.equal(L.problemaFicha({ ...f, libro: { titulo: 'Wari', url: 'http://x.pe' } }), 'libro');
  assert.equal(L.problemaFicha({ ...f, libro: { titulo: 'Wari', url: 'https://x.pe/libro' }, local: { lat: -13, lon: -74, direccion: 'Jr. Lima 120' } }), null);
  assert.ok(L.esNivelGuia('guia') && L.esNivelGuia('guia_prueba') && !L.esNivelGuia('plus'));
  assert.equal(L.diasDePrueba({ en_prueba: true, suscripcion: { fin: '2027-01-02T15:00:00Z' } }, new Date('2026-12-30T15:00:00Z')), 3);
  assert.equal(L.diasDePrueba({ en_prueba: false, suscripcion: { fin: null } }), null);
  assert.ok(L.comentarioConEnlace('mira www.mala.com') && L.comentarioConEnlace('https://x.pe') && !L.comentarioConEnlace('Excelente guía, muy amable'));
});

describe('identificación del guía (carné y RUC)', () => {
  const natural = base => { const p = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]; return base + String((11 - (base.split('').reduce((a, d, i) => a + p[i] * Number(d), 0) % 11)) % 10); };
  test('carné: normaliza y exige 4 a 20 de mayúsculas, dígitos y guion', async () => {
    const { carneGuia } = await import('../../../apps/web/js/negocio-logica.js');
    expect(carneGuia(' gt-12 34 ')).toBe('GT-1234');
    for (const malo of ['', 'ab', 'x'.repeat(21), 'GT_1234', 'GT 12#4', null]) expect(carneGuia(malo)).toBeNull();
  });
  test('RUC del guía: solo 10 o 20 y con dígito verificador', async () => {
    const { rucGuiaValido } = await import('../../../apps/web/js/negocio-logica.js');
    expect(rucGuiaValido(natural('1012345678'))).toBe(true);
    expect(rucGuiaValido(natural('2010011361'))).toBe(true);
    expect(rucGuiaValido(natural('1512345678'))).toBe(false);          // 15 vale para otros rubros, no para un guía
    const buena = natural('1012345678');
    expect(rucGuiaValido(buena.slice(0, 10) + String((Number(buena[10]) + 1) % 10))).toBe(false);
    expect(rucGuiaValido('123')).toBe(false);
  });
  test('la ficha exige años, experiencia, Mi plus y un lugar en todos los planes', async () => {
    const { problemaFicha } = await import('../../../apps/web/js/negocio-logica.js');
    const ok = { apodo: 'W', servicios: ['arqueologia'], anios: 3, experiencia: 'x', plus: 'y', lugares: ['wari'], numero: '966000111' };
    expect(problemaFicha(ok, false)).toBeNull();
    for (const [k, esperado] of [['anios', 'anios'], ['experiencia', 'experiencia'], ['plus', 'plus'], ['lugares', 'lugares']]) {
      expect(problemaFicha({ ...ok, [k]: k === 'lugares' ? [] : '' }, false)).toBe(esperado);
    }
  });
});
