// Pruebas Jest de la lógica pura de la web (apps/web/js/util.js). El DOM se prueba en E2E con Playwright.
import { jest, test } from '@jest/globals';
import assert from 'node:assert/strict';
import { agruparPorMes, etiquetaTipo, iniciales, intercalar, leerRuta, mensajeEstadoAcceso, partesFecha,
  rangoFechas, textoComentarios, textoLikes, conteo, etiquetaLikes, etiquetaComentarios, textosFoto, tiempoRelativo, validarFoto, validarFotoEntrada, FOTO_MAXIMA,
  diasEntre, diasConTextoFuera, esTituloAutomatico, etiquetaDia, sincronizarPrograma, programaParaEnviar, duracionEvento, entradaDelDia, MAX_DIAS_PROGRAMA } from '../../../apps/web/js/util.js';

test('Rutas válidas, filtros y rutas maliciosas', () => {
  assert.deepEqual(leerRuta('#/explorar?tipo=natural&q=wari'), { vista: 'explorar', parametro: null, filtros: { tipo: 'natural', q: 'wari' } });
  assert.deepEqual(leerRuta('#/lugar/complejo-arqueologico-wari').parametro, 'complejo-arqueologico-wari');
  assert.equal(leerRuta('#/lugar/<script>').vista, 'inicio');
  assert.equal(leerRuta('#/lugar/').vista, 'inicio');
  assert.equal(leerRuta('#/admin').vista, 'admin');
  assert.equal(leerRuta('#/configuracion').vista, 'inicio');
  assert.equal(leerRuta('').vista, 'inicio');
  assert.equal(leerRuta(undefined).vista, 'inicio');
  assert.equal(leerRuta('#/willaq-uma').vista, 'willaq-uma');
});

test('El muro intercala lugares sin inventar actividad', () => {
  const p = n => Array.from({ length: n }, (_, i) => ({ id: `p${i}` }));
  const l = n => Array.from({ length: n }, (_, i) => ({ slug: `l${i}` }));
  assert.deepEqual(intercalar([], l(2)).map(x => x.tipo), ['lugar', 'lugar']);
  assert.deepEqual(intercalar(p(4), l(1)).map(x => x.tipo), ['publicacion', 'publicacion', 'lugar', 'publicacion', 'publicacion']);
  assert.deepEqual(intercalar(p(2), l(3)).map(x => x.dato.slug || x.dato.id), ['p0', 'p1', 'l0', 'l1', 'l2']);
});

test('Fechas de eventos sin desfase de zona horaria', () => {
  assert.equal(partesFecha('2026-12-09').dia, 9);
  assert.equal(rangoFechas('2026-12-09', '2026-12-09'), '9 de diciembre de 2026');
  assert.equal(rangoFechas('2027-03-21', '2027-03-28'), '21 al 28 de marzo de 2027');
  assert.equal(rangoFechas('2027-07-31', '2027-08-02'), '31 de julio al 2 de agosto de 2027');
  const g = agruparPorMes([{ inicio: '2027-03-21' }, { inicio: '2027-03-28' }, { inicio: '2027-04-25' }]);
  assert.deepEqual(g.map(x => [x.mes, x.eventos.length]), [['marzo 2027', 2], ['abril 2027', 1]]);
});

test('Tiempo relativo legible', () => {
  const ahora = new Date('2026-11-17T12:00:00Z');
  const hace = s => new Date(ahora - s * 1000).toISOString();
  assert.equal(tiempoRelativo(hace(10), ahora), 'ahora');
  assert.equal(tiempoRelativo(hace(300), ahora), 'hace 5 min');
  assert.equal(tiempoRelativo(hace(7200), ahora), 'hace 2 h');
  assert.equal(tiempoRelativo(hace(86400), ahora), 'ayer');
  assert.equal(tiempoRelativo(hace(3 * 86400), ahora), 'hace 3 días');
  assert.equal(tiempoRelativo('2026-10-01T10:00:00Z', ahora), '1 oct');
  assert.equal(tiempoRelativo(new Date(ahora.getTime() + 60000).toISOString(), ahora), 'ahora');
});

