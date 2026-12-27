import json
import math
from typing import TYPE_CHECKING

from selectolax.lexbor import LexborHTMLParser

from .errors import INVALID_SEARCH, PageFetchError, PageFormatError, _with_title, google_error_code
from .model import (
    Airline,
    Airport,
    Alliance,
    CarbonEmission,
    Flights,
    JsMetadata,
    ResponseDiagnostics,
    ShoppingGroup,
    ShoppingMetadata,
    SimpleDatetime,
    SingleFlight,
)
from .shopping_options import SHOPPING_ID_TO_RANKING

if TYPE_CHECKING:
    from .shopping_options import ShoppingOptions


class MetaList(list[Flights]):
    """Searched flights list, with metadata attached."""

    metadata: JsMetadata
    diagnostics: "ResponseDiagnostics | None" = None


def _code_name_pairs(payload: list, index: int) -> list[tuple[str, str]]:
    try:
        pairs = payload[7][1][index]
    except (IndexError, TypeError, KeyError):
        return []
    if not isinstance(pairs, list):
        return []
    return [
        (pair[0], pair[1])
        for pair in pairs
        if isinstance(pair, list) and len(pair) == 2 and all(isinstance(text, str) for text in pair)
    ]


def _is_amount(value) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _parse_metadata(payload: list) -> tuple[JsMetadata, dict[str, str]]:
    alliances = [Alliance(code=code, name=name) for code, name in _code_name_pairs(payload, 0)]
    airlines = [Airline(code=code, name=name) for code, name in _code_name_pairs(payload, 1)]

    meta = JsMetadata(alliances=alliances, airlines=airlines)
    airline_name_to_code: dict[str, str] = {}
    for airline in airlines:
        if airline.name and airline.code:
            airline_name_to_code[airline.name] = airline.code

    return meta, airline_name_to_code


def _flight_entry_signature(entry: list) -> tuple | None:
    try:
        flight = entry[0]
        price = entry[1][0][1]
        select_token = None
        if entry[1] and len(entry[1]) > 1 and isinstance(entry[1][1], str):
            select_token = entry[1][1]

        segments = []
        for single_flight in flight[2]:
            airline_code = ""
            flight_number = ""
            try:
                if isinstance(single_flight[22], list):
                    if isinstance(single_flight[22][0], str):
                        airline_code = single_flight[22][0]
                    if isinstance(single_flight[22][1], str):
                        flight_number = single_flight[22][1]
            except (IndexError, TypeError):
                pass

            segments.append(
                (
                    single_flight[3],
                    single_flight[6],
                    tuple(single_flight[20]),
                    tuple(single_flight[21]),
                    tuple(single_flight[8]),
                    tuple(single_flight[10]),
                    airline_code,
                    flight_number,
                )
            )

        signature = (
            select_token,
            price,
            tuple(flight[1]) if isinstance(flight[1], list) else (),
            tuple(segments),
        )
        hash(signature)  # raises TypeError if a value has an unexpected type
        return signature
    except (IndexError, TypeError, KeyError):
        return None


