# v3.9.1 – Bot checks and fetch errors reach the caller everywhere

## Fixed

- **`SearchSession.results()` hid bot checks and fetch errors** behind
  `ValueError("Could not fetch exact shopping results…")` and went on to send
  more requests. It now raises the page's own error with its `.diagnostics`, and
  a bot check ends the session's requests at once. Only a `browser_provider` with
  `browser_fallback=True` is still asked.
- **`get_return_flights()` on a multi-city trip** did the same with the page of
  the chosen flights, and ignored `one_way_fallback=False`. Both are fixed.
- **`SearchSession` without `shopping`** now reads round-trip returns like
  `get_return_flights()`: trip totals, with `price_basis` set.
- **Returns to another airport of the same city** are kept. A trip from `LON` that
  goes out from Gatwick can come back to Stansted; those flights were replaced
  by one-way prices.
- `check_page_response()` accepts URL objects, such as those of `httpx`.
- A page whose data holds nothing but nulls is a `PageFormatError`, not "no
  flights". A price too large for a float costs only that flight.
- A `select_data` field with the wrong type makes the selection unreadable
  instead of being skipped.

## Note on 3.9.0

`ReturnQuery.url()` and `params()` leave the selection out when `select_data`
cannot be read. Before 3.9.0 they put the raw value into the URL.
