import copy
import unittest
from unittest.mock import patch

from _pages import PageServer, empty_payload, html_for, page, payload
from fast_flights import FlightQuery, Passengers, ShoppingOptions, create_query, get_flights
from fast_flights.parser import MetaList, parse, parse_payload


def _query(trip="round-trip", **kwargs):
    flights = [FlightQuery(date="2027-02-18", from_airport="LGW", to_airport="RAK")]
    if trip != "one-way":
        flights.append(FlightQuery(date="2027-03-03", from_airport="RAK", to_airport="LGW"))
    return create_query(
        flights=flights,
        trip=trip,
        passengers=Passengers(adults=1),
        language="en",
        currency="GBP",
        **kwargs,
    )


class PageParsingTest(unittest.TestCase):
    def test_reads_top_and_other_flights(self):
        result = parse(page("rt_eco"))
        self.assertEqual(min(f.price for f in result), 44)
        self.assertEqual(len(result), 8)
        self.assertEqual([g.key for g in result.metadata.shopping.groups], ["top", "other"])

    def test_cheapest_fare_can_sit_in_the_other_group(self):
        result = parse(page("rt_biz"))
        cheapest = min(result, key=lambda f: f.price)
        self.assertEqual((cheapest.price, cheapest.group_key), (446, "other"))
        self.assertEqual(result.metadata.shopping.cheapest_price, 446)

    def test_only_top_group(self):
        data = payload("rt_eco")
        data[3] = None
        self.assertEqual(len(parse(html_for(data))), 4)

    def test_only_other_group(self):
        data = payload("rt_eco")
        data[2] = None
        self.assertEqual(len(parse(html_for(data))), 4)

    def test_same_flight_in_both_groups_is_listed_once(self):
        data = payload("rt_eco")
        data[3][0].append(copy.deepcopy(data[2][0][0]))
        self.assertEqual(len(parse(html_for(data))), 8)

    def test_both_groups_empty_is_an_empty_result(self):
        for data in (empty_payload(), self._emptied_lists()):
            self.assertEqual(len(parse(html_for(data))), 0)

    @staticmethod
    def _emptied_lists():
        data = payload("rt_eco")
        data[2] = [[], None, 0, 0, [1]]
        data[3] = [[], 0, 0, 0, [1]]
        return data

    def test_hidden_count(self):
        self.assertEqual(parse(page("rt_biz")).metadata.shopping.hidden_count, 3)
        for bad in (None, "3", True, 1.5):
            data = payload("rt_biz")
            data[3][1] = bad
            self.assertIsNone(parse(html_for(data)).metadata.shopping.hidden_count)
        data = payload("rt_biz")
        data[3] = [data[3][0]]
        self.assertIsNone(parse(html_for(data)).metadata.shopping.hidden_count)

    def test_parse_payload_default_is_unchanged(self):
        self.assertEqual(len(parse_payload(payload("rt_eco"))), 4)


class TransportTest(unittest.TestCase):
    def setUp(self):
        rpc = patch("fast_flights.fetcher.fetch_shopping_results")
        self.rpc = rpc.start()
        self.rpc.return_value = ([], None, "", MetaList())
        self.addCleanup(rpc.stop)

    def test_shopping_sort_is_read_from_the_page(self):
        for ranking in ("best", "cheapest"):
            for sort in ("top_flights", "price", "departure_time", "arrival_time", "duration", "emissions"):
                with self.subTest(ranking=ranking, sort=sort):
                    options = ShoppingOptions(ranking_mode=ranking, result_sort=sort)
                    server = PageServer(page("rt_price"))
                    result = get_flights(_query(), integration=server, shopping=options)
                    self.assertEqual(len(server.params), 1)
                    if (ranking, sort) == ("best", "top_flights"):
                        self.assertNotIn("tfu", server.params[0])
                        self.assertNotIn("tfu=", server.queries[0].url())
                    else:
                        self.assertEqual(server.params[0]["tfu"], options.tfu())
                        self.assertIn("&tfu=" + options.tfu(), server.queries[0].url())
                    self.assertEqual(result.metadata.shopping.result_sort, sort)
        self.rpc.assert_not_called()

    def test_metadata_reports_source_basis_and_ranking(self):
        cases = {"rt_eco": "best", "rt_price": "best", "rt_cheapest": "cheapest"}
        for name, ranking in cases.items():
            result = get_flights(_query(), integration=PageServer(page(name)))
            shopping = result.metadata.shopping
            self.assertEqual(
                (shopping.source, shopping.price_basis, shopping.ranking_mode, shopping.result_sort),
                ("page", "trip_total", ranking, "top_flights"),
            )

    def test_one_way_is_a_trip_total(self):
        result = get_flights(_query("one-way"), integration=PageServer(page("rt_eco")))
        self.assertEqual(result.metadata.shopping.price_basis, "trip_total")

    def test_caller_query_is_not_modified(self):
        query = _query()
        get_flights(query, integration=PageServer(page("rt_price")), shopping=ShoppingOptions(result_sort="price"))
        self.assertEqual(query.tfu, "")
        self.assertNotIn("tfu", query.params())

    def test_multi_city_uses_the_rpc(self):
        get_flights(_query("multi-city"))
        self.rpc.assert_called_once()

    def test_multi_city_page_is_rejected(self):
        server = PageServer()
        with self.assertRaisesRegex(ValueError, "multi-city"):
            get_flights(_query("multi-city"), integration=server, transport="page")
        self.assertEqual(server.params, [])

    def test_rpc_transport_keeps_the_old_path(self):
        server = PageServer()
        get_flights(_query(), integration=server, shopping=ShoppingOptions(), transport="rpc")
        self.rpc.assert_called_once()
        self.assertEqual(server.params, [])

    def test_empty_rpc_does_not_switch_to_the_page(self):
        server = PageServer()
        self.assertEqual(len(get_flights(_query(), integration=server, transport="rpc")), 0)
        self.assertEqual(server.params, [])

    def test_unknown_transport(self):
        with self.assertRaisesRegex(ValueError, "transport"):
            get_flights(_query(), transport="html")

    def test_text_query_goes_to_the_page(self):
        server = PageServer(page("rt_eco"))
        result = get_flights("Flights from LGW to RAK on 2027-02-18", integration=server)
        self.assertEqual(server.params, [{"q": "Flights from LGW to RAK on 2027-02-18"}])
        self.assertEqual(min(f.price for f in result), 44)

    def test_text_query_cannot_be_sorted_or_sent_to_the_rpc(self):
        for kwargs in ({"shopping": ShoppingOptions(result_sort="price")}, {"transport": "rpc"}):
            with self.assertRaises(ValueError):
                get_flights("Flights from LGW to RAK", integration=PageServer(), **kwargs)


if __name__ == "__main__":
    unittest.main()
