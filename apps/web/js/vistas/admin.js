// Panel de administración: moderación, cuentas falsas, negocios verificados y planes.
// La web solo muestra el panel; cada acción la vuelve a validar el servidor (rol admin).
import { api } from '../api.js';
import { avatar, carruselNegocio, error, foto, iconoTipo, vacio } from '../componentes.js';
import { confirmar, pedirTexto } from '../confirmar.js';
import { avisar, el, icono, vaciar } from '../dom.js';
import { estado } from '../estado.js';
import { MAX_DIAS_PROGRAMA, TIPOS, diasConTextoFuera, diasEntre, etiquetaDia, hrefSeguro, precioPlan, precioSoles, programaParaEnviar, rangoFechas, sincronizarPrograma, tiempoRelativo } from '../util.js';
import { mensajePreparando, prepararParaSubir } from '../imagen.js';
import { fechaHoraLima, idioma, t } from '../i18n.js';
import { extrasNegocio, resumenSuscripcion } from './negocio.js';
import { linkIzipayValido, tamanoLegible } from '../negocio-logica.js';
import { selectorUbicacion } from './mapa.js';
import { musicaAdmin } from './admin-musica.js';
import { ventanaEditarFicha } from '../guia-ficha.js';

const PESTANAS = ['lugares', 'terminales', 'eventos', 'moderacion', 'reportes', 'contenido', 'cuentas', 'negocios', 'guias', 'planes', 'musica'];

function cifra(n, texto) {
  return el('li', {}, el('b', {}, n), el('span', {}, texto));
}

async function moderacion(panel) {
  const { publicaciones, comentarios } = await api.admin.moderacion();
  const fila = (tipo, x, contenido) => {
    const acciones = el('div', { class: 'post-pie' });
    for (const [aprobar, texto, clase] of [[true, t('adm.aprobar'), 'boton-secundario'], [false, t('adm.rechazar'), 'boton-borde']]) {
      acciones.append(el('button', { class: `boton ${clase}`, type: 'button', onclick: async ev => {
        if (!(await confirmar({ titulo: aprobar ? t('adm.aprobar') : t('adm.rechazar'), mensaje: aprobar ? t('adm.aprobar_msg') : t('adm.rechazar_msg'), aceptar: aprobar ? t('adm.aprobar') : t('adm.rechazar'), peligro: !aprobar }))) return;
        ev.target.disabled = true;
        try { await api.admin.decidir(tipo, x.id, aprobar); avisar(aprobar ? t('adm.aprobado') : t('adm.rechazado')); ev.target.closest('.admin-fila').remove(); }
        catch (e) { ev.target.disabled = false; avisar(e.message); }
      } }, texto));
    }
    return el('article', { class: 'admin-fila tarjeta' },
      el('div', { class: 'cuenta-fila' }, avatar(x.autor), el('div', {}, el('strong', {}, x.autor.nombre),
        el('span', {}, `${tipo === 'publicacion' ? t('adm.publicacion') : t('adm.comentario')} · ${tiempoRelativo(x.creado_en)}`))),
      contenido, acciones);
  };
  vaciar(panel,
    el('h2', { class: 'titulo-bloque' }, t('adm.pubs_revisar', { n: publicaciones.length })),
    publicaciones.length ? publicaciones.map(p => fila('publicacion', p,
      [p.foto_url ? el('img', { class: 'admin-foto', src: p.foto_url, alt: t('adm.foto_enviada') }) : null, el('p', {}, p.texto || t('adm.solo_foto'))]))
      : vacio(t('adm.nada_pendiente'), t('adm.pubs_ok')),
    el('h2', { class: 'titulo-bloque' }, t('adm.coms_revisar', { n: comentarios.length })),
    comentarios.length ? comentarios.map(c => fila('comentario', c, el('p', {}, c.texto)))
      : vacio(t('adm.nada_pendiente'), t('adm.coms_ok')));
}

// ---------------------------------------------------------------- Lugares del catálogo
function campo(id, etiqueta, control, ayuda) {
  return el('div', { class: 'campo' }, el('label', { class: 'etiqueta', for: id }, etiqueta), control,
    ayuda ? el('p', { class: 'nota' }, ayuda) : null);
}

let fotoSec = 0;
// Cada foto es una tarjeta: imagen grande, acciones claras y campos con su nombre a la vista.
// El enlace de una foto de otra web va aparte, en «Foto de otra web», para no confundir.
function filaFoto(f = {}, n) {
  const id = `foto-${++fotoSec}`;
  const url = el('input', { id: `${id}-url`, name: 'foto_url', type: 'text', placeholder: 'https://…', value: f.url || '' });
  const estadoSubida = el('p', { class: 'nota foto-estado', role: 'status' });
  const archivo = el('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp,image/heic,image/heif', hidden: true, 'aria-label': t('adm.elegir_foto_n', { n }) });
  const previa = el('img', { class: 'foto-tarjeta-img', alt: t('adm.foto_n', { n }), hidden: !f.url || null, src: f.url || '' });
  const vacia = el('div', { class: 'foto-tarjeta-vacia', hidden: Boolean(f.url) || null }, icono('foto'), el('span', {}, t('adm.sin_foto')));
  const subir = el('button', { class: 'boton boton-secundario', type: 'button', onclick: () => archivo.click() }, icono('subir'), f.url ? t('adm.cambiar_foto') : t('adm.subir_foto'));
  const mostrar = src => { previa.src = src; previa.hidden = !src; vacia.hidden = Boolean(src); subir.lastChild.textContent = src ? t('adm.cambiar_foto') : t('adm.subir_foto'); };
  archivo.addEventListener('change', async () => {
    const elegido = archivo.files[0];
    if (!elegido) return;
    estadoSubida.textContent = mensajePreparando();
    try {
      const lista = await prepararParaSubir(elegido);
      estadoSubida.textContent = t('adm.subiendo');
      const r = await api.admin.subirFotoLugar(lista);
      url.value = r.url; mostrar(r.url);
      estadoSubida.textContent = t('adm.foto_subida_lugar');
    } catch (e) { estadoSubida.textContent = e.message; }
    finally { archivo.value = ''; }
  });
  previa.addEventListener('error', () => {
    if (!previa.getAttribute('src')) return;
    mostrar('');
    estadoSubida.textContent = t('adm.foto_no_existe');
  });
  url.addEventListener('change', () => mostrar(url.value.trim()));
  const campo = (sufijo, etiqueta, ayuda, input) => el('div', { class: 'foto-campo' },
    el('label', { class: 'etiqueta', for: `${id}-${sufijo}` }, etiqueta, ayuda ? el('small', {}, ` ${ayuda}`) : null), input);
  const fila = el('article', { class: 'foto-tarjeta' },
    el('div', { class: 'foto-tarjeta-imagen' }, previa, vacia, el('span', { class: 'insignia-portada' }, icono('estrella', 'ico ico-mini'), t('adm.portada'))),
    el('div', { class: 'foto-tarjeta-datos' },
      el('div', { class: 'foto-acciones' },
        subir,
        el('button', { class: 'boton boton-borde boton-portada', type: 'button', onclick: () => { fila.parentElement.prepend(fila); avisar(t('adm.sera_portada')); } }, icono('estrella'), t('adm.usar_portada')),
        el('button', { class: 'boton peligro', type: 'button', 'aria-label': t('adm.quitar_foto_n', { n }), onclick: () => { fila.remove(); avisar(t('adm.foto_quitada')); } }, icono('papelera'), t('perfil.quitar'))),
      archivo, estadoSubida,
      el('div', { class: 'foto-campos' },
        campo('autor', t('adm.autor'), t('adm.autor_ayuda'), el('input', { id: `${id}-autor`, name: 'foto_autor', placeholder: t('adm.autor_ph'), value: f.autor && f.autor !== 'LlegueYa' ? f.autor : '', maxlength: 120 })),
        campo('licencia', t('adm.licencia'), t('adm.licencia_ayuda'), el('input', { id: `${id}-licencia`, name: 'foto_licencia', placeholder: 'CC BY-SA 4.0', value: f.licencia && f.licencia !== 'Foto propia' ? f.licencia : '', maxlength: 80 }))),
      el('details', { class: 'foto-web' },
        el('summary', {}, t('adm.foto_otra_web')),
        campo('url', t('adm.enlace_foto'), '', url),
        campo('fuente', t('adm.pagina_origen'), t('adm.opcional'), el('input', { id: `${id}-fuente`, name: 'foto_fuente', type: 'url', placeholder: 'https://commons.wikimedia.org/…', value: f.fuente_url && f.fuente_url !== f.url ? f.fuente_url : '' })))));
  return fila;
}

// Entrada al lugar: cuánto cuesta y dónde se compra (en el lugar o por internet, con su enlace).
function campoEntrada(e) {
  const compra = el('select', { id: 'lugar-entrada-compra', name: 'entrada_compra' },
    [['', t('adm.no_indicar')], ['lugar', t('adm.paga_lugar')], ['web', t('adm.compra_web')], ['ambos', t('adm.lugar_o_web')]]
      .map(([v, texto]) => el('option', { value: v, selected: v === (e.compra || '') || null }, texto)));
  const url = el('input', { id: 'lugar-entrada-url', name: 'entrada_url', type: 'url', placeholder: t('adm.url_venta_ph'), value: e.url || '', maxlength: 500 });
  const cajaUrl = el('div', { class: 'foto-campo', hidden: !['web', 'ambos'].includes(e.compra) || null },
    el('label', { class: 'etiqueta', for: 'lugar-entrada-url' }, t('adm.enlace_entradas'), el('small', {}, ` ${t('adm.anticipacion')}`)), url);
  compra.addEventListener('change', () => { cajaUrl.hidden = !['web', 'ambos'].includes(compra.value); });
  return el('fieldset', { class: 'grupo campo-entrada' }, el('legend', { class: 'etiqueta' }, t('adm.entrada')),
    el('p', { class: 'nota' }, t('adm.entrada_nota')),
    el('div', { class: 'foto-campos' },
      el('div', { class: 'foto-campo' }, el('label', { class: 'etiqueta', for: 'lugar-entrada-costo' }, t('adm.costo_ingreso')),
        el('input', { id: 'lugar-entrada-costo', name: 'entrada_costo', maxlength: 160, placeholder: t('adm.costo_ph'), value: e.costo || '' })),
      el('div', { class: 'foto-campo' }, el('label', { class: 'etiqueta', for: 'lugar-entrada-compra' }, t('adm.donde_paga')), compra)),
    cajaUrl);
}

