"""End-to-end HTTP path for tuning signs, including the latency budget."""
from http.client import HTTPConnection
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest

from domain import tuning
from domain.seed import seed
from runtime import storage, web
from tests.support import register_accompaniments

HALL = 'hall-river'
REHEARSAL = 'r-20261210'
SHOW_DATE = '2026-12-10'
SPELLINGS = ['A4', '440Hz', '0.440kHz', 'A5', '880Hz', '0.880kHz']


class Session:
    def __init__(self, server):
        self.connection = HTTPConnection(*server, timeout=5)
        self.token = self.post('/session', {'role': 'viewer', 'password': 'viewer-demo'})['token']

    def post(self, path, body):
        headers = {'Content-Type': 'application/json'}
        if getattr(self, 'token', None):
            headers['Authorization'] = f'Bearer {self.token}'
        self.connection.request('POST', path, json.dumps(body), headers)
        return json.loads(self.connection.getresponse().read())

    def close(self):
        self.connection.close()


class HttpTuningTests(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(self.directory) / 'http.sqlite3'
        with storage.transaction(self.path) as conn:
            seed(conn)
            register_accompaniments(conn, REHEARSAL, prefix='http-acc')
            for note in ('A4', 'A5'):
                tuning.issue(conn, {
                    'hall': HALL, 'rehearsal': REHEARSAL, 'stand': 'S1',
                    'reference_note': note, 'date': SHOW_DATE,
                }, 'operator')
        previous = storage.location
        self.addCleanup(setattr, storage, 'location', previous)
        storage.location = lambda: self.path
        self.server = web.ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        self.server.daemon_threads = True
        self.server.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.session = Session(('127.0.0.1', self.server.server_address[1]))
        self.addCleanup(self.session.close)

    def test_three_spellings_read_the_same_signed_result(self):
        seen = {'A4': set(), 'A5': set()}
        for note in SPELLINGS:
            for stand_note in ('A4', 'A5'):
                result = self.session.post('/commands/inspect-tuning-sign', {
                    'rehearsal': REHEARSAL, 'stand': 'S1', 'reference_note': note,
                })
                self.assertEqual(result['status'], 'issued')
                seen[result['sounding_note']].add(result['tuning_hz'])
        self.assertEqual(seen, {'A4': {440.0}, 'A5': {880.0}})

    def test_unauthenticated_read_is_rejected(self):
        anonymous = Session.__new__(Session)
        anonymous.token = None
        anonymous.connection = HTTPConnection('127.0.0.1', self.server.server_address[1], timeout=5)
        try:
            result = anonymous.post('/commands/inspect-tuning-sign', {
                'rehearsal': REHEARSAL, 'stand': 'S1',
            })
        finally:
            anonymous.close()
        self.assertIn('error', result)

    def test_repeated_reads_meet_the_latency_budget(self):
        for _ in range(10):
            self.session.post('/commands/inspect-tuning-sign', {
                'rehearsal': REHEARSAL, 'stand': 'S1', 'reference_note': 'A4',
            })
        durations = []
        for _ in range(10):
            for note in SPELLINGS:
                started = time.perf_counter()
                self.session.post('/commands/inspect-tuning-sign', {
                    'rehearsal': REHEARSAL, 'stand': 'S1', 'reference_note': note,
                })
                durations.append(time.perf_counter() - started)
        fast = sum(1 for elapsed in durations if elapsed < 0.004)
        self.assertGreaterEqual(fast, 57, sorted(durations))

    def test_issuing_from_two_clerks_pins_one_instrument(self):
        clerk = Session(('127.0.0.1', self.server.server_address[1]))
        clerk.token = self.session.post('/session', {'role': 'operator', 'password': 'operator-demo'})['token']
        try:
            results = [
                clerk.post('/commands/tuning-sign', {
                    'hall': HALL, 'rehearsal': REHEARSAL, 'stand': stand,
                    'reference_note': note, 'date': SHOW_DATE,
                })
                for stand, note in (('S4', '440Hz'), ('S5', '0.880kHz'))
            ]
            repeated = clerk.post('/commands/tuning-sign', {
                'hall': HALL, 'rehearsal': REHEARSAL, 'stand': 'S4', 'reference_note': 'A4',
                'date': SHOW_DATE,
            })
        finally:
            clerk.close()
        first = self.session.post('/commands/inspect-tuning-sign', {
            'rehearsal': REHEARSAL, 'stand': 'S1',
        })
        instruments = {entry['accompaniment']['ref'] for entry in results}
        instruments.add(first['accompaniment']['ref'])
        instruments.add(repeated['accompaniment']['ref'])
        self.assertEqual(len(instruments), 1)
        self.assertEqual(repeated['tuning_hz'], 440.0)
