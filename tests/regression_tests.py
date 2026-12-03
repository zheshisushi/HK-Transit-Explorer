"""Behavioral regression checks against an isolated copy of the delivered database.

No browser or third-party HTML parser is required. Run: python tests/regression_tests.py
"""
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import app
from i18n import TEXTS, t
from ui_strings import COPY


class Page(HTMLParser):
    def __init__(self, response):
        super().__init__(convert_charrefs=True)
        self.elements = []
        self.headings = []
        self.heading = None
        self.feed(response.get_data(as_text=True))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if tag == 'h1':
            self.heading = []

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)

    def handle_endtag(self, tag):
        if tag == 'h1' and self.heading is not None:
            self.headings.append(' '.join(''.join(self.heading).split()))
            self.heading = None

    def attrs(self, tag=None, **matches):
        return [a for name, a in self.elements if (tag is None or name == tag)
                and all(a.get(key) == value for key, value in matches.items())]


class RegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.database = Path(cls.temp.name) / 'test.sqlite'
        shutil.copy2(ROOT / 'hk_transit.sqlite', cls.database)
        cls.old_database = app.config['DATABASE']
        cls.old_testing = app.config['TESTING']
        app.config.update(DATABASE=str(cls.database), TESTING=True)

    @classmethod
    def tearDownClass(cls):
        app.config.update(DATABASE=cls.old_database, TESTING=cls.old_testing)
        cls.temp.cleanup()

    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as session:
            session['lang'] = 'zh-Hant'
        self.conn = sqlite3.connect(self.database)

    def tearDown(self):
        self.conn.close()

    def test_first_visit_defaults_to_english_across_the_site(self):
        client = app.test_client()
        for path in ('/', '/routes?q=1', '/routes/1001?seq=2',
                     '/stops?q=CHUK%20YUEN', '/stops/4001',
                     '/journey?from_id=4001&to_id=4010', '/stats', '/routes/invalid'):
            response = client.get(path)
            page = Page(response)
            self.assertEqual(len(page.attrs('html', lang='en')), 1, path)
            self.assertEqual(response.status_code, 404 if path.endswith('invalid') else 200)
        route = Page(client.get('/routes/1001?seq=2'))
        expected = self.conn.execute(
            'SELECT stop_name_en FROM RouteStop WHERE route_id=1001 AND route_seq=2 '
            'ORDER BY stop_seq').fetchall()
        self.assertEqual(route.headings, [f'{expected[0][0]} → {expected[-1][0]}'])
        self.assertIn('CHUK YUEN', Page(client.get('/stops/4001')).headings[0].upper())

    def test_direction_title_and_entire_rendered_stop_order(self):
        for seq in (1, 2):
            expected = self.conn.execute(
                'SELECT stop_seq,stop_id,stop_name_tc FROM RouteStop '
                'WHERE route_id=1001 AND route_seq=? ORDER BY stop_seq', (seq,)).fetchall()
            page = Page(self.client.get(f'/routes/1001?seq={seq}'))
            stops = [(int(a['data-stop-seq']), int(a['data-stop-id']))
                     for a in page.attrs('li') if 'data-stop-seq' in a]
            self.assertEqual(stops, [(r[0], r[1]) for r in expected])
            self.assertEqual(page.headings, [f'{expected[0][2]} → {expected[-1][2]}'])
            selected = page.attrs('a', **{'aria-current':'true', 'data-seq':str(seq)})
            self.assertEqual(len(selected), 1)

    def test_route_search_same_number_and_joint_operators(self):
        for number, operator in [('1', None), ('1','KMB'), ('103','KMB'), ('103','CTB')]:
            query = {'q':number}
            if operator:
                query['operator'] = operator
            page = Page(self.client.get('/routes', query_string=query))
            actual = [int(a['data-route-id']) for a in page.attrs('article')]
            expected = self.conn.execute(
                'SELECT route_id FROM Route WHERE route_name_en=? AND (? IS NULL OR route_id IN '
                '(SELECT route_id FROM RouteOperator WHERE operator_code=?)) ORDER BY route_id',
                (number, operator, operator)).fetchall()
            self.assertEqual(actual, [r[0] for r in expected])

    def test_repeated_stop_is_not_duplicated_in_reverse_lookup(self):
        for stop_id in (4001,1074):
            page = Page(self.client.get(f'/stops/{stop_id}'))
            actual = [(int(a['data-route-id']),int(a['data-route-seq']))
                      for a in page.attrs('a') if 'data-route-id' in a]
            expected = self.conn.execute('SELECT DISTINCT route_id,route_seq FROM RouteStop '
                                        'WHERE stop_id=? ORDER BY route_id,route_seq',(stop_id,)).fetchall()
            self.assertEqual(actual,expected)
            self.assertEqual(len(actual),len(set(actual)))

    def test_same_name_candidates_are_distinct_ids(self):
        response = self.client.get('/stops',query_string={'q':'竹園邨'})
        ids = [a['data-stop-id'] for a in Page(response).attrs('article')]
        expected = self.conn.execute("SELECT DISTINCT stop_id FROM RouteStop WHERE instr(stop_name_tc,'竹園邨')>0").fetchall()
        self.assertEqual(set(ids),{str(r[0]) for r in expected})
        self.assertEqual(len(ids),len(set(ids)))

    def test_missing_fare_renders_without_changing_original_database(self):
        old = self.conn.execute('SELECT full_fare FROM Route WHERE route_id=1001').fetchone()[0]
        try:
            self.conn.execute('UPDATE Route SET full_fare=NULL WHERE route_id=1001')
            self.conn.commit()
            for lang in TEXTS:
                with self.client.session_transaction() as session:
                    session['lang']=lang
                response = self.client.get('/routes/1001?seq=1')
                self.assertEqual(response.status_code,200)
                self.assertIn(t(lang,'fare_missing'),response.get_data(as_text=True))
        finally:
            self.conn.execute('UPDATE Route SET full_fare=? WHERE route_id=1001',(old,))
            self.conn.commit()

    def test_invalid_ids_never_raise_a_server_error(self):
        for value in ('999999','0','-1','abc','²','999999999999999999999999', '9'*200):
            for prefix in ('routes','stops'):
                self.assertEqual(self.client.get(f'/{prefix}/{value}').status_code,404)
            response = self.client.get('/journey',query_string={'from_id':value,'to_id':'4001'})
            self.assertEqual(response.status_code,200)
            self.assertTrue(Page(response).attrs(**{'role':'status'}))

    def test_invalid_branch_warns_and_renders_valid_fallback(self):
        for value in ('abc','999','-1','9'*200):
            response=self.client.get('/routes/1001',query_string={'seq':value})
            self.assertEqual(response.status_code,200)
            page=Page(response)
            self.assertTrue(page.attrs(**{'role':'status'}))
            self.assertTrue(page.attrs('a',**{'data-seq':'1','aria-current':'true'}))

    def test_empty_unknown_and_injection_inputs_have_feedback(self):
        for endpoint, params in [('/routes',{'q':''}),('/routes',{'q':'NO_SUCH_ROUTE'}),
                                 ('/routes',{'q':"1' OR 1=1 --"}),('/stops',{'q':''}),
                                 ('/stops',{'q':'NO_SUCH_STOP'}),('/journey',{'from_q':'','to_q':''}),
                                 ('/journey',{'from_id':'abc','to_id':'def'}),
                                 ('/journey',{'from_q':'NO_SUCH_STOP','to_id':4001})]:
            response=self.client.get(endpoint,query_string=params)
            self.assertEqual(response.status_code,200)
            self.assertTrue(Page(response).attrs(**{'role':'status'}),(endpoint,params))

    def test_redirect_blocks_external_and_preserves_local_query(self):
        for target in ('//example.com','https://example.com','/\\example.com','/\n/example.com',
                       '///example.com','javascript:alert(1)'):
            response=self.client.get('/set-language/en',query_string={'next':target})
            self.assertEqual(response.headers['Location'],'/')
        target='/routes/1001?seq=2'
        response=self.client.get('/set-language/en',query_string={'next':target})
        self.assertEqual(response.headers['Location'],target)
        self.assertIn('STAR FERRY',Page(self.client.get(target)).headings[0])

    def test_selected_journey_endpoint_survives_search_and_change(self):
        page=Page(self.client.get('/journey?from_id=4001'))
        self.assertEqual(page.attrs('input',name='from_id')[0]['value'],'4001')
        self.assertTrue(page.attrs('input',name='to_q'))
        page=Page(self.client.get('/journey',query_string={'from_id':'4001','to_q':'太子道西'}))
        links=[a['href'] for a in page.attrs('a') if 'to_id=4010' in a.get('href','')]
        self.assertTrue(links)
        response=self.client.get(links[-1])
        page=Page(response)
        self.assertEqual(page.attrs('input',name='from_id')[0]['value'],'4001')
        self.assertEqual(page.attrs('input',name='to_id')[0]['value'],'4010')
        self.assertTrue(page.attrs('article',**{'data-route-id':'1001','data-route-seq':'1'}))
        change=[a['href'] for a in page.attrs('a') if a.get('class')=='text-link change-stop']
        self.assertEqual(len(change),2)
        self.assertEqual(parse_qs(urlsplit(change[0]).query).get('to_id'),['4010'])
        self.assertEqual(parse_qs(urlsplit(change[1]).query).get('from_id'),['4001'])

    def test_direct_options_obey_order_and_exclude_same_stop(self):
        self.assertIn(t('zh-Hant','journey_same_stop'),self.client.get('/journey?from_id=4001&to_id=4001').get_data(as_text=True))
        expected=self.conn.execute('SELECT a.route_id,a.route_seq FROM RouteStop a JOIN RouteStop b '
            'ON a.route_id=b.route_id AND a.route_seq=b.route_seq AND a.stop_seq<b.stop_seq '
            'WHERE a.stop_id=4001 AND b.stop_id=4010 ORDER BY a.route_id,a.route_seq').fetchall()
        page=Page(self.client.get('/journey?from_id=4001&to_id=4010'))
        actual=[(int(a['data-route-id']),int(a['data-route-seq'])) for a in page.attrs('article')]
        self.assertEqual(sorted(actual),expected)

    def test_translation_keys_and_all_pages(self):
        keys=set(COPY['en'])
        for lang in TEXTS:
            self.assertEqual(set(COPY[lang]),keys)
            with self.client.session_transaction() as session:
                session['lang']=lang
            for path in ('/','/routes?q=1','/routes/1001?seq=2','/stops?q=竹園邨','/stops/4001',
                         '/journey','/journey?from_id=4001&to_id=4010','/stats'):
                self.assertEqual(self.client.get(path).status_code,200,(lang,path))

    def test_prefix_search_keeps_operator_filter_and_literal_input(self):
        expected = {r[0] for r in self.conn.execute(
            "SELECT route_id FROM Route WHERE substr(lower(route_name_en),1,1)='1' "
            "AND route_id IN (SELECT route_id FROM RouteOperator WHERE operator_code='KMB')")}
        actual = []
        link = '/routes?q=1&mode=prefix&operator=KMB'
        while link:
            page = Page(self.client.get(link))
            actual.extend(int(a['data-route-id']) for a in page.attrs('article'))
            links = page.attrs('a', rel='next')
            link = links[0]['href'] if links else None
        self.assertEqual(set(actual), expected)
        self.assertEqual(len(actual), len(expected))
        for value in ('%', '_', "1' OR 1=1 --"):
            page = Page(self.client.get('/routes', query_string={'q':value,'mode':'prefix'}))
            self.assertFalse(page.attrs('article'))

    def test_stop_pagination_has_no_duplicates_or_missing_matches(self):
        from query_runner import execute_query
        expected = {r['stop_id'] for r in execute_query(self.conn, 'stop_candidates', {'keyword':'Central'})}
        actual = []
        link = '/stops?q=Central'
        while link:
            page = Page(self.client.get(link))
            ids = [int(a['data-stop-id']) for a in page.attrs('article')]
            self.assertLessEqual(len(ids), 24)
            actual.extend(ids)
            links = page.attrs('a', rel='next')
            link = links[0]['href'] if links else None
        self.assertEqual(set(actual), expected)
        self.assertEqual(len(actual), len(expected))

    def test_stop_id_lookup_and_service_context(self):
        from search_helpers import enrich_stops
        self.conn.row_factory = sqlite3.Row
        result = enrich_stops(self.conn, [{'stop_id':4001}])[0]
        expected = self.conn.execute('SELECT COUNT(DISTINCT route_id) FROM RouteStop WHERE stop_id=4001').fetchone()[0]
        self.assertEqual(result['route_count'], expected)
        self.assertIn('1', result['route_numbers'])
        page = Page(self.client.get('/stops?q=4001'))
        self.assertEqual([a['data-stop-id'] for a in page.attrs('article')], ['4001'])
        self.assertTrue(page.attrs('div', **{'class':'candidate-services'}))

    def test_candidate_pagination_preserves_selected_endpoint(self):
        page = Page(self.client.get('/journey?from_id=4001&to_q=Central&sort=fare'))
        link = page.attrs('a', rel='next')[0]['href']
        query = parse_qs(urlsplit(link).query)
        self.assertEqual(query['from_id'], ['4001'])
        self.assertEqual(query['sort'], ['fare'])
        next_page = Page(self.client.get(link))
        self.assertEqual(next_page.attrs('input', name='from_id')[0]['value'], '4001')
        first_ids = {a['data-stop-id'] for a in page.attrs('article')}
        next_ids = {a['data-stop-id'] for a in next_page.attrs('article')}
        self.assertTrue(next_ids)
        self.assertFalse(first_ids & next_ids)
        choice = [a['href'] for a in next_page.attrs('a') if 'to_id=' in a.get('href','')][0]
        self.assertEqual(parse_qs(urlsplit(choice).query)['from_id'], ['4001'])

    def test_journey_swap_and_result_sorting(self):
        pair = self.conn.execute('''SELECT a.stop_id,b.stop_id FROM RouteStop a
            JOIN RouteStop b ON a.route_id=b.route_id AND a.route_seq=b.route_seq
            AND b.stop_seq=a.stop_seq+1 JOIN Route r ON r.route_id=a.route_id
            WHERE a.stop_id<>b.stop_id GROUP BY a.stop_id,b.stop_id
            HAVING COUNT(DISTINCT r.full_fare)>1 ORDER BY COUNT(*) DESC LIMIT 1''').fetchone()
        self.assertIsNotNone(pair)
        for sort,attr in [('fare','data-fare'),('stops','data-stop-span')]:
            page = Page(self.client.get('/journey',query_string={'from_id':pair[0],'to_id':pair[1],'sort':sort}))
            rows = page.attrs('article')
            self.assertGreater(len(rows),1)
            values = [float(a[attr]) for a in rows if a[attr]]
            self.assertEqual(values,sorted(values))
        page = Page(self.client.get('/journey?from_id=4001&to_id=4010&sort=stops'))
        swapped = [a['href'] for a in page.attrs('a') if 'from_id=4010' in a.get('href','') and 'to_id=4001' in a.get('href','')]
        self.assertEqual(len(swapped),1)
        result = Page(self.client.get(swapped[0]))
        self.assertEqual(result.attrs('input',name='from_id')[0]['value'],'4010')
        self.assertEqual(result.attrs('input',name='to_id')[0]['value'],'4001')

    def test_invalid_page_values_are_bounded(self):
        for value in ('0','-1','abc','²','9'*200):
            response = self.client.get('/stops',query_string={'q':'Central','page':value})
            self.assertEqual(response.status_code,200)
            self.assertLessEqual(len(Page(response).attrs('article')),24)
        response = self.client.get('/stops?q=Central&page=999')
        self.assertFalse(Page(response).attrs('a',rel='next'))

    def test_browser_titles_do_not_contain_pagination_markup(self):
        import re
        for path in ('/routes?q=1', '/routes?q=1&mode=prefix&page=2',
                     '/stops?q=Central', '/stops?q=Central&page=2'):
            html = self.client.get(path).get_data(as_text=True)
            title = re.search(r'<title>(.*?)</title>', html, re.S).group(1)
            self.assertNotIn('<', title, path)
            self.assertNotIn('pagination', title, path)


if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(RegressionTests)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    output={'total':result.testsRun,'passed':result.testsRun-len(result.failures)-len(result.errors),
            'failures':[(str(test),detail) for test,detail in result.failures],
            'errors':[(str(test),detail) for test,detail in result.errors],
            'scope':'Isolated SQLite copy; rendered HTML checks and actual request/response behavior.'}
    Path(__file__).with_name('regression_results.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    raise SystemExit(0 if result.wasSuccessful() else 1)
