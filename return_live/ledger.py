from dataclasses import asdict, dataclass

from return_live.custody import CustodySpan
from return_live.request import SwitchRequest


@dataclass(frozen=True)
class SwitchReceipt:
    switch_id: str
    program: str
    session: str
    confirmed_through: int
    cutoff: int

    def response(self):
        return {'status': 'switched', **asdict(self), 'resume_after': self.confirmed_through}


def initialize_switch_ledger(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS switch_receipts (
            switch_id TEXT PRIMARY KEY REFERENCES custody_spans(switch_id),
            program TEXT NOT NULL, session TEXT NOT NULL,
            confirmed_through INTEGER NOT NULL, cutoff INTEGER NOT NULL
        )
    ''')


def read_switch_receipt(db, switch_id):
    row = db.execute('''
        SELECT switch_id, program, session, confirmed_through, cutoff
        FROM switch_receipts WHERE switch_id = ?
    ''', (switch_id,)).fetchone()
    if row is not None:
        return SwitchReceipt(*row)
    return None


def record_switch_receipt(db, request: SwitchRequest, span: CustodySpan):
    if request.switch_id != span.switch_id:
        raise ValueError('invalid_custody_binding')
    receipt = SwitchReceipt(request.switch_id, request.program, request.session, span.confirmed_through, span.cutoff)
    db.execute('INSERT INTO switch_receipts VALUES (?, ?, ?, ?, ?)', (
        receipt.switch_id, receipt.program, receipt.session, receipt.confirmed_through, receipt.cutoff,
    ))
    return receipt
