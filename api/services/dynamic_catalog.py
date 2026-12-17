"""Ограниченное перелистывание каталога без передачи сетевого доступа браузеру."""

import asyncio
import os
import re
import sys
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from lxml import html

from .auto_links import find_links, image_records
from .challenges import CHALLENGE_FAILURES, raise_for_challenge
from .errors import FetchError
from .html_extract import decode_html
from .public_http import fetch_public_text

_NEXT_BUTTON = re.compile(
    r'^\s*(?:дальше|далее|впер[её]д|следующая(?: страница)?|(?:показать|загрузить) ещ[её]'
    r'|next(?: page)?|(?:load|show) more|suivant[e]?|voir plus|charger plus)\s*[›»→]?\s*$', re.I,
)
_CSP = ("default-src 'none'; script-src 'self' 'unsafe-inline'; connect-src 'self'; style-src 'unsafe-inline'; "
        "form-action 'none'; frame-src 'none'; worker-src 'none'; object-src 'none'")
_MAX_REQUESTS = 40
_MAX_ITEMS = 2000


def _executable():
    return os.environ.get('ERGO_BROWSER_EXECUTABLE') or next((p for p in (
        'C:/Program Files/Google/Chrome/Application/chrome.exe',
        'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    ) if Path(p).is_file()), None)


def _origin(url):
    target = urlsplit(url)
    return target.scheme, target.hostname, target.port or (443 if target.scheme == 'https' else 80)


class _Resources:
    """Браузер работает офлайн. Скрипты и GET того же источника загружает проверенный HTTP-клиент."""

    def __init__(self, url, body, deadline, budget):
        self.origin = _origin(url)
        self.document = body
        self.deadline = deadline
        self.budget = budget
        self.requests = 0
        self.error = None

    def allowed(self, url):
        try:
            return len(url) <= 4000 and _origin(url) == self.origin
        except ValueError:
            return False

    async def route(self, route):
        request = route.request
        if self.document is not None and request.resource_type == 'document' and self.allowed(request.url):
            body, self.document = self.document, None
            return await route.fulfill(body=body, content_type='text/html; charset=utf-8',
                                       headers={'Content-Security-Policy': _CSP})
        remaining = self.deadline - monotonic()
        if (self.error or request.resource_type not in ('script', 'xhr', 'fetch') or request.method != 'GET'
                or not self.allowed(request.url) or self.requests >= _MAX_REQUESTS or remaining <= 0 or self.budget <= 0):
            return await route.abort()
        self.requests += 1
        try:
            result = fetch_public_text(request.url, timeout_seconds=min(remaining, 5), max_bytes=self.budget,
                                       url_allowed=self.allowed, whole_timeout=True)
        except FetchError as exc:
            if exc.code in CHALLENGE_FAILURES or exc.code == 'http_429':
                self.error = exc
            return await route.abort()
        self.budget -= len(result['body'])
        return await route.fulfill(body=result['body'], content_type=result['content_type'], status=result['status'])


def _collect(body, page_url, crawl, collected):
    raise_for_challenge(headers={}, url=page_url, body=body, content_type='text/html; charset=utf-8')
    root = html.fromstring(body.decode('utf-8'))
    pages, items = find_links(root, page_url, crawl)
    for url in pages:
        collected.setdefault(('next', url), '')
    for url, node in items.items():
        collected.setdefault(('a', url), node.text_content().strip() or node.get('aria-label')
                             or node.get('title') or node.xpath('string(.//img/@alt)') or url)
    if crawl.get('auto_images'):
        for url, node in image_records(root, page_url, crawl).items():
            collected.setdefault(('img', url), (node.get('alt', ''), node.get('title', '')))
    if len(collected) > _MAX_ITEMS:
        raise FetchError('too_large', 'Слишком много адресов на динамической странице', retryable=False)


def _snapshot(collected, max_bytes):
    # При замене списка в DOM сохраняем и предыдущие карточки. В снимок попадают только данные каталога.
    root = html.Element('main')
    for (kind, url), title in collected.items():
        if kind == 'img':
            node = html.Element('img', src=url, alt=title[0], title=title[1])
        elif kind == 'next':
            node = html.Element('a', href=url, rel='next')
        else:
            node = html.Element('a', href=url)
            node.text = title
        root.append(node)
    body = html.tostring(root, encoding='utf-8')
    if len(body) > max_bytes:
        raise FetchError('too_large', 'Динамический каталог превысил лимит HTML', retryable=False)
    return body


async def _render(browser, url, body, crawl, resources, max_bytes):
    context = await browser.new_context(offline=True, service_workers='block', accept_downloads=False)
    await context.route('**/*', resources.route)

    async def close_connection(connection):
        await connection.close()

    await context.route_web_socket('**/*', close_connection)
    page = await context.new_page()
    page.on('popup', close_connection)
    await page.goto(url, wait_until='domcontentloaded', timeout=_timeout(resources))
    await page.wait_for_timeout(200)
    collected = {}
    _collect(body, url, crawl, collected)
    for step in range(crawl['auto_clicks'] + 1):
        previous = len(collected)
        for _ in range(12):
            if resources.error:
                raise resources.error
            _timeout(resources)
            rendered = (await page.content()).encode('utf-8')
            if len(rendered) > max_bytes:
                raise FetchError('too_large', 'Страница превысила лимит HTML', retryable=False)
            _collect(rendered, url, crawl, collected)
            if (step == 0 and collected) or len(collected) > previous:
                break
            await page.wait_for_timeout(100)
        if step >= crawl['auto_clicks'] or (step and len(collected) == previous):
            break
        buttons = page.get_by_role('button', name=_NEXT_BUTTON).and_(page.locator(
            ':is(button,[role=button]):not([disabled],[aria-disabled=true],[data-next-url],[data-href],'
            '[data-url],[form],[href]:not([href="#"]),form *,[contenteditable] *)'
        ))
        if await buttons.count() != 1 or not await buttons.first.is_visible() or not await buttons.first.is_enabled():
            break
        await buttons.first.click(timeout=min(1500, _timeout(resources)))
        await page.wait_for_timeout(150)
    if resources.error:
        raise resources.error
    return _snapshot(collected, max_bytes) if collected else body


def _timeout(resources):
    remaining = int((resources.deadline - monotonic()) * 1000)
    if remaining <= 0:
        raise FetchError('time', 'Истекло время работы браузера', retryable=False)
    return remaining


def render_catalog(result, crawl, *, max_bytes, timeout):
    text = decode_html(result['body'], result['content_type'], result.get('charset') or '')
    if not re.search(r'<button\b|role\s*=\s*["\']?button\b|<script\b', text, re.I):
        return result
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError as exc:
        raise FetchError('browser_unavailable', 'Для нажатий нужны Playwright и Chromium', retryable=False) from exc
    url = result['final_url']
    body = text.encode('utf-8')
    resources = _Resources(url, body, monotonic() + timeout, max_bytes)

    async def collect():
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=True, executable_path=_executable(), chromium_sandbox=True, timeout=_timeout(resources),
            )
            try:
                async with asyncio.timeout(_timeout(resources) / 1000):
                    return await _render(browser, url, body, crawl, resources, max_bytes)
            finally:
                await browser.close()

    try:
        # В Windows общий цикл Django может не поддерживать запуск дочерних процессов.
        factory = asyncio.ProactorEventLoop if sys.platform == 'win32' else None
        with asyncio.Runner(loop_factory=factory) as runner:
            snapshot = runner.run(collect())
    except TimeoutError as exc:
        raise FetchError('time', 'Истекло время работы браузера', retryable=False) from exc
    except Error as exc:
        if resources.error:
            raise resources.error from exc
        raise FetchError('browser_unavailable', 'Проверьте доступность Chromium и время загрузки', retryable=False) from exc
    return {**result, 'body': snapshot, 'charset': 'utf-8', 'content_type': 'text/html; charset=utf-8'}
