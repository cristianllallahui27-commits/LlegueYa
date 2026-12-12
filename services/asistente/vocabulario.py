"""Vocabulario multilingüe de Willaq Uma: entender la pregunta sin IA en en, zh, pt y qu.

El motor de reglas razona en español. Para los demás idiomas, las palabras clave de la pregunta
se cambian por su equivalente español («festivals» → «fiestas», «历史» → «historia») y el resto
del motor funciona igual. Los nombres propios (Wari, Quinua...) no se tocan. Sin frameworks ni E/S.
"""
import re
import unicodedata

from .dominio import GUSTOS, TEMAS, normalizar

_NUM_ES = {'a': 'un', 'an': 'un', 'one': 'un', 'two': 'dos', 'three': 'tres', 'four': 'cuatro', 'five': 'cinco',
           'um': 'un', 'uma': 'un', 'dois': 'dos', 'duas': 'dos',
           'huk': 'un', 'iskay': 'dos', 'kinsa': 'tres', 'tawa': 'cuatro', 'pichqa': 'cinco',
           '一': 'un', '两': 'dos', '二': 'dos', '三': 'tres', '四': 'cuatro', '五': 'cinco'}


def _dias(m) -> str:
    n = m.group(1).lower()
    return f' {_NUM_ES.get(n, n)} dias '


def _r(patron: str, cambio):
    return re.compile(patron), cambio


_EN = [
    _r(r'\b(?:who|what)\s+are\s+you\b|\bwhat\s+do\s+you\s+do\b', ' quien eres '),
    _r(r'\b(\d+|an?|one|two|three|four|five)[\s-]+days?\b', _dias),
    _r(r'\b(?:what|which)\s+(?:festivals?|events?|celebrations?)\b', ' que fiestas '),
    _r(r'\b(?:festivals?|events?|celebrations?)\b', ' fiestas '),
    _r(r'\b(?:plan|build|arrange|organi[sz]e|create|design)\s+(?:my\s+|me\s+|a\s+|an\s+|another\s+|other\s+)?(?:trip|itinerary|journey|plan)\b',
       ' arma mi viaje '),
    _r(r'\bitinerary\b', ' itinerario '),
    _r(r'\bhow\s+(?:do|can|should)\s+i\s+(?:get|go|arrive|travel|reach)(?:\s+to|\s+there)?\b', ' como llego a '),
    _r(r'\b(?:what|how)\s+(?:do|can|should)\s+i\s+(?:do|visit|see)\b', ' que hago '),
    _r(r'\b(?:recommend|suggest)\w*(?:\s+me)?\b', ' recomiendame '),
    _r(r'\b(?:based|depending)\s+on\s+what\s+i\s+(?:like|love|enjoy)\b|\baccording\s+to\s+what\s+i\s+(?:like|love|enjoy)\b',
       ' segun lo que me gusta '),
    _r(r'\bi\s+want\s+to\s+(?:see|visit)\b', ' quiero ver '),
    _r(r'\bi\s+(?:like|love|enjoy)\b', ' me gusta '),
    _r(r'\bhistory\b', ' historia '), _r(r'\bnature\b', ' naturaleza '), _r(r'\bruins\b', ' ruinas '),
    _r(r'\barchaeolog\w*\b', ' arqueologia '), _r(r'\bculture\b', ' cultura '), _r(r'\bfamily\b', ' familia '),
    _r(r'\bchurch(?:es)?\b', ' iglesias '), _r(r'\b(?:handicrafts?|crafts)\b', ' artesania '),
    _r(r'\blandscapes?\b', ' paisajes '), _r(r'\b(?:hiking|walking)\b', ' caminata '),
    _r(r'\brestaurants?\b', ' restaurantes '), _r(r'\b(?:where\s+to\s+eat|where\s+(?:can|could|should)\s+i\s+eat|food|dining|dinner|lunch)\b', ' comer '),
    _r(r'\bhotels?\b', ' hoteles '), _r(r'\b(?:lodgings?|accommodations?|where\s+to\s+stay|hostels?)\b', ' hospedaje '),
    _r(r'\b(?:packages?|tours?|agenc(?:y|ies))\b', ' paquetes agencias '),
    _r(r'\bhow\s+much\b|\bprices?\b|\bcosts?\b', ' cuanto cuesta '),
    _r(r'\b(?:tickets?|admission|entrance|entry\s+fee)\b', ' entrada '),
    _r(r'\baltitude(?:\s+sickness)?\b', ' altura '), _r(r'\b(?:weather|climate|rain|best\s+time)\b', ' clima '),
    _r(r'\b(?:transport|transportation|bus)\b', ' transporte '),
    _r(r'\b(?:thanks|thank\s+you)\b', ' gracias '), _r(r'\b(?:hello|hi|hey)\b', ' hola '),
]

