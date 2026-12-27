"""Bot checks and fetch errors must reach the caller from every entry point."""
import copy
import unittest
from unittest.mock import patch

from _pages import PageServer, empty_payload, html_for, page, payload
from _select_data import SELECT_DATA
from fast_flights import (
    ChallengeError,
    FlightQuery,
    PageFetchError,
    Passengers,
    SearchSession,
    ShoppingOptions,
    check_page_response,
    create_query,
    get_return_flights,
    select_flight,
)
from fast_flights.model import CarbonEmission, Flights
from fast_flights.querying import _decode_selected_segment
from fast_flights.shopping import ResponseDiagnostics
from test_return_page import _reversed_page, _selected


def _challenge() -> ChallengeError:
    return ChallengeError("bot check", diagnostics=ResponseDiagnostics(status="challenged", http_status=200))


def _blocked() -> PageFetchError:
    return PageFetchError("HTTP 429", diagnostics=ResponseDiagnostics(status="blocked", http_status=429))


def _multi_city():
    query = create_query(
        flights=[
            FlightQuery(date="2027-02-18", from_airport="LGW", to_airport="RAK"),
            FlightQuery(date="2027-03-03", from_airport="RAK", to_airport="LGW"),
            FlightQuery(date="2027-03-09", from_airport="LGW", to_airport="BCN"),
        ],
        trip="multi-city", passengers=Passengers(adults=1), language="en", currency="GBP",
    )
    return select_flight(query, Flights(
        type="", price=0, airlines=[], flights=[],
        carbon=CarbonEmission(typical_on_route=0, emission=0),
        select_token="token", select_data=SELECT_DATA["direct"],
    ))


class _Offline(unittest.TestCase):
    def setUp(self):
        for target in ("fetcher.fetch_shopping_results", "session.fetch_shopping_results"):
            p = patch(f"fast_flights.{target}", side_effect=RuntimeError("no RPC"))
            setattr(self, target.split(".")[0] + "_rpc", p.start())
            self.addCleanup(p.stop)
        for target in ("fetcher", "session"):
            p = patch(f"fast_flights.{target}._build_default_client", side_effect=RuntimeError("no network"))
            p.start()
            self.addCleanup(p.stop)


class MultiCityLegTest(_Offline):
    def test_errors_are_raised_after_one_request(self):
        for error in (_challenge(), _blocked()):
            server = PageServer(error, _reversed_page())
            with self.assertRaises(type(error)):
                get_return_flights(_multi_city(), integration=server)
            self.assertEqual(len(server.params), 1)

    def test_no_one_way_prices_when_they_are_not_wanted(self):
        server = PageServer(html_for(empty_payload()))
        result = get_return_flights(_multi_city(), integration=server, one_way_fallback=False)
        self.assertEqual((len(result), result.diagnostics.status, len(server.params)), (0, "empty", 1))

    def test_one_way_prices_are_labelled(self):
        server = PageServer(html_for(empty_payload()), _reversed_page())
        result = get_return_flights(_multi_city(), integration=server)
        self.assertEqual(result.metadata.shopping.price_basis, "one_way")


class SessionTest(_Offline):
    def _session(self, server, *, leg=0, shopping=None, mode="ssr-first"):
        q = _selected()
        return SearchSession(
            q.base, return_query=q if leg else None, integration=server, shopping=shopping, mode=mode
        )

    def test_bot_check_stops_the_session(self):
        for leg in (0, 1):
            for shopping in (None, ShoppingOptions()):
                with self.subTest(leg=leg, shopping=shopping):
                    server = PageServer(_challenge(), page("rt_eco"), page("rt_eco"))
                    with self.assertRaises(ChallengeError) as caught:
                        self._session(server, leg=leg, shopping=shopping).results()
                    self.assertEqual(caught.exception.diagnostics.status, "challenged")
                    self.assertEqual(len(server.params), 1)
                    self.session_rpc.assert_not_called()

    def test_fetch_error_is_raised_when_nothing_else_works(self):
        for leg in (0, 1):
            for mode in ("ssr-first", "rpc-first"):
                with self.subTest(leg=leg, mode=mode):
                    server = PageServer(_blocked())
                    with self.assertRaises(PageFetchError) as caught:
                        self._session(server, leg=leg, shopping=ShoppingOptions(), mode=mode).results()
                    self.assertEqual(caught.exception.diagnostics.http_status, 429)

    def test_return_leg_without_shopping_is_a_trip_total(self):
        server = PageServer(_reversed_page())
        result = self._session(server, leg=1).results()
        self.assertEqual(result.metadata.shopping.price_basis, "trip_total")
        self.assertNotIn("tfu", server.params[0])


class CityCodeTest(_Offline):
    def _other_airport_page(self, code="STN"):
        data = copy.deepcopy(payload("rt_eco"))
        for group in (2, 3):
            for entry in (data[group] or [[]])[0]:
                segments = entry[0][2]
                for s in segments:
                    s[3], s[6], s[4], s[5] = s[6], s[3], s[5], s[4]
                segments.reverse()
                segments[-1][6] = code
        return html_for(data)

    def test_returns_to_another_airport_of_the_city_are_kept(self):
        server = PageServer(self._other_airport_page())
        result = get_return_flights(_selected(frm="LON"), integration=server)
        self.assertEqual((len(server.params), result.metadata.shopping.price_basis), (1, "trip_total"))
        self.assertGreater(len(result), 0)

    def test_exact_airports_stay_exact(self):
        server = PageServer(self._other_airport_page())
        result = get_return_flights(_selected(frm="LGW"), integration=server, one_way_fallback=False)
        self.assertEqual(len(result), 0)


class SmallInputsTest(unittest.TestCase):
    def test_url_objects_are_accepted(self):
        class Url:
            def __str__(self):
                return "https://www.google.com/sorry/index"

        with self.assertRaises(ChallengeError):
            check_page_response(200, Url(), "")

    def test_a_field_with_the_wrong_wire_type_is_not_skipped(self):
        def text(number, value):
            return bytes([number << 3 | 2, len(value)]) + value.encode()

        good = text(1, "LGW") + text(2, "2027-02-18T14:40:00Z") + text(3, "RAK") + text(5, "U2") + text(6, "8709")
        self.assertEqual(_decode_selected_segment(good).to_airport, "RAK")
        with self.assertRaises(ValueError):
            _decode_selected_segment(good + bytes([3 << 3, 7]))


if __name__ == "__main__":
    unittest.main()
