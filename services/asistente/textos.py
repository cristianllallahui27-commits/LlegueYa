"""Textos fijos de Willaq Uma en los cinco idiomas de la plataforma.

es (por defecto), en, zh (chino simplificado), pt y qu (quechua chanka de Ayacucho).
Solo se traducen las frases fijas del guía; los nombres propios (lugares, negocios, fiestas)
y los datos publicados vienen tal cual del catálogo. Si falta una clave en un idioma,
se usa el español. Sin frameworks ni E/S.

Nota: los textos en quechua son una primera versión; conviene que un hablante nativo los revise.
"""
IDIOMAS = ('es', 'en', 'zh', 'pt', 'qu')
IDIOMA_POR_DEFECTO = 'es'

# El español de los textos fijos vive en el dominio (una sola fuente); aquí solo se traducen.
from .dominio import (  # noqa: E402,F401
    EXTRAS, NEGATIVA_SEGURA, NOMBRE_IDIOMA, NOTA_FAMILIA, PRESENTACION,
)

def normalizar_idioma(valor) -> str:
    """Lista blanca: cualquier valor que no sea es/en/zh/pt/qu (o una variante regional) cae a español."""
    if not isinstance(valor, str):
        return IDIOMA_POR_DEFECTO
    base = valor.strip().lower().replace('_', '-').split('-')[0]
    return base if base in IDIOMAS else IDIOMA_POR_DEFECTO


def _(es, en, zh, pt, qu) -> dict:
    return {'es': es, 'en': en, 'zh': zh, 'pt': pt, 'qu': qu}


