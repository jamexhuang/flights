import json
import unittest
from unittest.mock import MagicMock, patch

from _pages import PageServer, empty_payload, error_page, html_for, page, payload
from fast_flights import (
    ChallengeError,
    FastFlightsError,
    FlightQuery,
    PageFetchError,
    PageFormatError,
    SelectionDecodeError,
    check_page_response,
    create_query,
    get_flights,
)
from fast_flights.shopping import fetch_shopping_results

URL = "https://www.google.com/travel/flights?tfs=x"
# Captured 28 Dec 2026; session values replaced.
REJECTED = (
    ")]}'\n\n270\n"
    '[["wrb.fr",null,null,null,null,[13,null,[["type.googleapis.com/travel.frontend.flights.ErrorResponse",'
    '[[null,[[1,2,3],null,null,null,null,[[0]]],0,"SESSION","TOKEN"],0]]]]]]\n55\n'
    '[["di",34],["af.httprm",33,"-1",7]]\n25\n[["e",4,null,null,363]]'
)

# Captured 28 Dec 2026: the same refusal without details, for one-way and multi-city.
REJECTED_SHORT = (
    ")]}'\n\n59\n"
    '[["wrb.fr",null,null,null,null,[13]]]\n55\n'
    '[["di",21],["af.httprm",20,"-1",7]]\n25\n[["e",4,null,null,150]]'
)


def _query():
    return create_query(
        flights=[FlightQuery(date="2027-02-18", from_airport="LGW", to_airport="RAK")], trip="one-way"
    )


def _client(status=200, url=URL, text=""):
    client = MagicMock()
    client.get.return_value = MagicMock(status_code=status, url=url, text=text)
    client.post.return_value = MagicMock(status_code=status, url=url, text=text)
    return client


def _get(**response):
    with patch("fast_flights.fetcher._build_default_client", return_value=_client(**response)):
        return get_flights(_query())


class PageOutcomeTest(unittest.TestCase):
    def test_flights(self):
        result = _get(text=page("rt_eco"))
        self.assertEqual((result.diagnostics.status, result.diagnostics.http_status), ("ok", 200))
        self.assertIsNotNone(result.diagnostics.elapsed_ms)

    def test_no_flights_is_not_an_error(self):
        result = _get(text=html_for(empty_payload()))
        self.assertEqual((len(result), result.diagnostics.status), (0, "empty"))

    def test_bot_check(self):
        cases = [
            (200, "https://www.google.com/sgsync?continue=https://www.google.com/travel/flights"),
            (200, "https://consent.google.com/sgsync/redirect"),
            (429, "https://www.google.com/sorry/index?continue=x"),
        ]
        for status, url in cases:
            with self.subTest(url):
                with self.assertRaises(ChallengeError) as caught:
                    _get(status=status, url=url, text="<html><title>Sorry</title></html>")
                diagnostics = caught.exception.diagnostics
                self.assertEqual((diagnostics.status, diagnostics.http_status), ("challenged", status))
                self.assertIsNotNone(diagnostics.elapsed_ms)
                self.assertNotIn("HTTP 429", str(caught.exception))

    def test_a_query_that_mentions_the_bot_check_is_not_one(self):
        result = _get(url=URL + "&continue=/sorry/index", text=page("rt_eco"))
        self.assertEqual(result.diagnostics.status, "ok")

    def test_rate_limit(self):
        for status in (429, 403):
            with self.assertRaisesRegex(PageFetchError, f"HTTP {status}") as caught:
                _get(status=status)
            self.assertEqual(caught.exception.diagnostics.status, "blocked")

    def test_other_http_errors(self):
        for status in (400, 404, 500, 503, 204, 302):
            with self.assertRaisesRegex(PageFetchError, f"HTTP {status}") as caught:
                _get(status=status)
            self.assertEqual(caught.exception.diagnostics.status, "http_error")

    def test_layout_changes(self):
        broken_entries = payload("rt_eco")
        for group in (2, 3):
            for entry in broken_entries[group][0]:
                entry[0] = {"moved": entry[0]}
        cases = {
            "no data": "<html><title>Google Flights</title></html>",
            "empty body": "",
            "cut off": page("rt_eco")[:900],
            "not json": '<script class="ds:1">data:[[[, sideChannel</script>',
            "no data marker": '<script class="ds:1">nothing()</script>',
            "not a list": html_for({"a": 1}),
            "short list": html_for([1, 2]),
            "no entry understood": html_for(broken_entries),
        }
        for name, text in cases.items():
            with self.subTest(name):
                with self.assertRaises(PageFormatError) as caught:
                    _get(text=text)
                self.assertIsNotNone(caught.exception.diagnostics)

    def test_unknown_airports_have_no_flights(self):
        # Google answers "data:[]" for airports it does not know.
        result = _get(text=html_for([]))
        self.assertEqual((len(result), result.diagnostics.status), (0, "empty"))
        self.assertIsNone(result.metadata.shopping.cheapest_price)

    def test_dates_that_are_not_on_sale_have_no_flights(self):
        result = _get(text=error_page(3))
        self.assertEqual((len(result), result.diagnostics.status), (0, "empty"))
        self.assertEqual(result.diagnostics.error_code, 3)

    def test_other_error_codes_are_not_reported_as_no_flights(self):
        for code in (13, 7, 14, 8):
            with self.assertRaisesRegex(PageFetchError, f"error {code}") as caught:
                _get(text=error_page(code))
            diagnostics = caught.exception.diagnostics
            self.assertEqual((diagnostics.status, diagnostics.error_code), ("rejected", code))

    def test_a_page_can_be_refused_without_details_too(self):
        with self.assertRaisesRegex(PageFetchError, "error 13") as caught:
            _get(text=html_for([13]))
        self.assertEqual(caught.exception.diagnostics.status, "rejected")
        result = _get(text=html_for([3]))
        self.assertEqual((len(result), result.diagnostics.status), (0, "empty"))
        for value in ([7], [13, None], [13.0]):
            with self.assertRaises(PageFormatError):
                _get(text=html_for(value))

    def test_flights_without_a_fare_are_not_a_layout_change(self):
        data = payload("rt_eco")
        for group in (2, 3):
            for entry in data[group][0]:
                entry[1] = [[], entry[1][1]]
        result = _get(text=html_for(data))
        self.assertEqual((len(result), result.diagnostics.status), (0, "empty"))

    def test_message_is_short(self):
        text = "<html><title>" + "T" * 5000 + "</title>" + "SECRET-BODY" * 100 + "</html>"
        for kwargs in ({}, {"status": 500}, {"url": "https://www.google.com/sorry/index"}):
            with self.assertRaises(FastFlightsError) as caught:
                _get(text=text, **kwargs)
            self.assertNotIn("SECRET-BODY", str(caught.exception))
            self.assertLessEqual(str(caught.exception).count("T" * 80), 1)
            self.assertLess(len(str(caught.exception)), 400)


