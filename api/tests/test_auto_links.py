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
                        {'visit': [{'kind': 'prefix', 'pattern': '/'}]}, {'sitemap_from_robots': True}):
            with self.subTest(options=options), self.assertRaises(ScoutError):
                normalize_plan([PAGE], None, crawl={'mode': 'site', 'auto_links': 'follow', **options})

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
