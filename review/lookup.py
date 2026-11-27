from dataclasses import asdict

from program.catalog import read_sheet
from replay.confirm import confirmation_for_delivery, read_confirmation
from replay.delivery import read_delivery
from return_live.ledger import read_switch_receipt
from return_live.request import read_switch_request
from review.history import read_closeout


def replay_lookup(db, program, kind, identifier):
    if kind == 'confirmation':
        receipt = read_confirmation(db, identifier)
        if receipt is not None and receipt.program == program:
            return receipt.response()
    elif kind == 'delivery':
        delivery = read_delivery(db, identifier)
        if delivery is not None and delivery.program == program:
            receipt = confirmation_for_delivery(db, identifier)
            return {
                'status': 'issued', **asdict(delivery),
                'confirmation': None if receipt is None else receipt.response(),
            }
    return {'status': 'unknown_receipt'}


def lookup(db, program, kind, identifier, read_replay):
    if kind == 'switch':
        receipt = read_switch_receipt(db, identifier)
        if receipt is not None and receipt.program == program:
            return receipt.response()
        request = read_switch_request(db, identifier)
        if request is not None and request.program == program:
            return request.pending()
    elif kind == 'closeout':
        record = read_closeout(db, identifier)
        if record is not None and record.program == program:
            return record.response()
    elif kind == 'sheet':
        sheet = read_sheet(db, program, identifier)
        if sheet is not None:
            return {'status': 'published', **asdict(sheet)}
    elif kind in ('confirmation', 'delivery'):
        result = read_replay(program, kind, identifier)
        if result is None or result['status'] != 'unknown_receipt':
            return result
    else:
        raise ValueError('invalid_lookup_kind')
    raise KeyError('unknown_receipt')
