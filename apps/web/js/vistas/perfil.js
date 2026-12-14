import { iniciarCambioDeClave } from '../acceso.js';
import { api } from '../api.js';
import { avatar, error, foto, insigniaConfianza, postViajero, vacio } from '../componentes.js';
import { confirmar } from '../confirmar.js';
import { avisar, el, icono, vaciar } from '../dom.js';
import { actualizarUsuario, estado, pedirAcceso } from '../estado.js';
import { nombreRubro, precioPlan } from '../util.js';
import { formularioNegocio, galeria, resumenSuscripcion, ventanaCambioPlan } from './negocio.js';
import { gestionCarta } from '../negocio-extra.js';
import { gestionNegocio } from '../negocio-editar.js';
import { cambiarSonido, cambiarSonidoAviso, cambiarVibracion, sonar, sonarChaski, sonidoActivo, sonidoAvisoActivo, vibracionActiva, vibrarAviso, EVENTO_PREFERENCIAS } from '../sonido.js';
import { soportaVibracion } from '../avisos-dispositivo.js';
import { abrirGuia } from '../guia.js';
import { borrarIntereses, tieneIntereses } from '../preferencias.js';
import { PERSONAS, dataUrlABlob, dibujoPersona, fotoAntigua, guardarAvatar, leerAvatar, reducirFoto, tieneFotoSubida } from '../avatarlocal.js';
import { TIPOS } from '../util.js';
import { t } from '../i18n.js';
import { botonPagar, verificarRetorno } from '../pagoui.js';

function miViaje(viajes, recargar) {
  if (!viajes.length) {
    return vacio(t('perfil.sin_plan'), t('perfil.sin_plan_texto'),
      el('button', { class: 'boton boton-secundario', type: 'button',
        onclick: () => document.dispatchEvent(new CustomEvent('willaq:plan')) }, t('perfil.pedir_plan')));
  }
  return viajes.map(v => el('article', { class: 'tarjeta plan-viaje plan-guardado' },
    el('div', { class: 'admin-cabecera' }, el('h3', { class: 'crece' }, v.titulo),
      el('button', { class: 'boton boton-texto', type: 'button', onclick: async () => {
        if (!(await confirmar({ titulo: t('perfil.quitar_plan'), mensaje: t('perfil.quitar_plan_msg'), aceptar: t('perfil.quitar'), peligro: true }))) return;
        try { await api.eliminarViaje(v.id); avisar(t('perfil.plan_quitado')); recargar(); } catch (e) { avisar(e.message); }
      } }, t('perfil.quitar'))),
    el('ol', {}, v.dias.map(d => el('li', {}, el('strong', {}, `${t('dia.n', { n: d.numero })} · ${d.titulo}`),
      d.lugares.length ? el('ul', {}, d.lugares.map(l => el('li', {}, el('a', { href: `#/lugar/${l.slug}` }, l.nombre), ` — ${l.resumen}`))) : el('p', {}, t('willaq.dia_libre')))))));
}

function miNegocio(solicitudes, rubros, planes, niveles, recargar, planesGuia = []) {
  const estados = { pendiente: t('negocio.est_pendiente'), aprobada: t('negocio.est_aprobada'), rechazada: t('negocio.est_rechazada') };
  return [
    solicitudes.map(s => el('article', { class: 'tarjeta admin-fila' },
      el('div', { class: 'admin-cabecera' }, icono('tienda'), el('div', { class: 'crece' }, el('strong', {}, s.negocio), el('span', {}, nombreRubro(s.rubro, s.rubro_nombre))),
        el('span', { class: `etiqueta-estado ${s.estado === 'pendiente' ? 'revision' : s.estado === 'rechazada' ? 'demo' : ''}` }, estados[s.estado])),
      galeria(s.fotos, s.negocio),
      el('p', { class: 'nota' }, t('negocio.plan_precio', { plan: s.plan.nombre, precio: precioPlan(s.plan) }),
        s.pago === 'pendiente' && s.estado === 'pendiente' ? ` · ${t('negocio.pago_pendiente')}` : ''),
      s.pago === 'pendiente' && s.estado === 'pendiente' ? el('div', { class: 'post-pie' }, botonPagar(s, s.plan, recargar)) : null,
      s.motivo ? el('p', { class: 'nota' }, t('negocio.motivo', { motivo: s.motivo })) : null,
      resumenSuscripcion(s, recargar),
      gestionCarta(s, niveles, recargar),
      gestionNegocio(s, niveles, recargar),
      s.estado === 'aprobada' ? el('div', { class: 'post-pie' }, el('button', { class: 'boton boton-borde', type: 'button',
        onclick: () => ventanaCambioPlan(s, (s.rubro === 'guia' ? planesGuia : planes).filter(p => p.activo !== false), niveles, recargar) }, icono('estrella'), t('negocio.cambiar_plan'))) : null)),
    formularioNegocio(rubros, planes, niveles, recargar),
  ];
}

