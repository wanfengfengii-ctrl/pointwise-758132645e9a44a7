from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class SwitchRequest:
    switch_id: str
    program: str
    session: str

    def pending(self, **details):
        return {'status': 'pending', **asdict(self), **details}


def initialize_requests(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS switch_requests (
            switch_id TEXT PRIMARY KEY, program TEXT NOT NULL, session TEXT NOT NULL,
            UNIQUE (program, session)
        )
    ''')


def read_switch_request(db, switch_id):
    row = db.execute('SELECT switch_id, program, session FROM switch_requests WHERE switch_id = ?', (
        switch_id,
    )).fetchone()
    if row is not None:
        return SwitchRequest(*row)
    return None


def bind_switch_request(db, program, session, switch_id):
    request = SwitchRequest(switch_id, program, session)
    existing = read_switch_request(db, switch_id)
    if existing is not None:
        if existing != request:
            raise ValueError('switch_argument_mismatch')
        return existing
    if db.execute('SELECT 1 FROM switch_requests WHERE program = ? AND session = ?', (
        program, session,
    )).fetchone() is not None:
        raise ValueError('session_has_switch')
    db.execute('INSERT INTO switch_requests VALUES (?, ?, ?)', (switch_id, program, session))
    return request


def has_pending_switch(db, program):
    row = db.execute('''
        SELECT 1 FROM switch_requests AS request
        LEFT JOIN switch_receipts AS receipt ON receipt.switch_id = request.switch_id
        WHERE request.program = ? AND receipt.switch_id IS NULL LIMIT 1
    ''', (program,)).fetchone()
    return row is not None