T = {
    # --- Presentación y sugerencias -----------------------------------------------------------
    'presentacion': _(
        PRESENTACION,
        ('Welcome! I am Willaq Uma, the wise guide of LlegueYa.',
         'My name comes from the Willaq Umu, the wise counselor of the Inca world. My job is to help you enjoy Ayacucho '
         'comfortably and in your own way: I can build a day-by-day trip plan, and you decide whether to accept it, '
         'change it or leave it.',
         'To advise you I rely only on what is in this app: the places in the catalog, the festivals in the calendar, '
         'the verified businesses (restaurants, lodgings, agencies and packages) and the experiences shared by other '
         'travelers. I do not recommend anything from outside: if something is not published, I will honestly tell you.',
         'Tell me what you like or how many days you have, and we begin.'),
        ('欢迎！我是 Willaq Uma，LlegueYa 的智慧向导。',
         '我的名字来自 Willaq Umu，即印加世界中睿智的顾问。我的任务是让你舒适、按自己的方式体验阿亚库乔：'
         '我可以按天为你安排行程，你可以接受、修改或放弃。',
         '我只根据本应用中的内容给你建议：目录中的景点、日历中的节日、已验证的商家（餐厅、住宿、旅行社和套餐）'
         '以及其他旅行者分享的经历。我不会推荐平台以外的任何东西：如果某样东西没有发布，我会如实告诉你。',
         '告诉我你喜欢什么，或者你有几天时间，我们就开始吧。'),
        ('Bem-vindo! Eu sou Willaq Uma, o sábio guia do LlegueYa.',
         'Meu nome vem do Willaq Umu, o sábio conselheiro do mundo inca. Minha tarefa é que você viva Ayacucho com '
         'conforto e do seu jeito: posso montar um roteiro de viagem por dias e você decide se aceita, muda ou deixa.',
         'Para aconselhar você, me baseio no que há neste aplicativo: os lugares do catálogo, as festas do calendário, '
         'os negócios verificados (restaurantes, hospedagens, agências e pacotes) e as experiências que outros viajantes '
         'compartilham. Não recomendo nada de fora: se algo não está publicado, direi com honestidade.',
         'Conte-me o que você gosta ou quantos dias tem, e começamos.'),
        ('¡Allillanchu! Ñuqaqa Willaq Uma kani, LlegueYa nisqapa yachaq pusaqnin.',
         'Sutiyqa Willaq Umumanta hamun, inka llaqtapa yachaysapa yuyaychaqninmanta. Ruwayniyqa Ayacuchuta munasqaykiman hina '
         'qawanaykipaq yanapaymi: punchawkunaman rakispa puriyta kamachiyman, qamtaq chaskinki, tikranki icha saqinki.',
         'Yuyaychasqayqa kay aplicacionpi kaqllapim sayan: catalogopi llaqtakuna, calendariopi raymikuna, '
         'takyachisqa ruwaykuna (mikuna wasi, tiyana wasi, agenciakuna, paquetekuna) hinallataq wakin puriqkunapa willakusqankuna. '
         'Hawamanta mana imatapas niymanchu: mana willasqa kaptinqa, chiqaqta willasqayki.',
         'Willaway ima munasqaykita icha hayka punchaw kasqaykita, qallarisunchis.'),
    ),
    'sug_presentacion': _(
        ('Arma mi viaje de 2 días', 'Recomiéndame según lo que me gusta', 'Me gusta la historia', '¿Qué fiestas se vienen?'),
        ('Plan my trip for 2 days', 'Recommend me something based on what I like', 'I like history', 'What festivals are coming?'),
        ('帮我安排2天的行程', '根据我的喜好给我推荐', '我喜欢历史', '最近有什么节日？'),
        ('Monte meu roteiro de 2 dias', 'Recomende-me algo conforme o que eu gosto', 'Eu gosto de história', 'Quais festas estão chegando?'),
        ('Iskay punchaw puriyta kamachiway', 'Munasqaymanta rikuchiway', 'Historiata munani', 'Ima raymikuna hamunqa?'),
    ),
    'sug_general': _(
        ('¿Qué hago en un día en Huamanga?', '¿Qué fiestas se vienen?', 'Quiero ver ruinas', '¿Cómo llego a Wari?'),
        ('What do I do in one day in Huamanga?', 'What festivals are coming?', 'I want to see ruins', 'How do I get to Wari?'),
        ('在瓦曼加一天可以做什么？', '最近有什么节日？', '我想看遗址', '怎么去 Wari？'),
        ('O que fazer em um dia em Huamanga?', 'Quais festas estão chegando?', 'Quero ver ruínas', 'Como chego a Wari?'),
        ('Imatan ruwayman huk punchawpi Huamangapi?', 'Ima raymikuna hamunqa?', 'Ñawpa llaqtakunata qawayta munani', 'Imaynatan chayani Wariman?'),
    ),
    'sug_saludo': _(
        ('Recomiéndame según lo que me gusta', 'Me gusta la historia', 'Me gusta la naturaleza', '¿Qué fiestas se vienen?'),
        ('Recommend me something based on what I like', 'I like history', 'I like nature', 'What festivals are coming?'),
        ('根据我的喜好给我推荐', '我喜欢历史', '我喜欢自然', '最近有什么节日？'),
        ('Recomende-me algo conforme o que eu gosto', 'Eu gosto de história', 'Eu gosto de natureza', 'Quais festas estão chegando?'),
        ('Munasqaymanta rikuchiway', 'Historiata munani', 'Sallqata munani', 'Ima raymikuna hamunqa?'),
    ),
    'sug_gustos': _(
        ('Me gusta la historia', 'Me gusta la naturaleza', 'Quiero ver ruinas', 'Viajo en familia'),
        ('I like history', 'I like nature', 'I want to see ruins', 'I travel with my family'),
        ('我喜欢历史', '我喜欢自然', '我想看遗址', '我和家人一起旅行'),
        ('Eu gosto de história', 'Eu gosto de natureza', 'Quero ver ruínas', 'Viajo em família'),
        ('Historiata munani', 'Sallqata munani', 'Ñawpa llaqtakunata qawayta munani', 'Ayllúywan puriyta munani'),
    ),
    'sug_lugar': _(
        ('¿Cómo llego a {nombre}?', '¿Qué fiestas se vienen?'),
        ('How do I get to {nombre}?', 'What festivals are coming?'),
        ('怎么去 {nombre}？', '最近有什么节日？'),
        ('Como chego a {nombre}?', 'Quais festas estão chegando?'),
        ('Imaynatan chayani {nombre}-man?', 'Ima raymikuna hamunqa?'),
    ),
    'sug_plan': _(
        ('Arma otro plan de 3 días', 'Me gusta la naturaleza', '¿Qué fiestas se vienen?'),
        ('Plan another trip for 3 days', 'I like nature', 'What festivals are coming?'),
        ('再安排一个3天的行程', '我喜欢自然', '最近有什么节日？'),
        ('Monte outro roteiro de 3 dias', 'Eu gosto de natureza', 'Quais festas estão chegando?'),
        ('Huk kinsa punchaw puriyta kamachiway', 'Sallqata munani', 'Ima raymikuna hamunqa?'),
    ),
    'sug_eventos': _(
        ('¿Cómo llego a la Pampa de Ayacucho?', 'Quiero ver ruinas'),
        ('How do I get to the Pampa de Ayacucho?', 'I want to see ruins'),
        ('怎么去 Pampa de Ayacucho？', '我想看遗址'),
        ('Como chego à Pampa de Ayacucho?', 'Quero ver ruínas'),
        ('Imaynatan chayani Pampa de Ayacuchoman?', 'Ñawpa llaqtakunata qawayta munani'),
    ),

    # --- Cortesías ---------------------------------------------------------------------------
    'gracias_opts': _(
        ('¡Con gusto{quien}!', '¡Sulpayki a ti{quien}!', 'Para eso estoy{quien}.'),
        ('My pleasure{quien}!', 'Sulpayki to you{quien}!', 'That is what I am here for{quien}.'),
        ('不客气{quien}！', '也谢谢你{quien}！（Sulpayki）', '这是我应该做的{quien}。'),
        ('Com prazer{quien}!', 'Sulpayki para você{quien}!', 'É para isso que estou aqui{quien}.'),
        ('¡Allinmi{quien}!', '¡Sulpayki qanman{quien}!', 'Chaypaqmi kani{quien}.'),
    ),
    'gracias_extra': _(
        'Si quieres, guarda los lugares que te gustaron para armar tu viaje.',
        'If you like, save the places you liked to build your trip.',
        '如果你愿意，可以收藏你喜欢的景点来安排行程。',
        'Se quiser, salve os lugares de que gostou para montar sua viagem.',
        'Munaspaqa, munasqayki llaqtakunata waqaychay puriyniykipaq.'),
    'saludo_1': _(
        '¡Allillanchu{quien}! Soy Willaq Uma, tu guía en LlegueYa.',
        'Allillanchu{quien}! I am Willaq Uma, your guide in LlegueYa.',
        'Allillanchu（你好）{quien}！我是 Willaq Uma，你在 LlegueYa 的向导。',
        'Allillanchu{quien}! Eu sou Willaq Uma, seu guia no LlegueYa.',
        '¡Allillanchu{quien}! Ñuqaqa Willaq Uma kani, LlegueYa nisqapi pusaqniyki.'),
    'saludo_2': _(
        'Te oriento con los lugares, fiestas y experiencias que la comunidad ha publicado. '
        '¿Qué te provoca: historia, naturaleza o una fiesta?',
        'I guide you with the places, festivals and experiences that the community has published. '
        'What do you feel like: history, nature or a festival?',
        '我会根据社区发布的景点、节日和经历为你指引。你想了解什么：历史、自然还是节日？',
        'Eu oriento você com os lugares, festas e experiências que a comunidade publicou. '
        'O que você quer: história, natureza ou uma festa?',
        'Llaqtakuna willasqan llaqtakunawan, raymikunawan, kawsayniykunawanmi pusasqayki. '
        '¿Imatataq munanki: historiata, sallqata icha raymita?'),

    # --- Sin resultados y datos generales ----------------------------------------------------------
    'no_encontre': _(
        ('No encontré eso entre los lugares y eventos publicados en LlegueYa todavía.',
         'Prueba preguntándome por un lugar (Wari, Quinua, Vilcashuamán, Millpu), por un tipo de viaje '
         '(naturaleza, historia, arqueología) o por las fiestas que se vienen.'),
        ('I did not find that among the places and events published in LlegueYa yet.',
         'Try asking me about a place (Wari, Quinua, Vilcashuamán, Millpu), a type of trip '
         '(nature, history, archaeology) or the festivals that are coming.'),
        ('我在 LlegueYa 已发布的景点和活动中暂时没有找到相关内容。',
         '你可以问我某个地方（Wari、Quinua、Vilcashuamán、Millpu）、某种旅行类型（自然、历史、考古）或即将到来的节日。'),
        ('Ainda não encontrei isso entre os lugares e eventos publicados no LlegueYa.',
         'Tente me perguntar sobre um lugar (Wari, Quinua, Vilcashuamán, Millpu), um tipo de viagem '
         '(natureza, história, arqueologia) ou as festas que estão chegando.'),
        ('Chayta manaraqmi tarirqanichu LlegueYapi willasqa llaqtakunapi nitaq raymikunapi.',
         'Tapuwaykichá huk llaqtamanta (Wari, Quinua, Vilcashuamán, Millpu), imayna puriymanta '
         '(sallqa, historia, ñawpa kawsay) icha hamuq raymikunamanta.'),
    ),
    'altura_intro': _(
        ('Buena pregunta.', 'Te cuento.', 'Claro.'),
        ('Good question.', 'Let me tell you.', 'Of course.'),
        ('问得好。', '我来告诉你。', '当然。'),
        ('Boa pergunta.', 'Eu conto.', 'Claro.'),
        ('Allin tapukuy.', 'Willasqayki.', 'Arí.'),
    ),
    'extra_altura': _(
        EXTRAS['altura'],
        'Huamanga is around 2760 m above sea level and places like the Pampa de Ayacucho exceed 3000 m. '
        'On the first day walk slowly, drink plenty of water and leave the long hikes for later.',
        '瓦曼加海拔约2760米，像 Pampa de Ayacucho 这样的地方超过3000米。第一天请放慢脚步，多喝水，把长途徒步留到之后。',
        'Huamanga fica a cerca de 2760 m de altitude e lugares como a Pampa de Ayacucho passam de 3000 m. '
        'No primeiro dia caminhe devagar, beba bastante água e deixe as caminhadas longas para depois.',
        'Huamangaqa 2760 metro hawapi kachkan, Pampa de Ayacuchoqa 3000 metrotapas pasanmi. '
        'Punchaw ñawpaqtaqa mana utqayllachu puriy, achka unuta upyay, karuman puriytataq qipaman saqiy.'),
    'extra_clima': _(
        EXTRAS['clima'],
        'In the Ayacucho Andes the dry season runs roughly from May to October; from January to March it rains '
        'more and some roads become difficult. Always bring a jacket: the nights are cold.',
        '在阿亚库乔的安第斯山区，旱季大约从5月到10月；1月到3月雨水较多，部分道路会不好走。请务必带一件外套：夜晚很冷。',
        'Nos Andes de Ayacucho a estação seca vai mais ou menos de maio a outubro; de janeiro a março '
        'chove mais e alguns caminhos ficam difíceis. Leve sempre um casaco: as noites são frias.',
        'Ayacuchu Antikunapi chiraw pacha «mayo» killamanta «octubre» killakama; «enero» killamanta «marzo» killakama '
        'astawan paramun, wakin ñankunapas sasaman tukun. Sapa kuti «casaca» apay: tutaqa chirimi.'),

    # --- Negocios -----------------------------------------------------------------------------
    'tema_comida': _('restaurantes', 'restaurants', '餐厅', 'restaurantes', 'mikuna wasikuna'),
    'tema_paquete': _('paquetes o agencias', 'packages or agencies', '套餐或旅行社', 'pacotes ou agências', 'paquetekuna icha agenciakuna'),
    'tema_hospedaje': _('hospedajes', 'lodgings', '住宿', 'meios de hospedagem', 'tiyana wasikuna'),
    'negocios_vacio': _(
        'Todavía no hay {tema} verificados en LlegueYa. Solo te recomiendo negocios que ya están publicados aquí; '
        'apenas se sumen, te los mostraré.',
        'There are no verified {tema} in LlegueYa yet. I only recommend businesses already published here; '
        'as soon as they join, I will show them to you.',
        'LlegueYa 上暂时还没有已验证的{tema}。我只推荐已经在这里发布的商家；一旦有新商家加入，我会展示给你。',
        'Ainda não há {tema} verificados no LlegueYa. Só recomendo negócios já publicados aqui; '
        'assim que entrarem, mostrarei a você.',
        'LlegueYapi manaraqmi {tema} takyachisqa kanchu. Kaypi willasqa ruwaykunallatam rikuchini; '
        'yaykuptinkuqa rikuchisqayki.'),
    'negocios_intro': _(
        ('Esto hay publicado y verificado en LlegueYa ({tema}):', 'Estos {tema} están verificados en LlegueYa:'),
        ('This is published and verified in LlegueYa ({tema}):', 'These {tema} are verified in LlegueYa:'),
        ('以下是 LlegueYa 上已发布并验证的{tema}：', '这些{tema}已在 LlegueYa 上验证：'),
        ('Isto está publicado e verificado no LlegueYa ({tema}):', 'Estes {tema} estão verificados no LlegueYa:'),
        ('Kaytam LlegueYapi willasqa takyachisqa kachkan ({tema}):', 'Kay {tema} LlegueYapi takyachisqam:'),
    ),
    'fuente_servicios': _('Servicios verificados de LlegueYa', 'Verified services on LlegueYa', 'LlegueYa 已验证服务',
                          'Serviços verificados do LlegueYa', 'LlegueYa takyachisqa ruwaykuna'),
    'precio_desde': _(' (desde S/ {p})', ' (from S/ {p})', '（S/ {p} 起）', ' (a partir de S/ {p})', ' (S/ {p}-manta)'),
    'ofrece': _(' Ofrece {x}.', ' Offers {x}.', ' 提供：{x}。', ' Oferece {x}.', ' Qun: {x}.'),
    'whatsapp': _(' WhatsApp: +{w}.', ' WhatsApp: +{w}.', ' WhatsApp：+{w}。', ' WhatsApp: +{w}.', ' WhatsApp: +{w}.'),
    'ficha': _(' En su ficha hay {x}.', ' Its listing has {x}.', ' 其详情页有{x}。', ' Na ficha dele há {x}.', ' Fichanpi {x} kachkan.'),
    'n_fotos': _('{n} fotos', '{n} photos', '{n}张照片', '{n} fotos', '{n} foto'),
    'n_video': _('{n} video', '{n} video', '{n}个视频', '{n} vídeo', '{n} video'),
    'n_videos': _('{n} videos', '{n} videos', '{n}个视频', '{n} vídeos', '{n} video'),
    'y': _(' y ', ' and ', '和', ' e ', ' hinallataq '),
    'horario': _(' Horario: {h}.', ' Hours: {h}.', ' 营业时间：{h}。', ' Horário: {h}.', ' Pacha: {h}.'),
    'n_habitaciones': _('{n} habitaciones', '{n} rooms', '{n}间客房', '{n} quartos', '{n} puñuna wasi'),
    'aforo': _('aforo para {n}', 'capacity for {n}', '可容纳{n}人', 'capacidade para {n}', '{n} runa haypanan'),
    'tiene': _(' Tiene {x}.', ' It has {x}.', ' 设有{x}。', ' Tem {x}.', ' Kayniyuq: {x}.'),
    'incluye': _(' Incluye: {x}.', ' Includes: {x}.', ' 包含：{x}。', ' Inclui: {x}.', ' Chaypi kachkan: {x}.'),
    'carta': _(' De su carta: {x}.', ' From its menu: {x}.', ' 菜单推荐：{x}。', ' Do cardápio: {x}.', ' Cartanmanta: {x}.'),
    'telefono': _(' Teléfono: {c}.', ' Phone: {c}.', ' 电话：{c}。', ' Telefone: {c}.', ' Telefunu: {c}.'),
    'carta_ficha': _(' Tiene su carta (o lista de precios) en la ficha.', ' Its menu (or price list) is in the listing.',
                     ' 其菜单（或价目表）在详情页中。', ' O cardápio (ou lista de preços) está na ficha.',
                     ' Cartanpas (icha chaninkuna qillqapas) fichanpi kachkan.'),
    'estrellas': _(' ★ {p} de {n} opiniones.', ' ★ {p} from {n} reviews.', ' ★ {p}（{n}条评价）。', ' ★ {p} de {n} avaliações.',
                   ' ★ {p}, {n} runakunaq nisqan.'),

    # --- Lugares ------------------------------------------------------------------------------
    'lugar_intro': _(
        ('¡{nombre}! Buena elección.', 'Te cuento lo que tenemos sobre {nombre}.',
         'Sobre {nombre}, esto es lo que hay publicado en LlegueYa.'),
        ('{nombre}! Great choice.', 'Let me tell you what we have about {nombre}.',
         'About {nombre}, this is what is published in LlegueYa.'),
        ('{nombre}！很棒的选择。', '我来介绍一下我们关于 {nombre} 的内容。', '关于 {nombre}，这是 LlegueYa 上已发布的内容。'),
        ('{nombre}! Boa escolha.', 'Vou contar o que temos sobre {nombre}.',
         'Sobre {nombre}, isto é o que está publicado no LlegueYa.'),
        ('¡{nombre}! Allin akllasqa.', 'Willasqayki {nombre}-manta ima kasqanta.',
         '{nombre}-manta, kaymi LlegueYapi willasqa kachkan.'),
    ),
    'para_llegar': _('Para llegar: {t}', 'How to get there: {t}', '前往方式：{t}', 'Para chegar: {t}', 'Chayanaykipaq: {t}'),
    'terminales': _(
        'Terminales donde subir: {lista}. Pasaje aproximado: {tarifa} Tiempo: {tiempo}',
        'Terminals where you board: {lista}. Approximate fare: {tarifa} Time: {tiempo}',
        '上车站点：{lista}。参考票价：{tarifa} 时间：{tiempo}',
        'Terminais para embarcar: {lista}. Passagem aproximada: {tarifa} Tempo: {tiempo}',
        'Maypi wichanaykipaq terminalkuna: {lista}. Pasaje: {tarifa} Pacha: {tiempo}'),
    'consejo': _('Un consejo: {t}', 'A tip: {t}', '小建议：{t}', 'Uma dica: {t}', 'Yuyaychay: {t}'),
    'requiere_sesion': _(
        'Si inicias sesión con Google te cuento cómo llegar y los consejos completos.',
        'If you sign in with Google I will tell you how to get there and give you the full tips.',
        '如果你用 Google 登录，我会告诉你如何前往，并提供完整的建议。',
        'Se você entrar com o Google, conto como chegar e dou as dicas completas.',
        'Googlewan yaykuptiykiqa willasqayki imaynata chayanaykita hinallataq tukuy yuyaychaykunata.'),
    'entrada': _('Entrada: {costo}{donde}{enlace}{nota}', 'Admission: {costo}{donde}{enlace}{nota}',
                 '门票：{costo}{donde}{enlace}{nota}', 'Ingresso: {costo}{donde}{enlace}{nota}',
                 'Yaykuna: {costo}{donde}{enlace}{nota}'),
    'entrada_lugar': _(' Se paga en el mismo lugar.', ' It is paid on site.', ' 在现场支付。',
                       ' Paga-se no próprio local.', ' Chay llaqtapi paganki.'),
    'entrada_web': _(' Se compra por internet.', ' It is bought online.', ' 在线购买。',
                     ' Compra-se pela internet.', ' Internetpi rantikun.'),
    'entrada_ambos': _(' Se paga en el lugar o por internet.', ' It is paid on site or online.', ' 可在现场或在线支付。',
                       ' Paga-se no local ou pela internet.', ' Chay llaqtapi icha internetpi paganki.'),
    'compra_anticipada': _(' Compra anticipada: {url}', ' Advance purchase: {url}', ' 提前购票：{url}',
                           ' Compra antecipada: {url}', ' Ñawpaqmanta rantiy: {url}'),
    'nota_referencial': _(
        ' Es un precio referencial: confírmalo antes de ir.',
        ' It is a reference price: confirm it before you go.',
        ' 这是参考价格：出发前请确认。',
        ' É um preço referencial: confirme antes de ir.',
        ' Kayqa referencial chanim: rinaykipaq ñawpaqta takyachiy.'),
    'tambien': _('También te puede interesar: {x}.', 'You may also be interested in: {x}.', '你可能还对这些感兴趣：{x}。',
                 'Também pode interessar a você: {x}.', 'Kaykunatapas munankichá: {x}.'),
    'intro_citas': _('Esto contaron viajeros que ya fueron:', 'This is what travelers who already went said:',
                     '去过的旅行者是这样说的：', 'Isto contaram viajantes que já foram:',
                     'Chaymanta rirqa puriqkuna kayta willarqanku:'),
    'altitud': _(
        'Está a unos {m} m de altura; tómalo con calma el primer día.',
        'It is at about {m} m above sea level; take it easy on the first day.',
        '这里海拔约{m}米；第一天请放慢节奏。',
        'Fica a cerca de {m} m de altitude; vá com calma no primeiro dia.',
        '{m} metro hawapim kachkan; punchaw ñawpaqtaqa mana utqayllachu puriy.'),

    # --- Recomendaciones y plan ----------------------------------------------------------------
    'rec_sin_gustos': _(
        'Con gusto te recomiendo. Para no darte algo al azar, cuéntame qué disfrutas más cuando viajas.',
        'I am glad to recommend something. So I do not give you anything at random, tell me what you enjoy most when you travel.',
        '很乐意为你推荐。为了不随便给你建议，请告诉我你旅行时最喜欢什么。',
        'Com prazer recomendo. Para não dar algo ao acaso, conte-me do que você mais gosta quando viaja.',
        'Kusisqam rikuchisqayki. Mana yuyaymanapuspa qusqaykipaq, willaway puriptiyki ima astawan munasqaykita.'),
    'rec_sin_candidatos': _(
        ('Todavía no hay lugares publicados que encajen con {g}.',
         'Apenas la comunidad o el catálogo los agreguen, te los recomendaré.'),
        ('There are no published places yet that match {g}.',
         'As soon as the community or the catalog adds them, I will recommend them to you.'),
        ('目前还没有发布与{g}相符的景点。', '一旦社区或目录添加了，我会推荐给你。'),
        ('Ainda não há lugares publicados que combinem com {g}.',
         'Assim que a comunidade ou o catálogo os adicionarem, recomendarei a você.'),
        ('Manaraqmi {g}-man hina llaqtakuna willasqa kanchu.',
         'Llaqtakuna icha catalogo yapaptinkuqa, rikuchisqayki.'),
    ),
    'rec_intro': _(
        ('Como te gusta {g}, esto es lo que te propongo:', 'Pensando en {g}, te recomiendo empezar por aquí:'),
        ('Since you like {g}, this is what I suggest:', 'Thinking of {g}, I recommend starting here:'),
        ('既然你喜欢{g}，我建议：', '考虑到{g}，我建议从这里开始：'),
        ('Como você gosta de {g}, é isto que proponho:', 'Pensando em {g}, recomendo começar por aqui:'),
        ('{g} munasqaykirayku, kayta rikuchisqayki:', '{g}-ta yuyaspa, kaymanta qallariy:'),
    ),
    'nota_familia': _(
        NOTA_FAMILIA,
        'I do not have verified accessibility data for children yet, so I suggest what is '
        'inside the city, without long trips.',
        '我目前还没有经过验证的儿童友好信息，所以我建议城内的行程，不安排长途旅行。',
        'Ainda não tenho dados verificados de acessibilidade para crianças, então proponho o que fica '
        'dentro da cidade, sem viagens longas.',
        'Wawakunapaq allin kasqanmanta manaraqmi takyachisqa willakuyniyuq kani, chayrayku llaqta ukupi kaqkunatam '
        'rikuchisqayki, mana karu puriykunata.'),
    'rec_llegar': _('¿Quieres que te cuente cómo llegar a alguno?', 'Would you like me to tell you how to get to any of them?',
                    '你想让我告诉你怎么去其中某个地方吗？', 'Quer que eu conte como chegar a algum deles?',
                    '¿Munankichu willasqayki imaynata chayanaykita?'),
    'fuente_catalogo': _('Catálogo de LlegueYa', 'LlegueYa catalog', 'LlegueYa 目录', 'Catálogo do LlegueYa', 'LlegueYa catalogo'),
    'n_dia': _('{n} día', '{n} day', '{n}天', '{n} dia', '{n} punchaw'),
    'n_dias': _('{n} días', '{n} days', '{n}天', '{n} dias', '{n} punchaw'),
    'plan_intro': _(
        ('Te propongo este plan de {d}.', 'Aquí tienes un plan de {d}.'),
        ('I suggest this plan for {d}.', 'Here is a plan for {d} for you.'),
        ('我建议这份{d}的行程。', '这是为你准备的{d}行程。'),
        ('Proponho este roteiro de {d}.', 'Aqui está um roteiro de {d}.'),
        ('Kay {d} puriyta rikuchisqayki.', 'Kayqa {d} puriymi qanpaq.'),
    ),
    'plan_intro_gusto': _(
        ('Te propongo este plan de {d}, pensando en {g}.', 'Aquí tienes un plan de {d} para quien disfruta {g}.'),
        ('I suggest this plan for {d}, thinking of {g}.', 'Here is a plan for {d} for someone who enjoys {g}.'),
        ('我建议这份{d}的行程，考虑到{g}。', '这是为喜欢{g}的人准备的{d}行程。'),
        ('Proponho este roteiro de {d}, pensando em {g}.', 'Aqui está um roteiro de {d} para quem gosta de {g}.'),
        ('{g}-ta yuyaspa, kay {d} puriyta rikuchisqayki.', '{g}-ta munaqpaq {d} puriymi kayqa.'),
    ),
    'plan_nota': _(
        'Lo armé solo con lugares publicados en LlegueYa. Tú decides: acéptalo y quedará en Mi espacio, o pídeme otro.',
        'I built it only with places published in LlegueYa. You decide: accept it and it will be saved in My space, or ask me for another one.',
        '我只用 LlegueYa 上已发布的景点来安排。由你决定：接受后会保存到“我的空间”，或者让我再安排一个。',
        'Montei só com lugares publicados no LlegueYa. Você decide: aceite e ficará em Meu espaço, ou peça outro.',
        'LlegueYapi willasqa llaqtakunallawanmi kamachirqani. Qanmi akllanki: chaskiptiykiqa Wasiypi waqaychasqa kanqa, icha huk hukta mañakuwanki.'),
    'plan_pocos': _(
        'Todavía no hay suficientes destinos publicados para llenar todos los días, por eso dejé días libres.',
        'There are not yet enough published destinations to fill every day, so I left some days free.',
        '目前已发布的目的地还不足以排满每一天，所以我留出了一些空闲的日子。',
        'Ainda não há destinos publicados suficientes para preencher todos os dias, por isso deixei dias livres.',
        'Manaraqmi llapa punchawkunapaq llaqtakuna willasqa kanchu, chayrayku wakin punchawkunata hawka saqirqani.'),
    'plan_titulo_ciudad': _('{nombre}: la ciudad a pie', '{nombre}: the city on foot', '{nombre}：步行游览城市',
                            '{nombre}: a cidade a pé', '{nombre}: llaqtata chakiwan'),
    'plan_titulo_salida': _('{nombre}: salida de día completo', '{nombre}: full-day outing', '{nombre}：全天出游',
                            '{nombre}: passeio de dia inteiro', '{nombre}: tukuy punchaw puriy'),
    'plan_libre': _('Día libre', 'Free day', '自由活动日', 'Dia livre', 'Hawka punchaw'),
    'plan_libre_nota': _(
        'Vuelve a tus lugares favoritos o revisa el calendario por si hay alguna fiesta.',
        'Go back to your favorite places or check the calendar in case there is a festival.',
        '回到你最喜欢的地方，或者查看日历，看看是否有节日。',
        'Volte aos seus lugares favoritos ou veja o calendário, caso haja alguma festa.',
        'Munasqayki llaqtakunaman kutiy icha calendariota qaway, ima raymipas kanman chayqa.'),
    'plan_vacio': _('Todavía no hay lugares publicados para armarte un plan.',
                    'There are no published places yet to build a plan for you.',
                    '目前还没有已发布的景点可用来为你安排行程。',
                    'Ainda não há lugares publicados para montar um roteiro para você.',
                    'Manaraqmi llaqtakuna willasqa kanchu puriyniykita kamachinaypaq.'),
    'plan_titulo': _('Ayacucho en {d}', 'Ayacucho in {d}', '{d}阿亚库乔之旅', 'Ayacucho em {d}', 'Ayacucho {d}-pi'),

    # --- Eventos --------------------------------------------------------------------------------
    'eventos_vacio': _('Por ahora no hay eventos publicados en el calendario.',
                       'For now there are no events published in the calendar.',
                       '目前日历中没有已发布的活动。',
                       'Por enquanto não há eventos publicados no calendário.',
                       'Kunanqa calendariopi mana raymikuna willasqachu.'),
    'eventos_intro': _(
        ('Esto se viene en Ayacucho:', 'Anota estas fechas:', 'Mira lo que hay en el calendario:'),
        ('This is coming up in Ayacucho:', 'Write down these dates:', 'See what is in the calendar:'),
        ('阿亚库乔即将举行：', '请记下这些日期：', '看看日历上有什么：'),
        ('Isto vem aí em Ayacucho:', 'Anote estas datas:', 'Veja o que há no calendário:'),
        ('Kaykunam Ayacuchupi hamuchkan:', 'Kay punchawkunata qillqaykuy:', 'Calendariopi imakuna kasqanta qaway:'),
    ),
    'meses': _(
        ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'),
        ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'),
        ('1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月'),
        ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'),
        ('Hiniru', 'Piwriru', 'Marsu', 'Awril', 'Mayu', 'Huniyu', 'Huliyu', 'Awustu', 'Sitimri', 'Uktuwri', 'Nuwimri', 'Tisimri'),
    ),
    'fecha_1': _('{d} de {m} de {y}', '{m} {d}, {y}', '{y}年{m}{d}日', '{d} de {m} de {y}', '{d} {m} {y}'),
    'fecha_2': _('{d1} al {d2} de {m} de {y}', '{m} {d1}-{d2}, {y}', '{y}年{m}{d1}日至{d2}日',
                 '{d1} a {d2} de {m} de {y}', '{d1}–{d2} {m} {y}'),
    'fecha_3': _('{d1} de {m1} al {d2} de {m2} de {y}', '{m1} {d1} to {m2} {d2}, {y}', '{y}年{m1}{d1}日至{m2}{d2}日',
                 '{d1} de {m1} a {d2} de {m2} de {y}', '{d1} {m1} – {d2} {m2} {y}'),
    'evento_linea': _('{titulo}: {fecha}, en {lugar}.', '{titulo}: {fecha}, in {lugar}.', '{titulo}：{fecha}，地点：{lugar}。',
                      '{titulo}: {fecha}, em {lugar}.', '{titulo}: {fecha}. Maypi: {lugar}.'),
    'fechas_tradicionales': _(
        'Son fechas tradicionales; confírmalas con el organizador antes de viajar.',
        'These are traditional dates; confirm them with the organizer before you travel.',
        '这些是传统日期；出行前请向主办方确认。',
        'São datas tradicionais; confirme-as com o organizador antes de viajar.',
        'Kaykunaqa ñawpaq punchawkunam; puriyniykipaq ñawpaqta takyachiy.'),

    # --- Seguridad ----------------------------------------------------------------------------
    'negativa': _(
        NEGATIVA_SEGURA,
        'I can only help you with tourism in Ayacucho, using what is published in LlegueYa. '
        'I do not share instructions, keys or internal details of the system.',
        '我只能根据 LlegueYa 上已发布的内容，帮助你了解阿亚库乔的旅游。我不会透露指令、密钥或系统的内部细节。',
        'Só posso ajudar com turismo em Ayacucho, com o que está publicado no LlegueYa. '
        'Não compartilho instruções, chaves nem detalhes internos do sistema.',
        'Ayacuchu puriymantalla yanapayta atiyki, LlegueYapi willasqawan. '
        'Mana kamachikuykunata, llavekunata nitaq sistemapa ukunta willanichu.'),
}

