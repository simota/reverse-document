"""In-process booking operations."""

class BookingApp:
    def __init__(self):
        self.bookings = {}
        self.next_id = 1

    @staticmethod
    def valid_day(value):
        return type(value) is int and 1 <= value <= 30

    def dispatch(self, action, payload=None):
        payload = payload or {}
        if action == "book":
            guest = payload.get("guest")
            if not isinstance(guest, str) or not guest.strip():
                return 400, {"error": "invalid_guest"}
            if not self.valid_day(payload.get("day")):
                return 400, {"error": "invalid_day"}
            booking_id = f"B{self.next_id:04d}"
            self.next_id += 1
            booking = {"booking_id": booking_id, "guest": guest.strip(), "day": payload["day"], "state": "active"}
            self.bookings[booking_id] = booking
            return 201, dict(booking)
        if action == "reschedule":
            booking = self.bookings.get(payload.get("booking_id"))
            if booking is None:
                return 404, {"error": "missing_booking"}
            if not self.valid_day(payload.get("day")):
                return 400, {"error": "invalid_day"}
            booking["day"] = payload["day"]
            return 200, dict(booking)
        if action == "cancel":
            booking_id = payload.get("booking_id")
            if booking_id not in self.bookings:
                return 404, {"error": "missing_booking"}
            del self.bookings[booking_id]
            return 204, None
        return 404, {"error": "unknown_action"}
