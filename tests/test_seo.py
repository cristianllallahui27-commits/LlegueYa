"""SEO de la portada: metadatos para buscadores y vistas previas, robots.txt y sitemap.xml."""
import json
import re
from pathlib import Path
from xml.etree import ElementTree

WEB = Path(__file__).resolve().parents[1] / 'apps' / 'web'
URL = 'https://llegueya.lat/'
HTML = (WEB / 'index.html').read_text(encoding='utf-8')


def meta(clave: str, valor: str) -> str:
    m = re.search(rf'<meta\s+{clave}="{re.escape(valor)}"\s+content="([^"]*)"', HTML)
    assert m, f'falta meta {valor}'
    return m.group(1)


def test_index_tiene_metadatos_de_portada():
    assert '<html lang="es-PE">' in HTML
    assert 0 < len(meta('name', 'description')) <= 160
    assert meta('property', 'og:title') and meta('property', 'og:description')
    assert meta('property', 'og:image') == URL + 'img/compartir.png'
    assert meta('name', 'twitter:card') == 'summary_large_image'
    assert f'<link rel="canonical" href="{URL}">' in HTML
    assert (WEB / 'img' / 'compartir.png').stat().st_size < 300_000


def test_json_ld_valido_sin_romper_la_csp():
    bloque = re.search(r'<script type="application/ld\+json">(.*?)</script>', HTML, re.S).group(1)
    tipos = {n['@type'] for n in json.loads(bloque)['@graph']}
    assert tipos == {'WebSite', 'Organization', 'TouristDestination'}
    # Los únicos scripts ejecutables siguen siendo externos (CSP sin 'unsafe-inline').
    assert not re.findall(r'<script(?![^>]*(?:src=|application/ld\+json))[^>]*>', HTML)


def test_robots_y_sitemap():
    robots = (WEB / 'robots.txt').read_text(encoding='utf-8')
    assert 'Disallow: /api/' in robots and f'Sitemap: {URL}sitemap.xml' in robots
    raiz = ElementTree.parse(WEB / 'sitemap.xml').getroot()
    locs = [e.text for e in raiz.iter('{http://www.sitemaps.org/schemas/sitemap/0.9}loc')]
    assert locs == [URL, URL + 'privacidad', URL + 'terminos']
    assert not any(l.endswith('.html') for l in locs)
    json.loads((WEB / 'site.webmanifest').read_text(encoding='utf-8'))


def test_puerta_tiene_h1_visible_en_el_html_estatico():
    assert len(re.findall(r'<h1[ >]', HTML)) == 1
    assert '<h1 class="puerta-h1" data-i18n="puerta.h1">LlegueYa: turismo en Ayacucho</h1>' in HTML
    for clave in ('puerta.h1', 'puerta.descripcion', 'puerta.privacidad', 'puerta.terminos'):
        assert f'data-i18n="{clave}"' in HTML
        for idioma in ('es', 'en', 'pt', 'qu', 'zh'):
            assert f'"{clave}"' in (WEB / 'js' / 'i18n' / f'{idioma}.js').read_text(encoding='utf-8')
    assert 'href="/privacidad"' in HTML and 'href="/terminos"' in HTML
    # Honestidad: sin texto oculto con estilos en línea ni atributos de evento.
    assert not re.search(r'\sstyle=|\sonclick=', HTML)
    assert 'application-name' in HTML and 'name="theme-color"' in HTML
    assert re.search(r'<title>LlegueYa', HTML)


def test_json_ld_incluye_destino_y_contacto():
    bloque = re.search(r'<script type="application/ld\+json">(.*?)</script>', HTML, re.S).group(1)
    nodos = {n['@type']: n for n in json.loads(bloque)['@graph']}
    assert nodos['Organization']['email'] == 'contacto@llegueya.lat'
    assert nodos['Organization']['areaServed'] == {'@id': URL + '#destino'}
    assert nodos['TouristDestination']['name'] == 'Ayacucho' and 'url' not in nodos['TouristDestination']
    assert 'address' not in nodos['Organization']  # sin sede física
    assert 'review' not in bloque and 'aggregateRating' not in bloque


def test_security_txt_rfc9116():
    txt = (WEB / '.well-known' / 'security.txt').read_text(encoding='utf-8')
    assert 'Contact: mailto:contacto@llegueya.lat' in txt
    assert re.search(r'^Expires: 20\d\d-\d\d-\d\dT', txt, re.M)
    assert 'Canonical: https://llegueya.lat/.well-known/security.txt' in txt


def test_sin_marcador_de_verificacion_de_google():
    assert 'CODIGO_DE_GOOGLE' not in HTML
