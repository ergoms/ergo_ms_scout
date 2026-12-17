from django.test import SimpleTestCase

from modules.scout.api.services.challenges import raise_for_challenge
from modules.scout.api.services.errors import FetchError, ScoutError
from modules.scout.api.services.html_extract import extract_html
from modules.scout.api.services.page_links import iter_hrefs
from modules.scout.api.services.plan import normalize_plan, plan_hash

PAGE = 'https://example.org/books/'
CATALOG = b'''<html><head><base href="/shop/"><link rel="next" href="/books/?page=2"></head>
<body><header><a href="/news/">News</a></header><main>
<a href="a?utm_source=ad#sale"><img alt="A" src="a.png"></a><a href="a">Book A</a>
<a href="b?id=2&amp;utm_medium=email">Book B</a>
<a href="https://elsewhere.org/b">external</a><a href="javascript:void()">bad</a>
<a href="mailto:test@example.org">email</a><a href="/logout">Exit</a>
<a href="#photo">same</a><a href="file.pdf">File</a><a href="/books/">self</a>
<a href="//example.org.evil.test/b">wrong host</a>
<nav class="pagination"><a href="/books/?page=2">2</a><a href="?page=3">3</a></nav>
<footer><a href="/contact">Contact</a></footer></main></body></html>'''


