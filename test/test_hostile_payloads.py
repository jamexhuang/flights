"""Layout changes must surface as PageFormatError, never as a crash or "no flights"."""
import copy
import random
import unittest

from _pages import html_for, payload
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


if __name__ == "__main__":
    unittest.main()
