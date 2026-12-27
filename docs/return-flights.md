# Return Flights

`get_return_flights()` is the second step of a round-trip search.

## Supported flow

1. Query outbound options with `get_flights()`
2. Choose one outbound option
3. Build a `ReturnQuery` with `select_flight()`
4. Fetch return options with `get_return_flights()`

```python
from fast_flights import (
    FlightQuery,
    Passengers,
    create_query,
    get_flights,
    get_return_flights,
    select_flight,
)

query = create_query(
    flights=[
        FlightQuery(date="2026-03-31", from_airport="TPE", to_airport="NRT"),
        FlightQuery(date="2026-04-05", from_airport="NRT", to_airport="TPE"),
    ],
    trip="round-trip",
    seat="economy",
    passengers=Passengers(adults=1),
    currency="USD",
)

outbound = get_flights(query)
return_query = select_flight(query, outbound[0])
returning = get_return_flights(return_query)
```

## API pieces

### `select_flight(query, flight) -> ReturnQuery`

- `query`: the original round-trip `Query`
- `flight`: one outbound `Flights` result with a `select_token`

Raises `ValueError` if the chosen result has no `select_token`.

### `get_return_flights(q, /, *, proxy=None, integration=None, shopping=None, transport="auto", one_way_fallback=True) -> MetaList`

- `q`: a `ReturnQuery`
- `proxy`: optional proxy string
- `integration`: optional custom `Integration`
- `shopping`: optional `ShoppingOptions` for the ranking and sort order
- `transport`: `auto` and `page` read the return page; `rpc` calls the shopping RPC
- `one_way_fallback`: what to do if Google lists no returns for the chosen flight

Returns the same parsed `Flights` model as `get_flights()`.

One request is sent, for the chosen flights with the query's passengers, cabin and stop limit. `Flights.price` is the total for the whole trip, and `metadata.shopping.price_basis` is `"trip_total"`.

| Situation | `one_way_fallback=True` | `one_way_fallback=False` |
|---|---|---|
| Google lists no returns for the chosen flight, for example because it sold out | one-way search, `price_basis="one_way"` | empty list |
| The chosen flight cannot be read from `select_data` | one-way search, `price_basis="one_way"` | `SelectionDecodeError` |
| Bot check, HTTP error or new page layout | the error is raised | the error is raised |

A one-way price covers the return leg only. Do not show it as the trip total.

`FlightQuery.airlines` is not applied to return flights.

## Experimental browser parity

If you need an additional browser-assisted fallback for later legs, use `SearchSession` with `browser_fallback=True` and a `browser_provider`:

```python
from fast_flights import (
    PlaywrightBrowserProvider,
    SearchSession,
)

session = SearchSession(
    query,
    mode="rpc-first",
    browser_fallback=True,
    browser_provider=PlaywrightBrowserProvider(),
)

outbound = session.results()
session = session.select(outbound[0])
returning = session.results()
```

That browser path is experimental. It captures the real browser `GetShoppingResults` response for the next leg and parses that response directly.

## Search state vs booking state

`select_flight()` and the selected-page flow expose Google's search-state `tfs` for the next leg.

If you need the final selected-itinerary payload for a Google Flights booking URL, use `build_booking_tfs()` / `build_booking_url()` or `SearchSession.final_booking_tfs` / `SearchSession.booking_url()` after all legs are selected.

## Integrations

Round-trip return searches work with integrations:

```python
from fast_flights.integrations import BrightData

integration = BrightData(api_key="...")
outbound = get_flights(query, integration=integration)
return_query = select_flight(query, outbound[0])
returning = get_return_flights(return_query, integration=integration)
```

Custom integrations are used for every page, including the one-way fallback.

## Boundary with multi-city

`get_return_flights()` is a round-trip API.

Although the first leg of a `trip="multi-city"` query may expose a `select_token`, Google's HTML response for later multi-city legs does not provide the data required for this round-trip return-flight workflow. For multi-city itineraries, use the flows documented in [Multi-city](multicity.md) instead.

## One-way behavior

For `trip="one-way"`, results do not carry usable return-flight tokens. Calling `select_flight()` on such a result raises `ValueError`.
