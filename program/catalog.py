from dataclasses import dataclass

from program.timing import ScheduledSegment


@dataclass(frozen=True)
class ProgramSheet:
    sheet_id: int
    program: str
    segments: tuple[ScheduledSegment, ...]


def initialize_catalog(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS sheets (
            sheet_id INTEGER PRIMARY KEY, program TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS sheets_by_program ON sheets(program, sheet_id);
        CREATE TABLE IF NOT EXISTS schedule (
            sheet_id INTEGER NOT NULL REFERENCES sheets(sheet_id),
            position INTEGER NOT NULL, tick INTEGER NOT NULL,
            name TEXT NOT NULL, text TEXT NOT NULL,
            PRIMARY KEY (sheet_id, position)
        );
    ''')


def store_sheet(db, program, segments):
    cursor = db.execute('INSERT INTO sheets(program) VALUES (?)', (program,))
    sheet_id = cursor.lastrowid
    db.executemany('INSERT INTO schedule VALUES (?, ?, ?, ?, ?)', (
        (sheet_id, item.position, item.tick, item.name, item.text) for item in segments
    ))
    return ProgramSheet(sheet_id, program, segments)


def read_sheet(db, program, sheet_id=None):
    if sheet_id is None:
        row = db.execute(
            'SELECT MAX(sheet_id) FROM sheets WHERE program = ?', (program,)
        ).fetchone()
        sheet_id = row[0]
        if sheet_id is None:
            return None
    elif db.execute(
        'SELECT 1 FROM sheets WHERE sheet_id = ? AND program = ?', (sheet_id, program)
    ).fetchone() is None:
        return None
    rows = db.execute('''
        SELECT position, tick, name, text FROM schedule
        WHERE sheet_id = ? ORDER BY tick, position
    ''', (sheet_id,))
    return ProgramSheet(sheet_id, program, tuple(ScheduledSegment(*row) for row in rows))


def has_program(db, program):
    return db.execute('SELECT 1 FROM sheets WHERE program = ? LIMIT 1', (program,)).fetchone() is not None