def _parse_flight_entry(entry: list, airline_name_to_code: dict[str, str]) -> Flights | None:
    try:
        flight = entry[0]
        price = entry[1][0][1]
        if price is not None and not _is_amount(price):
            return None

        select_token = None
        select_data = None
        try:
            if entry[1] and len(entry[1]) > 1 and isinstance(entry[1][1], str):
                select_token = entry[1][1]
        except (IndexError, TypeError):
            pass
        try:
            if len(entry) > 8 and isinstance(entry[8], str):
                select_data = entry[8]
        except (IndexError, TypeError):
            pass

        typ = flight[0]
        airlines = flight[1]

        resolved_code = ""
        if isinstance(airlines, list):
            for name in airlines:
                code = airline_name_to_code.get(name, "")
                if code:
                    resolved_code = code
                    break

        sg_flights = []
        for single_flight in flight[2]:
            from_airport = Airport(code=single_flight[3], name=single_flight[4])
            to_airport = Airport(code=single_flight[6], name=single_flight[5])
            departure_time = single_flight[8]
            departure_date = single_flight[20]
            departure = SimpleDatetime(date=departure_date, time=departure_time)

            arrival_time = single_flight[10]
            arrival_date = single_flight[21]
            arrival = SimpleDatetime(date=arrival_date, time=arrival_time)

            plane_type = single_flight[17]
            duration = single_flight[11]
            segment_airline_code = resolved_code
            flight_number = ""
            try:
                if isinstance(single_flight[22], list):
                    if isinstance(single_flight[22][0], str):
                        segment_airline_code = single_flight[22][0]
                    if isinstance(single_flight[22][1], str):
                        flight_number = single_flight[22][1]
            except (IndexError, TypeError):
                pass

            sg_flights.append(
                SingleFlight(
                    from_airport=from_airport,
                    to_airport=to_airport,
                    departure=departure,
                    arrival=arrival,
                    duration=duration,
                    plane_type=plane_type,
                    airline_code=segment_airline_code,
                    flight_number=flight_number,
                )
            )

        extras = flight[22]
        carbon_emission = extras[7]
        typical_carbon_emission = extras[8]

        return Flights(
            type=typ,
            price=price,
            airlines=airlines,
            flights=sg_flights,
            carbon=CarbonEmission(
                typical_on_route=typical_carbon_emission, emission=carbon_emission
            ),
            select_token=select_token,
            select_data=select_data,
        )
    except (IndexError, TypeError, KeyError):
        return None


def _parse_cheapest_price(payload: list) -> int | None:
    try:
        price = payload[25][0][1]
    except (IndexError, TypeError, KeyError):
        return None
    return price if _is_amount(price) else None


def _parse_ranking_token(payload: list) -> str | None:
    try:
        token = payload[30][1]
    except (IndexError, TypeError, KeyError):
        return None
    return token if isinstance(token, str) else None


def _parse_ranking_mode(payload: list) -> str | None:
    try:
        ranking_id = payload[29]
    except (IndexError, TypeError, KeyError):
        return None
    if not isinstance(ranking_id, int):
        return None
    return SHOPPING_ID_TO_RANKING.get(ranking_id)


def _parse_hidden_count(payload: list) -> int | None:
    try:
        count = payload[3][1]
    except (IndexError, TypeError, KeyError):
        return None
    return count if type(count) is int else None


def parse_payload(
    payload: list,
    *,
    include_top_results: bool = False,
    shopping: "ShoppingOptions | None" = None,
    source: str | None = None,
) -> MetaList:
    meta, airline_name_to_code = _parse_metadata(payload)
    flights = MetaList()
    shopping_meta = ShoppingMetadata(
        ranking_mode=_parse_ranking_mode(payload),
        result_sort=shopping.result_sort if shopping is not None else None,
        source=source,
        cheapest_price=_parse_cheapest_price(payload),
        ranking_token=_parse_ranking_token(payload),
        hidden_count=_parse_hidden_count(payload),
    )
    meta.shopping = shopping_meta
    flights.metadata = meta

    top_results = None
    if include_top_results:
        try:
            if isinstance(payload[2][0], list):
                top_results = payload[2][0]
        except (IndexError, TypeError, KeyError):
            pass

    main_results = None
    try:
        if isinstance(payload[3][0], list):
            main_results = payload[3][0]
    except (IndexError, TypeError, KeyError):
        pass

    candidate_groups: list[tuple[str, str, list]] = []
    if top_results and main_results:
        candidate_groups.append(("top", "Top departing flights", top_results))
        candidate_groups.append(("other", "Other departing flights", main_results))
    elif main_results:
        candidate_groups.append(("all", "Departing flights", main_results))
    elif top_results:
        candidate_groups.append(("all", "Departing flights", top_results))

    seen_signatures: set[tuple] = set()
    for group_key, group_title, group in candidate_groups:
        group_indices: list[int] = []
        for entry in group:
            signature = _flight_entry_signature(entry)
            if signature is not None and signature in seen_signatures:
                continue
            parsed = _parse_flight_entry(entry, airline_name_to_code)
            if parsed is None:
                continue
            parsed.rank = len(flights)
            parsed.group_key = group_key
            parsed.group_title = group_title
            flights.append(parsed)
            group_indices.append(parsed.rank)
            if signature is not None:
                seen_signatures.add(signature)
        if group_indices:
            shopping_meta.groups.append(
                ShoppingGroup(key=group_key, title=group_title, flight_indices=group_indices)
            )

    return flights


