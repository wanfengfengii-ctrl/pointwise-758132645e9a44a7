from dataclasses import asdict, dataclass

from replay.archive import read_archived_emission
from replay.session import open_session


@dataclass(frozen=True)
class ReplayDelivery:
    delivery_id: int
    program: str
    session: str
    number: int


def initialize_deliveries(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS deliveries (
            delivery_id INTEGER PRIMARY KEY, program TEXT NOT NULL, session TEXT NOT NULL,
            number INTEGER NOT NULL, UNIQUE (program, session, number),
            FOREIGN KEY (program, session) REFERENCES sessions(program, session)
        )
    ''')


def read_delivery(db, delivery_id):
    row = db.execute('''
        SELECT delivery_id, program, session, number FROM deliveries WHERE delivery_id = ?
    ''', (delivery_id,)).fetchone()
    if row is not None:
        return ReplayDelivery(*row)
    return None


def replay_read(db, program, session, start=None):
    current = open_session(db, program, session, start)
    if current.switch_id is not None:
        raise ValueError('replay_handed_off')
    emission = read_archived_emission(db, program, current.next_read)
    if emission is None:
        return {'status': 'awaiting_archive', 'number': current.next_read}
    cursor = db.execute('INSERT INTO deliveries(program, session, number) VALUES (?, ?, ?)', (
        program, session, emission.number,
    ))
    db.execute('UPDATE sessions SET next_read = ? WHERE program = ? AND session = ?', (
        emission.number + 1, program, session,
    ))
    return {'status': 'delivered', 'delivery_id': cursor.lastrowid, 'segment': asdict(emission)}