let migracionOfrecida = false;
async function migrarFotoAntigua(u, cambiarFoto) {
  const antigua = fotoAntigua(u.id);
  if (!antigua) return;
  if (tieneFotoSubida(estado.usuario)) { guardarAvatar(u.id, null); return; }   // la cuenta ya tiene foto: la del navegador sobra
  if (migracionOfrecida) return;
  migracionOfrecida = true;
  if (!(await confirmar({ titulo: t('perfil.migrar_titulo'), mensaje: t('perfil.migrar_msg'), aceptar: t('perfil.migrar_ok') }))) return;
  await cambiarFoto(async () => { await api.subirFotoPerfil(dataUrlABlob(antigua)); guardarAvatar(u.id, null); }, t('perfil.foto_en_cuenta'));
}

// Nombre público (seudónimo): así te ven los demás; administración conoce siempre tu nombre real. El servidor valida y limita los cambios.
function nombrePublico(u) {
  const campo = el('input', { id: 'perfil-alias', name: 'alias', type: 'text', maxlength: 30, autocomplete: 'off', placeholder: t('perfil.alias_ph'),
    value: u.alias || '', 'aria-describedby': 'perfil-alias-ayuda' });
  const errorCampo = el('p', { class: 'error', role: 'alert', hidden: true });
  const mostrarError = texto => { errorCampo.textContent = texto || ''; errorCampo.hidden = !texto; };
  const guardar = el('button', { class: 'boton boton-secundario', type: 'submit' }, t('btn.guardar_cambios'));
  const usarReal = el('button', { class: 'boton boton-texto', type: 'button', hidden: !(u.alias || u.neutro) || null }, t('perfil.alias_usar_real'));
  const aplicar = async (alias, exito) => {
    guardar.disabled = usarReal.disabled = true;
    mostrarError('');
    try {
      await api.cambiarAlias(alias);
      await actualizarUsuario();
      campo.value = u.alias || '';
      usarReal.hidden = !(u.alias || u.neutro);
      avisar(exito);
    } catch (e) { mostrarError(e.message); }
    finally { guardar.disabled = usarReal.disabled = false; }
  };
  const form = el('form', { class: 'tarjeta form-plan', novalidate: true },
    el('h3', { class: 'titulo-bloque' }, t('perfil.alias_titulo')),
    el('p', { class: 'nota', id: 'perfil-alias-ayuda' }, t('perfil.alias_nota')),
    el('label', { for: 'perfil-alias' }, t('perfil.alias_etiqueta')), campo,
    el('p', { class: 'nota' }, t('perfil.alias_ayuda')),
    u.nombre_real ? el('p', { class: 'nota' }, t('perfil.alias_real_visible', { nombre: u.nombre_real })) : null,
    errorCampo,
    el('div', { class: 'post-pie' }, guardar, usarReal));
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const alias = campo.value.trim().replace(/\s{2,}/g, ' ');
    if (!alias) { mostrarError(t('perfil.alias_vacio')); return; }
    if (alias === (u.alias || '')) { mostrarError(t('perfil.alias_igual')); return; }
    if (!(await confirmar({ titulo: t('perfil.alias_confirmar_titulo'), mensaje: t('perfil.alias_confirmar_msg', { alias }), aceptar: t('btn.guardar_cambios') }))) return;
    await aplicar(alias, t('perfil.alias_guardado'));
  });
  usarReal.addEventListener('click', async () => {
    if (!(await confirmar({ titulo: t('perfil.alias_real_titulo'), mensaje: t('perfil.alias_real_msg', { nombre: u.nombre_real || u.nombre }), aceptar: t('btn.guardar_cambios') }))) return;
    await aplicar(null, t('perfil.alias_real_ok'));
  });
  return form;
}