_PT = [
    _r(r'\bquem\s+(?:e\s+voce|voce\s+e)\b|\bo\s+que\s+voce\s+faz\b', ' quien eres '),
    _r(r'\b(\d+|um|uma|dois|duas|tres|quatro|cinco)\s+dias?\b', _dias),
    _r(r'\bo\s+que\s+(?:fazer|eu\s+faco|posso\s+fazer|faco)\b', ' que hago '),
    _r(r'\bcomo\s+(?:eu\s+)?(?:chego|vou|chegar|ir)(?:\s+(?:a|ao|em|na|no|ate|para))?\b', ' como llego a '),
    _r(r'\b(?:monte|montar|planeje|planejar|organize|crie)\s+(?:meu\s+|minha\s+|um\s+|uma\s+|outro\s+|outra\s+|o\s+|a\s+)?(?:roteiro|viagem|plano)\b',
       ' arma mi viaje '),
    _r(r'\broteiro\b', ' itinerario '),
    _r(r'\b(?:festas?|festividades?|eventos?|celebracoes|celebracao)\b', ' fiestas '),
    _r(r'\b(?:recomend\w*|sugir\w*|sugest\w*|indique)\b', ' recomiendame '),
    _r(r'\b(?:conforme|segundo)\s+o\s+que\s+eu\s+gosto\b|\bde\s+acordo\s+com\s+o\s+que\s+eu\s+gosto\b', ' segun lo que me gusta '),
    _r(r'\bquero\s+ver\b', ' quiero ver '),
    _r(r'\bgosto\s+(?:de\s+|da\s+|do\s+)?(?:a\s+|o\s+|as\s+|os\s+)?', ' me gusta '),
    _r(r'\bnatureza\b', ' naturaleza '), _r(r'\bigrejas?\b', ' iglesias '), _r(r'\bartesanato\b', ' artesania '),
    _r(r'\bpaisagens\b', ' paisajes '), _r(r'\bcaminhadas?\b', ' caminata '),
    _r(r'\b(?:onde\s+comer|comida)\b', ' comer '), _r(r'\bhoteis\b', ' hoteles '),
    _r(r'\bhospedagens?\b', ' hospedaje '), _r(r'\bpacotes?\b', ' paquetes '),
    _r(r'\bquanto\s+custa\b|\bpreco\b', ' cuanto cuesta '), _r(r'\bingressos?\b', ' entrada '),
    _r(r'\baltitude\b', ' altura '),
    _r(r'\bobrigad[oa]\b', ' gracias '), _r(r'\b(?:ola|oi)\b', ' hola '),
]

_QU = [
    _r(r'\bpitaq\s+kanki\b|\bimataq\s+kanki\b', ' quien eres '),
    _r(r'\b(\d+|huk|iskay|kinsa|tawa|pichqa)\s+p.?unchaw\w*', _dias),
    _r(r'\bima\w*\s+ruway\w*', ' que hago '),
    _r(r'\bimayna\w*\s+(?:chaya\w*|ri\w*|puri\w*)', ' como llego a '),
    _r(r'\braymi\w*', ' fiestas '),
    _r(r'\bhamunqa\b|\bhamu(?:sh|chk)an\b', ' '),
    _r(r'\b(?:kamachiway|kamachiy)\b', ' arma mi viaje '),
    _r(r'\bmunasqay\w*(?:\s+(?:manta|man)\b)?', ' segun lo que me gusta recomiendame '),
    _r(r'\bmunani\b', ' me gusta '),
    _r(r'\b(?:nawpa|nawpaq)\s+llaqta\w*|\bruina\w*', ' ruinas '),
    _r(r'\bsallqa\w*', ' naturaleza '), _r(r'\bayllu\w*', ' familia '), _r(r'\bhistoria\w*', ' historia '),
    _r(r'\bmikuna\s+wasi\w*', ' restaurantes '), _r(r'\bmikuy\w*', ' comer '),
    _r(r'\b(?:tiyana\s+wasi\w*|pununa\s+wasi\w*)', ' hospedaje '),
    _r(r'\bwamanqa\w*', ' huamanga '),
]

# Sufijos de caso del quechua (-pi, -man, -manta, -ta...): «Wariman» → «wari», «Huamangapi» → «huamanga».
_SUFIJO_QU = re.compile(r'\b([a-z]{3,}?)(manta|man|pi|ta|wan|paq)\b')
# Nombres que sí admiten sufijo aunque el catálogo no los traiga: lugares conocidos y sustantivos quechuas comunes.
_RAICES_QU = {'wari', 'quinua', 'huamanga', 'ayacucho', 'ayacuchu', 'vilcashuaman', 'millpu', 'pampa', 'huanta', 'cangallo',
              'wasi', 'llaqta', 'mayu', 'urqu', 'qucha', 'runa', 'mikuna', 'raymi', 'plaza', 'inka', 'inca'}