test('Textos de interacción y etiquetas', () => {
  assert.equal(textoLikes(0), 'Sé el primero en darle me gusta');
  assert.equal(textoLikes(1), '1 me gusta');
  assert.match(textoLikes(1500), /me gusta$/);
  assert.equal(textoComentarios(0), 'Comentar');
  assert.equal(textoComentarios(1), 'Ver 1 comentario');
  assert.equal(textoComentarios(4), 'Ver los 4 comentarios');
  assert.equal(etiquetaTipo('arqueologico'), 'Arqueología');
  assert.equal(etiquetaTipo('desconocido'), 'Otros');
  assert.equal(iniciales('Cristian Mier Llallahui'), 'CL');
  assert.equal(iniciales('ana'), 'A');
  assert.equal(iniciales(''), 'V');
  assert.equal(iniciales(null), 'V');
});

test('Validación de fotos antes de subir', () => {
  assert.equal(validarFoto(null), null);
  assert.equal(validarFoto({ type: 'image/jpeg', size: 1000 }), null);
  assert.match(validarFoto({ type: 'image/svg+xml', size: 10 }), /JPG, PNG o WebP/);
  assert.match(validarFoto({ type: 'image/png', size: FOTO_MAXIMA + 1 }), /5 MB/);
  assert.match(validarFoto({ type: 'image/heic', size: 10 }), /JPG, PNG o WebP/);   // al servidor solo llega la foto ya convertida
  // Antes de preparar: una foto de cámara de 12 MB o un HEIC se aceptan (se comprimen después).
  assert.equal(validarFotoEntrada({ type: 'image/jpeg', size: 12 * 1024 * 1024 }), null);
  assert.equal(validarFotoEntrada({ type: 'image/heic', size: 3000 }), null);
  assert.equal(validarFotoEntrada({ type: 'image/heif', size: 3000 }), null);
  assert.equal(validarFotoEntrada({ type: '', size: 3000, name: 'IMG_01.HEIC' }), null);
  assert.match(validarFotoEntrada({ type: 'image/gif', size: 10 }), /JPG, PNG, WebP o HEIC/);
  assert.match(validarFotoEntrada({ type: 'image/jpeg', size: 41 * 1024 * 1024 }), /40 MB/);
});

test('Mensajes de acceso sin filtrar detalles', () => {
  assert.match(mensajeEstadoAcceso(null, false), /Supabase/);
  assert.match(mensajeEstadoAcceso('error', true), /Vuelve a intentarlo/);
  assert.match(mensajeEstadoAcceso('configuracion', true), /Falta configurar/);
  assert.equal(mensajeEstadoAcceso(null, true), null);
});

import { colocarPanel, limitarPosicion } from '../../../apps/web/js/util.js';

test('La burbuja de Willaq Uma nunca sale de la pantalla', () => {
  assert.deepEqual(limitarPosicion(-50, -50, 64, 64, 1440, 900), { x: 8, y: 8 });
  assert.deepEqual(limitarPosicion(5000, 5000, 64, 64, 1440, 900), { x: 1368, y: 824 });
  assert.deepEqual(limitarPosicion(5000, 5000, 58, 58, 390, 844, 76), { x: 324, y: 710 });
  assert.deepEqual(limitarPosicion(100.4, 200.6, 64, 64, 1440, 900), { x: 100, y: 201 });
  assert.deepEqual(limitarPosicion(10, 10, 64, 64, 40, 40), { x: 8, y: 8 });
});

