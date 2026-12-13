"""Willaq Uma, el sabio guía de LlegueYa.

Su nombre recuerda al Willaq Umu, el sabio consejero del mundo inca. No
gestiona ni decide el viaje del usuario: lo orienta para que viaje cómodo.
Recomienda SOLO con lo publicado en la plataforma (lugares del Catálogo,
fiestas del Calendario y experiencias aprobadas de la Comunidad). Si algo no
está publicado lo dice; los pocos datos generales que agrega van marcados.
No inventa lugares, precios, horarios ni opiniones de viajeros.

Aplica la misma regla de acceso que la web: sin sesión da la vista previa;
el «cómo llegar» y los consejos completos requieren iniciar sesión.
"""
import hashlib
import json
import re
import threading
from dataclasses import replace
from datetime import date
from typing import Callable, Optional

from services.compartido.cache import CacheTTL
from services.compartido.limite import LimiteSimple

from .textos import (
    IDIOMA_POR_DEFECTO, MARCADORES_DIRECTOS, intros_de_citas, nombre_gusto, normalizar_idioma, opciones as _op, texto as _t,
)
from .vocabulario import traducir_pregunta
from .dominio import (  # noqa: F401  (se reexportan para quien importe desde aplicacion)
    DIAS_EN_TEXTO,
    EXTRAS,
    GUSTOS,
    INTERESES,
    NOTA_FAMILIA,
    PRESENTACION,
    TEMAS,
    TIPO_POR_PALABRA,
    VACIAS,
    NEGATIVA_SEGURA,
    Experiencia,
    Redactor,
    Respuesta,
    es_intento_de_inyeccion,
    limpiar_salida,
    salida_valida,
    normalizar,
    palabras,
    raiz,
)

# Qué rubros del directorio verificado responde cada tema (nunca se recomienda nada de fuera de LlegueYa).
RUBROS_POR_TEMA = {
    'comida': ('restaurante',),
    'paquete': ('operador', 'transporte'),
    'hospedaje': ('hospedaje',),
}
# Fotos y videos que cada nivel muestra (igual que NIVELES de Publicidad; un test comprueba que coinciden).
TOPE_FOTOS = {'basico': 2, 'plus': 4, 'premium': 10}
TOPE_VIDEOS = {'basico': 0, 'plus': 1, 'premium': 3}
# Los negocios con plan superior se recomiendan primero y con más detalle (siempre solo lo publicado en LlegueYa).
PRIORIDAD_PLAN = {'premium': 2, 'plus': 1, 'basico': 0}

# Datos de contacto y enlaces: los pone siempre el motor, tal cual; nunca pasan por el modelo de IA.
# También los avisos de «precio referencial» y «confírmalo/confírmalas», para que la IA no los pierda.
_DIRECTO = re.compile('https?://|' + '|'.join(MARCADORES_DIRECTOS), re.IGNORECASE)
_NUMERO_LARGO = re.compile(r'\+?\d[\d\s\-()]{6,}\d')


class TopeDiario:
    """Máximo de llamadas por día a la IA para toda la plataforma (en memoria)."""
    def __init__(self, maximo=500, hoy=date.today):
        self.maximo, self.hoy, self.dia, self.usadas = maximo, hoy, None, 0
        self._cerrojo = threading.Lock()

    def permitir(self) -> bool:
        with self._cerrojo:
            if self.hoy() != self.dia:
                self.dia, self.usadas = self.hoy(), 0
            if self.usadas >= self.maximo:
                return False
            self.usadas += 1
            return True


