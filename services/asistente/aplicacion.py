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

from .dominio import (  # noqa: F401  (se reexportan para quien importe desde aplicacion)
    DIAS_EN_TEXTO,
    EXTRAS,
    GUSTOS,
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
NOMBRE_TEMA = {'comida': 'restaurantes', 'paquete': 'paquetes o agencias', 'hospedaje': 'hospedajes'}
# Fotos y videos que cada nivel muestra (igual que NIVELES de Publicidad; un test comprueba que coinciden).
TOPE_FOTOS = {'basico': 2, 'plus': 4, 'premium': 10}
TOPE_VIDEOS = {'basico': 0, 'plus': 1, 'premium': 3}
# Los negocios con plan superior se recomiendan primero y con más detalle (siempre solo lo publicado en LlegueYa).
PRIORIDAD_PLAN = {'premium': 2, 'plus': 1, 'basico': 0}

INTRO_CITAS = 'Esto contaron viajeros que ya fueron:'
# Datos de contacto y enlaces: los pone siempre el motor, tal cual; nunca pasan por el modelo de IA.
# También los avisos de «precio referencial» y «confírmalo/confírmalas», para que la IA no los pierda.
_DIRECTO = re.compile(r'WhatsApp:|Teléfono:|Compra anticipada:|https?://|referencial|confírma', re.IGNORECASE)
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

    def presentacion(self) -> Respuesta:
        return Respuesta(list(PRESENTACION), sugerencias=[
            'Arma mi viaje de 2 días', 'Recomiéndame según lo que me gusta', 'Me gusta la historia', '¿Qué fiestas se vienen?'])

    # -------------------------------------------------------------------
    def responder(self, pregunta: str, autenticado: bool, nombre: Optional[str] = None,
                  usuario_id: Optional[str] = None) -> Respuesta:
        """El motor de reglas elige los datos; la IA (si hay) solo reescribe los párrafos y siempre hay respaldo."""
        pregunta = (pregunta or '').strip()[:self.MAX_PREGUNTA]
        r = self._reglas(pregunta, autenticado, nombre)
        if es_intento_de_inyeccion(pregunta):
            return replace(r, parrafos=[NEGATIVA_SEGURA] + r.parrafos)
        if self.redactor is None:
            return r
        hechos, directos, cita = self._hechos(r)
        if not hechos:
            return r
        texto = self._redactar(pregunta, hechos, usuario_id)
        if not texto:
            return r
        parrafos = [p.strip() for p in texto.split('\n') if p.strip()] + directos + cita
        return replace(r, parrafos=parrafos, redactado_con_ia=True)

    @staticmethod
    def _hechos(r: Respuesta):
        """Hechos mínimos para el modelo: sin IDs, contactos, autores ni nombre del usuario."""
        if not (r.lugares or r.eventos or r.negocios or r.plan):
            return None, [], []
        datos = [p for p in r.parrafos if p != INTRO_CITAS and not _DIRECTO.search(p)]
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
        return {k: v for k, v in hechos.items() if v}, directos, [INTRO_CITAS] if INTRO_CITAS in r.parrafos else []

    def _redactar(self, pregunta: str, hechos: dict, usuario_id: Optional[str]) -> Optional[str]:
        clave = hashlib.sha256((normalizar(pregunta) + '\n' + json.dumps(hechos, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()
        if (guardado := self.cache.obtener(clave)) is not None:
            return guardado
        if not self.limite_usuario.permitir(usuario_id or 'anonimo') or not self.tope_diario.permitir():
            return None
        try:
            bruto = self.redactor.redactar(pregunta, hechos) or ''
        except Exception:  # cualquier falla del proveedor: se usan las reglas, sin error para el usuario
            return None
        # Se filtra el texto tal cual llegó (antes de quitar marcas) y otra vez ya limpio.
        texto = limpiar_salida(bruto)
        if not salida_valida(bruto, hechos) or not salida_valida(texto, hechos):
            return None
        self.cache.guardar(clave, texto)   # solo éxitos; los hechos no llevan datos personales
        return texto

    def _reglas(self, pregunta: str, autenticado: bool, nombre: Optional[str]) -> Respuesta:
        texto = normalizar(pregunta)
        temas = {t for t, claves in TEMAS.items() if any(re.search(r'\b' + re.escape(c) + r'\b', texto) for c in claves)}
        elegir = self._elegidor(pregunta)

        cortesia = {normalizar(c) for t in ('saludo', 'gracias') for frase in TEMAS[t] for c in frase.split()}
        cortesia |= {'gusta', 'gustan', 'encanta', 'interesa', 'segun', 'recomiendame', 'recomienda'}
        contenido = [w for w in palabras(pregunta) if w not in cortesia]
        if not contenido and temas & {'saludo', 'gracias'}:
            return self._cortesia(temas, nombre, elegir)

        if 'quien' in temas:
            return self.presentacion()

        if 'viaje' in temas or re.search(r'\b(\d|un|una|dos|tres|cuatro|cinco)\s+dias?\b', texto):
            return self._armar_viaje(texto, [g for g in GUSTOS if g in contenido], elegir)

        if 'evento' in temas:
            return self._eventos(texto, elegir)

        encontrados, por_nombre = self._buscar(pregunta)
        if temas & RUBROS_POR_TEMA.keys():
            return self._negocios(temas, encontrados if por_nombre else [], elegir)
        gustos = [g for g in GUSTOS if g in contenido]
        if encontrados and por_nombre:
            return self._sobre_lugares(encontrados, temas, autenticado, elegir)
        if gustos or 'recomendar' in temas:
            return self._recomendar(gustos, elegir)
        if encontrados:
            return self._sobre_lugares(encontrados, temas, autenticado, elegir)

        for tema in ('altura', 'clima'):
            if tema in temas:
                return Respuesta(
                    [elegir(['Buena pregunta.', 'Te cuento.', 'Claro.']), EXTRAS[tema]],
                    dato_general=True, sugerencias=self._sugerencias())
        return Respuesta(
            ['No encontré eso entre los lugares y eventos publicados en LlegueYa todavía.',
             'Prueba preguntándome por un lugar (Wari, Quinua, Vilcashuamán, Millpu), por un tipo de viaje '
             '(naturaleza, historia, arqueología) o por las fiestas que se vienen.'],
            sugerencias=self._sugerencias())

    # -------------------------------------------------------------------
    @staticmethod
    def _elegidor(pregunta):
        semilla = int(hashlib.sha256(pregunta.encode()).hexdigest(), 16)
        return lambda opciones: opciones[semilla % len(opciones)]

    def _sugerencias(self):
        return ['¿Qué hago en un día en Huamanga?', '¿Qué fiestas se vienen?', 'Quiero ver ruinas', '¿Cómo llego a Wari?']

    def _cortesia(self, temas, nombre, elegir):
        quien = f', {nombre.split()[0]}' if nombre else ''
        if 'gracias' in temas:
            return Respuesta([elegir([f'¡Con gusto{quien}!', f'¡Sulpayki a ti{quien}!', f'Para eso estoy{quien}.']),
                              'Si quieres, guarda los lugares que te gustaron para armar tu viaje.'],
                             sugerencias=self._sugerencias())
        return Respuesta([f'¡Allillanchu{quien}! Soy Willaq Uma, tu guía en LlegueYa.',
                          'Te oriento con los lugares, fiestas y experiencias que la comunidad ha publicado. '
                          '¿Qué te provoca: historia, naturaleza o una fiesta?'],
                         sugerencias=['Recomiéndame según lo que me gusta', 'Me gusta la historia',
                                      'Me gusta la naturaleza', '¿Qué fiestas se vienen?'])

    def _buscar(self, pregunta) -> list:
        ws = palabras(pregunta)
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

    def _negocios(self, temas, lugares, elegir):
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
                parrafos.append(f'Todavía no hay {NOMBRE_TEMA[tema]} verificados en LlegueYa. Solo te recomiendo '
                                'negocios que ya están publicados aquí; apenas se sumen, te los mostraré.')
                continue
            parrafos.append(elegir([f'Esto hay publicado y verificado en LlegueYa ({NOMBRE_TEMA[tema]}):',
                                    f'Estos {NOMBRE_TEMA[tema]} están verificados en LlegueYa:']))
            for n in elegidos:
                if n.id in vistos:
                    continue
                vistos.add(n.id)
                nombres.append({'nombre': n.negocio, 'rubro': n.rubro})
                parrafos.append(self._linea_negocio(n))
        return Respuesta(parrafos, negocios=nombres,
                         lugares=[{'slug': l.slug, 'nombre': l.nombre} for l in lugares],
                         fuentes=[{'nombre': 'Servicios verificados de LlegueYa', 'url': '#/servicios'}],
                         sugerencias=self._sugerencias())

    @staticmethod
    def _linea_negocio(n) -> str:
        """Cuanto mayor es el plan del negocio, más detalle comparte Willaq Uma (solo lo que el negocio publicó)."""
        nivel = getattr(n, 'nivel', 'basico')
        precio = lambda o: o['nombre'] + (f" (desde S/ {o['precio_desde']})" if o.get('precio_desde') is not None else '')
        cuantas = {'premium': 4, 'plus': 3}.get(nivel, 2)
        linea = ('★ ' if nivel == 'premium' else '') + n.negocio + (f', {n.direccion}' if n.direccion else '')
        descripcion = n.descripcion if nivel != 'basico' or len(n.descripcion) <= 160 else n.descripcion[:157].rstrip() + '…'
        linea += f': {descripcion}'
        ofertas = '; '.join(precio(o) for o in n.ofertas[:cuantas])
        if ofertas:
            linea += f' Ofrece {ofertas}.'
        if nivel in ('plus', 'premium'):
            if getattr(n, 'whatsapp', ''):
                linea += f' WhatsApp: +{n.whatsapp}.'
            # Solo lo que el nivel vigente deja ver (el negocio puede tener guardadas más fotos de un plan anterior).
            fotos = min(len(getattr(n, 'fotos', [])), TOPE_FOTOS[nivel])
            videos = min(len(getattr(n, 'videos', [])), TOPE_VIDEOS[nivel])
            if fotos or videos:
                linea += ' En su ficha hay ' + ' y '.join(
                    x for x in (f'{fotos} fotos' if fotos else '', f'{videos} video' + ('s' if videos > 1 else '') if videos else '') if x) + '.'
        if nivel == 'premium':
            if getattr(n, 'horario', ''):
                linea += f' Horario: {n.horario}.'
            capacidad = [f'{n.habitaciones} habitaciones' if getattr(n, 'habitaciones', None) else '',
                         f'aforo para {n.capacidad}' if getattr(n, 'capacidad', None) else '']
            if any(capacidad):
                linea += ' Tiene ' + ' y '.join(c for c in capacidad if c) + '.'
            if getattr(n, 'servicios', []):
                linea += ' Incluye: ' + ', '.join(n.servicios[:6]) + '.'
            if getattr(n, 'carta', []):
                linea += ' De su carta: ' + '; '.join(precio(o) for o in n.carta[:3]) + '.'
            if getattr(n, 'contacto', ''):
                linea += f' Teléfono: {n.contacto}.'
        return linea

    def _experiencias_de(self, slugs) -> list:
        return [e for e in self.experiencias() if e.lugar_slug in slugs and e.texto]

    @staticmethod
    def _cita(e) -> dict:
        texto = e.texto if len(e.texto) <= 160 else e.texto[:157].rsplit(' ', 1)[0] + '…'
        return {'autor': e.autor.split()[0] if e.autor else 'Un viajero', 'texto': texto,
                'lugar_slug': e.lugar_slug, 'publicacion_id': e.publicacion_id}

    def _recomendar(self, gustos, elegir):
        if not gustos:
            return Respuesta(
                ['Con gusto te recomiendo. Para no darte algo al azar, cuéntame qué disfrutas más cuando viajas.'],
                sugerencias=['Me gusta la historia', 'Me gusta la naturaleza', 'Quiero ver ruinas', 'Viajo en familia'])
        nombres = []
        for g in gustos:
            if GUSTOS[g][0] not in nombres:
                nombres.append(GUSTOS[g][0])
        candidatos = [l for l in self.lugares() if any(GUSTOS[g][1](l) for g in gustos)]
        if not candidatos:
            return Respuesta([f'Todavía no hay lugares publicados que encajen con {nombres[0]}.',
                              'Apenas la comunidad o el catálogo los agreguen, te los recomendaré.'],
                             sugerencias=self._sugerencias())
        # Primero los lugares con más experiencias reales de viajeros; luego el orden del catálogo.
        conteo = {}
        for e in self.experiencias():
            conteo[e.lugar_slug] = conteo.get(e.lugar_slug, 0) + 1
        orden = {l.slug: i for i, l in enumerate(self.lugares())}
        elegidos = sorted(candidatos, key=lambda l: (-conteo.get(l.slug, 0), orden[l.slug]))[:3]
        parrafos = [elegir([f'Como te gusta {" y ".join(nombres)}, esto es lo que te propongo:',
                            f'Pensando en {" y ".join(nombres)}, te recomiendo empezar por aquí:'])]
        if any(g in ('familia', 'ninos', 'tranquilo') for g in gustos):
            parrafos.append(NOTA_FAMILIA)
        parrafos += [f'{l.nombre}: {l.resumen}' for l in elegidos]
        citas = [self._cita(e) for e in self._experiencias_de({l.slug for l in elegidos})][:2]
        if citas:
            parrafos.append('Esto contaron viajeros que ya fueron:')
        parrafos.append('¿Quieres que te cuente cómo llegar a alguno?')
        return Respuesta(parrafos, lugares=[{'slug': l.slug, 'nombre': l.nombre} for l in elegidos],
                         fuentes=[{'nombre': 'Catálogo de LlegueYa', 'url': '#/explorar'}],
                         experiencias=citas,
                         sugerencias=[f'¿Cómo llego a {elegidos[0].nombre}?', '¿Qué fiestas se vienen?'])

    def _sobre_lugares(self, lugares, temas, autenticado, elegir):
        principal = lugares[0]
        parrafos = [elegir([f'¡{principal.nombre}! Buena elección.',
                            f'Te cuento lo que tenemos sobre {principal.nombre}.',
                            f'Sobre {principal.nombre}, esto es lo que hay publicado en LlegueYa.']),
                    principal.resumen]
        requiere = False
        if autenticado:
            if 'llegar' in temas and principal.como_llegar:
                parrafos.append('Para llegar: ' + principal.como_llegar)
                t = self.transporte().get(principal.slug)
                if t:
                    parrafos.append('Terminales donde subir: ' + '; '.join(
                        f"{p['nombre']} ({p['referencia']})" for p in t['paraderos']) +
                        f". Pasaje aproximado: {t['tarifa']} Tiempo: {t['tiempo']}")
            elif principal.recomendaciones:
                parrafos.append('Un consejo: ' + principal.recomendaciones[0][0].lower() + principal.recomendaciones[0][1:])
        else:
            requiere = True
            parrafos.append('Si inicias sesión con Google te cuento cómo llegar y los consejos completos.')
        # Entrada: siempre que la pidan y, si se paga, aunque no la pidan (para que nadie se lleve sorpresas).
        costo = getattr(principal, 'entrada_costo', '')
        compra = getattr(principal, 'entrada_compra', '')
        if costo and ('entrada' in temas or compra):
            donde = {'lugar': ' Se paga en el mismo lugar.', 'web': ' Se compra por internet.',
                     'ambos': ' Se paga en el lugar o por internet.'}.get(compra, '')
            enlace = f" Compra anticipada: {principal.entrada_url}" if getattr(principal, 'entrada_url', '') else ''
            nota = '' if costo.lower().startswith('libre') else ' Es un precio referencial: confírmalo antes de ir.'
            parrafos.append(f'Entrada: {costo}{donde}{enlace}{nota}')
        otros = lugares[1:]
        if otros:
            parrafos.append('También te puede interesar: ' + ', '.join(o.nombre for o in otros) + '.')
        citas = [self._cita(e) for e in self._experiencias_de({principal.slug})][:2]
        if citas:
            parrafos.append('Esto contaron viajeros que ya fueron:')
        extra = False
        if 'altura' in temas and principal.altitud_m:
            parrafos.append(f'Está a unos {principal.altitud_m} m de altura; tómalo con calma el primer día.')
        elif 'clima' in temas:
            parrafos.append(EXTRAS['clima'])
            extra = True
        return Respuesta(parrafos,
                         lugares=[{'slug': l.slug, 'nombre': l.nombre} for l in lugares],
                         fuentes=[{'nombre': principal.fuente, 'url': principal.fuente_url}] if principal.fuente_url else [],
                         dato_general=extra, requiere_sesion=requiere, experiencias=citas,
                         sugerencias=[f'¿Cómo llego a {principal.nombre}?', '¿Qué fiestas se vienen?'])

    def _armar_viaje(self, texto, gustos, elegir):
        m = re.search(r'\b(\d+|un|una|uno|dos|tres|cuatro|cinco)\s+dias?\b', texto)
        dias = 2
        if m:
            dias = int(m.group(1)) if m.group(1).isdigit() else DIAS_EN_TEXTO[m.group(1)]
        dias = max(1, min(dias, 5))
        lugares = list(self.lugares())
        if not lugares:
            return Respuesta(['Todavía no hay lugares publicados para armarte un plan.'], sugerencias=self._sugerencias())
        # Un destino por día, empezando por Huamanga (base del viaje). Si hay gustos,
        # primero los destinos que tienen lugares que encajan; los que más experiencias tienen, antes.
        conteo = {}
        for e in self.experiencias():
            conteo[e.lugar_slug] = conteo.get(e.lugar_slug, 0) + 1
        destinos = {}
        for i, l in enumerate(lugares):
            destinos.setdefault(l.destino, []).append(l)
        def peso(nombre):
            ls = destinos[nombre]
            afinidad = sum(1 for l in ls for g in gustos if GUSTOS[g][1](l))
            return (nombre != 'Huamanga', -afinidad, -sum(conteo.get(l.slug, 0) for l in ls), -len(ls))
        orden = sorted(destinos, key=peso)
        plan = []
        for n in range(dias):
            if n < len(orden):
                nombre = orden[n]
                ls = sorted(destinos[nombre], key=lambda l: -conteo.get(l.slug, 0))[:3]
                titulo = f'{nombre}: ' + ('la ciudad a pie' if nombre == 'Huamanga' else 'salida de día completo')
                plan.append({'numero': n + 1, 'titulo': titulo, 'destino': nombre,
                             'lugares': [{'slug': l.slug, 'nombre': l.nombre, 'resumen': l.resumen} for l in ls]})
            else:
                plan.append({'numero': n + 1, 'titulo': 'Día libre', 'destino': None, 'lugares': [],
                             'nota': 'Vuelve a tus lugares favoritos o revisa el calendario por si hay alguna fiesta.'})
        gusto = ' y '.join(dict.fromkeys(GUSTOS[g][0] for g in gustos)) if gustos else None
        parrafos = [elegir([f'Te propongo este plan de {dias} {"día" if dias == 1 else "días"}' + (f', pensando en {gusto}.' if gusto else '.'),
                            f'Aquí tienes un plan de {dias} {"día" if dias == 1 else "días"}' + (f' para quien disfruta {gusto}.' if gusto else '.')]),
                    'Lo armé solo con lugares publicados en LlegueYa. Tú decides: acéptalo y quedará en Mi espacio, o pídeme otro.']
        if len(orden) < dias:
            parrafos.append('Todavía no hay suficientes destinos publicados para llenar todos los días, por eso dejé días libres.')
        citas = [self._cita(e) for e in self._experiencias_de({l['slug'] for d in plan for l in d['lugares']})][:2]
        if citas:
            parrafos.append('Esto contaron viajeros que ya fueron:')
        return Respuesta(parrafos, plan={'titulo': f'Ayacucho en {dias} {"día" if dias == 1 else "días"}', 'dias': plan},
                         experiencias=citas, fuentes=[{'nombre': 'Catálogo de LlegueYa', 'url': '#/explorar'}],
                         sugerencias=['Arma otro plan de 3 días', 'Me gusta la naturaleza', '¿Qué fiestas se vienen?'])

    def _eventos(self, texto, elegir):
        eventos = list(self.eventos())
        filtrados = [e for e in eventos if any(raiz(w) in normalizar(e.titulo + ' ' + e.lugar_texto)
                                               for w in palabras(texto) if w not in ('fiesta', 'fiestas', 'evento', 'eventos'))]
        lista = (filtrados or eventos)[:3]
        if not lista:
            return Respuesta(['Por ahora no hay eventos publicados en el calendario.'], sugerencias=self._sugerencias())
        meses = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre',
                 'octubre', 'noviembre', 'diciembre']
        lineas = []
        for e in lista:
            if e.fin == e.inicio:
                fecha = f'{e.inicio.day} de {meses[e.inicio.month - 1]}'
            elif e.fin.month == e.inicio.month:
                fecha = f'{e.inicio.day} al {e.fin.day} de {meses[e.inicio.month - 1]}'
            else:
                fecha = f'{e.inicio.day} de {meses[e.inicio.month - 1]} al {e.fin.day} de {meses[e.fin.month - 1]}'
            lineas.append(f'{e.titulo}: {fecha} de {e.inicio.year}, en {e.lugar_texto}.')
        parrafos = [elegir(['Esto se viene en Ayacucho:', 'Anota estas fechas:', 'Mira lo que hay en el calendario:'])] + lineas
        if any(e.fecha_referencial for e in lista):
            parrafos.append('Son fechas tradicionales; confírmalas con el organizador antes de viajar.')
        return Respuesta(parrafos,
                         eventos=[{'id': e.id, 'titulo': e.titulo, 'inicio': e.inicio.isoformat()} for e in lista],
                         fuentes=[{'nombre': lista[0].fuente, 'url': lista[0].fuente_url}],
                         sugerencias=['¿Cómo llego a la Pampa de Ayacucho?', 'Quiero ver ruinas'])