function formularioLugar(lugar, destinos, alTerminar) {
  const l = lugar || {};
  const fotos = el('div', { class: 'fotos-editor' }, (l.fotos && l.fotos.length ? l.fotos : [{}]).map((f, i) => filaFoto(f, i + 1)));
  const agregarFoto = el('button', { class: 'boton boton-borde', type: 'button', onclick: () => {
    if (fotos.children.length < 8) fotos.append(filaFoto({}, fotos.children.length + 1));
  } }, icono('mas'), t('adm.agregar_foto'));
  const tipo = el('select', { id: 'lugar-tipo', name: 'tipo', required: true },
    Object.entries(TIPOS).map(([id, nombre]) => el('option', { value: id, selected: id === l.tipo || null }, nombre)));
  const nota = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' });
  const form = el('form', { class: 'form-plan form-lugar form-modal', novalidate: true },
    el('div', { class: 'negocio-modal-cuerpo' },
    el('div', { class: 'fila-campos' },
      campo('lugar-nombre', t('adm.nombre'), el('input', { id: 'lugar-nombre', name: 'nombre', required: true, maxlength: 120, value: l.nombre || '' })),
      campo('lugar-tipo', t('adm.tipo'), tipo)),
    el('div', { class: 'fila-campos' },
      campo('lugar-destino', t('adm.destino'), el('input', { id: 'lugar-destino', name: 'destino', list: 'lista-destinos', required: true, maxlength: 120, value: l.destino || '' })),
      campo('lugar-zona', t('adm.zona'), el('input', { id: 'lugar-zona', name: 'zona', maxlength: 120, value: l.zona || '', placeholder: t('adm.zona_ph') }))),
    el('datalist', { id: 'lista-destinos' }, destinos.map(d => el('option', { value: d }))),
    campo('lugar-resumen', t('adm.resumen_muro'), el('input', { id: 'lugar-resumen', name: 'resumen', required: true, maxlength: 280, value: l.resumen || '' })),
    campo('lugar-desc', t('adm.que_es'), el('textarea', { id: 'lugar-desc', name: 'descripcion', rows: 5, required: true, maxlength: 4000, placeholder: t('adm.que_es_ph') }, l.descripcion || '')),
    el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('adm.ubicacion_mapa')),
      selectorUbicacion({ lat: l.lat ?? null, lon: l.lon ?? null })),
    el('div', { class: 'fila-campos' },
      campo('lugar-altitud', t('adm.altitud'), el('input', { id: 'lugar-altitud', name: 'altitud_m', type: 'number', min: 0, max: 7000, value: l.altitud_m ?? '' })),
      campo('lugar-fuente', t('adm.fuente_info'), el('input', { id: 'lugar-fuente', name: 'fuente_url', type: 'url', placeholder: 'https://', value: l.fuente_url || '' }))),
    campo('lugar-llegar', t('adm.como_llegar'), el('textarea', { id: 'lugar-llegar', name: 'como_llegar', rows: 2, maxlength: 1000 }, l.como_llegar || '')),
    campo('lugar-recom', t('adm.recomendaciones'), el('textarea', { id: 'lugar-recom', name: 'recomendaciones', rows: 3 }, (l.recomendaciones || []).join('\n'))),
    campoEntrada(l.entrada || {}),
    el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('adm.fotos_hasta')),
      el('p', { class: 'nota' }, t('adm.fotos_nota')), fotos, agregarFoto)),
    el('div', { class: 'negocio-modal-pie' }, nota,
      el('div', { class: 'negocio-acciones' },
        el('button', { class: 'boton boton-borde', type: 'button', onclick: () => alTerminar(null) }, t('btn.cancelar')),
        el('button', { class: 'boton boton-principal', type: 'submit' }, lugar ? t('btn.guardar_cambios') : t('adm.publicar_lugar')))));
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const d = new FormData(form);
    const [urls, autores, licencias, fuentes] = ['foto_url', 'foto_autor', 'foto_licencia', 'foto_fuente'].map(k => d.getAll(k));
    const datos = {
      nombre: d.get('nombre'), tipo: d.get('tipo'), destino: d.get('destino'), zona: d.get('zona'),
      resumen: d.get('resumen'), descripcion: d.get('descripcion'), como_llegar: d.get('como_llegar'),
      fuente_url: d.get('fuente_url'), altitud_m: d.get('altitud_m') ? Number(d.get('altitud_m')) : null,
      lat: d.get('lat') ? Number(d.get('lat')) : null, lon: d.get('lon') ? Number(d.get('lon')) : null,
      recomendaciones: String(d.get('recomendaciones') || '').split('\n').map(x => x.trim()).filter(Boolean),
      entrada_costo: String(d.get('entrada_costo') || '').trim(), entrada_compra: d.get('entrada_compra') || '',
      entrada_url: String(d.get('entrada_url') || '').trim(),
      fotos: urls.map((url, i) => ({ url: url.trim(), autor: autores[i], licencia: licencias[i], fuente_url: fuentes[i].trim() })).filter(f => f.url),
    };
    if (!(await confirmar({ titulo: lugar ? t('btn.guardar_cambios') : t('adm.publicar_lugar'), mensaje: lugar ? t('adm.lugar_actualizar', { nombre: datos.nombre }) : t('adm.lugar_publicar', { nombre: datos.nombre }), aceptar: lugar ? t('btn.guardar_cambios') : t('adm.publicar') }))) return;
    const boton = form.querySelector('button[type="submit"]');
    boton.disabled = true; nota.textContent = t('adm.guardando');
    try {
      const r = lugar ? await api.admin.editarLugar(lugar.slug, datos) : await api.admin.crearLugar(datos);
      avisar(lugar ? t('adm.cambios_guardados') : t('adm.lugar_publicado'));
      alTerminar(r);
    } catch (e) { nota.textContent = e.message; boton.disabled = false; }
  });
  return form;
}

// ---- Calendario: eventos con foto pequeña ----
function formularioEvento(ev, lugares, alTerminar) {
  const nuevo = !ev;
  const e = ev || {};
  const titulo = el('input', { id: 'ev-titulo', name: 'titulo', required: true, maxlength: 120, value: e.titulo || '', placeholder: t('adm.ev_titulo_ph') });
  const desc = el('textarea', { id: 'ev-desc', name: 'descripcion', rows: 3, maxlength: 600, placeholder: t('adm.ev_desc_ph') }, e.descripcion || '');
  const historia = el('textarea', { id: 'ev-historia', name: 'historia', rows: 4, maxlength: 1200, placeholder: t('adm.ev_historia_ph') }, e.historia || '');
  const contador = el('span', { class: 'nota contador-historia', id: 'ev-historia-contador' });
  historia.setAttribute('aria-describedby', 'ev-historia-contador');
  const contar = () => { contador.textContent = t('adm.caracteres', { n: historia.value.length, max: 1200 }); };
  historia.addEventListener('input', contar);
  contar();
  const donde = el('input', { id: 'ev-donde', name: 'lugar_texto', required: true, maxlength: 120, value: e.lugar || '', placeholder: t('adm.ev_donde_ph') });
  const slug = el('select', { id: 'ev-slug', name: 'lugar_slug' }, el('option', { value: '' }, t('adm.sin_ficha')),
    lugares.map(l => el('option', { value: l.slug, selected: l.slug === e.lugar_slug || null }, l.nombre)));
  const inicio = el('input', { id: 'ev-inicio', name: 'inicio', type: 'date', required: true, value: e.inicio || '' });
  const fin = el('input', { id: 'ev-fin', name: 'fin', type: 'date', required: true, value: e.fin || '' });
  const repite = el('select', { id: 'ev-repite', name: 'repeticion' },
    [['no', 'adm.rep_no'], ['anual', 'adm.rep_anual'], ['pascua', 'adm.rep_pascua']].map(([v, k]) =>
      el('option', { value: v, selected: (e.repeticion || 'no') === v || null }, t(k))));
  // Programa por día: una fila por día entre «Empieza» y «Termina»; al cambiar fechas se conserva lo escrito.
  const filasProg = [];   // filas pintadas: { dia, titulo: input, detalle: textarea }
  const escritos = new Map((e.programa || []).map(p => [p.dia, { titulo: p.titulo, detalle: p.detalle }]));   // vive mientras el formulario está abierto
  const listaProg = el('div', { class: 'programa-admin-filas' });
  const avisoProg = el('p', { class: 'nota', role: 'status' });
  const valoresProg = () => filasProg.map(f => ({ dia: f.dia, titulo: f.titulo.value, detalle: f.detalle.value }));
  const pintarPrograma = () => {
    const previas = [...escritos].map(([dia, v]) => ({ dia, ...v }));
    const nuevas = sincronizarPrograma(inicio.value, fin.value, previas);
    const fuera = diasConTextoFuera(previas, inicio.value, fin.value);
    filasProg.length = 0;
    const total = diasEntre(inicio.value, fin.value).length;
    const base = !total ? t('adm.prog_elige')
      : total > MAX_DIAS_PROGRAMA ? t('adm.prog_max', { max: MAX_DIAS_PROGRAMA })
      : total === 1 ? t('adm.prog_un_dia') : t('adm.prog_cuenta');
    avisoProg.textContent = fuera ? `${base} ${t(fuera === 1 ? 'adm.prog_fuera.uno' : 'adm.prog_fuera.otro', { n: fuera })}` : base;
    vaciar(listaProg, nuevas.map((n, i) => {
      const idT = `ev-prog-t-${i}`, idD = `ev-prog-d-${i}`;
      const titulo = el('input', { id: idT, type: 'text', maxlength: 80, value: n.titulo, placeholder: t('adm.prog_titulo_ph') });
      const detalle = el('textarea', { id: idD, rows: 2, maxlength: 400, placeholder: t('adm.prog_detalle_ph') }, n.detalle);
      const guardar = () => escritos.set(n.dia, { titulo: titulo.value, detalle: detalle.value });
      titulo.addEventListener('input', guardar);
      detalle.addEventListener('input', guardar);
      filasProg.push({ dia: n.dia, titulo, detalle });
      return el('div', { class: 'programa-admin-fila' },
        el('p', { class: 'programa-admin-dia' }, `${t('dia.n', { n: i + 1 })} · ${etiquetaDia(n.dia)}`),
        el('label', { class: 'etiqueta', for: idT }, t('adm.prog_titulo')), titulo,
        el('label', { class: 'etiqueta', for: idD }, t('adm.prog_detalle')), detalle);
    }));
  };
  inicio.addEventListener('change', pintarPrograma);
  fin.addEventListener('change', pintarPrograma);
  pintarPrograma();
  const url = el('input', { id: 'ev-foto', name: 'foto_url', type: 'text', placeholder: t('adm.ev_foto_ph'), value: e.foto_url || '' });
  const previa = el('img', { class: 'foto-previa', alt: t('adm.vista_previa'), width: 96, height: 72, hidden: !e.foto_url || null, src: e.foto_url || '' });
  const estadoSubida = el('span', { class: 'nota', role: 'status' });
  const archivo = el('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp,image/heic,image/heif', hidden: true, 'aria-label': t('adm.elegir_foto_evento') });
  archivo.addEventListener('change', async () => {
    const elegido = archivo.files[0];
    if (!elegido) return;
    estadoSubida.textContent = mensajePreparando();
    try {
      const lista = await prepararParaSubir(elegido);
      estadoSubida.textContent = t('adm.subiendo');
      const r = await api.admin.subirFotoLugar(lista);
      url.value = r.url; previa.src = r.url; previa.hidden = false; estadoSubida.textContent = t('adm.foto_subida_ev');
    } catch (err) { estadoSubida.textContent = err.message; }
    finally { archivo.value = ''; }
  });
  previa.addEventListener('error', () => {
    if (!previa.getAttribute('src')) return;
    previa.hidden = true;
    estadoSubida.textContent = t('adm.foto_no_existe');
    avisar(t('adm.foto_no_existe'));
  });
  url.addEventListener('change', () => { previa.hidden = !url.value; previa.src = url.value; });
  const quitarFoto = el('button', { class: 'boton boton-texto', type: 'button', onclick: () => { url.value = ''; previa.hidden = true; estadoSubida.textContent = t('adm.sin_foto_guardar'); } }, t('adm.quitar_foto'));
  const guardar = el('button', { class: 'boton boton-principal', type: 'submit' }, nuevo ? t('adm.publicar_evento') : t('btn.guardar_cambios'));
  const form = el('form', { class: 'formulario-admin', novalidate: true },
    el('h2', {}, nuevo ? t('adm.nuevo_evento') : t('adm.editar_evento', { nombre: e.titulo })),
    campo('ev-titulo', t('adm.ev_nombre'), titulo),
    campo('ev-desc', t('adm.ev_resumen'), desc, t('adm.ev_resumen_ayuda')),
    campo('ev-historia', t('adm.ev_historia'), el('div', { class: 'historia-caja' }, historia, contador), t('adm.ev_historia_ayuda')),
    campo('ev-donde', t('adm.ev_donde'), donde),
    campo('ev-slug', t('adm.ev_ficha'), slug, t('adm.ev_ficha_ayuda')),
    el('div', { class: 'dos-columnas' }, campo('ev-inicio', t('adm.empieza'), inicio), campo('ev-fin', t('adm.termina'), fin)),
    campo('ev-repite', t('adm.se_repite'), repite, t('adm.se_repite_ayuda')),
    el('fieldset', { class: 'programa-admin' }, el('legend', {}, t('adm.programa')), avisoProg, listaProg),
    campo('ev-foto', t('adm.ev_foto'), el('div', { class: 'foto-fila' }, previa, url,
      el('button', { class: 'boton boton-borde', type: 'button', onclick: () => archivo.click() }, icono('subir'), t('adm.subir_foto')), quitarFoto, archivo, estadoSubida),
      t('adm.ev_foto_ayuda')),
    el('div', { class: 'post-pie' }, guardar, el('button', { class: 'boton boton-borde', type: 'button', onclick: () => alTerminar(false) }, t('btn.cancelar'))));
  form.addEventListener('submit', async ev2 => {
    ev2.preventDefault();
    if (titulo.value.trim().length < 2 || !donde.value.trim() || !inicio.value || !fin.value) { avisar(t('adm.ev_completa')); return; }
    if (fin.value < inicio.value) { avisar(t('adm.ev_fechas')); return; }
    if (!(await confirmar({ titulo: nuevo ? t('adm.publicar_evento') : t('btn.guardar_cambios'), mensaje: nuevo ? t('adm.ev_publicar_msg', { nombre: titulo.value.trim() }) : t('adm.ev_actualizar_msg', { nombre: titulo.value.trim() }), aceptar: nuevo ? t('adm.publicar') : t('adm.guardar') }))) return;
    guardar.disabled = true;
    const datos = { titulo: titulo.value.trim(), descripcion: desc.value.trim(), lugar_texto: donde.value.trim(), lugar_slug: slug.value || null,
      inicio: inicio.value, fin: fin.value, repeticion: repite.value, foto_url: url.value.trim() || null,
      historia: historia.value.trim(), programa: programaParaEnviar(valoresProg(), inicio.value) };
    try { nuevo ? await api.admin.crearEvento(datos) : await api.admin.editarEvento(e.id, datos); avisar(nuevo ? t('adm.ev_publicado') : t('adm.cambios_guardados')); alTerminar(true); }
    catch (err) { guardar.disabled = false; avisar(err.message); }
  });
  return form;
}