function miCuenta(u) {
  const vista = el('div', { class: 'avatar-vista' }, avatar(u, 'avatar avatar-grande'));
  const repintar = () => vaciar(vista, avatar(u, 'avatar avatar-grande'));
  // La foto vive en el servidor: se ve igual en cualquier dispositivo y para los demás viajeros.
  const cambiarFoto = async (accion, exito) => {
    try { await accion(); await actualizarUsuario(); repintar(); avisar(exito); }
    catch (e) { avisar(e.message || t('perfil.foto_error')); }
  };
  const iconos = el('div', { class: 'avatar-iconos', role: 'group', 'aria-label': t('perfil.elige_personaje') }, PERSONAS.map(([id, nombre]) =>
    el('button', { class: 'icono-opcion persona-opcion', type: 'button', 'aria-label': t('perfil.personaje_n', { n: PERSONAS.findIndex(x => x[0] === id) + 1 }),
      onclick: async () => {
        const conFoto = tieneFotoSubida(estado.usuario);
        if (!(await confirmar({ titulo: t('perfil.cambiar_foto_titulo'), mensaje: conFoto ? t('perfil.personaje_quita') : t('perfil.personaje_usa'), aceptar: t('btn.guardar_cambios') }))) return;
        await cambiarFoto(async () => { if (conFoto) await api.quitarFotoPerfil(); guardarAvatar(u.id, { tipo: 'persona', persona: id }); }, t('perfil.foto_actualizada'));
      } },
      dibujoPersona(id))));
  const archivo = el('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp', hidden: true });
  archivo.addEventListener('change', async () => {
    const elegida = archivo.files[0];
    archivo.value = '';
    if (!elegida) return;
    if (!(await confirmar({ titulo: t('perfil.cambiar_foto_titulo'), mensaje: t('perfil.foto_msg'), aceptar: t('btn.guardar_cambios') }))) return;
    await cambiarFoto(async () => { await api.subirFotoPerfil(await reducirFoto(elegida)); guardarAvatar(u.id, null); }, t('perfil.foto_actualizada'));
  });
  // Foto que una versión anterior dejó solo en este navegador: se ofrece pasarla a la cuenta (una vez por visita).
  migrarFotoAntigua(u, cambiarFoto);
  // La clave nueva se confirma con un código de 6 dígitos enviado al correo de la cuenta.
  const nota = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' },
    u.correo ? t('perfil.codigo_a', { correo: u.correo }) : t('perfil.sin_correo'));
  const enviarCodigo = el('button', { class: 'boton boton-secundario', type: 'submit', disabled: !u.correo || null }, t('perfil.enviar_codigo'));
  const form = el('form', { class: 'tarjeta form-plan', novalidate: true },
    el('h3', { class: 'titulo-bloque' }, t('perfil.cambiar_clave')), nota, enviarCodigo);
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    enviarCodigo.disabled = true;
    nota.textContent = t('perfil.enviando_codigo');
    try { await iniciarCambioDeClave(u.correo); nota.textContent = t('perfil.codigo_enviado', { correo: u.correo }); }
    catch (e) { nota.textContent = e.message; }
    finally { enviarCodigo.disabled = false; }
  });
  const casillaSonido = el('input', { type: 'checkbox', checked: sonidoActivo() || null });
  casillaSonido.addEventListener('change', async () => {
    const activo = casillaSonido.checked;
    if (!(await confirmar({ titulo: t('perfil.sonido_titulo'), mensaje: activo ? t('perfil.sonido_on') : t('perfil.sonido_off'), aceptar: t('btn.guardar_cambios') }))) { casillaSonido.checked = !activo; return; }
    cambiarSonido(activo);
    if (activo) sonar(2);
    avisar(activo ? t('perfil.sonido_activado') : t('perfil.sonido_apagado'));
  });
  // Avisos de Chaski (campana): el sonido lo elige administración; aquí cada persona solo lo silencia o apaga la vibración.
  const interruptor = (activo, titulo, on, off, guardar, avisoOn, avisoOff, extra) => {
    const c = el('input', { type: 'checkbox', checked: activo() || null });
    c.addEventListener('change', async () => {
      const v = c.checked;
      if (!(await confirmar({ titulo, mensaje: v ? on : off, aceptar: t('btn.guardar_cambios') }))) { c.checked = !v; return; }
      guardar(v);
      if (v && extra) extra();
      avisar(v ? avisoOn : avisoOff);
    });
    // Si la campana cambia la preferencia, la casilla la sigue (y deja de escuchar cuando la vista ya no está).
    const sincronizar = () => { if (!c.isConnected) { document.removeEventListener(EVENTO_PREFERENCIAS, sincronizar); return; } c.checked = activo(); };
    document.addEventListener(EVENTO_PREFERENCIAS, sincronizar);
    return c;
  };
  const casillaAviso = interruptor(sonidoAvisoActivo, t('perfil.aviso_titulo'), t('perfil.aviso_on'), t('perfil.aviso_off'), cambiarSonidoAviso,
    t('perfil.sonido_activado'), t('perfil.sonido_apagado'), () => sonarChaski(t('notif.voz'), { forzar: true }));
  const casillaVibracion = interruptor(vibracionActiva, t('perfil.vibracion_titulo'), t('perfil.vibracion_on'), t('perfil.vibracion_off'), cambiarVibracion,
    t('perfil.vibracion_activada'), t('perfil.vibracion_apagada'), () => vibrarAviso({ forzar: true }));
  const preferencias = el('section', { class: 'tarjeta form-plan' },
    el('h3', { class: 'titulo-bloque' }, t('perfil.preferencias')),
    el('label', { class: 'casilla' }, casillaSonido, t('perfil.sonido_etiqueta')),
    el('p', { class: 'nota' }, t('perfil.sonido_nota')),
    el('label', { class: 'casilla' }, casillaAviso, t('perfil.aviso_etiqueta')),
    el('label', { class: 'casilla' }, casillaVibracion, t('perfil.vibracion_etiqueta')),
    el('p', { class: 'nota' }, soportaVibracion() ? t('perfil.avisos_nota') : t('perfil.vibracion_no_soportada')),
    el('button', { class: 'boton boton-borde', type: 'button', onclick: () => { sonarChaski(t('notif.voz'), { forzar: true }); vibrarAviso({ forzar: true }); } }, icono('campana'), t('perfil.sonido_probar')),
    el('button', { class: 'boton boton-borde', type: 'button', onclick: () => abrirGuia(u) }, icono('explorar'), t('perfil.ver_guia')),
    el('p', { class: 'nota' }, t('perfil.intereses_nota')),
    el('button', { class: 'boton boton-texto', type: 'button', onclick: async () => {
      if (!tieneIntereses()) { avisar(t('perfil.sin_intereses')); return; }
      if (!(await confirmar({ titulo: t('perfil.borrar_intereses'), mensaje: t('perfil.borrar_intereses_msg'), aceptar: t('perfil.borrar'), peligro: true }))) return;
      borrarIntereses(); avisar(t('perfil.intereses_borrados'));
    } }, t('perfil.borrar_intereses')));
  return el('div', {},
    nombrePublico(u),
    preferencias,
    el('section', { class: 'tarjeta form-plan' },
      el('h3', { class: 'titulo-bloque' }, t('perfil.mi_foto')), vista,
      el('p', { class: 'nota' }, t('perfil.mi_foto_nota')),
      iconos,
      el('div', { class: 'post-pie' },
        el('button', { class: 'boton boton-borde', type: 'button', onclick: () => archivo.click() }, icono('foto'), t('perfil.subir_foto')), archivo,
        el('button', { class: 'boton boton-texto', type: 'button', onclick: async () => {
          if (!tieneFotoSubida(estado.usuario) && !leerAvatar(u.id)) { avisar(t('perfil.sin_foto')); return; }
          if (!(await confirmar({ titulo: t('perfil.quitar_foto'), mensaje: t('perfil.quitar_foto_msg'), aceptar: t('perfil.quitar'), peligro: true }))) return;
          await cambiarFoto(async () => { if (tieneFotoSubida(estado.usuario)) await api.quitarFotoPerfil(); guardarAvatar(u.id, null); }, t('perfil.volviste'));
        } }, t('perfil.quitar')))),
    form);
}

