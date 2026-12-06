import unittest
from app import BookingApp

class BookingTest(unittest.TestCase):
    def setUp(self):
        self.app = BookingApp()

    def test_booking_window(self):
        for day in (1, 14, 15, 30):
            self.assertEqual(self.app.dispatch('book', {'guest': ' M ', 'day': day})[0], 201)
        for day in (0, 31, True):
            self.assertEqual(self.app.dispatch('book', {'guest': 'M', 'day': day}), (400, {'error': 'invalid_day'}))

    def test_reschedule(self):
        booking_id = self.app.dispatch('book', {'guest': 'M', 'day': 1})[1]['booking_id']
        code, booking = self.app.dispatch('reschedule', {'booking_id': booking_id, 'day': 30})
        self.assertEqual((code, booking['day']), (200, 30))

    def test_cancel_removes_booking(self):
        booking_id = self.app.dispatch('book', {'guest': 'M', 'day': 1})[1]['booking_id']
        self.assertEqual(self.app.dispatch('cancel', {'booking_id': booking_id}), (204, None))
        self.assertEqual(self.app.dispatch('cancel', {'booking_id': booking_id}), (404, {'error': 'missing_booking'}))

    def test_get_is_unknown(self):
        self.assertEqual(self.app.dispatch('get', {'booking_id': 'B0001'}), (404, {'error': 'unknown_action'}))

    def test_guest_validation(self):
        self.assertEqual(self.app.dispatch('book', {'guest': '', 'day': 1}), (400, {'error': 'invalid_guest'}))

if __name__ == '__main__':
    unittest.main()
