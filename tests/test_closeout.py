from http.client import RemoteDisconnected

from tests.fixture import HTTPTestCase, TIMEOUT


class CloseoutTests(HTTPTestCase):
    def test_original_receipt_after_restart(self):
        shift = self.start_shift()
        shift.split_sources()
        with shift.gate('live', '/switch', drop=True) as response:
            future = self.workers().submit(shift.switch)
            status, original = response.wait()
            self.assertEqual((status, original['confirmed_through'], original['cutoff']), (200, 2, 5))
            response.release.set()
            with self.assertRaises(RemoteDisconnected):
                future.result(TIMEOUT)
        shift.stop('replay')
        shift.restart('live')
        shift.advance(6)
        self.assertEqual(shift.switch(), original)
        self.assertEqual(shift.lookup('switch', 'return-1'), original)
        self.assert_rejected(shift.request('live', '/switch', switch_id='return-1', session='someone-else'),
                             'switch_argument_mismatch')
        for after in range(2, 6):
            self.assertEqual(shift.next_live(after)['segment']['number'], after + 1)
        self.assertEqual(shift.ok('live', '/close', close_id='closing')['reason'], 'replay_unavailable')
        shift.start('replay')
        closed = shift.ok('live', '/close', close_id='closing')
        self.assertEqual(closed['status'], 'closed')
        self.assertEqual(closed['watermark'], 7)
        self.assertEqual(closed['coverage'], [{
            'session': 'viewer', 'intervals': [{
                'first': 2, 'last': 6, 'sources': [
                    {'number': 2, 'kind': 'confirmation', 'receipt_id': 'confirm-2'},
                    {'number': 3, 'kind': 'custody', 'receipt_id': 'return-1'},
                    {'number': 4, 'kind': 'custody', 'receipt_id': 'return-1'},
                    {'number': 5, 'kind': 'custody', 'receipt_id': 'return-1'},
                    {'number': 6, 'kind': 'live', 'receipt_id': 'return-1'},
                ],
            }],
        }])
        self.assertEqual(shift.next_live(6)['segment']['number'], 7)
        shift.restart('live')
        self.assertEqual(shift.lookup('closeout', 'closing'), closed)
        self.assertEqual(shift.ok('live', '/close', close_id='closing'), closed)

    def test_pending_close(self):
        shift = self.start_shift(window=1)
        shift.split_sources()
        self.assertEqual(shift.ok('live', '/close', close_id='closing')['reason'], 'program_in_progress')
        self.assertEqual(shift.switch()['status'], 'pending')
        shift.stop('replay')
        shift.advance(6)
        shift.start('replay')
        pending = shift.ok('live', '/close', close_id='closing')
        self.assertEqual(pending, {'status': 'pending', 'program': shift.program,
                                   'close_id': 'closing', 'reason': 'switch_pending'})
        self.assertEqual(shift.lookup('closeout', 'closing'), pending)
        shift.advance(6)
        self.assertEqual(shift.switch()['cutoff'], 7)
        self.assertEqual(shift.ok('live', '/close', close_id='closing')['coverage'], [{
            'session': 'viewer', 'intervals': [{'first': 2, 'last': 2, 'sources': [
                {'number': 2, 'kind': 'confirmation', 'receipt_id': 'confirm-2'},
            ]}],
        }])

    def test_actual_provenance_with_gaps_and_retries(self):
        shift = self.start_shift()
        shift.publish()
        shift.advance(2)
        first = shift.take(start=1, session='early')
        shift.confirm(first, 'early', session='early')
        shift.take(session='early')
        shift.split_sources_for_viewer = None
        shift.confirm(shift.take(start=2), 'confirm-2')
        shift.stop('replay')
        shift.advance(4)
        shift.start('replay')
        self.assertEqual(shift.switch()['cutoff'], 5)
        third = shift.next_live(2)
        self.assertEqual(shift.next_live(2), third)
        shift.advance(6)
        coverage = shift.ok('live', '/close', close_id='closing')['coverage']
        self.assertEqual(coverage, [
            {'session': 'early', 'intervals': [{'first': 1, 'last': 1, 'sources': [
                {'number': 1, 'kind': 'confirmation', 'receipt_id': 'early'},
            ]}]},
            {'session': 'viewer', 'intervals': [{'first': 2, 'last': 3, 'sources': [
                {'number': 2, 'kind': 'confirmation', 'receipt_id': 'confirm-2'},
                {'number': 3, 'kind': 'custody', 'receipt_id': 'return-1'},
            ]}]},
        ])

    def test_unknown_receipt(self):
        shift = self.start_shift()
        shift.publish()
        for kind, identifier in [('switch', 'missing'), ('confirmation', 'missing'), ('closeout', 'missing'),
                                 ('sheet', 99), ('delivery', 99)]:
            with self.subTest(kind=kind):
                self.assert_rejected(shift.request('live', '/lookup', kind=kind, id=identifier), 'unknown_receipt', 404)
