import argparse
from contextlib import closing, contextmanager
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from air.buffer import initialize_buffer
from air.dispatch import dispatch_pending, initialize_dispatch
from air.emission import Emission, initialize_emissions, read_emission_digests
from air.read import live_read
from air.run import advance, initialize_runs
from program.catalog import has_program, initialize_catalog
from program.draft import checked_integer, checked_text
from program.release import publish
from replay.archive import initialize_archive, read_archived_range
from replay.confirm import ConfirmationReceipt, confirm, initialize_confirmations, list_confirmed_deliveries
from replay.delivery import initialize_deliveries, replay_read
from replay.intake import accept_emission
from replay.session import initialize_sessions, read_session, record_handoff
from return_live.custody import initialize_custody
from return_live.handoff import switch
from return_live.ledger import initialize_switch_ledger
from return_live.request import initialize_requests
from return_live.resume import initialize_resume
from review.closeout import close
from review.history import initialize_history
from review.lookup import lookup, replay_lookup


PEER_TIMEOUT = 3
MAX_BODY = 16 * 1024 * 1024


def connect(directory, side):
    db = sqlite3.connect(Path(directory) / f'{side}.sqlite3', timeout=12)
    db.execute('PRAGMA foreign_keys = ON')
    db.execute('PRAGMA synchronous = FULL')
    return db


def initialize_stores(directory):
    Path(directory).mkdir(parents=True, exist_ok=True)
    initializers = {
        'live': (
            initialize_catalog, initialize_emissions, initialize_buffer, initialize_dispatch,
            initialize_runs, initialize_requests, initialize_custody, initialize_switch_ledger,
            initialize_resume, initialize_history,
        ),
        'replay': (initialize_archive, initialize_sessions, initialize_deliveries, initialize_confirmations),
    }
    for side, functions in initializers.items():
        with closing(connect(directory, side)) as db, db:
            db.execute('PRAGMA journal_mode = WAL')
            for initialize in functions:
                initialize(db)


@contextmanager
def transaction(db, write=False):
    with db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield


class PeerUnavailable(Exception):
    pass


