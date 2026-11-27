from air.run import read_run_status
from program.catalog import has_program
from return_live.request import has_pending_switch
from return_live.resume import list_resumed_deliveries
from review.coverage import build_coverage
from review.history import read_closeout, record_closeout_pending, seal_closeout


def close(db, program, close_id, read_confirmed):
    previous = read_closeout(db, close_id)
    if previous is not None:
        if previous.program != program:
            raise ValueError('close_argument_mismatch')
        if previous.status == 'closed':
            return previous.response()
    if not has_program(db, program):
        raise KeyError('unknown_program')

    run = read_run_status(db, program)
    if run is None or not run['complete']:
        return record_closeout_pending(db, program, close_id, 'program_in_progress').response()
    if has_pending_switch(db, program):
        return record_closeout_pending(db, program, close_id, 'switch_pending').response()
    confirmed = read_confirmed(program)
    if confirmed is None:
        return record_closeout_pending(db, program, close_id, 'replay_unavailable').response()
    coverage = build_coverage(confirmed, list_resumed_deliveries(db, program))
    return seal_closeout(db, program, close_id, run['watermark'], coverage).response()
