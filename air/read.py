from dataclasses import asdict

from air.buffer import read_live_occurrence
from air.emission import read_emission_watermark
from program.catalog import has_program
from return_live.resume import resume_read


def live_read(db, program, after, switch_id=None):
    if switch_id is not None:
        return resume_read(db, program, switch_id, after)
    if not has_program(db, program):
        raise KeyError('unknown_program')
    watermark = read_emission_watermark(db, program)
    if after > watermark:
        raise ValueError('cursor_ahead')
    if after == watermark:
        return {'status': 'waiting', 'after': after}
    emission = read_live_occurrence(db, program, after + 1)
    if emission is None:
        raise ValueError('outside_live_window')
    return {'status': 'delivered', 'segment': asdict(emission)}
