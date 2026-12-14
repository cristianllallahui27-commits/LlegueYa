// Acceso a la API. Mismo origen: el navegador envía la cookie HttpOnly y el
// encabezado Origin que el backend exige en cada escritura.
import { idioma, t } from './i18n.js';
import { mensajeServidorFallo, mensajeServidorNoDisponible, servidorNoDisponible } from './util.js';

export class ErrorApi extends Error {
  constructor(estado, mensaje, requiereSesion = false, noDisponible = false) {
    super(mensaje);
    this.estado = estado;
    this.requiereSesion = requiereSesion;
    this.noDisponible = noDisponible;   // servidor arrancando, caído o inalcanzable (no es un error normal del backend)
  }
}

// `timeoutMs` (opcional) corta la petición con AbortController: así no se queda colgada mientras el servidor despierta.
async function pedir(ruta, { timeoutMs = 0, ...opciones } = {}) {
  let respuesta;
  const control = timeoutMs && typeof AbortController !== 'undefined' ? new AbortController() : null;
  const reloj = control ? setTimeout(() => control.abort(), timeoutMs) : null;
  try {
    respuesta = await fetch(ruta, { credentials: 'same-origin', ...opciones, ...(control ? { signal: control.signal } : {}) });
  } catch {
    // Sin red del dispositivo se pide revisar la conexión; si hay red, es el servidor (o el tiempo se agotó).
    if (typeof navigator !== 'undefined' && navigator.onLine === false) throw new ErrorApi(0, t('red.sin_conexion'));
    throw new ErrorApi(0, mensajeServidorNoDisponible(), false, true);
  } finally { if (reloj) clearTimeout(reloj); }
  if (respuesta.status === 204) return null;
  const tipoContenido = respuesta.headers.get('content-type') || '';
  let datos = null;
  try { datos = await respuesta.json(); } catch { /* respuesta sin cuerpo JSON */ }
  if (servidorNoDisponible({ estado: respuesta.status, tipoContenido, datos })) {
    throw new ErrorApi(respuesta.status, mensajeServidorNoDisponible(), false, true);
  }
  if (!respuesta.ok) {
    // Sesión perdida o rol retirado: avisamos a la guardia (js/guardia.js) sin tocar el flujo de quien llamó.
    if (respuesta.status === 401 && !ruta.startsWith('/api/v1/auth/')) document.dispatchEvent(new CustomEvent('ly:sesion-vencida'));
    if (respuesta.status === 403 && ruta.includes('/admin')) document.dispatchEvent(new CustomEvent('ly:sin-permiso'));
    throw new ErrorApi(respuesta.status, (datos && datos.detail && typeof datos.detail === 'string')
      ? datos.detail : mensajeServidorFallo(), Boolean(datos && datos.requiere_sesion) || respuesta.status === 401);
  }
  return datos;
}

const TIMEOUT_SESION_MS = 20_000;
// Las listas del panel de administración nunca se toman de la caché: tras guardar, el admin ve su cambio al instante.
const SIN_CACHE = { cache: 'no-store' };
const json = (metodo, cuerpo) => ({ method: metodo, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });

