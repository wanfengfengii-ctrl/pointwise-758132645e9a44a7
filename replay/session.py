from dataclasses import dataclass


@dataclass(frozen=True)
class ReplaySession:
    program: str
    session: str
    start: int
    next_read: int
    confirmed_through: int
    switch_id: str | None
    cutoff: int | None


def initialize_sessions(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            program TEXT NOT NULL, session TEXT NOT NULL, start INTEGER NOT NULL,
            next_read INTEGER NOT NULL, confirmed_through INTEGER NOT NULL,
            switch_id TEXT, cutoff INTEGER,
            PRIMARY KEY (program, session)
        )
    ''')


def read_session(db, program, session):
    row = db.execute('''
        SELECT program, session, start, next_read, confirmed_through, switch_id, cutoff
        FROM sessions WHERE program = ? AND session = ?
    ''', (program, session)).fetchone()
    if row is not None:
        return ReplaySession(*row)
    return None


def open_session(db, program, session, start):
    existing = read_session(db, program, session)
    if existing is not None:
        if start is not None and start != existing.start:
            raise ValueError('session_argument_mismatch')
        return existing
    if start is None:
        raise ValueError('start_required')
    db.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, ?, NULL, NULL)', (
        program, session, start, start, start - 1,
    ))
    return ReplaySession(program, session, start, start, start - 1, None, None)


def record_handoff(db, program, session, switch_id, confirmed_through, cutoff):
    current = read_session(db, program, session)
    if current is None:
        return {"status": "unknown_session"}
    if current.switch_id is not None:
        if (switch_id, confirmed_through, cutoff) != (
            current.switch_id, current.confirmed_through, current.cutoff,
        ):
            return {"status": "handoff_conflict"}
    else:
        if confirmed_through != current.confirmed_through or cutoff < confirmed_through:
            return {"status": "boundary_changed"}
        db.execute(
            "UPDATE sessions SET switch_id = ?, cutoff = ? WHERE program = ? AND session = ?",
            (switch_id, cutoff, program, session),
        )
    return {"status": "committed", "confirmed_through": confirmed_through, "cutoff": cutoff}
