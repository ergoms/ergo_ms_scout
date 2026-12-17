"""Поиск содержательных ссылок в HTML без модели и дополнительных запросов."""

import re
from urllib.parse import urljoin, urlsplit

from .image_sources import image_source
from .url_norm import host_allowed, resolve_url

_PAGER = re.compile(r'(?:^|[\s_-])(?:pager|pagination|paginator|paging)(?:$|[\s_-])', re.I)
_PAGE_URL = re.compile(r'(?:[?&](?:p|page|pg|offset|pagen_\d+)=|/pages?[/_-])\d+(?:[&/.]|$)', re.I)
_NEXT = re.compile(r'^(?:next(?: page)?|дальше|далее|впер[её]д|следующая(?: страница)?|suivante?)?\s*[›»→]?$', re.I)
_SERVICE = re.compile(r'/(?:login|logout|sign-?in|sign-?out|register|account|cart|checkout|delete|unsubscribe)(?:/|$)', re.I)
_IGNORE = {'script', 'style', 'template', 'noscript', 'footer', 'aside', 'form'}
_MAX_LINKS = 2000


def auto_rules(*, images=False):
    selectors = (('title', 'self::a | self::img/@alt'), ('url', 'self::a/@href | self::img/@src')) if images else (
        ('title', '.'), ('url', './@href'),
    )
    fields = [{'name': name, 'kind': 'xpath', 'selector': selector, 'scope': 'record', 'many': False}
              for name, selector in selectors]
    if images:
        fields.append({'name': 'image', 'kind': 'xpath', 'selector': 'self::img', 'scope': 'record',
                       'many': False, 'value_source': 'image'})
    return (
        {'kind': 'xpath', 'selector': '//a[@href] | //img' if images else '//a[@href]'},
        fields,
        {'kind': 'field', 'field': 'url', 'namespace': 'auto_links'},
    )


def document_base(root, page):
    bases = root.xpath('//base[@href]')
    if bases and (href := bases[0].get('href')):
        try:
            candidate = urljoin(page, href)
            target = urlsplit(candidate)
            if target.scheme in ('http', 'https') and target.hostname and target.port != 0:
                return candidate
        except ValueError:
            pass
    return page


def _kind(node):
    rel = set(node.get('rel', '').lower().split())
    if 'next' in rel:
        return 'page'
    if node.tag == 'link' or 'prev' in rel or 'download' in node.attrib:
        return None
    title = (node.get('aria-label') or node.get('title') or node.text_content()).strip()
    if title and (_NEXT.fullmatch(title) or (title.isdecimal() and _PAGE_URL.search(node.get('href', '')))):
        return 'page'
    navigation = False
    for parent in node.iterancestors():
        if parent.tag in _IGNORE or 'hidden' in parent.attrib:
            return None
        if parent.tag == 'nav' or parent.get('role') == 'navigation':
            navigation = True
        if parent.tag == 'header' and not any(p.tag in ('main', 'article') for p in parent.iterancestors()):
            navigation = True
        if parent.tag == 'li' and 'next' in parent.get('class', '').lower().split():
            return 'page'
        if _PAGER.search(parent.get('class', '') + ' ' + parent.get('aria-label', '')):
            return 'page' if title.isdecimal() else None
    return None if navigation else 'item'


def find_links(root, page, crawl):
    """Общие границы для записей, предпросмотра и очереди обхода."""
    base = document_base(root, page)
    drop = crawl['drop_query']
    current = resolve_url(page, page, drop)[0]
    pages, items = {}, {}
    for node in root.iter('a', 'link', 'button'):
        href = node.get('href')
        if node.tag == 'button':
            if (not crawl.get('auto_pagination') or 'disabled' in node.attrib
                    or node.get('aria-disabled') == 'true' or node.get('aria-hidden') == 'true'):
                continue
            # Только явные адреса перелистывания. Не исполняем onclick и не отправляем формы.
            href = node.get('data-next-url') or node.get('data-href') or node.get('data-url')
            if not node.get('data-next-url') and _kind(node) != 'page':
                continue
        if len(items) + len(pages) >= _MAX_LINKS:
            break
        if not href or len(href) > 2000 or 'hidden' in node.attrib or 'download' in node.attrib:
            continue
        url, _ = resolve_url(href, base, drop)
        if not url or url == current or len(url) > 2000 or not host_allowed(url, crawl['allowed_hosts']):
            continue
        path = urlsplit(url).path
        if _SERVICE.search(path):
            continue
        kind = 'page' if node.tag == 'button' else _kind(node)
        if kind == 'page':
            pages[url] = None
            items.pop(url, None)
        elif kind == 'item' and url not in pages:
            if crawl.get('auto_filter', '') not in url:
                continue
            if url not in items or not items[url].text_content().strip():
                items[url] = node
    return pages, items


def link_records(root, page, crawl):
    _, items = find_links(root, page, crawl)
    for url, node in items.items():
        node.set('href', url)
        if not node.text_content().strip():
            node.text = node.get('aria-label') or node.get('title') or node.xpath('string(.//img/@alt)') or url
    if crawl.get('auto_images'):
        items.update(image_records(root, page, crawl))
    return list(items.values())


def image_records(root, page, crawl):
    """По одному кандидату на адрес. Загрузка возможна только после подтверждения плана."""
    base = document_base(root, page)
    pattern = crawl.get('auto_image_filter', '').casefold()
    images = {}
    for node in root.iter('img'):
        if len(images) >= _MAX_LINKS:
            break
        if any(node.get(attr, '').strip() in ('0', '1', '0px', '1px') for attr in ('width', 'height')):
            continue
        if 'hidden' in node.attrib or node.get('aria-hidden') == 'true':
            continue
        if any(parent.tag in _IGNORE or parent.tag in ('header', 'nav') or 'hidden' in parent.attrib
               or parent.get('aria-hidden') == 'true' for parent in node.iterancestors()):
            continue
        url = image_source(node, base)
        if not url or url in images or urlsplit(url).path.lower().endswith('.svg'):
            continue
        alt, title = node.get('alt', '').strip(), node.get('title', '').strip()
        if pattern and not any(pattern in text.casefold() for text in (alt, title, url)):
            continue
        # Закрепляем абсолютный адрес с учётом <base> до изоляции элемента при извлечении.
        for attr in ('data-src', 'data-lazy-src', 'data-original'):
            node.attrib.pop(attr, None)
        node.set('src', url)
        node.set('alt', alt or title or urlsplit(url).path.rsplit('/', 1)[-1] or url)
        images[url] = node
    return images
