import json
import random
import unittest
from base64 import b64decode, b64encode

from _select_data import SELECT_DATA
from fast_flights import FlightQuery, create_query, select_flight
from fast_flights.model import CarbonEmission, Flights
from fast_flights.querying import (
    SelectedSegment,
    _encode_field_varint,
    _encode_len,
    _extract_selected_leg_from_select_data,
    build_booking_tfs,
)

EXPECTED = {
    "direct": [("LGW", "2027-02-18", "RAK", "U2", "8709")],
    "direct_codeshare": [("LGW", "2027-02-18", "RAK", "BA", "2812")],
    "overnight_connection": [
        ("LGW", "2027-02-18", "ZRH", "LX", "433"),
        ("ZRH", "2027-02-19", "RAK", "WK", "114"),
    ],
    "connection": [
        ("LGW", "2027-02-18", "CMN", "AT", "803"),
        ("CMN", "2027-02-18", "RAK", "AT", "401"),
    ],
    "codeshare_connection": [
        ("LGW", "2027-02-18", "BCN", "VY", "7607"),
        ("BCN", "2027-02-18", "RAK", "VY", "8510"),
    ],
}


def _raw(select_data: str) -> bytes:
    text = json.loads(select_data)[0]
    return b64decode(text + "=" * (-len(text) % 4), altchars=b"-_")


def _wrap(raw: bytes) -> str:
    return json.dumps([b64encode(raw, altchars=b"-_").decode("ascii")])


def _segment(frm="LGW", dep="2027-02-18T14:40:00Z", to="RAK", arr="2027-02-18T18:25:00Z", airline="U2", number="8709", extra=b""):
    parts = b""
    for field, value in ((1, frm), (2, dep), (3, to), (4, arr), (5, airline), (6, number)):
        if value is not None:
            parts += _encode_len(field, value.encode("utf-8"))
    return parts + extra


def _blob(*segments: bytes) -> str:
    legs = b"".join(_encode_len(1, s) for s in segments)
    return _wrap(_encode_field_varint(1, 2) + _encode_len(4, _encode_len(1, legs)))


def _flight(select_data):
    return Flights(
        type="", price=0, airlines=[], flights=[],
        carbon=CarbonEmission(typical_on_route=0, emission=0),
        select_token="token", select_data=select_data,
    )


def _query(date="2027-02-18"):
    return create_query(
        flights=[
            FlightQuery(date=date, from_airport="LGW", to_airport="RAK"),
            FlightQuery(date="2027-03-03", from_airport="RAK", to_airport="LGW"),
        ],
        trip="round-trip",
    )


class SelectDataTest(unittest.TestCase):
    def test_real_samples(self):
        for name, expected in EXPECTED.items():
            with self.subTest(name):
                legs = _extract_selected_leg_from_select_data(SELECT_DATA[name])
                self.assertEqual(legs, tuple(SelectedSegment(*e) for e in expected))

    def test_offsets_and_utc_are_both_accepted(self):
        for suffix in ("Z", "+01:00", "-08:00", "+05:45", ""):
            legs = _extract_selected_leg_from_select_data(_blob(_segment(dep="2027-02-18T23:55:00" + suffix)))
            self.assertEqual(legs[0].departure_date, "2027-02-18")

    def test_unknown_fields_are_skipped(self):
        extra = _encode_field_varint(9, 300) + b"\x51" + b"\0" * 8 + b"\x5d" + b"\0" * 4
        self.assertEqual(len(_extract_selected_leg_from_select_data(_blob(_segment(extra=extra)))), 1)

    def test_one_bad_segment_rejects_the_whole_selection(self):
        good = _segment()
        bad = {
            "no airline": _segment(airline=None),
            "no flight number": _segment(number=None),
            "no destination": _segment(to=None),
            "no departure": _segment(dep=None),
            "long airport": _segment(frm="LGWX"),
            "lowercase airport": _segment(frm="lgw"),
            "long airline": _segment(airline="EASY"),
            "long flight number": _segment(number="123456789"),
            "not a date": _segment(dep="18/02/2027 14:40"),
            "impossible date": _segment(dep="2027-13-45T14:40:00Z"),
            "not utf-8": good.replace(b"RAK", b"\xff\xfe\xfd"),
        }
        for name, segment in bad.items():
            with self.subTest(name):
                self.assertEqual(_extract_selected_leg_from_select_data(_blob(good, segment)), ())
                self.assertEqual(_extract_selected_leg_from_select_data(_blob(segment)), ())

    def test_truncated_data_never_yields_a_partial_selection(self):
        for name, value in SELECT_DATA.items():
            full = tuple(SelectedSegment(*e) for e in EXPECTED[name])
            raw = _raw(value)
            for cut in range(len(raw)):
                self.assertIn(_extract_selected_leg_from_select_data(_wrap(raw[:cut])), ((), full))

    def test_garbage_never_raises(self):
        rng = random.Random(20271228)
        raw = _raw(SELECT_DATA["connection"])
        for _ in range(3000):
            data = bytearray(raw)
            for _ in range(rng.randint(1, 6)):
                data[rng.randrange(len(data))] = rng.randrange(256)
            legs = _extract_selected_leg_from_select_data(_wrap(bytes(data)))
            self.assertIsInstance(legs, tuple)
        for value in (None, "", "[]", "[null]", "{}", "[1]", "not base64 !!", '["%%%"]', '["é"]', "null", "3", '[""]', "[[" * 5000):
            self.assertEqual(_extract_selected_leg_from_select_data(value), ())

    def test_select_flight_builds_the_selected_itinerary(self):
        selected = select_flight(_query(), _flight(SELECT_DATA["direct"]))
        expected = build_booking_tfs(_query(), ((SelectedSegment("LGW", "2027-02-18", "RAK", "U2", "8709"),),))
        self.assertEqual(selected.params()["tfs"], expected)

    def test_selection_for_another_date_is_not_used(self):
        selected = select_flight(_query("2027-02-19"), _flight(SELECT_DATA["direct"]))
        self.assertEqual(selected.selected_legs, ((),))
        self.assertEqual(selected.params()["tfs"], _query("2027-02-19").to_str())

    def test_undecodable_selection_never_reaches_the_url(self):
        selected = select_flight(_query(), _flight('["opaque-session-blob"]'))
        self.assertEqual(selected.params()["tfs"], _query().to_str())
        self.assertNotIn("opaque-session-blob", selected.url())


if __name__ == "__main__":
    unittest.main()