export const api = {
  salud: () => pedir('/api/v1/health', { timeoutMs: TIMEOUT_SESION_MS }),
  yo: () => pedir('/api/v1/auth/me', { timeoutMs: TIMEOUT_SESION_MS }),
  // Foto de perfil guardada en el servidor (se ve igual en cualquier dispositivo y para los demás viajeros).
  subirFotoPerfil: blob => { const f = new FormData(); f.append('foto', blob, 'perfil.jpg'); return pedir('/api/v1/perfil/foto', { method: 'PUT', body: f }); },
  quitarFotoPerfil: () => pedir('/api/v1/perfil/foto', { method: 'DELETE' }),
  cambiarAlias: alias => pedir('/api/v1/auth/me/alias', json('PUT', { alias })),   // null = volver al nombre real
  registrar: datos => pedir('/api/v1/auth/registro', json('POST', datos)),
  entrar: (correo, clave) => pedir('/api/v1/auth/entrar', json('POST', { correo, clave })),
  recuperar: correo => pedir('/api/v1/auth/recuperar', json('POST', { correo })),
  verificarCodigo: (correo, codigo) => pedir('/api/v1/auth/verificar', json('POST', { correo, codigo })),
  reenviarCodigo: correo => pedir('/api/v1/auth/reenviar', json('POST', { correo })),
  confirmarRecuperacion: (correo, codigo, clave) => pedir('/api/v1/auth/recuperar/confirmar', json('POST', { correo, codigo, clave })),
  // `opciones` permite pedir sin caché ({ cache: 'no-store' }) cuando hace falta ver un cambio al instante.
  lugares: (params = {}, opciones = {}) => pedir('/api/v1/catalogo/lugares?' + new URLSearchParams(params), opciones),
  lugar: slug => pedir(`/api/v1/catalogo/lugares/${encodeURIComponent(slug)}`),
  transporte: () => pedir('/api/v1/catalogo/transporte'),
  terminales: () => pedir('/api/v1/catalogo/terminales'),
  // Música de bienvenida de la puerta (pública). Con tiempo límite: si no llega a tiempo, la puerta usa la pista original.
  musica: () => pedir('/api/v1/catalogo/musica', { timeoutMs: 1500 }),
  // Sonido de las notificaciones (Chaski): el original o el que eligió administración.
  sonidoAviso: () => pedir('/api/v1/catalogo/sonido-aviso', { timeoutMs: 1500 }),
  destinos: () => pedir('/api/v1/catalogo/destinos'),
  mapa: () => pedir('/api/v1/catalogo/mapa'),
  geoBuscar: q => pedir(`/api/v1/catalogo/geo/buscar?q=${encodeURIComponent(q)}`),
  geoRuta: (a, b, modo = 'driving') => pedir(`/api/v1/catalogo/geo/ruta?desde_lat=${a[0]}&desde_lon=${a[1]}&hasta_lat=${b[0]}&hasta_lon=${b[1]}&modo=${modo}`),
  favorito: (slug, activo) => pedir(`/api/v1/catalogo/favoritos/${encodeURIComponent(slug)}`, json('PUT', { activo })),
  favoritos: () => pedir('/api/v1/catalogo/favoritos'),
  muro: (params = {}) => pedir('/api/v1/comunidad/muro?' + new URLSearchParams(params), SIN_CACHE),
  publicar: formData => pedir('/api/v1/comunidad/publicaciones', { method: 'POST', body: formData }),
  like: (tipo, id, activo) => pedir('/api/v1/comunidad/likes', json('POST', { tipo, id, activo })),
  comentarios: id => pedir(`/api/v1/comunidad/publicaciones/${encodeURIComponent(id)}/comentarios`),
  comentar: (id, texto, padre_id) => pedir(`/api/v1/comunidad/publicaciones/${encodeURIComponent(id)}/comentarios`, json('POST', { texto, padre_id })),
  editarPublicacion: (id, texto, lugar) => pedir(`/api/v1/comunidad/publicaciones/${encodeURIComponent(id)}`, json('PUT', lugar === undefined ? { texto } : { texto, lugar })),
  eliminarPublicacion: id => pedir(`/api/v1/comunidad/publicaciones/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  eliminarComentario: id => pedir(`/api/v1/comunidad/comentarios/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  reportarComentario: (id, motivo, detalle) => pedir(`/api/v1/comunidad/comentarios/${encodeURIComponent(id)}/reportes`, json('POST', { motivo, detalle: detalle || undefined })),
  guardar: (id, activo) => pedir(`/api/v1/comunidad/guardados/${encodeURIComponent(id)}`, json('PUT', { activo })),
  motivosReporte: () => pedir('/api/v1/comunidad/motivos-reporte'),
  reportar: (id, motivo, detalle) => pedir(`/api/v1/comunidad/publicaciones/${encodeURIComponent(id)}/reportes`, json('POST', { motivo, detalle })),
  miComunidad: () => pedir('/api/v1/comunidad/yo'),
  eventos: () => pedir('/api/v1/eventos'),
  suscribir: (id, activa) => pedir(`/api/v1/eventos/${encodeURIComponent(id)}/suscripcion`, json('PUT', { activa })),
  // `idioma` (es, en, zh, pt, qu): el asistente responde en el idioma de la interfaz.
  // `extra` opcional: { dias, intereses } cuando Willaq Uma ya preguntó el plan de viaje (claves, no texto).
  preguntar: (texto, extra) => pedir('/api/v1/asistente/mensajes', json('POST', { texto, idioma: idioma(), ...(extra || {}) })),
  presentacionWillaq: () => pedir(`/api/v1/asistente/presentacion?idioma=${encodeURIComponent(idioma())}`),
  aceptarViaje: plan => pedir('/api/v1/recomendaciones/viajes', json('POST', { plan })),
  misViajes: () => pedir('/api/v1/recomendaciones/viajes'),
  eliminarViaje: id => pedir(`/api/v1/recomendaciones/viajes/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  destacados: () => pedir('/api/v1/comunidad/destacados'),
  anuncios: () => pedir('/api/v1/publicidad/anuncios'),
  rubros: () => pedir('/api/v1/publicidad/rubros'),
  planes: rubro => pedir('/api/v1/publicidad/planes' + (rubro ? `?rubro=${encodeURIComponent(rubro)}` : '')),
  solicitarPromocion: datos => pedir('/api/v1/publicidad/solicitudes', json('POST', datos)),
  directorio: rubro => pedir('/api/v1/publicidad/directorio' + (rubro ? `?rubro=${encodeURIComponent(rubro)}` : '')),
  misSolicitudes: () => pedir('/api/v1/publicidad/mis-solicitudes'),
  cambioPlan: (id, plan_id) => pedir(`/api/v1/publicidad/mis-solicitudes/${encodeURIComponent(id)}/cambio-plan`, json('POST', { plan_id })),
  reportarPago: (id, operacion) => pedir(`/api/v1/publicidad/mis-solicitudes/${encodeURIComponent(id)}/pago-reportado`, json('POST', { operacion })),
  subirCarta: archivo => { const f = new FormData(); f.append('archivo', archivo); return pedir('/api/v1/publicidad/cartas', { method: 'POST', body: f }); },
  // Acreditación del guía de turismo (carné o credencial): archivo privado, solo lo ven el dueño y administración.
  subirAcreditacion: archivo => { const f = new FormData(); f.append('archivo', archivo); return pedir('/api/v1/publicidad/acreditaciones', { method: 'POST', body: f }); },
  // Lugares que propone un guía acreditado (arqueología o naturaleza).
  subirFotoPropuesta: archivo => { const f = new FormData(); f.append('foto', archivo); return pedir('/api/v1/catalogo/lugares/propuestos/fotos', { method: 'POST', body: f }); },
  proponerLugar: datos => pedir('/api/v1/catalogo/lugares/propuestos', json('POST', datos)),
  misPropuestas: () => pedir('/api/v1/catalogo/mis-propuestas', { cache: 'no-store' }),
  cambiarDatosNegocio: (id, datos) => pedir(`/api/v1/publicidad/mis-solicitudes/${encodeURIComponent(id)}/datos`, json('PUT', datos)),
  darDeBajaNegocio: id => pedir(`/api/v1/publicidad/mis-solicitudes/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  cambiarCarta: (id, carta_archivo) => pedir(`/api/v1/publicidad/mis-solicitudes/${encodeURIComponent(id)}/carta`, json('PUT', { carta_archivo })),
  calificar: (id, estrellas, comentario) => pedir(`/api/v1/publicidad/negocios/${encodeURIComponent(id)}/calificacion`, json('PUT', comentario ? { estrellas, comentario } : { estrellas })),
  resenas: id => pedir(`/api/v1/publicidad/negocios/${encodeURIComponent(id)}/resenas`, { cache: 'no-store' }),
  cambiarFicha: (id, ficha, fotos, enlace) => pedir(`/api/v1/publicidad/mis-solicitudes/${encodeURIComponent(id)}/ficha`, json('PUT', { ficha, fotos, enlace })),
  quitarCalificacion: id => pedir(`/api/v1/publicidad/negocios/${encodeURIComponent(id)}/calificacion`, { method: 'DELETE' }),
  pagarSolicitud: id => pedir(`/api/v1/publicidad/mis-solicitudes/${encodeURIComponent(id)}/pago`, json('POST', {})),
  estadoPago: id => pedir(`/api/v1/publicidad/pagos/${encodeURIComponent(id)}`),
  notificaciones: () => pedir('/api/v1/notificaciones'),
  marcarAvisoLeido: id => pedir(`/api/v1/notificaciones/${encodeURIComponent(id)}/leida`, { method: 'PUT' }),
  marcarAvisosLeidos: () => pedir('/api/v1/notificaciones/leidas', { method: 'PUT' }),
  subirFotoNegocio: archivo => { const f = new FormData(); f.append('foto', archivo); return pedir('/api/v1/publicidad/fotos', { method: 'POST', body: f }); },
  admin: {
    resumen: () => pedir('/api/v1/admin/resumen'),
    moderacion: () => pedir('/api/v1/admin/moderacion'),
    decidir: (tipo, id, aprobar) => pedir(`/api/v1/admin/moderacion/${tipo}/${encodeURIComponent(id)}`, json('POST', { aprobar })),
    cuentas: () => pedir('/api/v1/admin/cuentas'),
    identidad: id => pedir(`/api/v1/admin/cuentas/${encodeURIComponent(id)}/identidad`, SIN_CACHE),
    quitarAlias: id => pedir(`/api/v1/admin/cuentas/${encodeURIComponent(id)}/alias`, { method: 'DELETE' }),
    suspensionMasiva: (ids, motivo) => pedir('/api/v1/admin/cuentas/suspension-masiva', json('POST', { ids, motivo })),
    lugares: () => pedir('/api/v1/catalogo/admin/lugares', SIN_CACHE),
    crearLugar: datos => pedir('/api/v1/catalogo/admin/lugares', json('POST', datos)),
    editarLugar: (slug, datos) => pedir(`/api/v1/catalogo/admin/lugares/${encodeURIComponent(slug)}`, json('PUT', datos)),
    estadoLugar: (slug, publicado) => pedir(`/api/v1/catalogo/admin/lugares/${encodeURIComponent(slug)}/estado`, json('POST', { publicado })),
    eliminarLugar: slug => pedir(`/api/v1/catalogo/admin/lugares/${encodeURIComponent(slug)}`, { method: 'DELETE' }),
    quitarDemostracion: () => pedir('/api/v1/catalogo/admin/demostracion', { method: 'DELETE' }),
    crearTerminal: datos => pedir('/api/v1/catalogo/admin/terminales', json('POST', datos)),
    editarTerminal: (id, datos) => pedir(`/api/v1/catalogo/admin/terminales/${encodeURIComponent(id)}`, json('PUT', datos)),
    eliminarTerminal: id => pedir(`/api/v1/catalogo/admin/terminales/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    musica: () => pedir('/api/v1/catalogo/musica', SIN_CACHE),
    // Audio o video tal cual (sin pasar por imagen.js): el servidor valida el formato por su contenido.
    subirMusica: archivo => { const f = new FormData(); f.append('archivo', archivo); return pedir('/api/v1/catalogo/admin/musica', { method: 'POST', body: f }); },
    quitarMusica: () => pedir('/api/v1/catalogo/admin/musica', { method: 'DELETE' }),
    sonidoAviso: () => pedir('/api/v1/catalogo/sonido-aviso', SIN_CACHE),
    subirSonidoAviso: archivo => { const f = new FormData(); f.append('archivo', archivo); return pedir('/api/v1/catalogo/admin/sonido-aviso', { method: 'POST', body: f }); },
    quitarSonidoAviso: () => pedir('/api/v1/catalogo/admin/sonido-aviso', { method: 'DELETE' }),
    subirFotoLugar: archivo => { const f = new FormData(); f.append('foto', archivo); return pedir('/api/v1/catalogo/admin/fotos', { method: 'POST', body: f }); },
    eventos: () => pedir('/api/v1/eventos/admin', SIN_CACHE),
    crearEvento: datos => pedir('/api/v1/eventos/admin', json('POST', datos)),
    editarEvento: (id, datos) => pedir(`/api/v1/eventos/admin/${encodeURIComponent(id)}`, json('PUT', datos)),
    eliminarEvento: id => pedir(`/api/v1/eventos/admin/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    reportes: () => pedir('/api/v1/admin/reportes'),
    resolverReporte: (id, datos) => pedir(`/api/v1/admin/reportes/${encodeURIComponent(id)}`, json('POST', datos)),
    contenido: () => pedir('/api/v1/admin/contenido'),
    quitarFoto: id => pedir(`/api/v1/admin/publicaciones/${encodeURIComponent(id)}/quitar-foto`, { method: 'POST' }),
    retirar: id => pedir(`/api/v1/admin/publicaciones/${encodeURIComponent(id)}/retirar`, { method: 'POST' }),
    suspension: (id, suspender, motivo) => pedir(`/api/v1/admin/cuentas/${encodeURIComponent(id)}/suspension`, json('POST', { suspender, motivo })),
    solicitudes: () => pedir('/api/v1/publicidad/admin/solicitudes'),
    // `identidad` (solo administración): { carne, ruc, nombre_completo }.
    fichaGuia: (id, ficha, fotos, enlace, identidad = {}) => pedir(`/api/v1/publicidad/admin/solicitudes/${encodeURIComponent(id)}/ficha`, json('PUT', { ficha, fotos, enlace, ...identidad })),
    rechazarLugar: (slug, motivo) => pedir(`/api/v1/catalogo/admin/lugares/${encodeURIComponent(slug)}/rechazar`, json('POST', { motivo })),
    resenasGuia: negocio => pedir(`/api/v1/publicidad/admin/negocios/${encodeURIComponent(negocio)}/resenas`, { cache: 'no-store' }),
    quitarResena: (negocio, usuario) => pedir(`/api/v1/publicidad/admin/negocios/${encodeURIComponent(negocio)}/resenas/${encodeURIComponent(usuario)}`, { method: 'DELETE' }),
    crearPlan: datos => pedir('/api/v1/publicidad/admin/planes', json('POST', datos)),
    activarPlan: (id, activo) => pedir(`/api/v1/publicidad/admin/planes/${encodeURIComponent(id)}`, json('PUT', { activo })),
    editarPlan: (id, datos) => pedir(`/api/v1/publicidad/admin/planes/${encodeURIComponent(id)}`, json('PUT', datos)),
    requisito: (id, requisito, cumple) => pedir(`/api/v1/publicidad/admin/solicitudes/${encodeURIComponent(id)}/requisitos`, json('PUT', { requisito, cumple })),
    pago: (id, referencia, monto, moneda) => pedir(`/api/v1/publicidad/admin/solicitudes/${encodeURIComponent(id)}/pago`, json('POST', monto ? { referencia, monto, ...(moneda ? { moneda } : {}) } : { referencia })),
    rechazarReporte: (id, motivo) => pedir(`/api/v1/publicidad/admin/solicitudes/${encodeURIComponent(id)}/pago-reportado/rechazo`, json('POST', { motivo: motivo || '' })),
    vencimientos: () => pedir('/api/v1/publicidad/admin/vencimientos', { method: 'POST' }),
    decisionSolicitud: (id, aprobar, motivo) => pedir(`/api/v1/publicidad/admin/solicitudes/${encodeURIComponent(id)}/decision`, json('POST', { aprobar, motivo })),
  },
};