test('El panel se abre hacia el lado con más espacio', () => {
  const abajoDerecha = colocarPanel({ left: 1360, top: 800, right: 1424, bottom: 864, width: 64, height: 64 }, 1440, 900);
  assert.deepEqual(abajoDerecha, { left: 1024, top: 188, ancho: 400, alto: 600 });
  const arribaIzquierda = colocarPanel({ left: 20, top: 20, right: 84, bottom: 84, width: 64, height: 64 }, 1440, 900);
  assert.deepEqual(arribaIzquierda, { left: 20, top: 96, ancho: 400, alto: 600 });
  const movil = colocarPanel({ left: 300, top: 700, right: 358, bottom: 758, width: 58, height: 58 }, 390, 844);
  assert.deepEqual(movil, { left: 8, top: 80, ancho: 374, alto: 608 });
  const pantallaBaja = colocarPanel({ left: 20, top: 20, right: 84, bottom: 84, width: 64, height: 64 }, 1000, 500);
  assert.equal(pantallaBaja.alto, 476);
  assert.equal(pantallaBaja.top, 12);
});

import { PAUSA_PARA_SALUDAR_MS, precioSoles, saludoPorHora, tipoDeSaludo } from '../../../apps/web/js/util.js';

test('Willaq Uma saluda según la hora y la frecuencia', () => {
  const a = h => new Date(2026, 10, 17, h, 0);
  assert.equal(saludoPorHora(a(4)), 'Buenas noches');
  assert.equal(saludoPorHora(a(8)), 'Buenos días');
  assert.equal(saludoPorHora(a(15)), 'Buenas tardes');
  assert.equal(saludoPorHora(a(21)), 'Buenas noches');
  const ahora = a(15);
  assert.equal(tipoDeSaludo(null, ahora), 'presentacion');
  assert.equal(tipoDeSaludo({ primera: 1 }, ahora), 'presentacion');
  assert.equal(tipoDeSaludo({ ultima: ahora.getTime() - 60000 }, ahora), 'ninguno');
  assert.equal(tipoDeSaludo({ ultima: ahora.getTime() - PAUSA_PARA_SALUDAR_MS }, ahora), 'regreso');
});

test('Precios en soles', () => {
  assert.equal(precioSoles('0'), 'Gratis');
  assert.equal(precioSoles('80'), 'S/ 80.00');
  assert.equal(precioSoles(12.5), 'S/ 12.50');
});

import { esCorreoInstitucional, limpiarOfertas, problemaClave } from '../../../apps/web/js/util.js';

test('Rutas nuevas: servicios; la vieja ruta de nueva clave ya no existe', () => {
  assert.deepEqual(leerRuta('#/servicios?rubro=artesania'), { vista: 'servicios', parametro: null, filtros: { rubro: 'artesania' } });
  assert.equal(leerRuta('#/nueva-clave').vista, 'inicio');
});

test('Acceso con correo: claves, correo institucional y avisos', () => {
  assert.match(problemaClave('abc1'), /al menos 8/);
  assert.match(problemaClave('a1'.repeat(37)), /como máximo/);
  assert.match(problemaClave('solamenteletras'), /letras y números/);
  assert.match(problemaClave('12345678'), /letras y números/);
  assert.equal(problemaClave('ayacucho2026'), null);
  assert.match(problemaClave(undefined), /al menos 8/);
  assert.ok(esCorreoInstitucional('cristian.q@unsch.edu.pe'));
  assert.ok(esCorreoInstitucional('ana@alumnos.uni.edu'));
  assert.ok(!esCorreoInstitucional('ana@gmail.com'));
  assert.ok(!esCorreoInstitucional(null));
  assert.match(mensajeEstadoAcceso('suspendida', true), /suspendida/);
  assert.equal(mensajeEstadoAcceso('enlace-vencido', true), null);   // la recuperación ya no usa enlaces
});

test('Ofertas de un negocio: limpia filas vacías y limita a 8', () => {
  assert.deepEqual(limpiarOfertas([{ nombre: ' Retablo ', precio_desde: 45, detalle: '' }, { nombre: '  ' }, {}]),
    [{ nombre: 'Retablo', precio_desde: '45', detalle: '' }]);
  assert.equal(limpiarOfertas(Array.from({ length: 12 }, (_, i) => ({ nombre: `x${i}` }))).length, 8);
  assert.deepEqual(limpiarOfertas(undefined), []);
});