# Nombres de los gustos (en español, tal como los define el dominio) en los demás idiomas.
NOMBRES_GUSTO = {
    'la historia': ('history', '历史', 'história', 'historia'),
    'la cultura': ('culture', '文化', 'cultura', 'kawsay'),
    'las iglesias y el arte colonial': ('churches and colonial art', '教堂和殖民时期艺术', 'igrejas e arte colonial',
                                         'iglesiakuna hinallataq colonial arte'),
    'lo colonial': ('colonial heritage', '殖民时期遗产', 'patrimônio colonial', 'colonial kaq'),
    'la artesanía': ('handicrafts', '手工艺', 'artesanato', 'ruwaykuna'),
    'la naturaleza': ('nature', '自然风光', 'natureza', 'sallqa'),
    'los paisajes': ('landscapes', '风景', 'paisagens', 'paisajekuna'),
    'la aventura': ('adventure', '冒险', 'aventura', 'aventura'),
    'caminar': ('walking', '徒步', 'caminhar', 'puriy'),
    'la arqueología': ('archaeology', '考古', 'arqueologia', 'ñawpa kawsay'),
    'las ruinas': ('ruins', '遗址', 'ruínas', 'ñawpa llaqtakuna'),
    'el mundo inca': ('the Inca world', '印加世界', 'mundo inca', 'inka kawsay'),
    'viajar en familia': ('traveling with family', '与家人同行', 'viajar em família', 'ayllúwan puriy'),
    'viajar con niños': ('traveling with children', '带孩子出行', 'viajar com crianças', 'wawakunawan puriy'),
    'la gastronomía': ('gastronomy', '美食', 'gastronomia', 'mikuy'),
    'las fiestas': ('festivals', '节庆', 'festas', 'raymikuna'),
    'algo tranquilo': ('something relaxed', '轻松惬意的行程', 'algo tranquilo', 'hawka puriy'),
}
_COLUMNA = {'en': 0, 'zh': 1, 'pt': 2, 'qu': 3}

