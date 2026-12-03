"""SEO de la portada: metadatos para buscadores y vistas previas, robots.txt y sitemap.xml."""
import json
import re
from pathlib import Path
from xml.etree import ElementTree

WEB = Path(__file__).resolve().parents[1] / 'apps' / 'web'
URL = 'https://llegueya-borde.llegueya-borde.workers.dev/'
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
    assert tipos == {'WebSite', 'Organization'}
    # Los únicos scripts ejecutables siguen siendo externos (CSP sin 'unsafe-inline').
    assert not re.findall(r'<script(?![^>]*(?:src=|application/ld\+json))[^>]*>', HTML)


def test_robots_y_sitemap():
    robots = (WEB / 'robots.txt').read_text(encoding='utf-8')
    assert 'Disallow: /api/' in robots and f'Sitemap: {URL}sitemap.xml' in robots
    raiz = ElementTree.parse(WEB / 'sitemap.xml').getroot()
    locs = [e.text for e in raiz.iter('{http://www.sitemaps.org/schemas/sitemap/0.9}loc')]
    assert locs == [URL]
    json.loads((WEB / 'site.webmanifest').read_text(encoding='utf-8'))