import { enlaceComoLlegar } from '../../../apps/web/js/util.js';
test('Cómo llegar abre Google Maps hacia el punto', () => {
  assert.equal(enlaceComoLlegar(-13.06056, -74.19889), 'https://www.google.com/maps/dir/?api=1&destination=-13.060560,-74.198890');
  assert.equal(enlaceComoLlegar('-13.1', '-74.2'), 'https://www.google.com/maps/dir/?api=1&destination=-13.100000,-74.200000');
  assert.equal(enlaceComoLlegar(-13.16, -74.22, 'Arco del Triunfo'), 'https://www.google.com/maps/dir/?api=1&destination=Arco%20del%20Triunfo%2C%20Ayacucho%2C%20Per%C3%BA');
});

import { precioPlan, sinRepetir } from '../../../apps/web/js/util.js';

test('sinRepetir quita de la descripción las frases que ya dice el resumen', () => {
  const resumen = 'Mirador colonial con vista panorámica de la ciudad.';
  const texto = 'Mirador colonial con vista panorámica. Tiene escalinatas de piedra y un arco histórico.';
  assert.deepEqual(sinRepetir(texto, resumen), ['Tiene escalinatas de piedra y un arco histórico.']);
  // Si todo se repite, conserva el texto original para no dejar la ficha vacía.
  assert.deepEqual(sinRepetir('Mirador colonial panorámica.', resumen), ['Mirador colonial panorámica.']);
  assert.deepEqual(sinRepetir('', resumen), ['']);
});

test('precioPlan muestra moneda y periodo del plan', () => {
  assert.equal(precioPlan({ precio: '0', moneda: 'PEN', duracion_dias: 30 }), 'Gratis');
  assert.equal(precioPlan({ precio: '20.00', moneda: 'PEN', duracion_dias: 30 }), 'S/ 20 / mes');
  assert.equal(precioPlan({ precio: '59', moneda: 'USD', duracion_dias: 365 }), 'US$ 59 / año');
  assert.equal(precioPlan({ precio: '12.50', moneda: 'PEN', duracion_dias: 90 }), 'S/ 12.50 / 90 días');
});

test('hrefSeguro solo deja pasar http(s) y rutas internas', async () => {
  const { hrefSeguro } = await import('../../../apps/web/js/util.js');
  assert.equal(hrefSeguro('https://es.wikipedia.org/wiki/Wari'), 'https://es.wikipedia.org/wiki/Wari');
  assert.equal(hrefSeguro('http://ejemplo.pe'), 'http://ejemplo.pe');
  assert.equal(hrefSeguro('#/servicios'), '#/servicios');
  for (const malo of ['javascript:alert(1)', 'JaVaScRiPt:alert(1)', 'data:text/html,<b>', 'vbscript:x', '//evil.com', '/ruta', 'https://a b', '', null, undefined]) {
    assert.equal(hrefSeguro(malo), null, String(malo));
  }
});

// ---- Servidor no disponible vs. errores normales del backend ----
import { t } from '../../../apps/web/js/i18n.js';
import { servidorNoDisponible, sesionConfirmada } from '../../../apps/web/js/util.js';