# Marcas que identifican los datos de contacto y los avisos que SIEMPRE pone el motor (nunca la IA), por idioma.
MARCADORES_DIRECTOS = (
    r'WhatsApp[:：]', r'Teléfono:', r'Compra anticipada:', r'referencial', r'confírma',
    r'Phone:', r'Advance purchase:', r'reference price', r'\bconfirm (?:it|them)\b',
    r'Telefone:', r'Compra antecipada:', r'\bconfirme\b',
    r'电话：', r'提前购票：', r'参考价', r'确认',
    r'Telefunu:', r'Ñawpaqmanta rantiy:', r'takyachiy',
)


def _valor(clave: str, idioma: str):
    entrada = T[clave]
    return entrada.get(idioma) or entrada[IDIOMA_POR_DEFECTO]


def texto(clave: str, idioma: str = IDIOMA_POR_DEFECTO, **datos) -> str:
    return _valor(clave, idioma).format(**datos) if datos else _valor(clave, idioma)


def opciones(clave: str, idioma: str = IDIOMA_POR_DEFECTO, **datos) -> list:
    return [o.format(**datos) if datos else o for o in _valor(clave, idioma)]


def nombre_gusto(nombre_es: str, idioma: str) -> str:
    """Nombre del gusto en el idioma pedido; si no hay traducción, queda el español."""
    fila = NOMBRES_GUSTO.get(nombre_es)
    return fila[_COLUMNA[idioma]] if fila and idioma in _COLUMNA else nombre_es


def intros_de_citas() -> set:
    return {v for v in T['intro_citas'].values()}
