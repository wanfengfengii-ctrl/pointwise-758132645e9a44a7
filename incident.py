from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from tempfile import TemporaryDirectory

from tests.fixture import Shift, TIMEOUT


MARKER = 'RETURN_GAP_OR_DUPLICATE'
REJECTED_LATE = (400, {'status': 'rejected', 'error': 'replay_handed_off'})


def business_response(response):
    status, body = response
    if status not in (200, 400, 404) or not isinstance(body, dict):
        raise RuntimeError(f'Expected a business response, received {response!r}')
    return response


def observe(shift):
    shift.split_sources()
    if shift.lookup('confirmation', 'confirm-2')['confirmed_through'] != 2:
        raise RuntimeError('The fixture did not establish confirmation of occurrence 2')

    with ThreadPoolExecutor(max_workers=1) as worker:
        with shift.gate('replay', '/replay_read') as gate:
            future = worker.submit(shift.take)
            status, held = gate.wait()
            if status != 200 or held['segment']['number'] != 3:
                raise RuntimeError(f'The fixture did not hold occurrence 3: {held!r}')
            switched = shift.switch()
            shift.stop('replay')
            if shift.advance(5)['numbers'] != [6]:
                raise RuntimeError('The fixture did not advance to occurrence 6')
        late_delivery = future.result(TIMEOUT)
    if late_delivery != held:
        raise RuntimeError('The released response changed')

    shift.restart('live')
    lookup = business_response(shift.request('live', '/lookup', kind='switch', id='return-1'))
    received = []
    stopped = None
    if switched['status'] == 'switched':
        after = switched['resume_after']
        for _ in range(4):
            status, reply = business_response(shift.request('live', '/live_read', switch_id='return-1', after=after))
            if status != 200 or reply['status'] != 'delivered':
                stopped = (status, reply)
                break
            received.append({'source': reply['source'], 'segment': reply['segment']})
            after = reply['segment']['number']
            if after >= 6:
                break

    shift.start('replay')
    late = business_response(shift.request(
        'replay', '/confirm', session='viewer', confirm_id='late-3', delivery_id=late_delivery['delivery_id'],
    ))
    shift.advance(6)
    closed = shift.ok('live', '/close', close_id='incident-close')
    return switched, lookup, received, stopped, late, closed


def expected_deliveries(shift):
    return [
        {
            'source': 'custody' if number < 6 else 'live',
            'segment': {'program': shift.program, 'number': number, 'position': number, **shift.sample['segments'][number - 1]},
        }
        for number in range(3, 7)
    ]


def main():
    with TemporaryDirectory(prefix='return-incident-') as directory, ExitStack() as cleanup:
        shift = Shift(directory)
        for side in ('live', 'replay'):
            shift.start(side)
            cleanup.callback(shift.stop, side)
        switched, lookup, received, stopped, late, closed = observe(shift)
        expected = expected_deliveries(shift)

    sources = [{'number': 2, 'kind': 'confirmation', 'receipt_id': 'confirm-2'}]
    sources.extend({'number': entry['segment']['number'], 'kind': entry['source'], 'receipt_id': 'return-1'}
                   for entry in expected)
    expected_coverage = [{'session': 'viewer', 'intervals': [{'first': 2, 'last': 6, 'sources': sources}]}]
    failures = []
    if (switched.get('status'), switched.get('confirmed_through'), switched.get('cutoff'),
            switched.get('resume_after')) != ('switched', 2, 5, 2):
        failures.append('resume-boundary')
    if lookup != (200, switched):
        failures.append('switch-lookup')
    if received != expected:
        failures.append('offline-segments')
    if late != REJECTED_LATE:
        failures.append('replay-confirmation')
    if closed.get('status') != 'closed' or closed.get('coverage') != expected_coverage:
        failures.append('closeout')

    print(json.dumps({
        'switch': switched,
        'lookup': lookup,
        'received': received,
        'stopped': stopped,
        'late_confirmation': late,
        'closeout': closed,
    }, ensure_ascii=False, indent=2))
    if failures:
        print(MARKER, ', '.join(failures))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
