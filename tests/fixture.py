from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from air.http import FestivalRequestHandler, initialize_stores, serve


TIMEOUT = 10
SAMPLE = Path(__file__).resolve().parents[1] / 'sample' / 'program.json'


class ResponseGate:
    def __init__(self, drop):
        self.drop = drop
        self.arrived = Event()
        self.release = Event()

    def park(self, status, result):
        self.status = status
        self.result = result
        self.arrived.set()
        if not self.release.wait(TIMEOUT):
            raise RuntimeError('response was not released')

    def wait(self):
        if not self.arrived.wait(TIMEOUT):
            raise AssertionError('request never reached the response gate')
        return self.status, self.result


class GatedHandler(FestivalRequestHandler):
    def send_result(self, status, result):
        gate = self.server.gates.pop(self.path, None)
        if gate is not None:
            gate.park(status, result)
            if gate.drop:
                self.close_connection = True
                return
        super().send_result(status, result)


class Shift:
    def __init__(self, directory, window=2):
        self.directory = directory
        self.window = window
        self.servers = {}
        self.ports = {}
        self.sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        self.program = self.sample['program']
        initialize_stores(directory)

    def start(self, side):
        server = serve(side, self.directory, self.ports.get(side, 0), window=self.window, handler=GatedHandler)
        self.ports[side] = server.server_port
        server.gates = {}
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        self.servers[side] = (server, thread)
        for current, (endpoint, _) in self.servers.items():
            peer = 'replay' if current == 'live' else 'live'
            if peer in self.ports:
                endpoint.peer = self.url(peer)
        thread.start()

    def stop(self, side):
        endpoint = self.servers.pop(side, None)
        if endpoint is not None:
            server, thread = endpoint
            server.shutdown()
            server.server_close()
            thread.join(TIMEOUT)
            if thread.is_alive():
                raise AssertionError(f'{side} listener did not stop')

    def restart(self, side):
        self.stop(side)
        self.start(side)

    def url(self, side):
        return f'http://127.0.0.1:{self.ports[side]}'

    def request(self, side, route, **fields):
        body = {'program': self.program, **fields}
        request = Request(self.url(side) + route, json.dumps(body).encode(), {'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=TIMEOUT) as response:
                return response.status, json.load(response)
        except HTTPError as response:
            with response:
                return response.code, json.load(response)

    def ok(self, side, route, **fields):
        status, result = self.request(side, route, **fields)
        if status != 200:
            raise AssertionError(f'{route} returned HTTP {status}: {result!r}')
        return result

    def publish(self):
        return self.ok('live', '/publish', **self.sample)

    def advance(self, tick, advance_id=None):
        return self.ok('live', '/advance', tick=tick, advance_id=advance_id or f'advance-{tick}')

    def take(self, start=None, session='viewer'):
        fields = {'session': session}
        if start is not None:
            fields['start'] = start
        return self.ok('replay', '/replay_read', **fields)

    def confirm(self, delivery, confirm_id, session='viewer'):
        return self.ok('replay', '/confirm', session=session, confirm_id=confirm_id, delivery_id=delivery['delivery_id'])

    def switch(self, **fields):
        return self.ok('live', '/switch', **{'session': 'viewer', 'switch_id': 'return-1', **fields})

    def next_live(self, after, switch_id='return-1'):
        return self.ok('live', '/live_read', after=after, switch_id=switch_id)

    def lookup(self, kind, identifier):
        return self.ok('live', '/lookup', kind=kind, id=identifier)

    def split_sources(self):
        self.publish()
        self.advance(2)
        second = self.take(start=2)
        self.confirm(second, 'confirm-2')
        self.stop('replay')
        self.advance(4)
        self.start('replay')

    @contextmanager
    def gate(self, side, path, drop=False):
        gate = ResponseGate(drop)
        server = self.servers[side][0]
        server.gates[path] = gate
        try:
            yield gate
        finally:
            gate.release.set()
            server.gates.pop(path, None)


class HTTPTestCase(unittest.TestCase):
    def start_shift(self, window=2):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        shift = Shift(temporary.name, window)
        self.addCleanup(shift.stop, 'live')
        self.addCleanup(shift.stop, 'replay')
        shift.start('live')
        shift.start('replay')
        return shift

    def workers(self):
        workers = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(workers.shutdown)
        return workers

    def assert_rejected(self, response, error, code=400):
        self.assertEqual(response, (code, {'status': 'rejected', 'error': error}))
