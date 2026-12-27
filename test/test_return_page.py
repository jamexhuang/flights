import copy
import unittest
from unittest.mock import patch

from _pages import PageServer, empty_payload, error_page, html_for, page, payload
from _select_data import SELECT_DATA
from fast_flights import (
    ChallengeError,
    FlightQuery,
    PageFetchError,
    PageFormatError,
    Passengers,
    SelectionDecodeError,
    ShoppingOptions,
    create_query,
    get_return_flights,
    select_flight,
)
from fast_flights.model import CarbonEmission, Flights
from fast_flights.querying import SelectedSegment, build_booking_tfs


def _selected(select_data=SELECT_DATA["direct"], *, seat="economy", adults=1, children=0, max_stops=None, frm="LGW"):
    query = create_query(
        flights=[
            FlightQuery(date="2027-02-18", from_airport=frm, to_airport="RAK"),
            FlightQuery(date="2027-03-03", from_airport="RAK", to_airport=frm),
        ],
        trip="round-trip", seat=seat, max_stops=max_stops,
        passengers=Passengers(adults=adults, children=children),
        language="en", currency="GBP",
    )
    flight = Flights(
        type="", price=0, airlines=[], flights=[],
        carbon=CarbonEmission(typical_on_route=0, emission=0),
        select_token="token", select_data=select_data,
    )
    return select_flight(query, flight)


def _reversed_page(name="rt_eco") -> str:
    """The same flights flown RAK to LGW, as a return page would list them."""
    data = copy.deepcopy(payload(name))
    for group in (2, 3):
        for entry in (data[group] or [[]])[0]:
            segments = entry[0][2]
            for s in segments:
                s[3], s[6], s[4], s[5] = s[6], s[3], s[5], s[4]
            segments.reverse()
    return html_for(data)


class ReturnPageTest(unittest.TestCase):
    def setUp(self):
        rpc = patch("fast_flights.fetcher.fetch_shopping_results", side_effect=AssertionError("RPC used"))
        rpc.start()
        self.addCleanup(rpc.stop)
        client = patch("fast_flights.fetcher._build_default_client", side_effect=AssertionError("direct client used"))
        client.start()
        self.addCleanup(client.stop)

    def test_one_request_gives_the_trip_total(self):
        server = PageServer(_reversed_page())
        q = _selected()
        result = get_return_flights(q, integration=server)
        self.assertEqual(len(server.params), 1)
        self.assertEqual(server.params[0]["tfs"], build_booking_tfs(q.base, q.selected_legs))
        self.assertNotIn("tfu", server.params[0])
        self.assertEqual(min(f.price for f in result), 44)
        self.assertEqual(result.metadata.shopping.price_basis, "trip_total")
        self.assertEqual(result.metadata.shopping.source, "page")
        self.assertEqual((result.diagnostics.status, result.diagnostics.http_status), ("ok", 200))

    def test_sort_is_applied_and_selection_token_is_not_sent(self):
        options = ShoppingOptions(ranking_mode="cheapest", result_sort="price")
        server = PageServer(_reversed_page())
        q = _selected()
        get_return_flights(q, integration=server, shopping=options)
        self.assertEqual(server.params[0]["tfu"], options.tfu())
        self.assertIn("tfu=", q.url())
        self.assertNotEqual(q.tfu, options.tfu())

    def test_no_match_falls_back_to_a_labelled_one_way(self):
        # An empty page and a page that ignored the selection mean the same thing.
        for first in (html_for(empty_payload()), page("rt_eco")):
            server = PageServer(first, _reversed_page())
            result = get_return_flights(_selected(seat="business", adults=2, max_stops=0), integration=server)
            self.assertEqual(len(server.params), 2)
            self.assertEqual(result.metadata.shopping.price_basis, "one_way")
            fallback = server.queries[1]
            self.assertEqual((fallback._flights[0].from_airport, fallback._flights[0].max_stops), ("RAK", 0))
            self.assertEqual((len(fallback.passengers), fallback.seat), (2, 3))

    def test_no_match_without_fallback_is_empty(self):
        for first in (html_for(empty_payload()), page("rt_eco")):
            server = PageServer(first)
            result = get_return_flights(_selected(), integration=server, one_way_fallback=False)
            self.assertEqual((len(result), len(server.params)), (0, 1))
            self.assertEqual(result.diagnostics.status, "empty")

    def test_undecodable_selection(self):
        q = _selected('["opaque"]')
        server = PageServer()
        with self.assertRaises(SelectionDecodeError):
            get_return_flights(q, integration=server, one_way_fallback=False)
        self.assertEqual(server.params, [])

        server = PageServer(_reversed_page())
        result = get_return_flights(q, integration=server)
        self.assertEqual(len(server.params), 1)
        self.assertEqual(result.metadata.shopping.price_basis, "one_way")

    def test_upstream_errors_never_become_one_way_prices(self):
        for error in (ChallengeError("x"), PageFetchError("HTTP 429"), TimeoutError("slow")):
            server = PageServer(error)
            with self.assertRaises(type(error)):
                get_return_flights(_selected(), integration=server)
            self.assertEqual(len(server.params), 1)
        with self.assertRaises(PageFormatError):
            get_return_flights(_selected(), integration=PageServer("<html><title>?</title></html>"))
        with self.assertRaises(PageFetchError):
            get_return_flights(_selected(), integration=PageServer(error_page(13)))

    def test_city_code_accepts_the_airport_actually_selected(self):
        result = get_return_flights(_selected(frm="LON"), integration=PageServer(_reversed_page()))
        self.assertEqual(result.metadata.shopping.price_basis, "trip_total")

    def test_city_code_still_spots_a_page_that_ignored_the_selection(self):
        server = PageServer(page("rt_eco"))
        result = get_return_flights(_selected(frm="LON"), integration=server, one_way_fallback=False)
        self.assertEqual(len(result), 0)


class ReturnQueryForPageTest(unittest.TestCase):
    def test_copy_drops_the_selection_token(self):
        q = _selected()
        original = q.tfu
        copy_ = q.for_page(None)
        self.assertNotIn("tfu", copy_.params())
        self.assertNotIn("tfu", copy_.url())
        self.assertNotIn("tfu", q.for_page(ShoppingOptions()).params())
        self.assertEqual(q.tfu, original)
        self.assertEqual(copy_.selected_legs, ((SelectedSegment("LGW", "2027-02-18", "RAK", "U2", "8709"),),))


if __name__ == "__main__":
    unittest.main()