// Miniatura de la lista: foto del evento, si no la portada del lugar vinculado (como el calendario) y, si falla, un ícono.
function miniaturaEvento(e, portadas) {
  const vacia = () => el('div', { class: 'foto-previa foto-vacia', 'aria-hidden': 'true' }, icono('foto'));
  const portada = portadas[e.lugar_slug] || '';
  const src = e.foto_url || portada;
  if (!src) return vacia();
  const img = el('img', { class: 'foto-previa', src, alt: '', width: 96, height: 72, referrerpolicy: 'no-referrer' });
  img.addEventListener('error', () => {
    if (portada && img.getAttribute('src') !== portada) { img.src = portada; return; }
    img.replaceWith(vacia());
  });
  return img;
}

async function eventos(panel) {
  const [{ items }, lug] = await Promise.all([api.admin.eventos(), api.lugares({ limite: 48 }, { cache: 'no-store' })]);
  const portadas = Object.fromEntries(lug.items.filter(l => l.portada && l.portada.url).map(l => [l.slug, l.portada.url]));
  const recargar = () => eventos(panel);
  const abrir = ev => { vaciar(panel, formularioEvento(ev, lug.items, ok => (ok ? recargar() : recargar()))); panel.scrollIntoView({ behavior: 'smooth', block: 'start' }); };
  vaciar(panel,
    el('div', { class: 'admin-cabecera barra-lugares' },
      el('p', { class: 'bajada crece' }, t('adm.ev_bajada')),
      el('button', { class: 'boton boton-principal', type: 'button', onclick: () => abrir(null) }, icono('mas'), t('adm.agregar_evento'))),
    items.length ? items.map(e => el('article', { class: 'admin-fila tarjeta fila-lugar' },
      miniaturaEvento(e, portadas),
      el('div', { class: 'crece' }, el('strong', {}, e.titulo), el('span', { class: 'nota fila-tipo' }, `${rangoFechas(e.inicio, e.fin)} · ${e.lugar}`)),
      el('div', { class: 'post-pie' },
        el('button', { class: 'boton boton-borde', type: 'button', onclick: () => abrir(e) }, t('adm.editar')),
        el('button', { class: 'boton boton-borde peligro', type: 'button', onclick: async ev => {
          if (!(await confirmar({ titulo: t('adm.eliminar_evento'), mensaje: t('adm.eliminar_evento_msg', { nombre: e.titulo }), aceptar: t('adm.si_eliminar'), peligro: true }))) return;
          const b = ev.currentTarget; b.disabled = true;
          try { await api.admin.eliminarEvento(e.id); avisar(t('adm.ev_eliminado')); recargar(); } catch (err) { b.disabled = false; avisar(err.message); }
        } }, icono('papelera'), t('adm.eliminar'))))) : vacio(t('adm.sin_eventos'), t('adm.agrega_primero')));
}

