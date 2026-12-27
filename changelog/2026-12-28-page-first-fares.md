# v3.9.0 – Page-first fares, correct return prices and typed errors

Google now refuses almost every anonymous shopping-RPC request, so this release
reads fares from the results page and fixes what the page parser was missing.

## Fixed

- **The page parser skipped "Top departing flights".** It only read the "Other"
  group, so the lowest fare was often missing. `parse()` and `parse_js()` now
  read both.
- **Return prices used 1 adult in economy** whatever the query said, and ignored
  `max_stops`. `build_booking_tfs()` now encodes the real passengers, cabin and
  stop limit. For 1 adult in economy without a stop limit the output is
  byte-identical to 3.8.0.
- **The selected outbound flight could not be read** when its times end in `Z`,
  as they do for UK winter flights. `select_data` is now decoded as protobuf. If
  any flight in it cannot be read, or it is for another date, none of it is used.
- **One damaged value no longer spoils a page.** A broken airline entry costs
  only its own name, and a flight whose price is not a finite number is left out.
- `SearchSession` sends the real passenger counts to the shopping RPC.
- `get_flights("a text query")` works again. It failed on a missing method.

## Changed

- **`get_flights(..., shopping=...)` reads the page** for one-way and round
  trips. All sort orders and the "cheapest" ranking work there. Multi-city trips
  still use the RPC, because their page holds no flights. Pass
  `transport="rpc"` for the 3.8.0 behaviour.
- **`get_return_flights()` sends one request** and returns trip totals. If Google
  lists no returns for the chosen flight, it falls back to a one-way search, and
  `metadata.shopping.price_basis` is `"one_way"`. Pass `one_way_fallback=False`
  to get an empty list instead.
- **An unreadable page is an error, not "no flights".**

  | What happened | Result |
  |---|---|
  | No flights, unknown airport, or date not on sale | empty list, status `empty` |
  | Bot check | `ChallengeError`, status `challenged` |
  | HTTP 429 or 403 | `PageFetchError`, status `blocked` |
  | Any other HTTP error | `PageFetchError`, status `http_error` |
  | Google sent an error instead of flights | `PageFetchError`, status `rejected` |
  | New or missing page layout | `PageFormatError`, status `format_error` |
  | Shopping RPC refused the request | empty list, status `rejected`, no retries |

  All of them derive from `FastFlightsError` and carry `.diagnostics`.
  `PageFetchError` is still a `RuntimeError`; the others are still a `ValueError`.

## Added

- `transport=` on `get_flights()` and `get_return_flights()`: `auto`, `page` or `rpc`.
- `check_page_response(status_code, final_url, html)` for custom integrations.
- `ShoppingMetadata.price_basis` and `ShoppingMetadata.hidden_count`.
- `ResponseDiagnostics.error_code`: Google's own error code, when it sent one.
- `Query.tfu`, `Query.for_page()`, `ReturnQuery.for_page()` and `ReturnQuery.is_decodable`.

## Known limits

- The page lists the first batch of flights. `hidden_count` says how many more
  Google has. In every page checked, the lowest fare was in that first batch.
- `FlightQuery.airlines` is not applied to return flights.
