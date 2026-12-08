// Lógica pura del pago en línea (apps/web/js/pago.js) y la ruta de retorno con `pago`.
import { test } from '@jest/globals';
import assert from 'node:assert/strict';
import { claveResultadoPago, datosFormularioPago, esOrdenValida, esperarPago } from '../../../apps/web/js/pago.js';
import { leerRuta } from '../../../apps/web/js/util.js';

const ID = '3f2b8c1e-5d4a-4b6f-9a7e-0c1d2e3f4a5b';

test('leerRuta acepta pago con UUID y descarta el que no lo es', () => {
  assert.equal(leerRuta(`#/mi-espacio?pestana=negocio&pago=${ID}`).filtros.pago, ID);
  assert.equal(leerRuta('#/mi-espacio?pestana=negocio&pago=../../x').filtros.pago, undefined);
  assert.equal(leerRuta('#/mi-espacio?pestana=negocio&pago=<script>').filtros.pestana, 'negocio');
  assert.equal(esOrdenValida(ID), true);
  assert.equal(esOrdenValida('abc'), false);
});

test('El formulario de pago incluye todos los campos y solo va a rutas propias o https', () => {
  const d = datosFormularioPago({ accion: 'https://secure.micuentaweb.pe/vads-payment/', campos: { vads_amount: 2000, signature: 'abc' } });
  assert.deepEqual(d.campos, [['vads_amount', '2000'], ['signature', 'abc']]);
  assert.equal(datosFormularioPago({ accion: '/api/v1/pagos/simulador', campos: { a: 'b' } }).accion, '/api/v1/pagos/simulador');
  for (const accion of ['http://malo.test/', '//malo.test/', 'javascript:alert(1)', '', undefined]) {
    assert.throws(() => datosFormularioPago({ accion, campos: { a: 'b' } }));
  }
  assert.throws(() => datosFormularioPago({ accion: '/x', campos: {} }));
  assert.throws(() => datosFormularioPago(null));
});

test('Resultado del pago según el estado', () => {
  assert.equal(claveResultadoPago('pagada', 'inicial'), 'pago.ok_inicial');
  assert.equal(claveResultadoPago('pagada', 'cambio'), 'pago.ok_cambio');
  assert.equal(claveResultadoPago('rechazada'), 'pago.rechazado');
  assert.equal(claveResultadoPago('revisar'), 'pago.revisar');
  assert.equal(claveResultadoPago('creada'), null);
});

test('esperarPago consulta hasta que el estado es definitivo o se agota el tiempo', async () => {
  const dormir = async () => {};
  const estados = ['creada', 'en_proceso', 'pagada'];
  let n = 0;
  const r = await esperarPago(ID, async () => ({ estado: estados[n++] }), { dormir });
  assert.equal(r.estado, 'pagada'); assert.equal(n, 3);
  const agotado = await esperarPago(ID, async () => ({ estado: 'creada' }), { dormir, intentos: 3 });
  assert.equal(agotado.estado, 'pendiente');
  assert.equal(claveResultadoPago(agotado.estado), null);
});
