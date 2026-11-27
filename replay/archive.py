from air.emission import Emission


def initialize_archive(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS archive (
            program TEXT NOT NULL, number INTEGER NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY (program, number)
        )
    ''')


def read_archived_emission(db, program, number):
    row = db.execute('SELECT body FROM archive WHERE program = ? AND number = ?', (
        program, number,
    )).fetchone()
    if row is not None:
        return Emission.decode(row[0])
    return None


def read_archived_range(db, program, after, through):
    rows = db.execute('''
        SELECT body FROM archive
        WHERE program = ? AND number > ? AND number <= ? ORDER BY number
    ''', (program, after, through))
    return [Emission.decode(row[0]) for row in rows]


def store_archived_emission(db, emission):
    saved = read_archived_emission(db, emission.program, emission.number)
    if saved is None:
        db.execute('INSERT INTO archive VALUES (?, ?, ?)', (
            emission.program, emission.number, emission.encode(),
        ))
    elif saved != emission:
        raise ValueError('archive_occurrence_conflict')