# Palabras de temas y gustos del guía (fiesta, historia...): jamás se les corta nada.
_PALABRAS_DEL_GUIA = ({w for claves in TEMAS.values() for c in claves for w in normalizar(c).split()}
                      | {normalizar(g) for g in GUSTOS})


def _quitar_sufijo_qu(texto: str, conocidas) -> str:
    """Quita el sufijo solo si lo que queda es un nombre conocido (lugar del catálogo o sustantivo quechua)
    y la palabra completa no es ya una palabra conocida («fiesta», «santa», «Huanta», «gusta» quedan intactas)."""
    raices = _RAICES_QU | set(conocidas)

    def cambio(m):
        completa, raiz = m.group(0), m.group(1)
        if completa in raices or completa in _PALABRAS_DEL_GUIA or raiz not in raices:
            return completa
        return ' ' + raiz + ' '
    return _SUFIJO_QU.sub(cambio, texto)

_ZH = [
    _r(r'你是谁|你是什么|你能做什么|你会什么', ' quien eres '),
    _r(r'(\d+|一|两|二|三|四|五)\s*天', _dias),
    _r(r'你好|您好|哈喽|嗨', ' hola '), _r(r'谢谢|感谢|多谢', ' gracias '),
    _r(r'瓦曼加', ' huamanga '), _r(r'瓦里', ' wari '), _r(r'基努阿', ' quinua '),
    # «活动» (actividad) no es una fiesta: «有什么活动» pregunta qué hacer.
    _r(r'节日|节庆|庆典', ' fiestas '), _r(r'活动', ' que hago '),
    _r(r'怎么去|怎么到|怎么走|如何到达|如何前往|怎样去', ' como llego a '),
    _r(r'可以做什么|做什么|做些什么|干什么', ' que hago '),
    # «计划/规划/安排» a secas no arman un viaje: «我计划下周去瓦里，怎么去？» pregunta cómo llegar.
    _r(r'行程|旅行计划', ' arma mi viaje '), _r(r'计划|规划|安排', ' plan '),
    _r(r'根据我的喜好|按我的喜好|我的喜好', ' segun lo que me gusta '),
    _r(r'推荐|建议', ' recomiendame '), _r(r'想看|想参观|想去看', ' quiero ver '), _r(r'喜欢', ' me gusta '),
    _r(r'遗址|遗迹|废墟', ' ruinas '), _r(r'考古', ' arqueologia '), _r(r'历史', ' historia '),
    _r(r'大自然|自然', ' naturaleza '), _r(r'文化', ' cultura '), _r(r'冒险|探险', ' aventura '),
    _r(r'风景|风光', ' paisajes '), _r(r'手工艺', ' artesania '), _r(r'教堂', ' iglesias '),
    _r(r'家人|家庭|带孩子|孩子|亲子', ' familia '),
    _r(r'餐厅|餐馆|饭店', ' restaurantes '), _r(r'美食|吃饭|吃', ' comer '),
    _r(r'酒店|旅馆|住宿|旅店|民宿', ' hospedaje '), _r(r'旅行社|旅行团|套餐', ' paquetes agencias '),
    _r(r'多少钱|价格', ' cuanto cuesta '), _r(r'门票|票价|票', ' entrada '),
    _r(r'海拔|高原反应|高反', ' altura '), _r(r'天气|气候|下雨', ' clima '),
    _r(r'交通|巴士|公交|大巴', ' transporte '),
]

REGLAS = {'en': _EN, 'pt': _PT, 'qu': _QU, 'zh': _ZH}


def _minusculas(texto: str) -> str:
    t = unicodedata.normalize('NFKC', texto or '').lower()
    t = unicodedata.normalize('NFKD', t)
    return ''.join(c for c in t if not unicodedata.combining(c))


def traducir_pregunta(pregunta: str, idioma: str, conocidas=()) -> str:
    """Pregunta con las palabras clave del idioma cambiadas por su equivalente español (es: sin cambios).

    `conocidas`: palabras de lugares del catálogo; en quechua solo a ellas (y a unos sustantivos fijos) se les quitan sufijos.
    """
    reglas = REGLAS.get(idioma)
    if not reglas:
        return pregunta
    texto = _minusculas(pregunta)
    for patron, cambio in reglas:
        texto = patron.sub(cambio, texto)
    if idioma == 'qu':
        texto = _quitar_sufijo_qu(texto, conocidas)
    return re.sub(r'\s+', ' ', texto).strip()
