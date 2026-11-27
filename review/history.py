from dataclasses import dataclass
import json


@dataclass(frozen=True)
class CloseoutRecord:
    close_id: str
    program: str
    status: str
    details: dict

    def response(self):
        return {'status': self.status, 'program': self.program, 'close_id': self.close_id, **self.details}


def initialize_history(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS closeouts (
            close_id TEXT PRIMARY KEY, program TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending', 'closed')), details TEXT NOT NULL
        )
    ''')


def read_closeout(db, close_id):
    row = db.execute('SELECT close_id, program, status, details FROM closeouts WHERE close_id = ?', (
        close_id,
    )).fetchone()
    if row is not None:
        return CloseoutRecord(row[0], row[1], row[2], json.loads(row[3]))
    return None


def save_closeout(db, record):
    db.execute('''
        INSERT INTO closeouts VALUES (?, ?, ?, ?)
        ON CONFLICT(close_id) DO UPDATE SET status = excluded.status, details = excluded.details
        WHERE closeouts.status = 'pending' AND closeouts.program = excluded.program
    ''', (record.close_id, record.program, record.status, json.dumps(record.details)))
    return read_closeout(db, record.close_id)


def record_closeout_pending(db, program, close_id, reason):
    return save_closeout(db, CloseoutRecord(close_id, program, 'pending', {'reason': reason}))


def seal_closeout(db, program, close_id, watermark, coverage):
    return save_closeout(db, CloseoutRecord(close_id, program, 'closed', {
        'watermark': watermark, 'coverage': coverage,
    }))