test('Clasifica cuándo el servidor no está disponible', () => {
  assert.match(t('servidor.no_disponible'), /se está iniciando o no está disponible. Espera un minuto/);
  assert.equal(servidorNoDisponible({ estado: 0 }), true);                                   // red o timeout
  for (const estado of [502, 503, 504]) assert.equal(servidorNoDisponible({ estado, tipoContenido: 'text/plain' }), true);
  assert.equal(servidorNoDisponible({ estado: 404, tipoContenido: 'text/plain' }), true);      // 404 de Render sin servidor
  assert.equal(servidorNoDisponible({ estado: 404, tipoContenido: '' }), true);
  assert.equal(servidorNoDisponible({ estado: 500, tipoContenido: 'text/html' }), true);
  assert.equal(servidorNoDisponible({ estado: 200, tipoContenido: 'text/html; charset=utf-8' }), true);
  assert.equal(servidorNoDisponible({ estado: 418, tipoContenido: 'application/json', datos: { mantenimiento: true } }), true);
  // Errores normales del backend: JSON con detail.
  assert.equal(servidorNoDisponible({ estado: 404, tipoContenido: 'application/json', datos: { detail: 'No existe.' } }), false);
  assert.equal(servidorNoDisponible({ estado: 401, tipoContenido: 'application/json; charset=utf-8', datos: { detail: 'Inicia sesión.' } }), false);
  assert.equal(servidorNoDisponible({ estado: 422, tipoContenido: 'application/json', datos: { detail: [] } }), false);
  assert.equal(servidorNoDisponible({ estado: 500, tipoContenido: 'application/json', datos: { detail: 'Falló.' } }), false);
  assert.equal(servidorNoDisponible({ estado: 200, tipoContenido: 'application/json', datos: { id: 1 } }), false);
  assert.equal(servidorNoDisponible({ estado: 401, tipoContenido: 'application/json' }), false);
});

test('Solo un usuario válido confirma la sesión', () => {
  assert.equal(sesionConfirmada({ id: 'u1', correo: 'a@b.pe', nombre: 'Ana' }), true);
  assert.equal(sesionConfirmada({ nombre: 'Ana' }), true);
  for (const x of [null, undefined, '', 'html', 5, [], {}, { detail: 'x' }]) assert.equal(sesionConfirmada(x), false);
});

test('503 JSON con detail es error normal; con mantenimiento o sin JSON es servidor no disponible', () => {
  assert.equal(servidorNoDisponible({ estado: 503, tipoContenido: 'application/json', datos: { detail: 'Las cuentas aún no están configuradas.' } }), false);
  assert.equal(servidorNoDisponible({ estado: 503, tipoContenido: 'application/json', datos: { detail: 'x', mantenimiento: true } }), true);
  assert.equal(servidorNoDisponible({ estado: 502, tipoContenido: 'text/html' }), true);
  assert.equal(servidorNoDisponible({ estado: 504, tipoContenido: 'application/json', datos: null }), true);
});

test('rucValido: 11 dígitos, prefijo peruano y dígito verificador de SUNAT', async () => {
  const { rucValido } = await import('../../../apps/web/js/util.js');
  for (const ruc of ['20100113610', '20100055237', '20100047218', '20100053455', '20100017491', '20131312955', '10123456781', '15000000016', '17000000027']) assert.equal(rucValido(ruc), true, ruc);
  for (const ruc of ['', '2010011361', '201001136100', '20100113611', '30100113610', '2010011361A', '16000000004', '20 100113610', null, undefined, 20100113611]) {
    assert.equal(rucValido(ruc), false, String(ruc));
  }
  assert.equal(rucValido(20100113610), true);   // un número también se normaliza a texto
});