class CompatibilityTest(unittest.TestCase):
    def test_existing_handlers_still_catch(self):
        for error, builtin in (
            (ChallengeError, ValueError),
            (PageFormatError, ValueError),
            (SelectionDecodeError, ValueError),
            (PageFetchError, RuntimeError),
        ):
            self.assertTrue(issubclass(error, FastFlightsError))
            self.assertTrue(issubclass(error, builtin))
            self.assertIsNone(error("x").diagnostics)

    def test_custom_integrations_share_the_check(self):
        self.assertIsNone(check_page_response(200, URL, page("rt_eco")))
        self.assertIsNone(check_page_response(200, None, ""))
        with self.assertRaises(ChallengeError):
            check_page_response(200, "https://www.google.com/sgsync", "")
        with self.assertRaises(PageFormatError):
            get_flights(_query(), integration=PageServer("<html><title>Before you continue</title></html>"))


class RpcOutcomeTest(unittest.TestCase):
    def _call(self, *texts, **kwargs):
        client = _client()
        client.post.side_effect = [MagicMock(status_code=200, text=t) for t in texts]
        with patch("time.sleep"):
            *_, flights = fetch_shopping_results(client, _query()._flights, [], **kwargs)
        return client, flights

    def test_rejection_is_reported_and_not_retried(self):
        client, flights = self._call(REJECTED, REJECTED, REJECTED, REJECTED)
        self.assertEqual(client.post.call_count, 1)
        self.assertEqual((len(flights), flights.diagnostics.status), (0, "rejected"))
        self.assertEqual((flights.diagnostics.http_status, flights.diagnostics.attempts), (200, 1))
        self.assertEqual(flights.diagnostics.error_code, 13)

    def test_dates_that_are_not_on_sale_are_not_retried(self):
        client, flights = self._call(REJECTED.replace("[13,", "[3,"))
        self.assertEqual((client.post.call_count, flights.diagnostics.status), (1, "empty"))
        self.assertEqual(flights.diagnostics.error_code, 3)

    def test_a_refusal_without_details_is_not_retried(self):
        client, flights = self._call(*[REJECTED_SHORT] * 4)
        self.assertEqual((client.post.call_count, flights.diagnostics.status), (1, "rejected"))
        self.assertEqual((flights.diagnostics.error_code, flights.diagnostics.attempts), (13, 1))

        client, flights = self._call(*[REJECTED_SHORT.replace("[13]", "[3]")] * 4)
        self.assertEqual((client.post.call_count, flights.diagnostics.status), (1, "empty"))

    def test_a_multi_city_refusal_reaches_the_caller(self):
        query = create_query(
            flights=[
                FlightQuery(date="2027-02-18", from_airport="LGW", to_airport="BCN"),
                FlightQuery(date="2027-02-23", from_airport="BCN", to_airport="LGW"),
            ],
            trip="multi-city",
        )
        client = _client(text=REJECTED_SHORT)
        with patch("fast_flights.fetcher._build_default_client", return_value=client), patch("time.sleep"):
            result = get_flights(query)
        self.assertEqual((len(result), result.diagnostics.status), (0, "rejected"))
        self.assertEqual(client.post.call_count, 1)

    def test_other_short_answers_are_still_retried(self):
        for value in ("[7]", "[13,null]", "[[13]]", '["13"]', "[13.0]", "[true]", "[]", "13", "null"):
            text = REJECTED_SHORT.replace("[13]", value)
            client, flights = self._call(text, text, max_retries=1)
            self.assertEqual((client.post.call_count, flights.diagnostics.status), (2, "empty"), value)

    def test_other_empty_answers_are_still_retried(self):
        for text in (")]}'\n\n5\n[[\"wrb.fr\"]]\n", "", REJECTED.replace("[13,", "[7,").replace("ErrorResponse", "Other")):
            client, flights = self._call(text, text, max_retries=1)
            self.assertEqual((client.post.call_count, flights.diagnostics.status), (2, "empty"))

    def test_flights_that_mention_the_error_type_are_kept(self):
        body = json.dumps([["wrb.fr", None, json.dumps(payload("rt_price")).replace("easyJet", "x.ErrorResponse")]])
        client, flights = self._call(")]}'\n\n1\n" + body)
        self.assertEqual((len(flights), flights.diagnostics.status), (6, "ok"))


if __name__ == "__main__":
    unittest.main()