let soloGuias = false;   // filtro de la lista: solo los lugares que aportaron guías acreditados
async function lugares(panel) {
  const [{ items: todos }, { destinos }] = await Promise.all([api.admin.lugares(), api.destinos()]);
  const propuestos = todos.filter(l => l.estado === 'en_revision');                   // propuestas de guías que esperan revisión
  const items = (soloGuias ? todos.filter(l => l.aportado_por_guia) : todos).filter(l => l.estado !== 'en_revision');
  const deGuias = todos.filter(l => l.aportado_por_guia).length;
  const nombresDestino = [...new Set([...destinos.map(d => d.nombre), ...todos.map(l => l.destino)])];
  const recargar = () => lugares(panel);
  // El formulario vive en una ventana: cabecera y botones fijos, solo el cuerpo se desplaza.
  const abrirFormulario = lugar => {
    let sucio = false, preguntando = false;
    const form = formularioLugar(lugar, nombresDestino, r => {
      if (!r) { pedirCierre(); return; }
      sucio = false; d.close(); recargar(); location.hash = '#/admin?seccion=lugares';
    });
    // Cualquier cambio cuenta: escribir, elegir, marcar el pin del mapa o tocar botones (quitar foto, usar como portada…).
    form.addEventListener('input', () => { sucio = true; });
    form.addEventListener('change', () => { sucio = true; });
    form.addEventListener('click', ev => { if (ev.target.closest('.mapa-selector, .foto-fila button, .fotos-editor button')) sucio = true; });
    const pedirCierre = async () => {
      if (preguntando) return;
      if (sucio) {
        preguntando = true;
        const descartar = await confirmar({ titulo: t('neg.descartar'), mensaje: t('neg.descartar_msg'), aceptar: t('neg.descartar_ok'), cancelar: t('neg.seguir'), peligro: true });
        preguntando = false;
        if (!descartar) return;
      }
      d.close();
    };
    const d = el('dialog', { class: 'dialogo-negocio', 'aria-labelledby': 'lugar-titulo' },
      el('header', { class: 'negocio-modal-cab' },
        el('h2', { id: 'lugar-titulo' }, lugar ? t('adm.editar_lugar', { nombre: lugar.nombre }) : t('adm.nuevo_lugar')),
        el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('btn.cerrar'), onclick: pedirCierre }, icono('cerrar'))),
      form);
    d.addEventListener('cancel', ev => { ev.preventDefault(); pedirCierre(); });   // Escape
    d.addEventListener('keydown', ev => { if (ev.key === 'Escape') { ev.preventDefault(); pedirCierre(); } });   // un segundo Escape seguido no cierra sin preguntar
    d.addEventListener('close', () => { document.body.classList.remove('modal-abierto'); d.remove(); });
    document.body.append(d);
    document.body.classList.add('modal-abierto');
    d.showModal();
    d.querySelector('#lugar-nombre').focus();
    const medir = () => window.dispatchEvent(new Event('resize'));   // el mapa se mide al abrir la ventana
    requestAnimationFrame(() => requestAnimationFrame(medir));
    setTimeout(medir, 300);
  };
  const publicados = todos.filter(l => l.estado === 'publicado').length;
  const demos = todos.filter(l => l.demostracion).length;
  const publicarPropuesta = async l => {
    if (!(await confirmar({ titulo: t('adm.prop_publicar_titulo'), mensaje: t('adm.prop_publicar_msg', { nombre: l.nombre, guia: l.aportado_por_guia || '' }), aceptar: t('adm.publicar') }))) return;
    try { await api.admin.estadoLugar(l.slug, true); avisar(t('adm.prop_publicada')); recargar(); } catch (e) { avisar(e.message); }
  };
  const rechazarPropuesta = async l => {
    const motivo = await pedirTexto({ titulo: t('adm.prop_rechazar'), mensaje: t('adm.prop_rechazar_msg', { nombre: l.nombre }), aceptar: t('adm.prop_rechazar'), peligro: true, ayuda: t('adm.prop_motivo'), vacio: t('adm.prop_motivo_vacio') });
    if (!motivo) return;
    try { await api.admin.rechazarLugar(l.slug, motivo); avisar(t('adm.prop_rechazada')); recargar(); } catch (e) { avisar(e.message); }
  };
  vaciar(panel,
    propuestos.length ? el('section', { class: 'propuestos-guias', 'aria-label': t('adm.propuestos_titulo') },
      el('h3', { class: 'titulo-bloque' }, `${t('adm.propuestos_titulo')} (${propuestos.length})`),
      el('p', { class: 'nota' }, t('adm.propuestos_texto')),
      propuestos.map(l => el('article', { class: 'admin-fila tarjeta fila-lugar' },
        el('div', { class: 'crece' }, el('strong', {}, l.nombre),
          el('span', { class: 'nota fila-tipo' }, iconoTipo(l.tipo, 'ico ico-mini'), `${TIPOS[l.tipo] || l.tipo} · ${l.destino}`),
          el('span', { class: 'etiqueta-estado revision' }, t('adm.aportado_guia', { nombre: l.aportado_por_guia || '' })),
          el('p', { class: 'nota' }, l.descripcion),
          l.como_llegar ? el('p', { class: 'nota' }, l.como_llegar) : null,
          el('div', { class: 'fotos-negocio' }, (l.fotos || []).map((f, i) => el('figure', { class: 'foto-negocio' }, el('img', { src: f.url, alt: t('neg.foto_alt', { n: i + 1 }) }))))),
        el('div', { class: 'post-pie' },
          el('button', { class: 'boton boton-borde', type: 'button', onclick: () => abrirFormulario(l) }, t('adm.editar')),
          el('button', { class: 'boton boton-secundario', type: 'button', onclick: () => publicarPropuesta(l) }, t('adm.publicar')),
          el('button', { class: 'boton boton-borde peligro', type: 'button', onclick: () => rechazarPropuesta(l) }, t('adm.prop_rechazar')))))) : null,
    el('div', { class: 'admin-cabecera barra-lugares' },
      el('p', { class: 'bajada crece' }, t('adm.lugares_bajada', { pub: publicados, ret: todos.length - publicados })),
      deGuias || soloGuias ? el('button', { class: 'boton boton-borde', type: 'button', 'aria-pressed': String(soloGuias),
        onclick: () => { soloGuias = !soloGuias; recargar(); } }, icono('escudo'), t('adm.filtro_guias', { n: deGuias })) : null,
      demos ? el('button', { class: 'boton boton-borde peligro', type: 'button', onclick: async ev => {
        if (!(await confirmar({ titulo: t('adm.quitar_demo_titulo'), mensaje: t('adm.quitar_demo_msg', { n: demos }), aceptar: t('adm.si_eliminar'), peligro: true }))) return;
        const b = ev.currentTarget; b.disabled = true;
        try { const r = await api.admin.quitarDemostracion(); avisar(t('adm.demo_eliminados', { n: r.eliminados })); recargar(); }
        catch (e) { b.disabled = false; avisar(e.message); }
      } }, icono('papelera'), t('adm.quitar_demo', { n: demos })) : null,
      el('button', { class: 'boton boton-principal', type: 'button', onclick: () => abrirFormulario(null) }, icono('mas'), t('adm.agregar_lugar'))),
    items.length ? items.map(l => {
      const retirado = l.estado !== 'publicado';
      return el('article', { class: `admin-fila tarjeta fila-lugar${retirado ? ' retirado' : ''}` },
        foto(l.portada, l.tipo, { alt: '', ancho: 200 }),
        el('div', { class: 'crece' }, el('strong', {}, l.nombre),
          el('span', { class: 'nota fila-tipo' }, iconoTipo(l.tipo, 'ico ico-mini'), `${TIPOS[l.tipo] || l.tipo} · ${l.destino}${l.lat === null ? ` · ${t('adm.sin_ubicacion')}` : ''}`),
          retirado ? el('span', { class: 'etiqueta-estado demo' }, l.estado === 'rechazado' ? `${t('adm.estado_rechazado')}${l.motivo_rechazo ? ` · ${l.motivo_rechazo}` : ''}` : t('adm.retirado')) : null,
          l.aportado_por_guia ? el('span', { class: 'etiqueta-estado' }, t('adm.aportado_guia', { nombre: l.aportado_por_guia })) : null,
          l.demostracion ? el('span', { class: 'etiqueta-estado demo' }, t('adm.demostracion')) : null),
        el('div', { class: 'post-pie' },
          retirado ? null : el('a', { class: 'boton boton-texto', href: `#/lugar/${l.slug}` }, t('adm.ver')),
          el('button', { class: 'boton boton-borde', type: 'button', onclick: () => abrirFormulario(l) }, t('adm.editar')),
          el('button', { class: `boton ${retirado ? 'boton-secundario' : 'boton-borde peligro'}`, type: 'button', onclick: async ev => {
            if (!retirado && !(await confirmar({ titulo: t('adm.retirar_lugar'), mensaje: t('adm.retirar_lugar_msg', { nombre: l.nombre }), aceptar: t('adm.retirar'), peligro: true }))) return;
            if (retirado && !(await confirmar({ titulo: t('adm.publicar_de_nuevo'), mensaje: t('adm.publicar_de_nuevo_msg', { nombre: l.nombre }), aceptar: t('adm.publicar') }))) return;
            ev.target.disabled = true;
            try { await api.admin.estadoLugar(l.slug, retirado); avisar(retirado ? t('adm.lugar_publicado_nuevo') : t('adm.lugar_retirado')); recargar(); }
            catch (e) { ev.target.disabled = false; avisar(e.message); }
          } }, retirado ? t('adm.publicar_de_nuevo') : t('adm.retirar')),
          el('button', { class: 'boton boton-borde peligro', type: 'button', 'aria-label': t('adm.eliminar_nombre', { nombre: l.nombre }), onclick: async ev => {
            if (!(await confirmar({ titulo: t('adm.eliminar_lugar'), mensaje: t('adm.eliminar_lugar_msg', { nombre: l.nombre }), aceptar: t('adm.si_eliminar'), peligro: true }))) return;
            const b = ev.currentTarget; b.disabled = true;
            try { await api.admin.eliminarLugar(l.slug); avisar(t('adm.lugar_eliminado')); recargar(); }
            catch (e) { b.disabled = false; avisar(e.message); }
          } }, icono('papelera'), t('adm.eliminar'))));
    }) : soloGuias ? vacio(t('adm.sin_aportes_guias'), t('adm.sin_aportes_guias_texto')) : vacio(t('adm.sin_lugares'), t('adm.agrega_primero')));
}

async function pedirMotivo(texto) {
  return (await pedirTexto({ titulo: t('adm.suspender_cuenta'), mensaje: texto, aceptar: t('adm.suspender'), peligro: true, ayuda: t('adm.motivo'), vacio: t('adm.motivo_vacio') })) || '';
}

const verIdentidad = autor => (autor && autor.id ? el('button', { class: 'boton boton-texto', type: 'button', onclick: () => dialogoIdentidad(autor.id) }, t('adm.identidad_ver')) : null);

async function reportes(panel) {
  const { items } = await api.admin.reportes();
  const resolver = async (r, datos, boton) => {
    const esCom = r.tipo === 'comentario';
    if (!datos.suspender_autor && !(await confirmar({ titulo: datos.retirar ? t(esCom ? 'adm.retirar_com' : 'adm.retirar_pub') : t('adm.desestimar_reporte'), mensaje: datos.retirar ? t(esCom ? 'adm.retirar_com_msg' : 'adm.retirar_pub_msg') : t('adm.desestimar_msg'), aceptar: datos.retirar ? t('adm.retirar') : t('adm.desestimar'), peligro: Boolean(datos.retirar) }))) return;
    boton.disabled = true;
    try {
      const x = await api.admin.resolverReporte(r.id, datos);
      avisar(x.retirado ? (x.autor_suspendido ? t('adm.pub_retirada_susp') : t(esCom ? 'adm.com_retirado' : 'adm.pub_retirada')) : t('adm.reporte_desestimado'));
      reportes(panel);
    } catch (e) { boton.disabled = false; avisar(e.message); }
  };
  vaciar(panel,
    el('p', { class: 'bajada' }, t('adm.reportes_bajada')),
    items.length ? items.map(r => {
      const p = r.publicacion;
      const com = r.tipo === 'comentario' ? r.comentario : null;   // reporte de un comentario: texto, autor y enlace a la publicación
      const acciones = el('div', { class: 'post-pie' });
      acciones.append(
        el('button', { class: 'boton boton-secundario', type: 'button', onclick: ev => resolver(r, { retirar: true, decision: 'Contenido retirado' }, ev.target) }, t(com || r.tipo === 'comentario' ? 'adm.retirar_com' : 'adm.retirar_pub')),
        el('button', { class: 'boton boton-borde peligro', type: 'button', onclick: async ev => {
          const motivo = await pedirMotivo(t('adm.motivo_suspender', { nombre: (com ? com.autor : p && p.autor) ? (com ? com.autor : p.autor).nombre : t('adm.la_cuenta') }));
          if (motivo) resolver(r, { retirar: true, suspender_autor: true, decision: motivo }, ev.target);
        } }, t('adm.retirar_suspender')),
        el('button', { class: 'boton boton-texto', type: 'button', onclick: ev => resolver(r, { retirar: false, decision: 'Sin falta' }, ev.target) }, t('adm.desestimar')));
      return el('article', { class: 'admin-fila tarjeta' },
        el('div', { class: 'admin-cabecera' }, icono('bandera'),
          el('div', { class: 'crece' }, el('strong', {}, r.motivo), el('span', {}, t('adm.reportado', { cuando: tiempoRelativo(r.creado_en) }))),
          el('span', { class: 'etiqueta-estado revision' }, t('adm.pendiente'))),
        r.detalle ? el('p', { class: 'nota' }, `«${r.detalle}»`) : null,
        r.tipo === 'comentario' ? el('div', { class: 'reporte-contenido' },
          el('span', { class: 'etiqueta-estado' }, t('adm.es_comentario')),
          com ? [el('div', { class: 'cuenta-fila' }, com.autor ? avatar(com.autor) : null, el('strong', {}, (com.autor && com.autor.nombre) || t('adm.la_cuenta')), verIdentidad(com.autor)),
            el('p', {}, com.texto || '')] : el('p', { class: 'nota' }, t('adm.com_no_existe')),
          p ? el('p', { class: 'nota' }, t('adm.en_publicacion_de', { nombre: p.autor ? p.autor.nombre : '', texto: (p.texto || t('adm.solo_foto')).slice(0, 140) }),
            p.lugar_slug ? [' ', el('a', { class: 'enlace-suave', href: `#/lugar/${encodeURIComponent(p.lugar_slug)}` }, t('adm.ver_publicacion'))] : null) : null)
        : p ? el('div', { class: 'reporte-contenido' },
          el('div', { class: 'cuenta-fila' }, avatar(p.autor), el('strong', {}, p.autor.nombre), verIdentidad(p.autor)),
          p.foto_url ? el('img', { class: 'admin-foto', src: p.foto_url, alt: t('adm.foto_reportada') }) : null,
          el('p', {}, p.texto || t('adm.solo_foto'))) : el('p', { class: 'nota' }, t('adm.pub_no_existe')),
        acciones);
    }) : vacio(t('adm.sin_reportes'), t('adm.sin_reportes_texto')));
}

