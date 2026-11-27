from dataclasses import dataclass

from air.emission import Emission
from return_live.request import SwitchRequest


@dataclass(frozen=True)
class CustodySpan:
    switch_id: str
    confirmed_through: int
    cutoff: int


def initialize_custody(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS custody_spans (
            switch_id TEXT PRIMARY KEY REFERENCES switch_requests(switch_id),
            confirmed_through INTEGER NOT NULL, cutoff INTEGER NOT NULL,
            CHECK (cutoff >= confirmed_through)
        );
        CREATE TABLE IF NOT EXISTS custody_segments (
            switch_id TEXT NOT NULL REFERENCES custody_spans(switch_id) ON DELETE CASCADE,
            number INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY (switch_id, number)
        );
    ''')


def prepare_custody(db, request: SwitchRequest, confirmed_through, cutoff, candidates):
    expected = range(confirmed_through + 1, cutoff + 1)
    by_number = {item.number: item for item in candidates}
    missing = [number for number in expected if number not in by_number]
    if missing:
        return None, missing
    if (cutoff < confirmed_through or len(by_number) != len(candidates)
            or len(by_number) != len(expected) or any(item.program != request.program for item in candidates)):
        raise ValueError('invalid_custody_span')
    span = CustodySpan(request.switch_id, confirmed_through, cutoff)
    db.execute('INSERT INTO custody_spans VALUES (?, ?, ?)', (
        span.switch_id, span.confirmed_through, span.cutoff,
    ))
    db.executemany('INSERT INTO custody_segments VALUES (?, ?, ?)', (
        (span.switch_id, number, by_number[number].encode()) for number in expected
    ))
    return span, []


def read_custody_span(db, switch_id):
    row = db.execute('SELECT switch_id, confirmed_through, cutoff FROM custody_spans WHERE switch_id = ?', (
        switch_id,
    )).fetchone()
    if row is not None:
        return CustodySpan(*row)
    return None


def discard_custody(db, switch_id):
    db.execute('DELETE FROM custody_spans WHERE switch_id = ?', (switch_id,))


def read_custodied_segment(db, switch_id, number):
    row = db.execute('SELECT body FROM custody_segments WHERE switch_id = ? AND number = ?', (
        switch_id, number,
    )).fetchone()
    if row is not None:
        return Emission.decode(row[0])
    return None