class AutoLinkTests(SimpleTestCase):
    def test_extract_and_visit_use_the_same_urls(self):
        plan = normalize_plan([PAGE], None, crawl={'mode': 'site', 'auto_links': 'follow'})
        crawl = plan['crawl']
        self.assertEqual(crawl['allowed_hosts'], ['example.org'])
        self.assertEqual(plan['identity']['field'], 'url')
        urls, base = iter_hrefs(CATALOG, 'text/html', 'utf-8', PAGE, crawl=crawl)
        self.assertEqual(base, PAGE)
        self.assertEqual(urls, [PAGE + '?page=2', 'https://example.org/shop/?page=3',
                                'https://example.org/shop/a', 'https://example.org/shop/b?id=2'])
        rows = extract_html(CATALOG, plan['fields'], plan['record'], source_url=PAGE,
                            sku_field='url', auto_crawl=crawl)
        self.assertEqual([r['values']['url']['normalized'] for r in rows], urls[2:])
        self.assertEqual([r['values']['title']['normalized'] for r in rows], ['Book A', 'Book B'])
        self.assertEqual(rows[1]['sku_match'], ('resolved', urls[-1]))
        self.assertEqual(normalize_plan(**plan), plan)

    def test_catalog_only_and_filter(self):
        args = {'mode': 'site', 'auto_links': 'catalog', 'auto_filter': 'shop/b'}
        plan = normalize_plan([PAGE], None, crawl=args)
        urls, _ = iter_hrefs(CATALOG, 'text/html', 'utf-8', PAGE, crawl=plan['crawl'])
        self.assertEqual(len(urls), 2)
        rows = extract_html(CATALOG, plan['fields'], plan['record'], source_url=PAGE, auto_crawl=plan['crawl'])
        self.assertEqual([r['values']['title']['normalized'] for r in rows], ['Book B'])
        args['auto_links'] = 'follow'
        self.assertNotEqual(plan_hash(plan), plan_hash(normalize_plan([PAGE], None, crawl=args)))
        self.assertIn('/contact', iter_hrefs(CATALOG, 'text/html', 'utf-8', PAGE)[0])

    def test_invalid_or_mixed_settings(self):
        for options in ({'mode': 'pages'}, {'auto_links': 'none'}, {'auto_filter': 12},
                        {'auto_pagination': 'yes'}, {'auto_images': 1}, {'auto_image_filter': 'foo'},
                        {'auto_clicks': True}, {'auto_clicks': 21}, {'auto_clicks': 5, 'max_depth': 0},
                        {'auto_images': True, 'auto_image_filter': 3}, {'auto_max_images': 10},
                        {'visit': [{'kind': 'prefix', 'pattern': '/'}]}, {'sitemap_from_robots': True}):
            with self.subTest(options=options), self.assertRaises(ScoutError):
                normalize_plan([PAGE], None, crawl={'mode': 'site', 'auto_links': 'follow', **options})

    def test_auto_limits_buttons_and_legacy_plan(self):
        opts = {'mode': 'site', 'auto_links': 'catalog'}
        old = normalize_plan([PAGE], None, crawl=opts)
        self.assertNotIn('auto_pagination', old['crawl'])
        self.assertEqual(plan_hash(old), plan_hash(normalize_plan(
            [PAGE], None, crawl={**opts, 'auto_pagination': False, 'auto_images': False})))
        high = dict(max_pages=60000, max_seconds=60000, max_total_bytes=2_000_000_000)
        plan = normalize_plan([PAGE], None, crawl={**opts, **high, 'auto_pagination': True})
        crawl = plan['crawl']
        self.assertEqual((crawl['max_pages'], crawl['max_seconds'], crawl['max_total_bytes'], crawl['frontier_cap']),
                         (10000, 43200, 1_000_000_000, 20000))
        manual = normalize_plan([PAGE], [{'name': 'title', 'kind': 'css', 'selector': 'h1'}],
                                crawl={'mode': 'site', **high})['crawl']
        self.assertEqual((manual['max_pages'], manual['max_seconds'], manual['max_total_bytes']), (200, 3600, 50000000))
        body = b'''<button data-next-url="?page=2">More</button><button data-url="?page=3">Next</button>
                   <button disabled data-next-url="?page=4">Next</button>
                   <button data-next-url="https://elsewhere.org/page/5">Next</button>
                   <button data-href="/buy">Buy</button><button onclick="doMore()">Next</button>'''
        self.assertEqual(iter_hrefs(body, 'text/html', 'utf-8', PAGE, crawl=crawl)[0],
                         [PAGE + '?page=2', PAGE + '?page=3'])
        self.assertEqual(iter_hrefs(body, 'text/html', 'utf-8', PAGE, crawl=old['crawl'])[0], [])

    def test_auto_images_are_candidates_not_html_targets(self):
        plan = normalize_plan([PAGE], None, crawl={'mode': 'site', 'auto_links': 'follow', 'auto_images': True,
                                                  'auto_image_filter': ' ПЛАН ', 'auto_max_images': 20000})
        crawl = plan['crawl']
        self.assertEqual(normalize_plan(**plan), plan)
        self.assertEqual((crawl['auto_max_images'], crawl['auto_max_image_bytes']), (10000, 1024 ** 3))
        body = '''<html><head><base href="/cdn/"></head><body><a href="/detail">Квартира</a>
                  <img src="/blank" data-original="1.jpg#fragment" alt="Планировка">
                  <img src="1.jpg" title="Планировка"><img src="2.jpg" alt="Вход">
                  <nav><img src="3.png" alt="План"></nav><img src="4.png" width="1" alt="План">
                  <img src="5.svg" alt="План"><img src="data:image/png;base64,xxx" alt="План">
                  </body></html>'''.encode()
        self.assertEqual(iter_hrefs(body, 'text/html', 'utf-8', PAGE, crawl=crawl)[0], ['https://example.org/detail'])
        link, photo = extract_html(body, plan['fields'], plan['record'], source_url=PAGE, auto_crawl=crawl, sku_field='url')
        self.assertEqual(link['values']['image']['images'], [])
        self.assertEqual(photo['sku_match'], ('resolved', 'https://example.org/cdn/1.jpg'))
        self.assertEqual(photo['values']['title']['normalized'], 'Планировка')
        self.assertEqual(photo['values']['image']['images'], [
            {'source_url': 'https://example.org/cdn/1.jpg', 'status': 'candidate'}])

    def test_numeric_paging_and_long_links_inside_article_headers(self):
        long_url = PAGE + 'a' * 230
        body = (f'<article><header><a href="{long_url}"><img alt="Cover"></a></header></article>'
                '<a href="?page=2">2</a><a href="?page=3">Next →</a>').encode()
        plan = normalize_plan([PAGE], None, crawl={'mode': 'site', 'auto_links': 'catalog'})
        urls, _ = iter_hrefs(body, 'text/html', 'utf-8', PAGE, crawl=plan['crawl'])
        self.assertEqual(urls, [PAGE + '?page=2', PAGE + '?page=3'])
        rows = extract_html(body, plan['fields'], plan['record'], source_url=PAGE, charset='utf-8',
                            sku_field='url', auto_crawl=plan['crawl'])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['sku_match'], ('resolved', long_url))
        self.assertEqual(rows[0]['values']['title']['normalized'], 'Cover')

    def test_rotation_challenge_has_to_be_a_gate(self):
        for message in ('Разверните картинку горизонтально. Пройдите проверку, чтобы получить доступ к сайту.',
                        'Verify you are human. Rotate the image.'):
            with self.assertRaises(FetchError) as raised:
                raise_for_challenge(headers={}, url=PAGE, body=('<div>'+message+'</div>').encode(),
                                    content_type='text/html; charset=utf-8')
            self.assertEqual(raised.exception.code, 'captcha_required')
            self.assertFalse(raised.exception.retryable)
            raise_for_challenge(headers={}, url=PAGE, body=('<article>'+message+'</article>').encode())
        raise_for_challenge(headers={}, url=PAGE, body=b'<p>Rotate the image</p>')
        with self.assertRaises(FetchError):
            raise_for_challenge(headers={}, url=PAGE, body=b'<body><js-challenge-loader/></body>')
        raise_for_challenge(headers={}, url=PAGE, body=b'<body><js-challenge-loader/><a href="/news">News</a></body>')