async function contenido(panel) {
  const { items } = await api.admin.contenido();
  vaciar(panel,
    el('p', { class: 'bajada' }, t('adm.contenido_bajada')),
    items.length ? el('div', { class: 'admin-rejilla' }, items.map(p => {
      const tarjeta = el('article', { class: 'tarjeta admin-pieza' });
      const acciones = el('div', { class: 'post-pie' });
      if (p.foto_url) {
        acciones.append(el('button', { class: 'boton boton-borde', type: 'button', onclick: async ev => {
          if (!(await confirmar({ titulo: t('adm.quitar_foto'), mensaje: t('adm.quitar_foto_msg', { nombre: p.autor.nombre }), aceptar: t('adm.quitar_foto'), peligro: true }))) return;
          ev.target.disabled = true;
          try { await api.admin.quitarFoto(p.id); avisar(t('adm.foto_eliminada')); contenido(panel); } catch (e) { ev.target.disabled = false; avisar(e.message); }
        } }, t('adm.quitar_foto')));
      }
      acciones.append(el('button', { class: 'boton boton-borde peligro', type: 'button', onclick: async ev => {
        if (!(await confirmar({ titulo: t('adm.retirar_pub'), mensaje: t('adm.dejara_verse'), aceptar: t('adm.retirar'), peligro: true }))) return;
        ev.target.disabled = true;
        try { await api.admin.retirar(p.id); avisar(t('adm.pub_retirada')); tarjeta.remove(); } catch (e) { ev.target.disabled = false; avisar(e.message); }
      } }, t('adm.retirar')));
      vaciar(tarjeta,
        p.foto_url ? el('img', { class: 'admin-foto', src: p.foto_url, alt: t('adm.foto_de', { nombre: p.autor.nombre }), loading: 'lazy' }) : null,
        el('div', { class: 'cuenta-fila' }, avatar(p.autor), el('div', {}, el('strong', {}, p.autor.nombre), el('span', {}, tiempoRelativo(p.creado_en)))),
        p.texto ? el('p', {}, p.texto) : null, acciones);
      return tarjeta;
    })) : vacio(t('adm.nada_publicado'), t('adm.nada_publicado_texto')));
}

// Identidad de una cuenta (solo administración): quién es la persona real detrás del perfil y el historial de su seudónimo.
async function quitarSeudonimo(id, alias, recargar) {
  if (!(await confirmar({ titulo: t('adm.identidad_quitar'), mensaje: t('adm.identidad_quitar_msg', { alias }), aceptar: t('adm.identidad_quitar'), peligro: true }))) return false;
  try { await api.admin.quitarAlias(id); avisar(t('adm.identidad_quitado')); recargar(); return true; }
  catch (e) { avisar(e.estado === 409 ? t('adm.identidad_ocupada') : e.estado === 404 ? t('adm.identidad_sin_alias') : e.message); return false; }
}

async function dialogoIdentidad(id, recargar) {
  let f;
  try { f = await api.admin.identidad(id); }
  catch (e) { avisar(e.estado === 404 ? t('adm.identidad_no_existe') : e.message); return; }
  const fila = (k, v) => el('div', { class: 'identidad-fila' }, el('dt', {}, t(`adm.identidad_${k}`)), el('dd', {}, v || '—'));
  const fecha = v => (v ? fechaHoraLima(v) : '—');
  const d = el('dialog', { class: 'dialogo-negocio', 'aria-labelledby': 'identidad-titulo' },
    el('header', { class: 'negocio-modal-cab' }, el('h2', { id: 'identidad-titulo' }, t('adm.identidad_titulo')),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('btn.cerrar'), onclick: () => d.close() }, icono('cerrar'))),
    el('div', { class: 'negocio-modal-cuerpo' },
      el('dl', { class: 'identidad-datos' }, fila('real', f.nombre_real), fila('correo', f.correo), fila('alias', f.alias), fila('publico', f.nombre_publico),
        fila('metodo', f.metodo), fila('creado', fecha(f.creado_en)), fila('ultimo', fecha(f.ultimo_acceso)),
        fila('estado', f.suspendida ? t('adm.suspendida', { motivo: f.motivo_suspension }) : t('adm.identidad_activa'))),
      el('h3', { class: 'subtitulo' }, t('adm.identidad_historial')),
      f.historial.length ? el('table', { class: 'tabla-identidad' },
        el('thead', {}, el('tr', {}, ['fecha', 'alias', 'por', 'retirado'].map(k => el('th', { scope: 'col' }, t(`adm.identidad_h_${k}`))))),
        el('tbody', {}, f.historial.map(h => el('tr', {}, el('td', {}, fecha(h.fecha)), el('td', {}, h.alias || t('adm.identidad_quitado_txt')),
          el('td', {}, h.por || '—'), el('td', {}, h.retirado ? t('adm.identidad_si') : t('adm.identidad_no')))))) : el('p', { class: 'nota' }, t('adm.identidad_sin_historial')),
      f.alias ? el('div', { class: 'negocio-acciones' }, el('button', { class: 'boton boton-borde peligro', type: 'button', onclick: async () => {
        if (await quitarSeudonimo(id, f.alias, recargar || (() => {}))) d.close();
      } }, t('adm.identidad_quitar'))) : null));
  d.addEventListener('close', () => { document.body.classList.remove('modal-abierto'); d.remove(); });
  document.body.append(d);
  document.body.classList.add('modal-abierto');
  d.showModal();
}

async function cuentas(panel) {
  const { items } = await api.admin.cuentas();
  const elegidas = new Set();
  const contador = el('span', { class: 'nota' }, t('adm.ninguna'));
  const masiva = el('button', { class: 'boton boton-borde peligro', type: 'button', disabled: true }, t('adm.suspender_sel'));
  const actualizar = () => {
    contador.textContent = elegidas.size ? t(elegidas.size > 1 ? 'adm.n_sel.otro' : 'adm.n_sel.uno', { n: elegidas.size }) : t('adm.ninguna');
    masiva.disabled = !elegidas.size;
  };
  masiva.addEventListener('click', async () => {
    const motivo = await pedirMotivo(t('adm.motivo_masivo', { n: elegidas.size }));
    if (!motivo) return;
    try {
      const r = await api.admin.suspensionMasiva([...elegidas], motivo);
      avisar(t('adm.suspendidas', { n: r.suspendidas, ocultos: r.contenido_oculto }));
      cuentas(panel);
    } catch (e) { avisar(e.message); }
  });
  vaciar(panel,
    el('p', { class: 'bajada' }, t('adm.cuentas_bajada')),
    el('div', { class: 'barra-masiva tarjeta' }, contador, masiva),
    items.length ? items.map(c => {
      const boton = el('button', { class: `boton ${c.suspendida ? 'boton-secundario' : 'boton-borde peligro'}`, type: 'button', disabled: c.eres_tu || null },
        c.eres_tu ? t('adm.tu_cuenta') : (c.suspendida ? t('adm.reactivar') : t('adm.suspender')));
      boton.addEventListener('click', async () => {
        let motivo = '';
        if (!c.suspendida) {
          motivo = await pedirMotivo(t('adm.motivo_suspender', { nombre: c.nombre }));
          if (!motivo) return;
        }
        try {
          const r = await api.admin.suspension(c.id, !c.suspendida, motivo);
          avisar(r.suspendida ? t('adm.cuenta_suspendida', { ocultos: r.contenido_oculto }) : t('adm.cuenta_reactivada'));
          cuentas(panel);
        } catch (e) { avisar(e.message); }
      });
      const caja = (c.eres_tu || c.suspendida) ? el('span', { class: 'caja-vacia' })
        : el('input', { type: 'checkbox', 'aria-label': t('adm.seleccionar', { nombre: c.nombre }), onchange: ev => { if (ev.target.checked) elegidas.add(c.id); else elegidas.delete(c.id); actualizar(); } });
      return el('article', { class: 'admin-fila tarjeta cuenta-fila' }, caja, avatar(c),
        el('div', { class: 'crece' }, el('strong', {}, c.nombre),
          c.alias || c.nombre_real || c.correo ? el('small', { class: 'identidad-linea' }, [c.alias, c.nombre_real, c.correo].filter(Boolean).join(' · ')) : null,
          el('span', {}, t('adm.n_pubs', { n: c.publicaciones }), c.suspendida ? ` · ${t('adm.suspendida', { motivo: c.motivo })}` : '')),
        el('button', { class: 'boton boton-borde', type: 'button', onclick: () => dialogoIdentidad(c.id, () => cuentas(panel)) }, icono('ojo'), t('adm.identidad_boton')),
        c.alias ? el('button', { class: 'boton boton-borde peligro', type: 'button', onclick: () => quitarSeudonimo(c.id, c.alias, () => cuentas(panel)) }, t('adm.identidad_quitar')) : null,
        boton);
    }) : vacio(t('adm.sin_cuentas'), t('adm.sin_cuentas_texto')));
}

const CONSULTA_RUC = 'https://e-consultaruc.sunat.gob.pe/cl-ti-itmrconsruc/FrameCriterioBusquedaWeb.jsp';

// Credencial del guía de turismo: es privada, solo la ven el dueño y administración. Sin ella no se debe aprobar.
const RUTA_ACRED = /^\/api\/v1\/publicidad\/acreditaciones\/[\w.-]+$/;
function acreditacionGuia(s) {
  if (s.rubro !== 'guia') return null;
  const a = s.acreditacion;
  if (!a || !RUTA_ACRED.test(a.url || '')) return el('p', { class: 'aviso-plan', role: 'status' }, t('adm.acred_falta'));
  // Todo junto para verificar a la persona antes de aprobar: nombre completo, carné, RUC (se comprueba en SUNAT a mano) y certificado.
  return el('div', { class: 'aviso-plan aviso-pago' },
    el('strong', {}, t('adm.guia_ident_titulo')),
    el('ul', { class: 'lista-simple' },
      el('li', {}, `${t('neg.acred_nombre')}: ${a.nombre_completo || '—'}`),
      el('li', {}, `${t('neg.acred_carne')}: ${a.carne || '—'}`),
      el('li', {}, `${t('neg.ruc')}: ${s.ruc || '—'}`)),
    el('p', { class: 'nota' }, t('adm.guia_sunat'), ' ',
      el('a', { href: hrefSeguro('https://e-consultaruc.sunat.gob.pe'), target: '_blank', rel: 'noopener noreferrer' }, t('adm.guia_sunat_enlace'))),
    el('strong', {}, t('adm.acred_titulo')),
    el('p', { class: 'nota' }, `${a.nombre} · ${tamanoLegible(a.bytes, idioma())} · ${t('adm.acred_privada')}`),
    el('a', { class: 'boton boton-borde', href: a.url, target: '_blank', rel: 'noopener noreferrer' }, icono('ojo'), t('adm.acred_ver')));
}