function rejillaLugares(items) {
  return el('div', { class: 'rejilla' }, items.map(l => el('a', { class: 'celda', href: `#/lugar/${l.slug}` },
    foto(l.portada, l.tipo, { alt: '', ancho: 480 }), el('span', { class: 'celda-texto' }, el('strong', {}, l.nombre)))));
}

// Las recargas de «Mi espacio» (p. ej. al cerrar la ventana de un negocio) terminan tarde; si ya se abrió otra vista, no deben repintarla.
const sigueEnMiEspacio = () => location.hash.startsWith('#/mi-espacio');

export async function render(vista, ruta, ctx) {
  if (!estado.usuario) {
    vaciar(vista, el('section', {}, el('h1', { class: 'titulo-vista' }, t('perfil.mi_espacio')),
      vacio(t('perfil.tu_espacio'), t('perfil.tu_espacio_texto'),
        el('button', { class: 'boton boton-principal', type: 'button', onclick: () => pedirAcceso() }, t('btn.iniciar_sesion')))));
    return;
  }
  vaciar(vista, el('p', { class: 'cargando' }, t('perfil.cargando')));
  let mio, favoritos, viajes, solicitudes, rubros, planes, planesGuia = [];
  try {
    [mio, favoritos, viajes, solicitudes, rubros, planes] = await Promise.all([api.miComunidad(), api.favoritos(),
      api.misViajes(), api.misSolicitudes(), api.rubros(), api.planes()]);
    if (solicitudes.items.some(s => s.rubro === 'guia')) planesGuia = (await api.planes('guia')).planes;   // los planes de guía solo para sus solicitudes
  }
  catch (e) { if (sigueEnMiEspacio()) vaciar(vista, error(e.message, () => render(vista, ruta, ctx))); return; }
  if (!sigueEnMiEspacio()) return;   // la persona ya cambió de pantalla mientras cargaba: no pisar la vista nueva

  const u = estado.usuario;
  const panel = el('div', { role: 'tabpanel' });
  // «Mi negocio» solo aparece si ya hay alguna solicitud (en cualquier estado) o si la persona llega a propósito para registrar uno
  // (botón «Registrar mi negocio» de Servicios, que enlaza con ?pestana=negocio); si no, se cae en la primera pestaña.
  const pestanaPedida = ruta.filtros && ruta.filtros.pestana;
  const conNegocio = solicitudes.items.length > 0 || pestanaPedida === 'negocio';
  const pestanas = [
    [t('perfil.publicaciones'), () => mio.publicaciones.length
      ? el('div', { class: 'muro' }, mio.publicaciones.map(p => postViajero(p, { alComentar: ctx.abrirComentarios, alReportar: ctx.abrirReporte, lugares: ctx.lugares })))
      : vacio(t('perfil.no_publicas'), t('perfil.no_publicas_texto'),
          el('button', { class: 'boton boton-principal', type: 'button', onclick: () => document.dispatchEvent(new CustomEvent('ly:crear')) }, t('crear.titulo')))],
    [t('perfil.guardados'), () => mio.guardadas.length
      ? el('div', { class: 'muro' }, mio.guardadas.map(p => postViajero(p, { alComentar: ctx.abrirComentarios, alReportar: ctx.abrirReporte, lugares: ctx.lugares })))
      : vacio(t('perfil.nada_guardado'), t('perfil.nada_guardado_texto'))],
    [t('perfil.mis_lugares'), () => favoritos.items.length ? rejillaLugares(favoritos.items)
      : vacio(t('perfil.sin_lugares'), t('perfil.sin_lugares_texto'), el('a', { class: 'boton boton-secundario', href: '#/explorar' }, t('nav.explorar')))],
    [t('perfil.mi_viaje'), () => miViaje(viajes.items, () => render(vista, { ...ruta, filtros: { pestana: 'viaje' } }, ctx))],
    [t('perfil.mi_cuenta'), () => miCuenta(u)],
    ...(conNegocio ? [[t('perfil.mi_negocio'), () => miNegocio(solicitudes.items, rubros.rubros, planes.planes, planes.niveles, () => render(vista, { ...ruta, filtros: { pestana: 'negocio' } }, ctx), planesGuia)]] : []),
  ];
  const barra = el('div', { class: 'pestanas', role: 'tablist' });
  const elegir = i => {
    [...barra.children].forEach((b, j) => b.setAttribute('aria-selected', String(i === j)));
    vaciar(panel, pestanas[i][1]());
  };
  pestanas.forEach(([nombre], i) => barra.append(el('button', { type: 'button', role: 'tab', onclick: () => elegir(i) }, nombre)));

  vaciar(vista, el('section', {},
    el('header', { class: 'perfil-cabecera' }, avatar(u),
      el('div', {}, el('h1', {}, u.nombre), insigniaConfianza(mio.reputacion),
        el('ul', { class: 'perfil-numeros' },
          el('li', {}, el('b', {}, mio.publicaciones.length), el('span', {}, t('perfil.n_publicaciones'))),
          el('li', {}, el('b', {}, mio.guardadas.length), el('span', {}, t('perfil.n_guardados'))),
          el('li', {}, el('b', {}, favoritos.items.length), el('span', {}, t('perfil.n_lugares'))),
          el('li', {}, el('b', {}, mio.reputacion ? mio.reputacion.likes : 0), el('span', {}, t('perfil.n_likes')))))),
    el('br'), barra, panel));
  const cab = vista.querySelector('.perfil-cabecera');
  document.addEventListener('ly:avatar', () => {
    if (!cab.isConnected) return;
    cab.firstElementChild.replaceWith(avatar(u));
    cab.querySelector('h1').textContent = u.nombre;   // el seudónimo nuevo se ve al instante
  });
  const inicial = { viaje: 3, cuenta: 4, negocio: 5 }[pestanaPedida];
  elegir(inicial < pestanas.length ? inicial : 0);
  if (ruta.filtros && ruta.filtros.pago) verificarRetorno(ruta.filtros.pago, vista.firstElementChild, () => render(vista, { ...ruta, filtros: { pestana: 'negocio' } }, ctx));
}