test('avisar usa el popover (capa superior, sobre las ventanas) y, sin Popover API, se inserta en el dialog abierto', async () => {
  jest.useFakeTimers();
  const eventos = [];
  const aviso = { textContent: '', hidden: true, abierto: false, append() {},
    showPopover() { eventos.push('show'); this.abierto = true; }, hidePopover() { if (!this.abierto) throw new Error('cerrado'); eventos.push('hide'); this.abierto = false; } };
  globalThis.document = { getElementById: () => aviso, querySelectorAll: () => [], body: { append: n => eventos.push('body') } };
  const { avisar } = await import('../../../apps/web/js/dom.js');
  avisar('Uno'); avisar('Dos');
  assert.deepEqual(eventos, ['show', 'hide', 'show']);          // se vuelve a mostrar para quedar sobre la última ventana
  assert.equal(aviso.textContent, 'Dos'); assert.equal(aviso.hidden, false);
  jest.advanceTimersByTime(3300);
  assert.equal(aviso.hidden, true); assert.equal(aviso.abierto, false);
  // Respaldo: sin showPopover el aviso va dentro del dialog abierto más reciente.
  const sinPopover = { textContent: '', hidden: true };
  const dentro = [];
  const dialogo = { append: n => dentro.push(n) };
  globalThis.document = { getElementById: () => sinPopover, querySelectorAll: () => [{ append() {} }, dialogo], body: { append: n => eventos.push('body') } };
  avisar('Tres');
  assert.deepEqual(dentro, [sinPopover]); assert.equal(sinPopover.hidden, false);
  jest.advanceTimersByTime(3300);
  assert.equal(sinPopover.hidden, true);
  jest.useRealTimers(); delete globalThis.document;
});

test('Programa por día: días entre fechas, etiquetas y duración', () => {
  assert.deepEqual(diasEntre('2027-04-12', '2027-04-15'), ['2027-04-12', '2027-04-13', '2027-04-14', '2027-04-15']);
  assert.deepEqual(diasEntre('2027-02-27', '2027-03-01'), ['2027-02-27', '2027-02-28', '2027-03-01']);
  assert.deepEqual(diasEntre('2027-04-12', '2027-04-12'), ['2027-04-12']);
  assert.deepEqual(diasEntre('2027-04-15', '2027-04-12'), []);
  assert.deepEqual(diasEntre('', '2027-04-12'), []);
  assert.equal(etiquetaDia('2027-03-14'), 'dom 14 mar');
  assert.equal(etiquetaDia('2027-03-13'), 'sáb 13 mar');
  assert.equal(duracionEvento('2027-04-12', '2027-04-15'), '4 días · 12–15 abr');
  assert.equal(duracionEvento('2027-04-28', '2027-05-02'), '5 días · 28 abr–2 may');
  assert.equal(duracionEvento('2027-04-25', '2027-04-25'), 'Un día · 25 abr');
});

test('Programa por día: conservar lo escrito al cambiar fechas y no enviar filas vacías', () => {
  const previas = [{ dia: '2027-04-12', titulo: 'Víspera', detalle: 'Fuegos' }, { dia: '2027-04-14', titulo: 'Procesión', detalle: '' }];
  const ampliado = sincronizarPrograma('2027-04-12', '2027-04-16', previas);
  assert.equal(ampliado.length, 5);
  assert.equal(ampliado[0].titulo, 'Víspera');
  assert.equal(ampliado[1].titulo, '');
  assert.equal(ampliado[2].titulo, 'Procesión');
  const acortado = sincronizarPrograma('2027-04-13', '2027-04-14', ampliado);
  assert.deepEqual(acortado.map(f => [f.dia, f.titulo]), [['2027-04-13', ''], ['2027-04-14', 'Procesión']]);
  assert.equal(sincronizarPrograma('2027-01-01', '2027-12-31').length, MAX_DIAS_PROGRAMA);
  assert.deepEqual(programaParaEnviar(ampliado, '2027-04-12'), [
    { dia: '2027-04-12', titulo: 'Víspera', detalle: 'Fuegos' }, { dia: '2027-04-14', titulo: 'Procesión', detalle: '' }]);
  assert.deepEqual(programaParaEnviar([{ dia: '2027-04-13', titulo: ' ', detalle: 'Solo detalle' }], '2027-04-12'),
    [{ dia: '2027-04-13', titulo: 'Día 2', detalle: 'Solo detalle' }]);
});