function tarjetaSolicitud(s, recargar) {
  const requisitos = el('ul', { class: 'requisitos' }, Object.entries(s.requisitos).map(([nombre, cumple]) => {
    const id = `req-${s.id}-${nombre}`.replace(/[^a-z0-9-]/gi, '');
    const caja = el('input', { type: 'checkbox', id, checked: cumple || null, disabled: s.estado !== 'pendiente' || null });
    caja.addEventListener('change', async () => {
      try { await api.admin.requisito(s.id, nombre, caja.checked); } catch (e) { caja.checked = !caja.checked; avisar(e.message); }
    });
    return el('li', {}, caja, el('label', { for: id }, nombre));
  }));
  const acciones = el('div', { class: 'post-pie' });
  const rep = s.pago_reportado;            // pago hecho con el link de Izipay que el dueño avisó y falta verificar
  const montoRep = rep ? `${rep.moneda === 'USD' ? 'US$' : 'S/'} ${rep.monto}` : '';
  if (rep && !['rechazada', 'retirada'].includes(s.estado)) {
    acciones.append(
      el('button', { class: 'boton boton-secundario', type: 'button', onclick: async () => {
        if (!(await confirmar({ titulo: t('adm.confirmar_pago'), mensaje: t('adm.confirmar_pago_msg', { negocio: s.negocio, op: rep.operacion, monto: montoRep }), aceptar: t('adm.confirmar_pago') }))) return;
        try { await api.admin.pago(s.id, `LINK-${rep.operacion}`, rep.monto, rep.moneda); avisar(t('adm.pago_confirmado')); recargar(); } catch (e) { avisar(e.message); }
      } }, t('adm.confirmar_pago')),
      el('button', { class: 'boton boton-borde', type: 'button', onclick: async () => {
        if (!(await confirmar({ titulo: t('adm.rechazar_reporte'), mensaje: t('adm.rechazar_reporte_msg', { negocio: s.negocio, op: rep.operacion }), aceptar: t('adm.rechazar_reporte'), peligro: true }))) return;
        try { await api.admin.rechazarReporte(s.id, ''); avisar(t('adm.reporte_rechazado')); recargar(); } catch (e) { avisar(e.message); }
      } }, t('adm.rechazar_reporte')));
  }
  if (s.estado === 'pendiente') {
    if (s.pago === 'pendiente' && !rep) {
      acciones.append(el('button', { class: 'boton boton-borde', type: 'button', onclick: async () => {
        const ref = (await pedirTexto({ titulo: t('adm.registrar_pago'), mensaje: t('adm.ref_pago', { monto: precioSoles(s.monto) }), aceptar: t('adm.registrar'), ayuda: t('adm.referencia') })) || '';
        if (!ref) return;
        try { await api.admin.pago(s.id, ref); avisar(t('adm.pago_registrado')); recargar(); } catch (e) { avisar(e.message); }
      } }, t('adm.registrar_pago')));
    }
    acciones.append(
      el('button', { class: 'boton boton-secundario', type: 'button', onclick: async () => {
        if (!(await confirmar({ titulo: t('adm.verificar_negocio'), mensaje: t('adm.verificar_msg'), aceptar: t('adm.aprobar') }))) return;
        try { await api.admin.decisionSolicitud(s.id, true, ''); avisar(t('adm.negocio_verificado')); recargar(); }
        catch (e) { avisar(e.message); }
      } }, t('adm.aprobar')),
      el('button', { class: 'boton boton-borde', type: 'button', onclick: async () => {
        const motivo = (await pedirTexto({ titulo: t('adm.rechazar_solicitud'), mensaje: t('adm.rechazar_solicitud_msg'), aceptar: t('adm.rechazar'), peligro: true, ayuda: t('adm.motivo') })) || '';
        if (!motivo) return;
        try { await api.admin.decisionSolicitud(s.id, false, motivo); avisar(t('adm.solicitud_rechazada')); recargar(); } catch (e) { avisar(e.message); }
      } }, t('adm.rechazar')));
  }
  const cambio = s.suscripcion && s.suscripcion.cambio;
  if (s.estado === 'aprobada' && cambio && cambio.pago === 'pendiente') {
    acciones.append(el('button', { class: 'boton boton-secundario', type: 'button', onclick: async () => {
      const ref = (await pedirTexto({ titulo: t('adm.registrar_pago'), mensaje: t('adm.ref_pago_plan', { plan: cambio.plan.nombre, precio: precioPlan(cambio.plan).split(' / ')[0] }), aceptar: t('adm.registrar'), ayuda: t('adm.referencia') })) || '';
      if (!ref) return;
      try { await api.admin.pago(s.id, ref); avisar(t('adm.pago_registrado')); recargar(); } catch (e) { avisar(e.message); }
    } }, t('adm.registrar_pago_plan', { plan: cambio.plan.nombre })));
  }
  const pago = { no_requerido: t('adm.sin_pago'), pendiente: t('adm.pago_pendiente', { precio: precioPlan(s.plan).split(' / ')[0] }), registrado: t('adm.pagado', { ref: s.referencia_pago }) + (/^SIM-/.test(s.referencia_pago || '') ? ` · ${t('adm.pago_simulado')}` : /^IZP-/.test(s.referencia_pago || '') ? ` · ${t('adm.pago_izipay')}` : '') }[s.pago];
  return el('article', { class: 'admin-fila tarjeta' },
    el('div', { class: 'admin-cabecera' }, icono('tienda'),
      el('div', { class: 'crece' }, el('strong', {}, s.negocio), el('span', {}, t('adm.pedido_por', { rubro: s.rubro_nombre, solicitante: s.solicitante }))),
      el('span', { class: `etiqueta-estado ${s.estado === 'pendiente' ? 'revision' : s.estado === 'rechazada' ? 'demo' : ''}` }, t(`negocio.est_${s.estado}`))),
    carruselNegocio(s.fotos, s.negocio),
    el('p', {}, s.descripcion),
    extrasNegocio(s),
    acreditacionGuia(s),
    el('p', { class: 'nota' }, t('adm.contacto', { contacto: s.contacto }), s.whatsapp ? ` · WhatsApp +${s.whatsapp}` : '', hrefSeguro(s.enlace) ? [' · ', el('a', { href: hrefSeguro(s.enlace), target: '_blank', rel: 'noopener' }, s.enlace)] : null),
    el('p', { class: 'nota' }, t('adm.plan_linea', { nivel: s.plan.nivel_nombre, plan: s.plan.nombre, precio: precioPlan(s.plan), pago })),
    resumenSuscripcion(s),
    rep ? el('div', { class: 'aviso-plan aviso-pago', role: 'status' }, el('strong', {}, t('adm.pago_rep', { op: rep.operacion, monto: montoRep, fecha: fechaHoraLima(rep.fecha), codigo: rep.codigo })),
      el('p', { class: 'nota' }, t('adm.pago_rep_verificar'))) : null,
    el('p', { class: 'nota' }, `RUC: ${s.ruc || t('adm.sin_ruc')}`, s.ruc ? [' · ', el('a', { href: hrefSeguro(CONSULTA_RUC), target: '_blank', rel: 'noopener noreferrer' }, t('adm.verificar_sunat')), ` ${t('adm.escribe_ruc')}`] : null),
    el('p', { class: 'nota' }, s.direccion || t('adm.sin_direccion'), s.lat != null && s.lon != null ? [' · ', el('a', { href: hrefSeguro(`https://www.google.com/maps/search/?api=1&query=${s.lat},${s.lon}`), target: '_blank', rel: 'noopener noreferrer' }, t('adm.ver_ubicacion'))] : ` · ${t('adm.sin_ubicacion_cap')}`),
    s.motivo ? el('p', { class: 'nota' }, t('negocio.motivo', { motivo: s.motivo })) : null,
    el('h3', { class: 'subtitulo' }, t('adm.requisitos')), requisitos, acciones);
}

async function negocios(panel) {
  const { items } = await api.admin.solicitudes();
  const recargar = () => negocios(panel);
  const pendientes = items.filter(s => s.estado === 'pendiente');
  const resueltas = items.filter(s => s.estado !== 'pendiente');
  vaciar(panel,
    el('p', { class: 'bajada' }, t('adm.negocios_bajada')),
    el('div', { class: 'post-pie' }, el('button', { class: 'boton boton-borde', type: 'button', onclick: async () => {
      if (!(await confirmar({ titulo: t('adm.vencimientos'), mensaje: t('adm.vencimientos_msg'), aceptar: t('adm.revisar_ahora') }))) return;
      try {
        const r = await api.admin.vencimientos();
        avisar(t('adm.vencimientos_res', { rev: r.revisados, venc: r.vencidos, camb: r.cambiados, avisos: r.avisos }));
        recargar();
      } catch (e) { avisar(e.message); }
    } }, t('adm.vencimientos_ahora'))),
    el('h2', { class: 'titulo-bloque' }, t('adm.por_verificar', { n: pendientes.length })),
    pendientes.length ? pendientes.map(s => tarjetaSolicitud(s, recargar)) : vacio(t('adm.sin_solicitudes'), t('adm.sin_solicitudes_texto')),
    resueltas.length ? [el('h2', { class: 'titulo-bloque' }, t('adm.resueltas')), resueltas.map(s => tarjetaSolicitud(s, recargar))] : null);
}

// Guías de turismo: ficha, acreditación privada, plan y reseñas. Administración puede editar todo (mismos límites que el guía).
async function guias(panel) {
  const { items } = await api.admin.solicitudes();
  const lista = items.filter(s => s.rubro === 'guia');
  const recargar = () => guias(panel);
  const resenasDe = async (s, caja) => {
    vaciar(caja, el('p', { class: 'cargando' }, t('adm.cargando')));
    try {
      const r = await api.admin.resenasGuia(s.id);
      vaciar(caja, r.items.length ? el('ul', { class: 'resenas' }, r.items.map(i => el('li', {},
        el('span', { class: 'resena-estrellas' }, '★'.repeat(i.estrellas) + '☆'.repeat(5 - i.estrellas)), el('strong', {}, ` ${i.autor}`),
        i.comentario ? el('p', {}, i.comentario) : null,
        el('button', { class: 'boton boton-borde peligro', type: 'button', onclick: async () => {
          if (!(await confirmar({ titulo: t('adm.guia_quitar_resena'), mensaje: t('adm.guia_quitar_resena_msg', { autor: i.autor }), aceptar: t('adm.guia_quitar_resena'), peligro: true }))) return;
          try { await api.admin.quitarResena(s.id, i.usuario_id); avisar(t('adm.guia_resena_quitada')); resenasDe(s, caja); } catch (e) { avisar(e.message); }
        } }, t('adm.guia_quitar_resena'))))) : el('p', { class: 'nota' }, t('guia.sin_resenas')));
    } catch (e) { vaciar(caja, el('p', { class: 'nota' }, e.message)); }
  };
  vaciar(panel,
    el('p', { class: 'bajada' }, t('adm.guias_bajada')),
    el('p', { class: 'nota' }, t('adm.guias_nota')),
    lista.length ? lista.map(s => {
      const f = s.ficha;
      const cajaResenas = el('div', { class: 'resenas-admin', hidden: true });
      return el('article', { class: 'admin-fila tarjeta' },
        el('div', { class: 'admin-cabecera' }, icono('escudo'),
          el('div', { class: 'crece' }, el('strong', {}, s.negocio), el('span', {}, `${s.solicitante} · ${s.suscripcion ? s.suscripcion.plan.nombre : s.plan.nombre}${s.suscripcion && s.suscripcion.fin ? ` · ${fechaHoraLima(s.suscripcion.fin)}` : ''}`)),
          el('span', { class: `etiqueta-estado ${s.estado === 'aprobada' ? 'verificado' : 'revision'}` }, s.estado)),
        acreditacionGuia(s),
        f ? el('p', { class: 'nota' }, `${f.apodo} · ${(f.servicios || []).map(id => t(`guia.srv.${id}`)).join(', ')}${f.plus ? ` · «${f.plus}»` : ''}`) : el('p', { class: 'nota' }, t('adm.guia_sin_ficha')),
        el('div', { class: 'post-pie' },
          !['rechazada', 'retirada'].includes(s.estado) ? el('button', { class: 'boton boton-secundario', type: 'button', onclick: () => ventanaEditarFicha(s, recargar, { admin: true }) }, t('guia.editar_ficha')) : null,
          s.estado === 'aprobada' ? el('button', { class: 'boton boton-borde', type: 'button', onclick: () => { cajaResenas.hidden = !cajaResenas.hidden; if (!cajaResenas.hidden) resenasDe(s, cajaResenas); } }, t('adm.guia_resenas')) : null,
          el('a', { class: 'boton boton-texto', href: '#/admin?seccion=lugares' }, t('adm.guia_ver_lugares'))),
        cajaResenas);
    }) : vacio(t('adm.guias_vacio'), t('adm.guias_vacio_texto')));
}

