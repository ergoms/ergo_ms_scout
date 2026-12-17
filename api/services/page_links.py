"""Ссылки со сохранённой страницы. Скачивание и записи здесь не делаются."""

from lxml import html as lxml_html
from lxml.etree import LxmlError

from .auto_links import document_base, find_links
from .html_extract import decode_html


def has_crawl_links(body: bytes, content_type: str, charset: str, page_url: str, *, crawl=None) -> bool | None:
    try:
        hrefs, _base = iter_hrefs(body, content_type, charset, page_url, crawl=crawl)
    except (LxmlError, ValueError):
        return None
    return bool(hrefs)


def link_groups(body: bytes, content_type: str, charset: str, page_url: str, *, crawl=None):
    """Вернуть пагинацию, обычные переходы и базовый адрес одним разбором HTML."""
    root = lxml_html.fromstring(decode_html(body, content_type, charset))
    if crawl and crawl.get('auto_links'):
        pages, items = find_links(root, page_url, crawl)
        return list(pages), list(items) if crawl['auto_links'] == 'follow' else [], page_url
    base = document_base(root, page_url)
    hrefs = []
    for element in root.xpath('//a[@href]'):
        hrefs.append(element.get('href') or '')
    for element in root.xpath('//link[@href]'):
        rel = element.get('rel') or ''
        if not isinstance(rel, str):
            rel = ' '.join(rel)
        if 'next' in rel.lower().split():
            hrefs.append(element.get('href') or '')
    return [], hrefs, base


def iter_hrefs(body: bytes, content_type: str, charset: str, page_url: str, *, crawl=None) -> tuple[list[str], str]:
    pages, links, base = link_groups(body, content_type, charset, page_url, crawl=crawl)
    return pages + links, base