test('Programa por día: entrada de un día concreto para el tooltip', () => {
  const e = { inicio: '2027-04-12', fin: '2027-04-15', programa: [{ dia: '2027-04-13', titulo: 'Procesión', detalle: 'x' }] };
  assert.deepEqual(entradaDelDia(e, '2027-04-13'), { numero: 2, dia: '2027-04-13', titulo: 'Procesión', detalle: 'x' });
  assert.equal(entradaDelDia(e, '2027-04-14'), null);
  assert.equal(entradaDelDia({ inicio: '2027-04-12', fin: '2027-04-12' }, '2027-04-12'), null);
});

test('Programa por día: el texto no se pierde al pasar por fechas intermedias o vacías', () => {
  const escritos = [{ dia: '2027-04-14', titulo: 'Procesión', detalle: 'x' }, { dia: '2027-04-12', titulo: '', detalle: '' }];
  assert.equal(diasConTextoFuera(escritos, '2027-04-12', '2027-04-15'), 0);
  assert.equal(diasConTextoFuera(escritos, '', ''), 1);                      // rango vacío
  assert.equal(diasConTextoFuera(escritos, '2027-04-15', '2027-04-12'), 1);  // invertido
  assert.equal(diasConTextoFuera(escritos, '2027-04-12', '2027-04-13'), 1);
  assert.equal(sincronizarPrograma('', '', escritos).length, 0);
  const vuelta = sincronizarPrograma('2027-04-12', '2027-04-15', escritos);   // el original: reaparece
  assert.equal(vuelta[2].titulo, 'Procesión');
  assert.equal(esTituloAutomatico('Día 3', 3), true);
  assert.equal(esTituloAutomatico('Procesión', 3), false);
});

import { fechaLima } from '../../../apps/web/js/util.js';

test('fechaLima muestra la fecha en hora de Lima, no la del navegador', () => {
  // 03:00 UTC del 31 de diciembre es todavía el 30 en Lima (UTC-5).
  assert.match(fechaLima('2026-12-31T03:00:00+00:00'), /^30 de diciembre de 2026$/);
  assert.match(fechaLima('2027-12-03T21:11:50Z'), /^3 de diciembre de 2027$/);
});

test('Conteo junto al ícono y etiquetas accesibles', () => {
  assert.equal(conteo(0), '');
  assert.equal(conteo(null), '');
  assert.equal(conteo(undefined), '');
  assert.equal(conteo(-3), '');
  assert.equal(conteo(12), '12');
  assert.equal(conteo(999), '999');
  assert.match(conteo(1500), /1[.,]5/);
  assert.equal(etiquetaLikes(0), 'Me gusta');
  assert.equal(etiquetaLikes(1), '1 me gusta');
  assert.equal(etiquetaLikes(12), '12 me gusta');
  assert.equal(etiquetaComentarios(0), 'Comentar');
  assert.equal(etiquetaComentarios(1), '1 comentario');
  assert.equal(etiquetaComentarios(3), '3 comentarios');
});

test('Textos del visor nunca muestran null ni undefined', () => {
  assert.deepEqual(textosFoto({ url: 'x', descripcion: null, autor: null, licencia: null }, 'Wari'), { alt: 'Wari', autor: '', licencia: '', credito: '' });
  assert.deepEqual(textosFoto({ url: 'x' }, 'Wari'), { alt: 'Wari', autor: '', licencia: '', credito: '' });
  assert.equal(textosFoto({ autor: 'Ana', licencia: null }).credito, 'Ana');
  assert.equal(textosFoto({ autor: null, licencia: 'CC BY' }).credito, 'CC BY');
  assert.equal(textosFoto({ autor: 'Ana', licencia: 'CC BY', descripcion: 'Plaza' }, 'Wari').credito, 'Ana · CC BY');
  assert.equal(textosFoto({ descripcion: 'Plaza' }, 'Wari').alt, 'Plaza');
  assert.equal(textosFoto({ autor: 'null', licencia: 'undefined' }).credito, '');
  assert.equal(textosFoto(null, undefined).alt, '');
  assert.equal(textosFoto(undefined).credito, '');
});
