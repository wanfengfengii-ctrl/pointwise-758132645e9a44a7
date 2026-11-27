import json
import unittest

from tests.fixture import HTTPTestCase, TIMEOUT


class FestivalDayTests(HTTPTestCase):
    def test_festival_shift(self):
        shift = self.start_shift()
        published = shift.publish()
        self.assertEqual([item['position'] for item in published['segments']], list(range(1, 8)))
        first = shift.advance(1)
        self.assertEqual(first['numbers'], [1, 2])
        self.assertEqual(shift.next_live(0, None)['segment']['text'], '门廊的灯亮起。')
        shift.advance(2)
        for number in (1, 2):
            delivery = shift.take(start=1 if number == 1 else None)
            self.assertEqual(shift.confirm(delivery, f'confirm-{number}')['confirmed_through'], number)

        shift.stop('replay')
        shift.advance(4)
        shift.start('replay')
        with shift.gate('replay', '/replay_read') as response:
            future = self.workers().submit(shift.take)
            status, held = response.wait()
            self.assertEqual((status, held['segment']['number']), (200, 3))
            switched = shift.switch()
            self.assertEqual((switched['confirmed_through'], switched['cutoff']), (2, 5))
            shift.stop('replay')
            shift.advance(5)
            response.release.set()
            late = future.result(TIMEOUT)
        shift.restart('live')
        self.assertEqual(shift.switch(), switched)
        resumed = [shift.next_live(after) for after in range(2, 6)]
        actual = [[row['segment']['number'], row['segment']['text'], row['source']] for row in resumed]
        expected = [
            [3, '远处亮了一扇窗。', 'custody'], [4, '远处亮了一扇窗。', 'custody'],
            [5, '雨停了，孩子走回来。', 'custody'], [6, '银幕上的船靠岸。', 'live'],
        ]
        self.assertEqual(actual, expected)
        shift.advance(6)
        shift.start('replay')
        self.assert_rejected(shift.request('replay', '/confirm', session='viewer', confirm_id='late',
                                           delivery_id=late['delivery_id']), 'replay_handed_off')
        closed = shift.ok('live', '/close', close_id='evening-close')
        self.assertEqual(closed['status'], 'closed')
        self.assertEqual(closed['watermark'], 7)
        downstream = closed['coverage']
        expected_coverage = [{'session': 'viewer', 'intervals': [{
            'first': 1, 'last': 6, 'sources': [
                {'number': 1, 'kind': 'confirmation', 'receipt_id': 'confirm-1'},
                {'number': 2, 'kind': 'confirmation', 'receipt_id': 'confirm-2'},
                {'number': 3, 'kind': 'custody', 'receipt_id': 'return-1'},
                {'number': 4, 'kind': 'custody', 'receipt_id': 'return-1'},
                {'number': 5, 'kind': 'custody', 'receipt_id': 'return-1'},
                {'number': 6, 'kind': 'live', 'receipt_id': 'return-1'},
            ],
        }]}]
        self.assertEqual(downstream, expected_coverage)
        self.assertEqual(shift.lookup('closeout', 'evening-close'), closed)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v05.split_sources',
            'input': {'sheet': shift.sample, 'confirmed_through': 2, 'cutoff': 5, 'advance_offline_to_tick': 5},
            'expected': expected, 'actual': actual,
            'downstream_expected': expected_coverage, 'downstream_actual': downstream,
            'code_paths': ['return_live/handoff.py', 'return_live/resume.py', 'review/coverage.py'],
            'oracle': '在样例中手工标出确认的两段、截点前的三段与截点后的第六段，逐条列出处。',
        }, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