async function planes(panel) {
  const { planes: lista } = await api.admin.solicitudes();
  const form = el('form', { class: 'tarjeta form-plan' },
    el('h2', { class: 'titulo-bloque' }, t('adm.nuevo_plan')),
    el('label', { class: 'etiqueta', for: 'plan-nombre' }, t('adm.nombre')), el('input', { id: 'plan-nombre', name: 'nombre', required: true, maxlength: 60 }),
    el('label', { class: 'etiqueta', for: 'plan-desc' }, t('adm.que_incluye')), el('input', { id: 'plan-desc', name: 'descripcion', maxlength: 300 }),
    el('div', { class: 'fila-campos' },
      el('div', {}, el('label', { class: 'etiqueta', for: 'plan-nivel' }, t('adm.nivel')), el('select', { id: 'plan-nivel', name: 'nivel' },
        el('option', { value: 'basico' }, t('adm.nivel_basico')), el('option', { value: 'plus', selected: true }, 'Plus'), el('option', { value: 'premium' }, 'Premium'))),
      el('div', {}, el('label', { class: 'etiqueta', for: 'plan-moneda' }, t('adm.moneda')), el('select', { id: 'plan-moneda', name: 'moneda' },
        el('option', { value: 'PEN' }, t('adm.soles')), el('option', { value: 'USD' }, t('adm.dolares'))))),
    el('div', { class: 'fila-campos' },
      el('div', {}, el('label', { class: 'etiqueta', for: 'plan-precio' }, t('adm.precio')), el('input', { id: 'plan-precio', name: 'precio', type: 'number', min: 0, step: '0.01', required: true })),
      el('div', {}, el('label', { class: 'etiqueta', for: 'plan-dias' }, t('adm.duracion')), el('input', { id: 'plan-dias', name: 'duracion_dias', type: 'number', min: 1, max: 365, value: 30, required: true }),
        el('p', { class: 'nota', id: 'plan-dias-nota', hidden: true }, t('adm.sin_fecha_limite')))),
    el('label', { class: 'casilla' }, el('input', { type: 'checkbox', name: 'destacado' }), t('adm.destacado')),
    el('button', { class: 'boton boton-principal', type: 'submit' }, t('adm.crear_plan')));
  // El plan Básico no tiene fecha límite: sin días que elegir.
  const nivelNuevo = form.querySelector('#plan-nivel'), diasNuevo = form.querySelector('#plan-dias'), notaDias = form.querySelector('#plan-dias-nota');
  const sincronizarDias = () => {
    const basico = nivelNuevo.value === 'basico';
    diasNuevo.disabled = basico; diasNuevo.required = !basico; diasNuevo.hidden = basico; notaDias.hidden = !basico;
    if (!basico && !diasNuevo.value) diasNuevo.value = 30;
  };
  nivelNuevo.addEventListener('change', sincronizarDias);
  sincronizarDias();
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const d = new FormData(form);
    if (!(await confirmar({ titulo: t('adm.crear_plan'), mensaje: t('adm.crear_plan_msg', { nombre: d.get('nombre') }), aceptar: t('adm.crear_plan') }))) return;
    try {
      await api.admin.crearPlan({ nombre: d.get('nombre'), descripcion: d.get('descripcion'), precio: d.get('precio'),
        duracion_dias: d.get('nivel') === 'basico' ? 0 : Number(d.get('duracion_dias')), destacado: d.get('destacado') === 'on', nivel: d.get('nivel'), moneda: d.get('moneda') });
      avisar(t('adm.plan_creado')); planes(panel);
    } catch (e) { avisar(e.message); }
  });
  vaciar(panel,
    el('p', { class: 'bajada' }, t('adm.planes_bajada')),
    lista.map(p => el('article', { class: `admin-fila tarjeta admin-cabecera${p.activo ? '' : ' inactivo'}` },
      el('span', { class: `etiqueta-estado nivel-plan nivel-${p.nivel}` }, p.nivel_nombre),
      el('div', { class: 'crece' }, el('strong', {}, `${p.nombre} · ${precioPlan(p)}`),
        el('span', {}, `${p.nivel === 'basico' ? t('adm.sin_fecha_limite') : t('adm.n_dias', { n: p.duracion_dias })}${p.destacado ? ` · ${t('adm.destacado_min')}` : ''}${p.gratuidad_inicial ? ` · ${t('adm.una_vez_negocio')}` : ''}${p.activo ? '' : ` · ${t('adm.desactivado')}`}`)),
      el('button', { class: 'boton boton-borde', type: 'button', onclick: async () => {
        if (!(await confirmar({ titulo: p.activo ? t('adm.desactivar_plan') : t('adm.activar_plan'), mensaje: p.activo ? t('adm.desactivar_msg', { nombre: p.nombre }) : t('adm.activar_msg', { nombre: p.nombre }), aceptar: p.activo ? t('adm.desactivar') : t('adm.activar'), peligro: p.activo }))) return;
        try { await api.admin.activarPlan(p.id, !p.activo); planes(panel); } catch (e) { avisar(e.message); }
      } }, p.activo ? t('adm.desactivar') : t('adm.activar')),
      editorPrecio(p, () => planes(panel)),
      p.gratuidad_inicial || p.nivel === 'basico' || p.nivel === 'guia_prueba' ? null : editorLink(p, () => planes(panel)))),
    form);
}

// Link de Pago de Izipay del plan (monto fijo creado en panel.izipay.pe). Vacío = sin link.
function editorLink(p, recargar) {
  const link = el('input', { type: 'url', maxlength: 120, value: p.link_pago || '', placeholder: t('adm.link_ph'), 'aria-label': t('adm.link_de', { nombre: p.nombre }) });
  const form = el('form', { class: 'editor-precio editor-link' }, el('label', { class: 'etiqueta' }, t('adm.link_pago')), link,
    el('button', { class: 'boton boton-secundario', type: 'submit' }, t('adm.link_guardar')),
    el('p', { class: 'nota' }, t('adm.link_nota')));
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const valor = link.value.trim();
    if (!linkIzipayValido(valor)) { avisar(t('adm.link_invalido')); link.focus(); return; }
    const mensaje = valor ? t('adm.link_msg', { nombre: p.nombre, precio: precioPlan(p).split(' / ')[0] }) : t('adm.link_quitar_msg', { nombre: p.nombre });
    if (!(await confirmar({ titulo: t('adm.link_titulo'), mensaje, aceptar: t('btn.guardar_cambios'), peligro: !valor }))) return;
    try { await api.admin.editarPlan(p.id, { link_pago: valor }); avisar(t('adm.link_actualizado')); recargar(); } catch (e) { avisar(e.message); }
  });
  return form;
}

// Cambiar precio, moneda y duración de un plan existente. Los negocios ya aprobados conservan lo que pagaron.
function editorPrecio(p, recargar) {
  // El Básico gratuito no tiene fecha límite ni precio que editar.
  if (p.nivel === 'basico' && p.gratuidad_inicial) return el('p', { class: 'nota editor-precio' }, t('adm.sin_fecha_limite'));
  const basico = p.nivel === 'basico';
  const precio = el('input', { type: 'number', min: 0, step: '0.01', value: p.precio, 'aria-label': t('adm.precio_de', { nombre: p.nombre }), disabled: p.gratuidad_inicial || p.nivel === 'guia_prueba' || null });
  const moneda = el('select', { 'aria-label': t('adm.moneda_de', { nombre: p.nombre }) },
    el('option', { value: 'PEN', selected: p.moneda === 'PEN' || null }, 'S/'), el('option', { value: 'USD', selected: p.moneda === 'USD' || null }, 'US$'));
  const dias = basico ? null : el('input', { type: 'number', min: 1, max: 365, value: p.duracion_dias, 'aria-label': t('adm.dias_de', { nombre: p.nombre }) });
  const form = el('form', { class: 'editor-precio' }, moneda, precio, dias || el('span', { class: 'nota' }, t('adm.sin_fecha_limite')), dias ? el('span', { class: 'nota' }, t('adm.dias')) : null,
    el('button', { class: 'boton boton-secundario', type: 'submit' }, t('adm.guardar_precio')));
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const nuevo = { precio: precio.value, moneda: moneda.value, ...(basico ? {} : { duracion_dias: Number(dias.value) }) };
    if (!(await confirmar({ titulo: t('adm.cambiar_precio'), mensaje: t('adm.cambiar_precio_msg', { nombre: p.nombre, precio: precioPlan({ duracion_dias: p.duracion_dias, ...nuevo }) }), aceptar: t('btn.guardar_cambios') }))) return;
    try { await api.admin.editarPlan(p.id, p.gratuidad_inicial || p.nivel === 'guia_prueba' ? { duracion_dias: nuevo.duracion_dias } : nuevo); avisar(t('adm.precio_actualizado')); recargar(); }
    catch (e) { avisar(e.message); }
  });
  return form;
}