class WillaqUma:
    MAX_PREGUNTA = 500

    def __init__(self, lugares: Callable[[], list], eventos: Callable[[], list],
                 experiencias: Callable[[], list] = lambda: [],
                 negocios: Callable[[], list] = lambda: [], transporte: Callable[[], dict] = lambda: {},
                 redactor: Optional[Redactor] = None, cache: Optional[CacheTTL] = None,
                 limite_usuario: Optional[LimiteSimple] = None, tope_diario: Optional[TopeDiario] = None):
        self.lugares, self.eventos, self.experiencias = lugares, eventos, experiencias
        self.negocios, self.transporte = negocios, transporte   # solo lo publicado y verificado en LlegueYa
        # IA opcional: solo redacta; sin redactor todo sigue con el motor de reglas.
        self.redactor = redactor
        self.cache = cache if cache is not None else CacheTTL(ttl=600.0, maximo=500)
        self.limite_usuario = limite_usuario if limite_usuario is not None else LimiteSimple(maximo=10, ventana=60.0)
        self.tope_diario = tope_diario if tope_diario is not None else TopeDiario()

    def presentacion(self, idioma: str = IDIOMA_POR_DEFECTO) -> Respuesta:
        idioma = normalizar_idioma(idioma)
        sug = list(_op('sug_presentacion', idioma))
        # La primera sugerencia es el viaje: la web abre las preguntas guiadas sin depender del idioma del texto.
        return Respuesta(list(_op('presentacion', idioma)), sugerencias=sug, acciones=['plan'] + [None] * (len(sug) - 1))

    # -------------------------------------------------------------------
    def responder(self, pregunta: str, autenticado: bool, nombre: Optional[str] = None,
                  usuario_id: Optional[str] = None, idioma: str = IDIOMA_POR_DEFECTO,
                  dias: Optional[int] = None, intereses: Optional[list] = None) -> Respuesta:
        """El motor de reglas elige los datos; la IA (si hay) solo reescribe los párrafos y siempre hay respaldo.

        `idioma` (es, en, zh, pt, qu; otro valor = es) define en qué idioma salen las frases fijas y la redacción de la IA.
        """
        idioma = normalizar_idioma(idioma)
        pregunta = (pregunta or '').strip()[:self.MAX_PREGUNTA]
        r = self._reglas(pregunta, autenticado, nombre, idioma, dias, intereses)
        if es_intento_de_inyeccion(pregunta):
            return replace(r, parrafos=[_t('negativa', idioma)] + r.parrafos)
        if self.redactor is None:
            return r
        hechos, directos, cita = self._hechos(r)
        if not hechos:
            return r
        texto = self._redactar(pregunta, hechos, usuario_id, idioma)
        if not texto:
            return r
        parrafos = [p.strip() for p in texto.split('\n') if p.strip()] + directos + cita
        return replace(r, parrafos=parrafos, redactado_con_ia=True)

    @staticmethod
    def _hechos(r: Respuesta):
        """Hechos mínimos para el modelo: sin IDs, contactos, autores ni nombre del usuario."""
        if not (r.lugares or r.eventos or r.negocios or r.plan):
            return None, [], []
        intros = intros_de_citas()
        datos = [p for p in r.parrafos if p not in intros and not _DIRECTO.search(p)]
        directos = [p for p in r.parrafos if _DIRECTO.search(p)]
        if not datos:
            return None, [], []
        # El nombre del usuario solo aparece en las cortesías, que no van a la IA; aquí no hay nada que quitar.
        hechos = {'datos': [_NUMERO_LARGO.sub('', p) for p in datos],
                  'lugares': [l['nombre'] for l in r.lugares],
                  'eventos': [e['titulo'] for e in r.eventos],
                  'negocios': [{'nombre': n['nombre'], 'rubro': n['rubro']} for n in r.negocios],
                  'plan': [{'dia': d['numero'], 'titulo': d['titulo'], 'lugares': [l['nombre'] for l in d['lugares']]}
                           for d in (r.plan or {}).get('dias', [])]}
        return {k: v for k, v in hechos.items() if v}, directos, [p for p in r.parrafos if p in intros][:1]

    def _redactar(self, pregunta: str, hechos: dict, usuario_id: Optional[str],
                  idioma: str = IDIOMA_POR_DEFECTO) -> Optional[str]:
        # El idioma forma parte de la clave: una respuesta en inglés no se sirve a quien pidió español.
        clave = hashlib.sha256((idioma + '\n' + normalizar(pregunta) + '\n'
                                + json.dumps(hechos, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()
        if (guardado := self.cache.obtener(clave)) is not None:
            return guardado
        if not self.limite_usuario.permitir(usuario_id or 'anonimo') or not self.tope_diario.permitir():
            return None
        try:
            # Los redactores que no conocen idiomas (solo español) se llaman como siempre.
            bruto = (self.redactor.redactar(pregunta, hechos) if idioma == IDIOMA_POR_DEFECTO
                     else self.redactor.redactar(pregunta, hechos, idioma=idioma)) or ''
        except Exception:  # cualquier falla del proveedor: se usan las reglas, sin error para el usuario
            return None
        # Se filtra el texto tal cual llegó (antes de quitar marcas) y otra vez ya limpio.
        texto = limpiar_salida(bruto)
        if not salida_valida(bruto, hechos) or not salida_valida(texto, hechos):
            return None
        self.cache.guardar(clave, texto)   # solo éxitos; los hechos no llevan datos personales
        return texto

    def _reglas(self, pregunta: str, autenticado: bool, nombre: Optional[str], idioma: str = IDIOMA_POR_DEFECTO,
                dias: Optional[int] = None, intereses: Optional[list] = None) -> Respuesta:
        i = idioma
        elegir = self._elegidor(pregunta)
        if dias is not None or intereses:
            # La interfaz ya preguntó los días y los gustos: se arma el plan sin interpretar el texto.
            return self._armar_viaje(normalizar(pregunta), [], elegir, i, dias=dias, intereses=intereses)
        # Las palabras clave de en/zh/pt/qu se pasan a su equivalente español; el motor razona igual en todos los idiomas.
        pregunta = traducir_pregunta(pregunta, i, self._nombres_conocidos() if i == 'qu' else ())
        texto = normalizar(pregunta)
        temas = {t for t, claves in TEMAS.items() if any(re.search(r'\b' + re.escape(c) + r'\b', texto) for c in claves)}

        cortesia = {normalizar(c) for t in ('saludo', 'gracias') for frase in TEMAS[t] for c in frase.split()}
        cortesia |= {'gusta', 'gustan', 'encanta', 'interesa', 'segun', 'recomiendame', 'recomienda'}
        contenido = [w for w in palabras(pregunta, i) if w not in cortesia]
        if not contenido and temas & {'saludo', 'gracias'}:
            return self._cortesia(temas, nombre, elegir, i)

        if 'quien' in temas:
            return self.presentacion(i)

        if 'viaje' in temas or re.search(r'\b(\d|un|una|dos|tres|cuatro|cinco)\s+dias?\b', texto):
            return self._armar_viaje(texto, [g for g in GUSTOS if g in contenido], elegir, i)

        if 'evento' in temas:
            return self._eventos(texto, elegir, i)

        encontrados, por_nombre = self._buscar(pregunta, i)
        if temas & RUBROS_POR_TEMA.keys():
            return self._negocios(temas, encontrados if por_nombre else [], elegir, i)
        gustos = [g for g in GUSTOS if g in contenido]
        if encontrados and por_nombre:
            return self._sobre_lugares(encontrados, temas, autenticado, elegir, i)
        if gustos or 'recomendar' in temas:
            return self._recomendar(gustos, elegir, i)
        if encontrados:
            return self._sobre_lugares(encontrados, temas, autenticado, elegir, i)

        for tema in ('altura', 'clima'):
            if tema in temas:
                return Respuesta(
                    [elegir(_op('altura_intro', i)), _t('extra_' + tema, i)],
                    dato_general=True, sugerencias=self._sugerencias(i))
        return Respuesta(_op('no_encontre', i), sugerencias=self._sugerencias(i))

    # -------------------------------------------------------------------
    @staticmethod
    def _elegidor(pregunta):
        semilla = int(hashlib.sha256(pregunta.encode()).hexdigest(), 16)
        return lambda opciones: opciones[semilla % len(opciones)]

    def _sugerencias(self, idioma=IDIOMA_POR_DEFECTO):
        return _op('sug_general', idioma)

    def _cortesia(self, temas, nombre, elegir, idioma=IDIOMA_POR_DEFECTO):
        quien = f"{'，' if idioma == 'zh' else ', '}{nombre.split()[0]}" if nombre else ''
        if 'gracias' in temas:
            return Respuesta([elegir(_op('gracias_opts', idioma, quien=quien)), _t('gracias_extra', idioma)],
                             sugerencias=self._sugerencias(idioma))
        return Respuesta([_t('saludo_1', idioma, quien=quien), _t('saludo_2', idioma)],
                         sugerencias=_op('sug_saludo', idioma))

    def _nombres_conocidos(self) -> set:
        """Palabras de los lugares del catálogo (sin tildes): el quechua solo les quita sufijos a estos nombres."""
        return {w for l in self.lugares() for w in re.findall(r'[a-z]+', normalizar(f'{l.nombre} {l.destino} {l.zona}'))}

    def _buscar(self, pregunta, idioma=IDIOMA_POR_DEFECTO) -> list:
        ws = palabras(pregunta, idioma)
        tipos = {TIPO_POR_PALABRA[w] for w in ws if w in TIPO_POR_PALABRA}
        raices = {raiz(w) for w in ws}
        puntuados = []
        for l in self.lugares():
            nombre = {raiz(w) for w in palabras(l.nombre)}
            lugar = {raiz(w) for w in palabras(f'{l.destino} {l.zona}')}
            cuerpo = {raiz(w) for w in palabras(f'{l.resumen} {l.descripcion}')}
            puntos = 5 * len(raices & nombre) + 3 * len(raices & lugar) + len(raices & cuerpo)
            if l.tipo in tipos:
                puntos += 4
            if puntos >= 3:
                # «Me gusta la historia» no debe tomarse como el nombre «Santuario Histórico».
                propias = {raiz(w) for w in ws if w not in GUSTOS}
                puntuados.append((puntos, l, bool(propias & nombre)))
        puntuados.sort(key=lambda x: -x[0])
        if puntuados and puntuados[0][0] >= 8:
            # Si un lugar destaca claramente, nos centramos en él.
            mejor = puntuados[0][0]
            puntuados = [p for p in puntuados if p[0] >= mejor - 2]
        por_nombre = bool(puntuados) and puntuados[0][2]
        return [l for _, l, _ in puntuados[:3]], por_nombre

    def _negocios(self, temas, lugares, elegir, i=IDIOMA_POR_DEFECTO):
        slugs = {l.slug for l in lugares}
        parrafos, vistos, nombres = [], set(), []
        for tema in [t for t in RUBROS_POR_TEMA if t in temas]:
            rubros = RUBROS_POR_TEMA[tema]
            # Primero Premium, luego Plus y al final Básico (el orden estable respeta el del directorio).
            todos = sorted((n for n in self.negocios() if n.rubro in rubros),
                           key=lambda n: -PRIORIDAD_PLAN.get(getattr(n, 'nivel', 'basico'), 0))
            cercanos = [n for n in todos if n.lugar_slug in slugs] if slugs else []
            elegidos = (cercanos or todos)[:4]
            if not elegidos:
                parrafos.append(_t('negocios_vacio', i, tema=_t('tema_' + tema, i)))
                continue
            parrafos.append(elegir(_op('negocios_intro', i, tema=_t('tema_' + tema, i))))
            for n in elegidos:
                if n.id in vistos:
                    continue
                vistos.add(n.id)
                nombres.append({'nombre': n.negocio, 'rubro': n.rubro})
                parrafos.append(self._linea_negocio(n, i))
        return Respuesta(parrafos, negocios=nombres,
                         lugares=[{'slug': l.slug, 'nombre': l.nombre} for l in lugares],
                         fuentes=[{'nombre': _t('fuente_servicios', i), 'url': '#/servicios'}],
                         sugerencias=self._sugerencias(i))

    @staticmethod
    def _linea_negocio(n, i=IDIOMA_POR_DEFECTO) -> str:
        """Cuanto mayor es el plan del negocio, más detalle comparte Willaq Uma (solo lo que el negocio publicó)."""
        nivel = getattr(n, 'nivel', 'basico')
        precio = lambda o: o['nombre'] + (_t('precio_desde', i, p=o['precio_desde']) if o.get('precio_desde') is not None else '')
        cuantas = {'premium': 4, 'plus': 3}.get(nivel, 2)
        linea = ('★ ' if nivel == 'premium' else '') + n.negocio + (f', {n.direccion}' if n.direccion else '')
        descripcion = n.descripcion if nivel != 'basico' or len(n.descripcion) <= 160 else n.descripcion[:157].rstrip() + '…'
        linea += f': {descripcion}'
        ofertas = '; '.join(precio(o) for o in n.ofertas[:cuantas])
        if ofertas:
            linea += _t('ofrece', i, x=ofertas)
        if nivel in ('plus', 'premium'):
            if getattr(n, 'whatsapp', ''):
                linea += _t('whatsapp', i, w=n.whatsapp)
            if getattr(n, 'carta_archivo', None):
                linea += _t('carta_ficha', i)       # solo avisa que existe: el contenido del archivo no se lee ni se inventa
            promedio, total = getattr(n, 'calificacion', None) or (None, 0)
            if promedio is not None and total >= 3:
                p = f'{promedio:.1f}'
                linea += _t('estrellas', i, p=p.replace('.', ',') if i in ('es', 'pt', 'qu') else p, n=total)
            # Solo lo que el nivel vigente deja ver (el negocio puede tener guardadas más fotos de un plan anterior).
            fotos = min(len(getattr(n, 'fotos', [])), TOPE_FOTOS[nivel])
            videos = min(len(getattr(n, 'videos', [])), TOPE_VIDEOS[nivel])
            if fotos or videos:
                linea += _t('ficha', i, x=_t('y', i).join(
                    x for x in (_t('n_fotos', i, n=fotos) if fotos else '',
                                _t('n_videos' if videos > 1 else 'n_video', i, n=videos) if videos else '') if x))
        if nivel == 'premium':
            if getattr(n, 'horario', ''):
                linea += _t('horario', i, h=n.horario)
            capacidad = [_t('n_habitaciones', i, n=n.habitaciones) if getattr(n, 'habitaciones', None) else '',
                         _t('aforo', i, n=n.capacidad) if getattr(n, 'capacidad', None) else '']
            if any(capacidad):
                linea += _t('tiene', i, x=_t('y', i).join(c for c in capacidad if c))
            if getattr(n, 'servicios', []):
                linea += _t('incluye', i, x=', '.join(n.servicios[:6]))
            if getattr(n, 'carta', []):
                linea += _t('carta', i, x='; '.join(precio(o) for o in n.carta[:3]))
            if getattr(n, 'contacto', ''):
                linea += _t('telefono', i, c=n.contacto)
        return linea

    def _experiencias_de(self, slugs) -> list:
        return [e for e in self.experiencias() if e.lugar_slug in slugs and e.texto]

    @staticmethod
    def _cita(e) -> dict:
        texto = e.texto if len(e.texto) <= 160 else e.texto[:157].rsplit(' ', 1)[0] + '…'
        return {'autor': e.autor.split()[0] if e.autor else 'Un viajero', 'texto': texto,
                'lugar_slug': e.lugar_slug, 'publicacion_id': e.publicacion_id}

    def _recomendar(self, gustos, elegir, i=IDIOMA_POR_DEFECTO):
        if not gustos:
            return Respuesta([_t('rec_sin_gustos', i)], sugerencias=_op('sug_gustos', i))
        nombres = []
        for g in gustos:
            if GUSTOS[g][0] not in nombres:
                nombres.append(GUSTOS[g][0])
        union = lambda ns: (' y ' if i == 'es' else _t('y', i)).join(nombre_gusto(x, i) for x in ns)
        candidatos = [l for l in self.lugares() if any(GUSTOS[g][1](l) for g in gustos)]
        if not candidatos:
            return Respuesta(_op('rec_sin_candidatos', i, g=nombre_gusto(nombres[0], i)), sugerencias=self._sugerencias(i))
        # Primero los lugares con más experiencias reales de viajeros; luego el orden del catálogo.
        conteo = {}
        for e in self.experiencias():
            conteo[e.lugar_slug] = conteo.get(e.lugar_slug, 0) + 1
        orden = {l.slug: k for k, l in enumerate(self.lugares())}
        elegidos = sorted(candidatos, key=lambda l: (-conteo.get(l.slug, 0), orden[l.slug]))[:3]
        parrafos = [elegir(_op('rec_intro', i, g=union(nombres)))]
        if any(g in ('familia', 'ninos', 'tranquilo') for g in gustos):
            parrafos.append(_t('nota_familia', i))
        parrafos += [f'{l.nombre}: {l.resumen}' for l in elegidos]
        citas = [self._cita(e) for e in self._experiencias_de({l.slug for l in elegidos})][:2]
        if citas:
            parrafos.append(_t('intro_citas', i))
        parrafos.append(_t('rec_llegar', i))
        return Respuesta(parrafos, lugares=[{'slug': l.slug, 'nombre': l.nombre} for l in elegidos],
                         fuentes=[{'nombre': _t('fuente_catalogo', i), 'url': '#/explorar'}],
                         experiencias=citas,
                         sugerencias=_op('sug_lugar', i, nombre=elegidos[0].nombre))

    def _sobre_lugares(self, lugares, temas, autenticado, elegir, i=IDIOMA_POR_DEFECTO):
        principal = lugares[0]
        parrafos = [elegir(_op('lugar_intro', i, nombre=principal.nombre)), principal.resumen]
        requiere = False
        if autenticado:
            if 'llegar' in temas and principal.como_llegar:
                parrafos.append(_t('para_llegar', i, t=principal.como_llegar))
                t = self.transporte().get(principal.slug)
                if t:
                    parrafos.append(_t('terminales', i, lista='; '.join(
                        f"{p['nombre']} ({p['referencia']})" for p in t['paraderos']),
                        tarifa=t['tarifa'], tiempo=t['tiempo']))
            elif principal.recomendaciones:
                parrafos.append(_t('consejo', i, t=principal.recomendaciones[0][0].lower() + principal.recomendaciones[0][1:]))
        else:
            requiere = True
            parrafos.append(_t('requiere_sesion', i))
        # Entrada: siempre que la pidan y, si se paga, aunque no la pidan (para que nadie se lleve sorpresas).
        costo = getattr(principal, 'entrada_costo', '')
        compra = getattr(principal, 'entrada_compra', '')
        if costo and ('entrada' in temas or compra):
            donde = {'lugar': _t('entrada_lugar', i), 'web': _t('entrada_web', i),
                     'ambos': _t('entrada_ambos', i)}.get(compra, '')
            enlace = _t('compra_anticipada', i, url=principal.entrada_url) if getattr(principal, 'entrada_url', '') else ''
            nota = '' if costo.lower().startswith('libre') else _t('nota_referencial', i)
            parrafos.append(_t('entrada', i, costo=costo, donde=donde, enlace=enlace, nota=nota))
        otros = lugares[1:]
        if otros:
            parrafos.append(_t('tambien', i, x=', '.join(o.nombre for o in otros)))
        citas = [self._cita(e) for e in self._experiencias_de({principal.slug})][:2]
        if citas:
            parrafos.append(_t('intro_citas', i))
        extra = False
        if 'altura' in temas and principal.altitud_m:
            parrafos.append(_t('altitud', i, m=principal.altitud_m))
        elif 'clima' in temas:
            parrafos.append(_t('extra_clima', i))
            extra = True
        return Respuesta(parrafos,
                         lugares=[{'slug': l.slug, 'nombre': l.nombre} for l in lugares],
                         fuentes=[{'nombre': principal.fuente, 'url': principal.fuente_url}] if principal.fuente_url else [],
                         dato_general=extra, requiere_sesion=requiere, experiencias=citas,
                         sugerencias=_op('sug_lugar', i, nombre=principal.nombre))

    def _armar_viaje(self, texto, gustos, elegir, i=IDIOMA_POR_DEFECTO, dias=None, intereses=None):
        m = re.search(r'\b(\d+|un|una|uno|dos|tres|cuatro|cinco)\s+dias?\b', texto)
        if dias is None:
            dias = 2
            if m:
                dias = int(m.group(1)) if m.group(1).isdigit() else DIAS_EN_TEXTO[m.group(1)]
        dias = max(1, min(dias, 5))
        if intereses:
            gustos = list(dict.fromkeys(g for g in intereses if g in INTERESES))[:7]
        lugares = list(self.lugares())
        if not lugares:
            return Respuesta([_t('plan_vacio', i)], sugerencias=self._sugerencias(i))
        # Un destino por día, empezando por Huamanga (base del viaje). Si hay gustos,
        # primero los destinos que tienen lugares que encajan; los que más experiencias tienen, antes.
        conteo = {}
        for e in self.experiencias():
            conteo[e.lugar_slug] = conteo.get(e.lugar_slug, 0) + 1
        destinos = {}
        for l in lugares:
            destinos.setdefault(l.destino, []).append(l)
        def peso(nombre):
            ls = destinos[nombre]
            afinidad = sum(1 for l in ls for g in gustos if INTERESES[g][1](l))
            return (nombre != 'Huamanga', -afinidad, -sum(conteo.get(l.slug, 0) for l in ls), -len(ls))
        orden = sorted(destinos, key=peso)
        plan = []
        for n in range(dias):
            if n < len(orden):
                nombre = orden[n]
                ls = sorted(destinos[nombre], key=lambda l: -conteo.get(l.slug, 0))[:3]
                titulo = _t('plan_titulo_ciudad' if nombre == 'Huamanga' else 'plan_titulo_salida', i, nombre=nombre)
                plan.append({'numero': n + 1, 'titulo': titulo, 'destino': nombre,
                             'lugares': [{'slug': l.slug, 'nombre': l.nombre, 'resumen': l.resumen} for l in ls]})
            else:
                plan.append({'numero': n + 1, 'titulo': _t('plan_libre', i), 'destino': None, 'lugares': [],
                             'nota': _t('plan_libre_nota', i)})
        nombres_gusto = list(dict.fromkeys(nombre_gusto(INTERESES[g][0], i) for g in gustos))
        gusto = (' y ' if i == 'es' else _t('y', i)).join(nombres_gusto) if gustos else None
        d = _t('n_dia' if dias == 1 else 'n_dias', i, n=dias)
        parrafos = [elegir(_op('plan_intro_gusto', i, d=d, g=gusto) if gusto else _op('plan_intro', i, d=d)),
                    _t('plan_nota', i)]
        if len(orden) < dias:
            parrafos.append(_t('plan_pocos', i))
        # «Fiestas»: solo las publicadas en el calendario que aún no terminaron (las más próximas).
        proximas = []
        if 'fiestas' in gustos:
            hoy = date.today()
            proximas = sorted((e for e in self.eventos() if e.fin >= hoy), key=lambda e: e.inicio)[:2]
            parrafos += [self._linea_evento(e, i) for e in proximas]
        citas = [self._cita(e) for e in self._experiencias_de({l['slug'] for d in plan for l in d['lugares']})][:2]
        if citas:
            parrafos.append(_t('intro_citas', i))
        return Respuesta(parrafos, plan={'titulo': _t('plan_titulo', i, d=d), 'dias': plan},
                         eventos=[{'id': e.id, 'titulo': e.titulo, 'inicio': e.inicio.isoformat()} for e in proximas],
                         experiencias=citas, fuentes=[{'nombre': _t('fuente_catalogo', i), 'url': '#/explorar'}],
                         sugerencias=_op('sug_plan', i))

    @staticmethod
    def _linea_evento(e, i):
        meses = _op('meses', i)
        m, y = meses[e.inicio.month - 1], e.inicio.year
        if e.fin == e.inicio:
            fecha = _t('fecha_1', i, d=e.inicio.day, m=m, y=y)
        elif e.fin.month == e.inicio.month:
            fecha = _t('fecha_2', i, d1=e.inicio.day, d2=e.fin.day, m=m, y=y)
        else:
            fecha = _t('fecha_3', i, d1=e.inicio.day, m1=m, d2=e.fin.day, m2=meses[e.fin.month - 1], y=y)
        return _t('evento_linea', i, titulo=e.titulo, fecha=fecha, lugar=e.lugar_texto)

    def _eventos(self, texto, elegir, i=IDIOMA_POR_DEFECTO):
        eventos = list(self.eventos())
        filtrados = [e for e in eventos if any(raiz(w) in normalizar(e.titulo + ' ' + e.lugar_texto)
                                               for w in palabras(texto, i) if w not in ('fiesta', 'fiestas', 'evento', 'eventos'))]
        lista = (filtrados or eventos)[:3]
        if not lista:
            return Respuesta([_t('eventos_vacio', i)], sugerencias=self._sugerencias(i))
        lineas = [self._linea_evento(e, i) for e in lista]
        parrafos = [elegir(_op('eventos_intro', i))] + lineas
        if any(e.fecha_referencial for e in lista):
            parrafos.append(_t('fechas_tradicionales', i))
        return Respuesta(parrafos,
                         eventos=[{'id': e.id, 'titulo': e.titulo, 'inicio': e.inicio.isoformat()} for e in lista],
                         fuentes=[{'nombre': lista[0].fuente, 'url': lista[0].fuente_url}],
                         sugerencias=_op('sug_eventos', i))
