"""Поиск содержательных ссылок в HTML без модели и дополнительных запросов."""

import re
from urllib.parse import urljoin, urlsplit

from .url_norm import host_allowed, resolve_url

_PAGER = re.compile(r'(?:^|[\s_-])(?:pager|pagination|paginator|paging)(?:$|[\s_-])', re.I)
_PAGE_URL = re.compile(r'(?:[?&](?:p|page|pg|offset|pagen_\d+)=|/pages?[/_-])\d+(?:[&/.]|$)', re.I)
_NEXT = re.compile(r'^(?:next(?: page)?|дальше|далее|впер[её]д|следующая(?: страница)?|suivante?)?\s*[›»→]?$', re.I)
_SERVICE = re.compile(r'/(?:login|logout|sign-?in|sign-?out|register|account|cart|checkout|delete|unsubscribe)(?:/|$)', re.I)
_IGNORE = {'script', 'style', 'template', 'noscript', 'footer', 'aside', 'form'}
_MAX_LINKS = 2000


def auto_rules():
    return (
        {'kind': 'xpath', 'selector': '//a[@href]'},
        [{'name': name, 'kind': 'xpath', 'selector': selector, 'scope': 'record', 'many': False}
         for name, selector in (('title', '.'), ('url', './@href'))],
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
    for node in root.iter('a', 'link'):
        href = node.get('href')
        if len(items) + len(pages) >= _MAX_LINKS:
            break
        if not href or len(href) > 2000 or 'hidden' in node.attrib or 'download' in node.attrib:
            continue
        url, _ = resolve_url(href, base, drop)
        if not url or url == current or len(url) > 2000 or not host_allowed(url, crawl['allowed_hosts']):
            continue
        path = urlsplit(url).path
        if _SERVICE.search(path) or not path:
            continue
        kind = _kind(node)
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
    return list(items.values())