// ---------------------------------------------------------------- Terminales y paraderos
function formularioTerminal(term, lugares, alTerminar) {
  term = term || { tipo: 'paradero', destinos: [], fuentes: [] };
  const destinos = el('div', { class: 'ofertas-editor' });
  const filaDestino = (d = {}) => {
    const sel = el('select', { name: 'dest_slug', 'aria-label': t('adm.lugar_destino') }, el('option', { value: '' }, t('adm.elige_lugar')),
      lugares.map(l => el('option', { value: l.slug, selected: l.slug === d.slug || null }, l.nombre)));
    const f = el('div', { class: 'destino-fila' }, sel,
      el('input', { name: 'dest_tiempo', placeholder: t('adm.ter_tiempo_ph'), maxlength: 80, value: d.tiempo || '', 'aria-label': t('adm.ter_tiempo') }),
      el('input', { name: 'dest_tarifa', placeholder: t('adm.ter_pasaje_ph'), maxlength: 160, value: d.tarifa || '', 'aria-label': t('adm.ter_pasaje') }),
      el('input', { name: 'dest_nota', placeholder: t('adm.ter_nota_ph'), maxlength: 200, value: d.nota || '', 'aria-label': t('adm.ter_nota') }),
      el('button', { class: 'boton-icono', type: 'button', 'aria-label': t('adm.quitar_destino'), onclick: () => f.remove() }, icono('cerrar')));
    destinos.append(f);
  };
  (term.destinos.length ? term.destinos : [{}]).forEach(filaDestino);
  const fuente = (term.fuentes || [])[0] || {};
  const nota = el('p', { class: 'nota', role: 'status', 'aria-live': 'polite' });
  const form = el('form', { class: 'tarjeta form-plan form-lugar', novalidate: true },
    el('h2', { class: 'titulo-bloque' }, term.id ? t('adm.corregir', { nombre: term.nombre }) : t('adm.nuevo_terminal')),
    campo('ter-nombre', t('adm.nombre'), el('input', { id: 'ter-nombre', name: 'nombre', required: true, maxlength: 120, value: term.nombre || '', placeholder: t('adm.ter_nombre_ph') })),
    campo('ter-tipo', t('adm.tipo'), el('select', { id: 'ter-tipo', name: 'tipo' },
      el('option', { value: 'terminal', selected: term.tipo === 'terminal' || null }, t('adm.ter_buses')),
      el('option', { value: 'paradero', selected: term.tipo === 'paradero' || null }, t('adm.ter_paradero')))),
    campo('ter-ref', t('adm.ter_ref'), el('input', { id: 'ter-ref', name: 'referencia', required: true, maxlength: 200, value: term.referencia || '', placeholder: t('adm.ter_ref_ph') })),
    el('div', { class: 'foto-campos' },
      campo('ter-horario', t('adm.ter_horario'), el('input', { id: 'ter-horario', name: 'horario', maxlength: 40, value: term.horario || '', placeholder: '24 h  ·  05:30 – 19:00' })),
      campo('ter-frec', t('adm.ter_frec'), el('input', { id: 'ter-frec', name: 'frecuencia', maxlength: 40, value: term.frecuencia || '', placeholder: t('adm.ter_frec_ph') }))),
    el('div', { class: 'foto-campos' },
      campo('ter-pasaje', t('adm.ter_pasaje_resumen'), el('input', { id: 'ter-pasaje', name: 'pasaje', maxlength: 60, value: term.pasaje || '', placeholder: 'S/ 5 – 10' })),
      campo('ter-mapa', t('adm.ter_mapa'), el('input', { id: 'ter-mapa', name: 'mapa', maxlength: 200, value: term.mapa || '', placeholder: t('adm.ter_mapa_ph') }))),
    campo('ter-desc', t('adm.ter_desc'), el('input', { id: 'ter-desc', name: 'descripcion', maxlength: 240, value: term.descripcion || '', placeholder: t('adm.ter_desc_ph') })),
    el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('adm.ubicacion_mapa')),
      selectorUbicacion({ lat: term.lat ?? null, lon: term.lon ?? null, ayuda: t('adm.ter_mapa_ayuda') })),
    el('fieldset', { class: 'grupo' }, el('legend', { class: 'etiqueta' }, t('adm.ter_destinos')),
      el('p', { class: 'nota' }, t('adm.ter_destinos_nota')), destinos,
      el('button', { class: 'boton boton-borde', type: 'button', onclick: () => filaDestino() }, icono('mas'), t('adm.agregar_destino'))),
    el('div', { class: 'foto-campos' },
      campo('ter-fnombre', t('adm.ter_fuente_nombre'), el('input', { id: 'ter-fnombre', name: 'fuente_nombre', maxlength: 80, value: fuente.nombre || '', placeholder: t('adm.ter_fuente_ph') })),
      campo('ter-furl', t('adm.ter_fuente_enlace'), el('input', { id: 'ter-furl', name: 'fuente_url', type: 'url', maxlength: 500, value: fuente.url || '', placeholder: 'https://' }))),
    nota,
    el('div', { class: 'post-pie' },
      el('button', { class: 'boton boton-principal', type: 'submit' }, term.id ? t('btn.guardar_cambios') : t('adm.publicar_terminal')),
      el('button', { class: 'boton boton-texto', type: 'button', onclick: () => alTerminar(false) }, t('btn.cancelar'))));
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const d = new FormData(form);
    const [slugs, tiempos, tarifas, notas] = ['dest_slug', 'dest_tiempo', 'dest_tarifa', 'dest_nota'].map(k => d.getAll(k));
    const datos = {
      nombre: String(d.get('nombre') || '').trim(), tipo: d.get('tipo'), referencia: String(d.get('referencia') || '').trim(),
      horario: d.get('horario'), frecuencia: d.get('frecuencia'), pasaje: d.get('pasaje'), mapa: d.get('mapa'), descripcion: d.get('descripcion'),
      lat: d.get('lat') ? Number(d.get('lat')) : null, lon: d.get('lon') ? Number(d.get('lon')) : null, foto_url: term.foto_url || '',
      destinos: slugs.map((slug, i) => ({ slug, tiempo: tiempos[i], tarifa: tarifas[i], nota: notas[i] })).filter(x => x.slug),
      // La primera fuente se edita aquí; las demás se conservan tal cual.
      fuentes: [...(d.get('fuente_url') ? [{ nombre: d.get('fuente_nombre') || 'Fuente', url: d.get('fuente_url') }] : []), ...(term.fuentes || []).slice(1)].slice(0, 4),
    };
    if (datos.lat === null) { nota.textContent = t('adm.ter_marca'); return; }
    if (!(await confirmar({ titulo: term.id ? t('btn.guardar_cambios') : t('adm.publicar_terminal'), mensaje: term.id ? t('adm.lugar_actualizar', { nombre: datos.nombre }) : t('adm.ter_publicar_msg', { nombre: datos.nombre }), aceptar: term.id ? t('btn.guardar_cambios') : t('adm.publicar') }))) return;
    nota.textContent = t('adm.guardando');
    try {
      if (term.id) await api.admin.editarTerminal(term.id, datos); else await api.admin.crearTerminal(datos);
      avisar(term.id ? t('adm.ter_actualizado') : t('adm.ter_publicado')); alTerminar(true);
    } catch (e) { nota.textContent = e.message; }
  });
  return form;
}

async function terminalesAdmin(panel) {
  const [{ items }, lug] = await Promise.all([api.terminales(), api.lugares({ limite: 48 })]);
  const recargar = () => terminalesAdmin(panel);
  const abrir = term => { vaciar(panel, formularioTerminal(term, lug.items, () => recargar())); panel.scrollIntoView({ behavior: 'smooth', block: 'start' }); };
  const nombres = new Map(lug.items.map(l => [l.slug, l.nombre]));
  vaciar(panel,
    el('div', { class: 'admin-cabecera barra-lugares' },
      el('p', { class: 'bajada crece' }, t('adm.ter_bajada')),
      el('button', { class: 'boton boton-principal', type: 'button', onclick: () => abrir(null) }, icono('mas'), t('adm.agregar_terminal'))),
    items.length ? items.map(term => el('article', { class: 'admin-fila tarjeta fila-lugar' },
      el('span', { class: 'terminal-icono', 'aria-hidden': 'true' }, icono('bus')),
      el('div', { class: 'crece' }, el('strong', {}, term.nombre),
        el('span', { class: 'nota fila-tipo' }, [term.tipo_nombre, term.horario, term.pasaje && t('adm.ter_pasaje_valor', { valor: term.pasaje })].filter(Boolean).join(' · ')),
        el('span', { class: 'nota' }, `${t('adm.lleva_a')} `, term.destinos.map(d => nombres.get(d.slug) || d.slug).join(', ') || '—')),
      el('div', { class: 'post-pie' },
        el('a', { class: 'boton boton-texto', href: `#/mapa?terminal=${term.id}` }, t('adm.ver_mapa')),
        el('button', { class: 'boton boton-borde', type: 'button', onclick: () => abrir(term) }, t('adm.corregir_btn')),
        el('button', { class: 'boton boton-borde peligro', type: 'button', onclick: async ev => {
          if (!(await confirmar({ titulo: t('adm.eliminar_terminal'), mensaje: t('adm.eliminar_terminal_msg', { nombre: term.nombre }), aceptar: t('adm.si_eliminar'), peligro: true }))) return;
          const b = ev.currentTarget; b.disabled = true;
          try { await api.admin.eliminarTerminal(term.id); avisar(t('adm.ter_eliminado')); recargar(); } catch (err) { b.disabled = false; avisar(err.message); }
        } }, icono('papelera'), t('adm.eliminar'))))) : vacio(t('adm.sin_terminales'), t('adm.agrega_primero')));
}

const SECCIONES = { lugares, terminales: terminalesAdmin, eventos, moderacion, reportes, contenido, cuentas, negocios, guias, planes, musica: musicaAdmin };

export async function render(vista, ruta) {
  if (!estado.usuario || !estado.usuario.admin) {
    vaciar(vista, vacio(t('adm.solo_admin'), t('adm.solo_admin_texto'), el('a', { class: 'boton boton-secundario', href: '#/inicio' }, t('adm.volver_inicio'))));
    return;
  }
  const actual = SECCIONES[ruta.filtros.seccion] ? ruta.filtros.seccion : 'lugares';
  const panel = el('div', { role: 'tabpanel' }, el('p', { class: 'cargando' }, t('adm.cargando')));
  let resumen = null;
  try { resumen = await api.admin.resumen(); } catch (e) { vaciar(vista, error(e.message)); return; }
  // Cifras en tarjetas: se resaltan y llevan a su sección solo cuando hay algo pendiente.
  const pendiente = (n, texto, seccion, icn) => el(n ? 'a' : 'div', { class: `admin-cifra${n ? ' con-pendientes' : ''}`, href: n ? `#/admin?seccion=${seccion}` : null },
    icono(icn, 'ico'), el('b', {}, n), el('span', {}, texto));
  const ICONOS = { lugares: 'explorar', terminales: 'bus', eventos: 'calendario', moderacion: 'escudo', reportes: 'bandera',
    contenido: 'foto', cuentas: 'perfil', negocios: 'tienda', guias: 'escudo', planes: 'estrella', musica: 'volumen' };
  vaciar(vista, el('section', { class: 'ancho admin' },
    el('h1', { class: 'titulo-vista' }, t('adm.titulo')),
    el('div', { class: 'admin-cifras-tarjetas' },
      pendiente(resumen.publicaciones_pendientes, t('adm.c_pubs'), 'moderacion', 'foto'),
      pendiente(resumen.comentarios_pendientes, t('adm.c_coms'), 'moderacion', 'comentario'),
      pendiente(resumen.reportes_pendientes ?? 0, t('adm.c_reportes'), 'reportes', 'bandera'),
      pendiente(resumen.solicitudes_pendientes, t('adm.c_negocios'), 'negocios', 'tienda'),
      pendiente(resumen.cuentas_suspendidas, t('adm.c_cuentas'), 'cuentas', 'perfil')),
    el('nav', { class: 'admin-secciones', role: 'tablist', 'aria-label': t('adm.secciones') }, PESTANAS.map(id =>
      el('a', { role: 'tab', href: `#/admin?seccion=${id}`, 'aria-selected': String(id === actual) }, icono(ICONOS[id] || 'escudo', 'ico'), t(`adm.tab.${id}`)))),
    panel));
  try { await SECCIONES[actual](panel); } catch (e) { vaciar(panel, error(e.message, () => SECCIONES[actual](panel))); }
}
