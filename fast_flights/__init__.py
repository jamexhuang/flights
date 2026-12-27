import logging as _logging

from . import integrations
from .errors import (
    ChallengeError,
    FastFlightsError,
    PageFetchError,
    PageFormatError,
    SelectionDecodeError,
    check_page_response,
)
from .model import ResponseDiagnostics

_logging.getLogger("fast_flights").addHandler(_logging.NullHandler())
from .browser import (
    BrowserArtifacts,
    BrowserCapture,
    BrowserProvider,
    PlaywrightBrowserProvider,
    capture_browser_artifacts,
)
from .querying import (
    FlightQuery,
    Query,
    ReturnQuery,
    Passengers,
    build_booking_tfs,
    build_booking_url,
    build_selected_search_url,
    create_query,
    create_query as create_filter,
    select_flight,
)
from .fetcher import (
    get_flights,
    get_return_flights,
    get_flights_multicity,
    get_flights_multicity_chained,
    get_selected_flight_page,
    fetch_flights_html,
    GoogleFlightsDataServiceRequest,
    MulticityLeg,
    MulticityLegChained,
    SelectedFlightPage,
)
from .shopping_options import ShoppingOptions
from .session import SearchSession

__all__ = [
    "ResponseDiagnostics",
    "FastFlightsError",
    "ChallengeError",
    "PageFetchError",
    "PageFormatError",
    "SelectionDecodeError",
    "check_page_response",
    "BrowserArtifacts",
    "BrowserCapture",
    "BrowserProvider",
    "PlaywrightBrowserProvider",
    "capture_browser_artifacts",
    "FlightQuery",
    "Query",
    "ReturnQuery",
    "Passengers",
    "build_booking_tfs",
    "build_booking_url",
    "build_selected_search_url",
    "create_query",
    "create_filter",
    "select_flight",
    "SearchSession",
    "get_flights",
    "get_return_flights",
    "get_flights_multicity",
    "get_flights_multicity_chained",
    "get_selected_flight_page",
    "fetch_flights_html",
    "GoogleFlightsDataServiceRequest",
    "MulticityLeg",
    "MulticityLegChained",
    "SelectedFlightPage",
    "ShoppingOptions",
    "integrations",
]
