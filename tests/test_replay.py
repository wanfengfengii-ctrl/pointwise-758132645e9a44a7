from tests.fixture import HTTPTestCase


class ReplayTests(HTTPTestCase):
    def test_identical_text_occurrences(self):
        shift = self.start_shift()
        shift.publish()
        shift.advance(3)
        third = shift.take(start=3)
        fourth = shift.take()
        self.assertEqual(third['segment']['text'], fourth['segment']['text'])
        self.assertEqual([third['segment']['number'], fourth['segment']['number']], [3, 4])
        self.assertNotEqual(third['delivery_id'], fourth['delivery_id'])
        for delivery, number in ((third, 3), (fourth, 4)):
            identifier = f'confirm-{number}'
            receipt = shift.confirm(delivery, identifier)
            self.assertEqual(receipt['confirmed_through'], number)
            self.assertEqual(shift.lookup('confirmation', identifier), receipt)
            self.assertEqual(shift.lookup('delivery', delivery['delivery_id'])['confirmation'], receipt)

    def test_out_of_order_confirmation(self):
        shift = self.start_shift()
        shift.publish()
        shift.advance(3)
        third = shift.take(start=3)
        fourth = shift.take()
        self.assert_rejected(shift.request('replay', '/confirm', session='viewer', confirm_id='fourth',
                                           delivery_id=fourth['delivery_id']), 'nonconsecutive_confirmation')
        self.assertIsNone(shift.lookup('delivery', fourth['delivery_id'])['confirmation'])
        self.assert_rejected(shift.request('live', '/lookup', kind='confirmation', id='fourth'), 'unknown_receipt', 404)
        self.assertEqual(shift.confirm(third, 'third')['confirmed_through'], 3)
        self.assertEqual(shift.confirm(fourth, 'fourth')['confirmed_through'], 4)

    def test_confirmation_receipt_retry(self):
        shift = self.start_shift()
        shift.publish()
        shift.advance(1)
        first = shift.take(start=1)
        second = shift.take()
        receipt = shift.confirm(first, 'first')
        shift.confirm(second, 'second')
        shift.restart('replay')
        self.assertEqual(shift.confirm(first, 'first'), receipt)
        self.assert_rejected(shift.request('replay', '/confirm', session='viewer', confirm_id='first',
                                           delivery_id=second['delivery_id']), 'confirm_argument_mismatch')

    def test_pending_archive(self):
        shift = self.start_shift()
        shift.publish()
        shift.stop('replay')
        original = shift.advance(1)
        shift.start('replay')
        self.assertEqual(shift.take(start=1), {'status': 'awaiting_archive', 'number': 1})
        self.assertEqual(shift.take(), {'status': 'awaiting_archive', 'number': 1})
        self.assertEqual(shift.advance(1), original)
        self.assertEqual(shift.advance(1), original)
        first = shift.take()
        self.assertEqual(first['segment']['number'], 1)
        self.assertEqual(shift.confirm(first, 'first')['confirmed_through'], 1)

    def test_delivery_binding(self):
        shift = self.start_shift()
        shift.publish()
        shift.advance(1)
        first = shift.take(start=1)
        other = shift.take(start=1, session='other-viewer')
        self.assert_rejected(shift.request('replay', '/confirm', session='other-viewer', confirm_id='wrong',
                                           delivery_id=first['delivery_id']), 'invalid_delivery_binding')
        self.assertIsNone(shift.lookup('delivery', other['delivery_id'])['confirmation'])
        self.assertEqual(shift.confirm(other, 'other', session='other-viewer')['confirmed_through'], 1)
