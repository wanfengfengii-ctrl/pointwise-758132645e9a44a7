from air.http import initialize_stores
from tests.fixture import HTTPTestCase


class BroadcastTests(HTTPTestCase):
    def test_same_tick_order(self):
        shift = self.start_shift()
        published = shift.publish()
        self.assertEqual([item['name'] for item in published['segments'][:2]], ['Z 开场', 'A 雨声'])
        self.assertEqual(shift.advance(1)['numbers'], [1, 2])
        first = shift.next_live(0, None)['segment']
        second = shift.next_live(1, None)['segment']
        self.assertEqual([(item['number'], item['text']) for item in (first, second)], [
            (1, '门廊的灯亮起。'), (2, '两个人走进雨里。'),
        ])

    def test_invalid_sheet(self):
        shift = self.start_shift()
        published = shift.publish()
        original = shift.lookup('sheet', published['sheet_id'])
        self.assert_rejected(shift.request('live', '/publish', segments=[
            {'tick': 1, 'name': '替换', 'text': '新前段'}, {'tick': 2, 'name': '末段', 'text': ' \n'},
        ]), 'invalid_text')
        for tick in (True, 1.5, -1):
            with self.subTest(tick=tick):
                self.assert_rejected(shift.request('live', '/publish', segments=[
                    {'tick': tick, 'name': '段', 'text': '正文'},
                ]), 'invalid_tick')
        self.assertEqual(shift.lookup('sheet', published['sheet_id']), original)
        result = shift.advance(1)
        self.assertEqual(result['sheet_id'], published['sheet_id'])
        self.assertEqual(shift.next_live(0, None)['segment']['text'], '门廊的灯亮起。')

    def test_advance_retry(self):
        shift = self.start_shift()
        shift.publish()
        empty = shift.advance(0, 'before-start')
        self.assertEqual((empty['numbers'], empty['watermark']), ([], 0))
        first = shift.advance(1)
        self.assertEqual(shift.advance(1, 'same-tick')['numbers'], [])
        self.assertEqual(shift.advance(3)['numbers'], [3, 4])
        self.assertEqual(shift.advance(1), first)
        self.assertEqual(shift.advance(0, 'before-start'), empty)
        self.assert_rejected(shift.request('live', '/advance', advance_id='advance-1', tick=3), 'advance_argument_mismatch')
        self.assert_rejected(shift.request('live', '/advance', advance_id='backwards', tick=2), 'tick_regression')
        self.assertEqual(shift.advance(4)['numbers'], [5])

    def test_emitted_only(self):
        shift = self.start_shift()
        shift.publish()
        shift.advance(1)
        self.assertEqual(shift.next_live(2, None), {'status': 'waiting', 'after': 2})
        self.assertEqual(shift.take(start=3), {'status': 'awaiting_archive', 'number': 3})
        self.assertEqual(shift.advance(2)['numbers'], [3])
        third = shift.take()
        self.assertEqual(third['segment']['number'], 3)
        self.assertEqual(shift.take(), {'status': 'awaiting_archive', 'number': 4})
        status, _ = shift.request('replay', '/_archive', segment={
            **third['segment'], 'number': 4, 'tick': 3, 'position': 4, 'name': '远处二',
        })
        self.assertEqual(status, 400)
        self.assertEqual(shift.take(), {'status': 'awaiting_archive', 'number': 4})

    def test_window(self):
        shift = self.start_shift()
        shift.publish()
        shift.advance(3)
        self.assert_rejected(shift.request('live', '/live_read', after=0), 'outside_live_window')
        self.assert_rejected(shift.request('live', '/live_read', after=5), 'cursor_ahead')
        self.assertEqual(shift.next_live(2, None)['segment']['number'], 3)
        self.assertEqual(shift.next_live(4, None), {'status': 'waiting', 'after': 4})

    def test_restart_initialization(self):
        shift = self.start_shift()
        published = shift.ok('live', '/publish', segments=[
            {'tick': 1, 'name': '自存', 'text': '  值班员自己录入的原文。  '},
            {'tick': 3, 'name': '续段', 'text': '保存原固定单。'},
        ])
        first = shift.advance(1)
        taken = shift.take(start=1)
        receipt = shift.confirm(taken, 'user-confirm')
        replacement = shift.publish()
        shift.stop('live')
        shift.stop('replay')
        initialize_stores(shift.directory)
        initialize_stores(shift.directory)
        shift.start('live')
        shift.start('replay')
        self.assertEqual(shift.lookup('sheet', published['sheet_id']), published)
        self.assertEqual(shift.lookup('sheet', replacement['sheet_id']), replacement)
        self.assertEqual(shift.lookup('confirmation', 'user-confirm'), receipt)
        self.assertEqual(shift.advance(1), first)
        self.assertEqual(shift.next_live(0, None)['segment']['text'], '  值班员自己录入的原文。  ')
        self.assertEqual(shift.advance(3)['sheet_id'], published['sheet_id'])
        self.assertEqual(shift.next_live(1, None)['segment']['text'], '保存原固定单。')
