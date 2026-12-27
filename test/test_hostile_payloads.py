"""Layout changes must surface as PageFormatError, never as a crash or "no flights"."""
import copy
import random
import unittest

from _pages import empty_payload, html_for, payload
from fast_flights import PageFormatError
from fast_flights.parser import parse


class HostilePayloadTest(unittest.TestCase):
    def test_groups_of_the_wrong_type(self):
        for bad in ({"0": []}, "flights", 7, True, [7], ["flights"], [{"a": 1}], [[7]], [["x"]], [[None]]):
            data = payload("rt_eco")
            data[2] = None
            data[3] = bad
            with self.subTest(repr(bad)):
                with self.assertRaises(PageFormatError):
                    parse(html_for(data))
            # The other group is still readable, so its fares are still useful.
            data = payload("rt_eco")
            data[2] = bad
            self.assertEqual(len(parse(html_for(data))), 4)

    def test_broken_airline_names_do_not_hide_fares(self):
        for bad in (None, 7, [None, 7], [None, [[["a"]], [["b", "c", "d"]]]], [None, [[["*A"]], []]]):
            data = payload("rt_eco")
            data[7] = bad
            self.assertEqual(len(parse(html_for(data))), 8)

    def test_one_broken_entry_does_not_hide_the_others(self):
        for bad in (None, 7, [], {}, [None] * 9, "x"):
            data = payload("rt_eco")
            data[2][0][1] = bad
            self.assertEqual(len(parse(html_for(data))), 7)

    def test_unhashable_values_inside_an_entry(self):
        data = payload("rt_eco")
        data[2][0][0][0][2][0][3] = ["LGW"]
        self.assertGreaterEqual(len(parse(html_for(data))), 7)

    def test_cheapest_price_must_be_a_number(self):
        for bad in ("44", [44], None, True, {"a": 1}):
            data = payload("rt_eco")
            data[25] = [[None, bad]]
            self.assertIsNone(parse(html_for(data)).metadata.shopping.cheapest_price)

    def test_one_broken_airline_costs_only_its_own_name(self):
        for bad in ([["U2"], "easyJet"], ["U2", {"a": 1}], ["U2", None], ["U2"], ["U2", "easyJet", 1], None, 7, "U2"):
            data = payload("rt_eco")
            airlines = data[7][1][1]
            total = len(airlines)
            airlines[0] = bad
            with self.subTest(repr(bad)):
                result = parse(html_for(data))
                self.assertEqual(len(result), 8)
                self.assertEqual(len(result.metadata.airlines), total - 1)
                for airline in result.metadata.airlines:
                    self.assertIsInstance(airline.code, str)
                    self.assertIsInstance(airline.name, str)

    def test_an_entry_with_an_impossible_price_is_left_out(self):
        for bad in ("44", [44], True, {"a": 1}, float("1e999")):
            data = payload("rt_eco")
            data[2][0][0][1][0][1] = bad
            page = html_for(data).replace("Infinity", "1e999")
            with self.subTest(repr(bad)):
                result = parse(page)
                self.assertEqual(len(result), 7)
                self.assertTrue(all(type(flight.price) in (int, float) for flight in result))

    def test_no_readable_price_at_all_is_a_layout_change(self):
        data = payload("rt_eco")
        for group in (data[2][0], data[3][0]):
            for entry in group:
                entry[1][0][1] = {"amount": 44}
        with self.assertRaises(PageFormatError):
            parse(html_for(data))

    def test_an_infinite_cheapest_price_is_ignored(self):
        data = payload("rt_eco")
        data[25] = [[None, float("inf")]]
        page = html_for(data).replace("Infinity", "1e999")
        self.assertIsNone(parse(page).metadata.shopping.cheapest_price)

    def test_values_that_json_does_not_have(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            data = payload("rt_eco")
            data[2][0][0][0][2][0][11] = bad
            with self.assertRaises(PageFormatError):
                parse(html_for(data))

    def test_random_damage_never_crashes(self):
        rng = random.Random(28)
        junk = (None, 0, -1, "", "x", [], {}, [[]], True, 1.5, [None] * 40)
        base = payload("rt_eco")
        for _ in range(1500):
            data = copy.deepcopy(base)
            for _ in range(rng.randint(1, 4)):
                node = data
                for _ in range(rng.randint(1, 9)):
                    if not isinstance(node, list) or not node:
                        break
                    index = rng.randrange(len(node))
                    if isinstance(node[index], list) and node[index] and rng.random() < 0.8:
                        node = node[index]
                    else:
                        node[index] = copy.deepcopy(rng.choice(junk))
                        break
            try:
                parse(html_for(data))
            except PageFormatError:
                pass


class ImpossiblePageTest(unittest.TestCase):
    def test_a_price_too_large_for_a_float_costs_one_flight(self):
        data = payload("rt_eco")
        before = len(parse(html_for(data)))
        data[3][0][0][1][0][1] = 10**400
        self.assertEqual(len(parse(html_for(data))), before - 1)

    def test_a_page_of_nothing_but_nulls_is_not_an_empty_result(self):
        with self.assertRaisesRegex(PageFormatError, r"list of 4 \(null, null, null, null\)"):
            parse(html_for([None] * 4))
        self.assertEqual(len(parse(html_for(empty_payload()))), 0)


if __name__ == "__main__":
    unittest.main()
