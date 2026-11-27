from dataclasses import asdict, dataclass

from air.emission import Emission


@dataclass(frozen=True)
class ArchiveDispatch:
    emission: Emission

    def payload(self):
        return {'segment': asdict(self.emission)}


def initialize_dispatch(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS archive_dispatch (
            program TEXT NOT NULL, number INTEGER NOT NULL, pending_body TEXT,
            PRIMARY KEY (program, number)
        )
    ''')


def enqueue_emissions(db, emissions):
    db.executemany('INSERT INTO archive_dispatch VALUES (?, ?, ?)', (
        (item.program, item.number, item.encode()) for item in emissions
    ))


def dispatch_pending(db, program, send):
    rows = db.execute('''
        SELECT number, pending_body FROM archive_dispatch
        WHERE program = ? AND pending_body IS NOT NULL ORDER BY number
    ''', (program,)).fetchall()
    for number, body in rows:
        item = Emission.decode(body)
        reply = send(ArchiveDispatch(item).payload())
        if reply is None:
            break
        expected = {'status': 'archived', 'program': program, 'number': number, 'digest': item.digest()}
        if reply != expected:
            raise RuntimeError('archive acknowledgment does not match the dispatched occurrence')
        with db:
            db.execute('''
                UPDATE archive_dispatch SET pending_body = NULL
                WHERE program = ? AND number = ?
            ''', (program, number))
