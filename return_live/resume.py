from dataclasses import asdict, dataclass

from air.buffer import read_live_occurrence
from air.emission import Emission, read_emission_watermark
from return_live.custody import read_custodied_segment
from return_live.ledger import read_switch_receipt


@dataclass(frozen=True)
class ResumedDelivery:
    program: str
    session: str
    switch_id: str
    number: int
    source: str


def initialize_resume(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS resumed_deliveries (
            switch_id TEXT NOT NULL REFERENCES switch_receipts(switch_id),
            number INTEGER NOT NULL, source TEXT NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY (switch_id, number)
        )
    ''')


def list_resumed_deliveries(db, program):
    rows = db.execute('''
        SELECT receipt.program, receipt.session, delivery.switch_id, delivery.number, delivery.source
        FROM resumed_deliveries AS delivery JOIN switch_receipts AS receipt USING (switch_id)
        WHERE receipt.program = ? ORDER BY receipt.session, delivery.number
    ''', (program,))
    return [ResumedDelivery(*row) for row in rows]


def resume_read(db, program, switch_id, after):
    receipt = read_switch_receipt(db, switch_id)
    if receipt is None or receipt.program != program:
        raise ValueError('invalid_switch')
    last = db.execute('SELECT MAX(number) FROM resumed_deliveries WHERE switch_id = ?', (
        switch_id,
    )).fetchone()[0]
    if last is None:
        last = receipt.confirmed_through
    if not receipt.confirmed_through <= after <= last:
        raise ValueError('invalid_resume_cursor')

    number = after + 1
    previous = db.execute('SELECT source, body FROM resumed_deliveries WHERE switch_id = ? AND number = ?', (
        switch_id, number,
    )).fetchone()
    if previous is not None:
        source, body = previous
        item = Emission.decode(body)
    else:
        if number <= receipt.cutoff:
            source = 'custody'
            item = read_custodied_segment(db, switch_id, number)
            if item is None:
                raise RuntimeError('committed custody segment is missing')
        else:
            source = 'live'
            if number > read_emission_watermark(db, program):
                return {'status': 'waiting', 'after': after}
            item = read_live_occurrence(db, program, number)
            if item is None:
                raise ValueError('outside_live_window')
        db.execute('INSERT INTO resumed_deliveries VALUES (?, ?, ?, ?)', (
            switch_id, number, source, item.encode(),
        ))
    return {'status': 'delivered', 'switch_id': switch_id, 'source': source, 'segment': asdict(item)}
