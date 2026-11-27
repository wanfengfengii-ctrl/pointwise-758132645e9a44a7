from tests.fixture import HTTPTestCase, TIMEOUT


class ReturnTests(HTTPTestCase):
    def test_catchup_then_live(self):
        shift = self.start_shift()
        shift.split_sources()
        third = shift.take()
        self.assertEqual(third['segment']['number'], 3)
        self.assertEqual(shift.take(), {'status': 'awaiting_archive', 'number': 4})
        self.assert_rejected(shift.request('live', '/live_read', after=2), 'outside_live_window')
        result = shift.switch()
        self.assertEqual((result['confirmed_through'], result['cutoff']), (2, 5))
        shift.stop('replay')
        shift.restart('live')
        shift.advance(6)
        self.assert_rejected(shift.request('live', '/live_read', after=4), 'outside_live_window')
        observed = [shift.next_live(after) for after in range(2, 6)]
        self.assertEqual([(item['segment']['number'], item['segment']['text'], item['source']) for item in observed], [
            (3, '远处亮了一扇窗。', 'custody'), (4, '远处亮了一扇窗。', 'custody'),
            (5, '雨停了，孩子走回来。', 'custody'), (6, '银幕上的船靠岸。', 'live'),
        ])
        self.assertEqual(shift.next_live(2), observed[0])
        self.assertEqual(shift.lookup('switch', 'return-1'), result)

    def test_pending_keeps_replay(self):
        shift = self.start_shift(window=1)
        shift.split_sources()
        third = shift.take()
        refused = shift.switch()
        self.assertEqual((refused['status'], refused['missing']), ('pending', [4]))
        self.assertEqual(shift.lookup('switch', 'return-1')['status'], 'pending')
        self.assert_rejected(shift.request('live', '/live_read', switch_id='return-1', after=2), 'invalid_switch')
        self.assert_rejected(shift.request('live', '/switch', session='other', switch_id='return-1'), 'switch_argument_mismatch')
        self.assertEqual(shift.confirm(third, 'confirm-3')['confirmed_through'], 3)
        shift.advance(4)
        result = shift.switch()
        self.assertEqual((result['status'], result['confirmed_through'], result['cutoff']), ('switched', 3, 5))
        self.assertEqual(shift.next_live(3)['segment']['number'], 4)
        self.assertEqual(shift.next_live(4)['segment']['number'], 5)

    def test_late_replay_confirmation(self):
        shift = self.start_shift()
        shift.split_sources()
        with shift.gate('replay', '/replay_read') as response:
            future = self.workers().submit(shift.take)
            status, held = response.wait()
            self.assertEqual((status, held['segment']['number']), (200, 3))
            switched = shift.switch()
            self.assertEqual(switched['confirmed_through'], 2)
            response.release.set()
            late = future.result(TIMEOUT)
        self.assert_rejected(shift.request('replay', '/confirm', session='viewer', confirm_id='late-3',
                                           delivery_id=late['delivery_id']), 'replay_handed_off')
        self.assert_rejected(shift.request('replay', '/replay_read', session='viewer'), 'replay_handed_off')
        self.assertIsNone(shift.lookup('delivery', late['delivery_id'])['confirmation'])
        original = shift.lookup('confirmation', 'confirm-2')
        self.assertEqual(shift.confirm({'delivery_id': original['delivery_id']}, 'confirm-2'), original)
        self.assertEqual(shift.next_live(2)['segment']['number'], 3)

    def test_confirmation_first_while_switch_is_in_flight(self):
        shift = self.start_shift()
        shift.split_sources()
        third = shift.take()
        with shift.gate('replay', '/_snapshot') as response:
            future = self.workers().submit(shift.switch)
            status, held = response.wait()
            self.assertEqual((status, held['confirmed_through']), (200, 2))
            self.assertEqual(shift.confirm(third, 'confirm-3')['confirmed_through'], 3)
            response.release.set()
            switched = future.result(TIMEOUT)
        self.assertEqual((switched['confirmed_through'], switched['cutoff']), (3, 5))
        shift.stop('replay')
        self.assertEqual(shift.next_live(3)['segment']['number'], 4)
        self.assertEqual(shift.next_live(4)['segment']['number'], 5)

    def test_live_seam_and_empty_span(self):
        shift = self.start_shift()
        shift.publish()
        shift.advance(1)
        shift.confirm(shift.take(start=2), 'confirm-2')
        result = shift.switch()
        self.assertEqual((result['resume_after'], result['cutoff']), (2, 2))
        self.assert_rejected(shift.request('live', '/live_read', after=3, switch_id='return-1'), 'invalid_resume_cursor')
        self.assertEqual(shift.next_live(2), {'status': 'waiting', 'after': 2})
        shift.advance(2)
        next_item = shift.next_live(2)
        self.assertEqual((next_item['source'], next_item['segment']['number']), ('live', 3))
        self.assertEqual(shift.next_live(3), {'status': 'waiting', 'after': 3})

    def test_recover_lost_decision_reply(self):
        shift = self.start_shift()
        shift.split_sources()
        with shift.gate('replay', '/_decide', drop=True) as response:
            future = self.workers().submit(shift.switch)
            self.assertEqual(response.wait(), (200, {'status': 'committed', 'confirmed_through': 2, 'cutoff': 5}))
            response.release.set()
            self.assertEqual(future.result(TIMEOUT)['reason'], 'decision_unavailable')
        shift.restart('live')
        shift.advance(6)
        self.assertEqual(shift.switch()['cutoff'], 5)
        self.assertEqual([shift.next_live(after)['segment']['number'] for after in range(2, 6)], [3, 4, 5, 6])

    def test_missing_custody_reports_pending(self):
        shift = self.start_shift(window=1)
        shift.split_sources()
        # Occurrence 4 was emitted while replay was offline, so it never
        # reached the archive; with a one-occurrence window it has also rolled
        # out of the live buffer.  The switch can only report it as missing.
        refused = shift.switch()
        self.assertEqual((refused['status'], refused['reason'], refused['missing']),
                         ('pending', 'missing_custody', [4]))
        self.assertEqual(shift.lookup('switch', 'return-1')['status'], 'pending')
        third = shift.take()
        self.assertEqual(third['segment']['number'], 3)
        self.assertEqual(shift.confirm(third, 'confirm-3')['confirmed_through'], 3)
        still = shift.switch()
        self.assertEqual((still['status'], still['reason'], still['missing']),
                         ('pending', 'missing_custody', [4]))
        self.assert_rejected(shift.request('live', '/live_read', switch_id='return-1', after=3), 'invalid_switch')

    def test_switch_receipt_survives_live_restart(self):
        shift = self.start_shift()
        shift.split_sources()
        switched = shift.switch()
        shift.stop('replay')
        shift.restart('live')
        self.assertEqual(shift.switch(), switched)
        self.assertEqual(shift.lookup('switch', 'return-1'), switched)
        self.assert_rejected(shift.request('live', '/switch', session='other', switch_id='return-1'),
                             'switch_argument_mismatch')
        self.assert_rejected(shift.request('live', '/live_read', switch_id='return-1', after=0),
                             'invalid_resume_cursor')

    def test_cutoff_behind_initial_cursor(self):
        shift = self.start_shift()
        shift.publish()
        shift.advance(1)
        self.assertEqual(shift.take(start=5), {'status': 'awaiting_archive', 'number': 5})
        self.assertEqual(shift.switch()['reason'], 'cutoff_before_cursor')
        shift.advance(4)
        result = shift.switch()
        self.assertEqual((result['confirmed_through'], result['cutoff']), (4, 5))
        self.assertEqual(shift.next_live(4)['segment']['number'], 5)