def exchange(base, path, body):
    if base is None:
        return None
    request = Request(base + path, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    try:
        with urlopen(request, timeout=PEER_TIMEOUT) as response:
            return json.load(response)
    except HTTPError as error:
        with error:
            if error.code == 503:
                return None
            raise RuntimeError(f'peer rejected {path} with HTTP {error.code}') from error
    except (URLError, OSError):
        return None


class FestivalRequestHandler(BaseHTTPRequestHandler):
    def send_result(self, status, result):
        body = json.dumps(result, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format, *args):
        pass

    def do_POST(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_BODY:
                raise ValueError('invalid_body_size')
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError('invalid_body')
            with closing(connect(self.server.directory, self.server.side)) as db:
                handle = self.live_api if self.server.side == 'live' else self.replay_api
                result = handle(db, body)
        except KeyError as error:
            self.send_result(404, {'status': 'rejected', 'error': str(error.args[0])})
        except ValueError as error:
            self.send_result(400, {'status': 'rejected', 'error': str(error)})
        except PeerUnavailable:
            self.send_result(503, {'status': 'unavailable', 'error': 'peer_unavailable'})
        except Exception:
            self.log_error('request failed internally: %s', self.path)
            self.send_result(500, {'status': 'error', 'error': 'internal_error'})
            raise
        else:
            self.send_result(200, result)

    def call_peer(self, path, body):
        return exchange(self.server.peer, path, body)

    def snapshot(self, program, session, cutoff):
        return self.call_peer('/_snapshot', {'program': program, 'session': session, 'cutoff': cutoff})

    def decide(self, request, span):
        return self.call_peer('/_decide', {
            **asdict(request), 'confirmed_through': span.confirmed_through, 'cutoff': span.cutoff,
        })

    def confirmed_facts(self, program):
        response = self.call_peer('/_confirmed', {'program': program})
        if response is not None:
            return [ConfirmationReceipt(**record) for record in response['facts']]
        return None

    def lookup_replay(self, program, kind, identifier):
        return self.call_peer('/_lookup', {'program': program, 'kind': kind, 'id': identifier})

    def live_api(self, db, body):
        path = self.path
        program = checked_text(body.get('program'), 'program')
        if path == '/_program':
            return {'exists': has_program(db, program)}
        if path == '/_emission':
            number = checked_integer(body.get('number'), 'number', 1)
            return {'digest': read_emission_digests(db, program, number - 1, number).get(number)}
        if path == '/publish':
            with transaction(db, write=True):
                return publish(db, program, body.get('segments'))
        if path == '/advance':
            advance_id = checked_text(body.get('advance_id'), 'advance_id')
            tick = checked_integer(body.get('tick'), 'tick')
            with transaction(db, write=True):
                receipt = advance(db, program, advance_id, tick, self.server.window)
            dispatch_pending(db, program, lambda item: self.call_peer('/_archive', item))
            return receipt
        if path == '/live_read':
            after = checked_integer(body.get('after'), 'after')
            switch_id = body.get('switch_id')
            if switch_id is not None:
                checked_text(switch_id, 'switch_id')
            with transaction(db, write=switch_id is not None):
                return live_read(db, program, after, switch_id)
        if path == '/switch':
            session = checked_text(body.get('session'), 'session')
            switch_id = checked_text(body.get('switch_id'), 'switch_id')
            return switch(db, program, session, switch_id, self.snapshot, self.decide)
        if path == '/lookup':
            kind = checked_text(body.get('kind'), 'kind')
            identifier = lookup_id(body, kind)
            with transaction(db):
                result = lookup(db, program, kind, identifier, self.lookup_replay)
            if result is None:
                raise PeerUnavailable()
            return result
        if path == '/close':
            close_id = checked_text(body.get('close_id'), 'close_id')
            with transaction(db, write=True):
                return close(db, program, close_id, self.confirmed_facts)
        raise KeyError('unknown_route')

    def replay_api(self, db, body):
        path = self.path
        if path == '/_archive':
            return self.receive_archive(db, body)
        program = checked_text(body.get('program'), 'program')
        if path == '/_confirmed':
            with transaction(db):
                return {'facts': [asdict(item) for item in list_confirmed_deliveries(db, program)]}
        if path == '/_lookup':
            kind = checked_text(body.get('kind'), 'kind')
            with transaction(db):
                return replay_lookup(db, program, kind, lookup_id(body, kind))
        if path not in ('/replay_read', '/confirm', '/_snapshot', '/_decide'):
            raise KeyError('unknown_route')
        session = checked_text(body.get('session'), 'session')
        if path == '/replay_read':
            start = body.get('start')
            if start is not None:
                checked_integer(start, 'start', 1)
            if read_session(db, program, session) is None:
                if start is None:
                    raise ValueError('start_required')
                known = self.call_peer('/_program', {'program': program})
                if known is None:
                    raise PeerUnavailable()
                if not known['exists']:
                    raise KeyError('unknown_program')
            with transaction(db, write=True):
                return replay_read(db, program, session, start)
        if path == '/confirm':
            delivery_id = checked_integer(body.get('delivery_id'), 'delivery_id', 1)
            confirm_id = checked_text(body.get('confirm_id'), 'confirm_id')
            with transaction(db, write=True):
                return confirm(db, program, session, delivery_id, confirm_id)
        cutoff = checked_integer(body.get('cutoff'), 'cutoff')
        if path == '/_snapshot':
            with transaction(db):
                current = read_session(db, program, session)
                if current is None:
                    return {'status': 'unknown_session'}
                segments = read_archived_range(db, program, current.confirmed_through, cutoff)
                return {'status': 'ready', **asdict(current), 'segments': [asdict(item) for item in segments]}
        switch_id = checked_text(body.get('switch_id'), 'switch_id')
        boundary = checked_integer(body.get('confirmed_through'), 'confirmed_through')
        with transaction(db, write=True):
            return record_handoff(db, program, session, switch_id, boundary, cutoff)

    def receive_archive(self, db, body):
        item = body.get('segment')
        if not isinstance(item, dict):
            raise ValueError('invalid_segment')
        emission = Emission(
            checked_text(item.get('program'), 'program'),
            checked_integer(item.get('number'), 'number', 1),
            checked_integer(item.get('tick'), 'tick'),
            checked_integer(item.get('position'), 'position', 1),
            checked_text(item.get('name'), 'name'),
            checked_text(item.get('text'), 'text'),
        )
        identity = self.call_peer('/_emission', {'program': emission.program, 'number': emission.number})
        if identity is None:
            raise PeerUnavailable()
        with transaction(db, write=True):
            return accept_emission(db, emission, identity['digest']).response()


def lookup_id(body, kind):
    if kind in ('sheet', 'delivery'):
        return checked_integer(body.get('id'), 'id', 1)
    return checked_text(body.get('id'), 'id')


def serve(side, directory, port=0, peer=None, window=2, handler=FestivalRequestHandler):
    if side not in ('live', 'replay'):
        raise ValueError('invalid_side')
    checked_integer(window, 'window', 1)
    server = ThreadingHTTPServer(('127.0.0.1', port), handler)
    server.side = side
    server.directory = directory
    server.window = window
    server.peer = peer
    return server


def main():
    parser = argparse.ArgumentParser(description='榆桥影展口述服务')
    commands = parser.add_subparsers(dest='command', required=True)
    initialize = commands.add_parser('init')
    initialize.add_argument('directory')
    run = commands.add_parser('run')
    run.add_argument('side', choices=('live', 'replay'))
    run.add_argument('directory')
    run.add_argument('--port', type=int, required=True)
    run.add_argument('--peer-port', type=int, required=True)
    run.add_argument('--window', type=int, default=2)
    options = parser.parse_args()
    if options.command == 'init':
        initialize_stores(options.directory)
        return
    path = Path(options.directory) / f'{options.side}.sqlite3'
    if not path.is_file():
        parser.error('initialize the shift directory first')
    with serve(options.side, options.directory, options.port, f'http://127.0.0.1:{options.peer_port}', options.window) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