def _format_error(message: str, html: str | None = None) -> PageFormatError:
    return PageFormatError(
        _with_title(message, html), diagnostics=ResponseDiagnostics(status="format_error")
    )


def parse(
    html: str,
    *,
    shopping: "ShoppingOptions | None" = None,
    source: str | None = None,
) -> MetaList:
    """Parse a results page.

    An empty list means that Google listed no priced flights. It also does that
    for airports it does not know and for dates that are not on sale.

    Raises:
        PageFetchError: The page holds an error from Google instead of flights.
        PageFormatError: The page holds no flight data, or its layout changed.
    """
    # find js
    script = LexborHTMLParser(html).css_first(r"script.ds\:1") if html else None
    if script is None:
        raise _format_error(
            "Could not find flight data in the HTML response. "
            "The page may have been blocked by Google, or the HTML structure has changed.",
            html,
        )
    return parse_js(script.text(), shopping=shopping, source=source)


def _reject_constant(name: str):
    raise ValueError(f"{name} is not valid JSON")


# Data discovery by @kftang, huge shout out!
def parse_js(
    js: str,
    *,
    shopping: "ShoppingOptions | None" = None,
    source: str | None = None,
) -> MetaList:
    try:
        decoder = json.JSONDecoder(parse_constant=_reject_constant)
        payload, _ = decoder.raw_decode(js.split("data:", 1)[1].lstrip())
    except (IndexError, ValueError, RecursionError) as exc:
        raise _format_error("The page's flight data is not valid JSON.") from exc

    error_code = google_error_code(payload)
    if error_code is not None and error_code != INVALID_SEARCH:
        raise PageFetchError(
            f"Google Flights answered with error {error_code} instead of flights.",
            diagnostics=ResponseDiagnostics(status="rejected", http_status=200, error_code=error_code),
        )
    if error_code == INVALID_SEARCH or payload == []:
        flights = parse_payload([], shopping=shopping, source=source)
        flights.diagnostics = ResponseDiagnostics(status="empty", error_code=error_code)
        return flights
    # Results live at fixed positions; a shorter list cannot say "no flights".
    if not isinstance(payload, list) or len(payload) < 4 or all(item is None for item in payload):
        raise _format_error(f"The page's flight data has an unknown layout: {_shape(payload)}.")

    flights = parse_payload(payload, include_top_results=True, shopping=shopping, source=source)
    if not flights and _has_unreadable_entries(payload):
        raise _format_error("The page lists flights, but none of them could be read.")
    return flights


def _shape(payload) -> str:
    """What the data looks like, without quoting any of it."""
    if not isinstance(payload, list):
        return type(payload).__name__
    items = ["null" if item is None else type(item).__name__ for item in payload[:6]]
    return f"list of {len(payload)} ({', '.join(items)}{', …' if len(payload) > 6 else ''})"


def _has_unreadable_entries(payload: list) -> bool:
    """Whether the page lists something other than flights without a fare."""
    for index in (2, 3):
        group = payload[index]
        if group is None:
            continue
        if not isinstance(group, list) or (group and not isinstance(group[0], (list, type(None)))):
            return True
        for entry in (group[0] or []) if group else []:
            if not _is_unpriced_entry(entry):
                return True
    return False


def _is_unpriced_entry(entry: list) -> bool:
    try:
        return bool(entry[0][2]) and not entry[1][0]
    except (IndexError, TypeError, KeyError):
        return False
