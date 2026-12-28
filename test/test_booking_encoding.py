import unittest

from _pages import PageServer, page
from fast_flights import FlightQuery, Passengers, create_query, get_flights, select_flight
from fast_flights.querying import SelectedSegment, build_booking_tfs

EASYJET = ((SelectedSegment("LGW", "2027-02-18", "RAK", "U2", "8709"),),)
BRITISH = ((SelectedSegment("LGW", "2027-02-18", "RAK", "BA", "2812"),),)
VIA_CMN = (
    (
        SelectedSegment("LGW", "2027-02-18", "CMN", "AT", "803"),
        SelectedSegment("CMN", "2027-02-18", "RAK", "AT", "401"),
    ),
)


def _query(*, adults=1, children=0, seat="economy", max_stops=None, trip="round-trip", **pax):
    flights = [FlightQuery(date="2027-02-18", from_airport="LGW", to_airport="RAK")]
    if trip == "round-trip":
        flights.append(FlightQuery(date="2027-03-03", from_airport="RAK", to_airport="LGW"))
    return create_query(
        flights=flights,
        trip=trip,
        seat=seat,
        max_stops=max_stops,
        passengers=Passengers(adults=adults, children=children, **pax),
    )


class BookingEncodingTest(unittest.TestCase):
    """Every value here was either produced by 3.8.0 or opened on Google Flights."""

    def test_default_trip_is_byte_identical_to_3_8_0(self):
        self.assertEqual(
            build_booking_tfs(_query(), EASYJET),
            "CBwQAhpAEgoyMDI3LTAyLTE4IiAKA0xHVxIKMjAyNy0wMi0xOBoDUkFLKgJVMjIEODcwOWoHCAESA0xHV3IHCAESA1JBSxoeEgoyMDI3LTAzLTAzagcIARIDUkFLcgcIARIDTEdXQAFIAXABggELCP___________wGYAQE",
        )
        self.assertEqual(
            build_booking_tfs(_query(), VIA_CMN),
            "CBwQAhpgEgoyMDI3LTAyLTE4Ih8KA0xHVxIKMjAyNy0wMi0xOBoDQ01OKgJBVDIDODAzIh8KA0NNThIKMjAyNy0wMi0xOBoDUkFLKgJBVDIDNDAxagcIARIDTEdXcgcIARIDUkFLGh4SCjIwMjctMDMtMDNqBwgBEgNSQUtyBwgBEgNMR1dAAUgBcAGCAQsI____________AZgBAQ",
        )
        self.assertEqual(
            build_booking_tfs(_query(trip="one-way"), EASYJET),
            "CBwQARpAEgoyMDI3LTAyLTE4IiAKA0xHVxIKMjAyNy0wMi0xOBoDUkFLKgJVMjIEODcwOWoHCAESA0xHV3IHCAESA1JBS0ABSAFwAYIBCwj___________8BmAEC",
        )

    def test_multi_city_link_from_one_way_searches(self):
        legs = [
            FlightQuery(date="2027-02-18", from_airport="LGW", to_airport="RAK"),
            FlightQuery(date="2027-03-03", from_airport="LGW", to_airport="RAK"),
        ]
        choice = create_query(flights=legs, trip="multi-city")
        for leg in legs:
            one_way = create_query(flights=[leg], trip="one-way")
            options = get_flights(one_way, integration=PageServer(page("rt_price")))
            choice = select_flight(choice, options[0])
        self.assertEqual((choice.next_leg_index, choice.is_decodable), (2, True))
        self.assertEqual([leg[0].flight_number for leg in choice.selected_legs], ["8709", "8709"])
        # Opened on Google Flights with real flights: "Multi-city trip", with a total.
        self.assertEqual(build_booking_tfs(choice.base, choice.selected_legs)[:8], "CAIQAhpA")

    def test_family(self):
        self.assertEqual(
            build_booking_tfs(_query(adults=2, children=1), EASYJET),
            "CBwQAhpAEgoyMDI3LTAyLTE4IiAKA0xHVxIKMjAyNy0wMi0xOBoDUkFLKgJVMjIEODcwOWoHCAESA0xHV3IHCAESA1JBSxoeEgoyMDI3LTAzLTAzagcIARIDUkFLcgcIARIDTEdXQAFAAUACSAFwAYIBCwj___________8BmAEB",
        )

    def test_business(self):
        self.assertEqual(
            build_booking_tfs(_query(seat="business"), BRITISH),
            "CBwQAhpAEgoyMDI3LTAyLTE4IiAKA0xHVxIKMjAyNy0wMi0xOBoDUkFLKgJCQTIEMjgxMmoHCAESA0xHV3IHCAESA1JBSxoeEgoyMDI3LTAzLTAzagcIARIDUkFLcgcIARIDTEdXQAFIA3ABggELCP___________wGYAQE",
        )

    def test_direct_only(self):
        self.assertEqual(
            build_booking_tfs(_query(max_stops=0), EASYJET),
            "CBwQAhpCEgoyMDI3LTAyLTE4IiAKA0xHVxIKMjAyNy0wMi0xOBoDUkFLKgJVMjIEODcwOSgAagcIARIDTEdXcgcIARIDUkFLGiASCjIwMjctMDMtMDMoAGoHCAESA1JBS3IHCAESA0xHV0ABSAFwAYIBAggAmAEB",
        )

    def test_infants_are_encoded(self):
        tfs = build_booking_tfs(_query(adults=1, infants_in_seat=1, infants_on_lap=1), EASYJET)
        self.assertIn(b"\x40\x01\x40\x03\x40\x04\x48\x01", _decode(tfs))

    def test_missing_passengers_default_to_one_adult(self):
        self.assertEqual(
            build_booking_tfs(_query(adults=0), EASYJET), build_booking_tfs(_query(), EASYJET)
        )


def _decode(tfs: str) -> bytes:
    from base64 import urlsafe_b64decode

    return urlsafe_b64decode(tfs + "=" * (-len(tfs) % 4))


if __name__ == "__main__":
    unittest.main()
