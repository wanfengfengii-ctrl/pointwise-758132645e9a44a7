from dataclasses import asdict, dataclass

from replay.delivery import read_delivery
from replay.session import read_session


@dataclass(frozen=True)
class ConfirmationReceipt:
    confirm_id: str
    program: str
    session: str
    delivery_id: int
    confirmed_through: int

    def response(self):
        return {'status': 'confirmed', **asdict(self)}


def initialize_confirmations(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS confirmations (
            confirm_id TEXT PRIMARY KEY, program TEXT NOT NULL, session TEXT NOT NULL,
            delivery_id INTEGER NOT NULL UNIQUE REFERENCES deliveries(delivery_id),
            number INTEGER NOT NULL, UNIQUE (program, session, number)
        );
        CREATE INDEX IF NOT EXISTS confirmations_by_program ON confirmations(program, session, number);
    ''')


def read_confirmation(db, confirm_id):
    row = db.execute('''
        SELECT confirm_id, program, session, delivery_id, number
        FROM confirmations WHERE confirm_id = ?
    ''', (confirm_id,)).fetchone()
    if row is not None:
        return ConfirmationReceipt(*row)
    return None


def confirmation_for_delivery(db, delivery_id):
    row = db.execute('SELECT confirm_id FROM confirmations WHERE delivery_id = ?', (delivery_id,)).fetchone()
    if row is not None:
        return read_confirmation(db, row[0])
    return None


def list_confirmed_deliveries(db, program):
    rows = db.execute('''
        SELECT confirm_id, program, session, delivery_id, number FROM confirmations
        WHERE program = ? ORDER BY session, number
    ''', (program,))
    return [ConfirmationReceipt(*row) for row in rows]


def confirm(db, program, session, delivery_id, confirm_id):
    previous = read_confirmation(db, confirm_id)
    if previous is not None:
        if (program, session, delivery_id) != (previous.program, previous.session, previous.delivery_id):
            raise ValueError('confirm_argument_mismatch')
        return previous.response()

    current = read_session(db, program, session)
    if current is None:
        raise KeyError('unknown_session')
    delivery = read_delivery(db, delivery_id)
    if delivery is None or (delivery.program, delivery.session) != (program, session):
        raise ValueError('invalid_delivery_binding')
    if current.switch_id is not None:
        raise ValueError('replay_handed_off')
    if delivery.number != current.confirmed_through + 1:
        raise ValueError('nonconsecutive_confirmation')

    receipt = ConfirmationReceipt(confirm_id, program, session, delivery_id, delivery.number)
    db.execute('INSERT INTO confirmations VALUES (?, ?, ?, ?, ?)', (
        confirm_id, program, session, delivery_id, delivery.number,
    ))
    db.execute('UPDATE sessions SET confirmed_through = ? WHERE program = ? AND session = ?', (
        delivery.number, program, session,
    ))
    return receipt.response()
