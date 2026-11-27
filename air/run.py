from dataclasses import asdict, dataclass
import json

from air.buffer import update_live_window
from air.dispatch import enqueue_emissions
from air.emission import append_emissions
from program.catalog import read_sheet


@dataclass(frozen=True)
class AdvanceReceipt:
    program: str
    advance_id: str
    tick: int
    sheet_id: int
    numbers: list[int]
    watermark: int
    complete: bool

    def response(self):
        return {'status': 'advanced', **asdict(self)}


def initialize_runs(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS runs (
            program TEXT PRIMARY KEY, sheet_id INTEGER NOT NULL REFERENCES sheets(sheet_id),
            tick INTEGER NOT NULL, watermark INTEGER NOT NULL, complete INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS advances (advance_id TEXT PRIMARY KEY, receipt TEXT NOT NULL);
    ''')


def read_run_status(db, program):
    row = db.execute('SELECT sheet_id, tick, watermark, complete FROM runs WHERE program = ?', (
        program,
    )).fetchone()
    if row is None:
        return None
    sheet_id, tick, watermark, complete = row
    return {'sheet_id': sheet_id, 'tick': tick, 'watermark': watermark, 'complete': bool(complete)}


def advance(db, program, advance_id, tick, window):
    previous = db.execute('SELECT receipt FROM advances WHERE advance_id = ?', (advance_id,)).fetchone()
    if previous is not None:
        receipt = AdvanceReceipt(**json.loads(previous[0]))
        if (program, tick) != (receipt.program, receipt.tick):
            raise ValueError('advance_argument_mismatch')
        return receipt.response()

    status = read_run_status(db, program)
    if status is None:
        sheet = read_sheet(db, program)
        watermark = 0
    else:
        if tick < status['tick']:
            raise ValueError('tick_regression')
        sheet = read_sheet(db, program, status['sheet_id'])
        watermark = status['watermark']
    if sheet is None:
        raise KeyError('unknown_program')

    ready = []
    for segment in sheet.segments[watermark:]:
        if segment.tick > tick:
            break
        ready.append(segment)
    emissions = append_emissions(db, program, ready)
    update_live_window(db, program, emissions, window)
    enqueue_emissions(db, emissions)

    watermark += len(emissions)
    complete = watermark == len(sheet.segments)
    db.execute('''
        INSERT INTO runs VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(program) DO UPDATE SET
            tick = excluded.tick, watermark = excluded.watermark, complete = excluded.complete
    ''', (program, sheet.sheet_id, tick, watermark, complete))
    receipt = AdvanceReceipt(
        program, advance_id, tick, sheet.sheet_id, [item.number for item in emissions], watermark, complete
    )
    db.execute('INSERT INTO advances VALUES (?, ?)', (advance_id, json.dumps(asdict(receipt))))
    return receipt.response()
