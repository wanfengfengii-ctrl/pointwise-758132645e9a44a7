from air.emission import Emission, read_emission_watermark


def initialize_buffer(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS live_window (
            program TEXT NOT NULL, number INTEGER NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY (program, number)
        )
    ''')


def update_live_window(db, program, emissions, capacity):
    db.executemany('INSERT INTO live_window VALUES (?, ?, ?)', (
        (item.program, item.number, item.encode()) for item in emissions
    ))
    watermark = read_emission_watermark(db, program)
    db.execute('DELETE FROM live_window WHERE program = ? AND number <= ?', (
        program, watermark - capacity,
    ))


def read_live_occurrence(db, program, number):
    row = db.execute('SELECT body FROM live_window WHERE program = ? AND number = ?', (
        program, number,
    )).fetchone()
    if row is not None:
        return Emission.decode(row[0])
    return None
