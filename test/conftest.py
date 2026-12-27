"""The mocked suite must not contact Google: a real answer depends on where it runs."""
import pytest

LIVE_SCRIPTS = {
    "test_baggage.py",
    "test_cabin_stability.py",
    "test_flight_search.py",
    "test_tw_comprehensive.py",
}


@pytest.fixture(autouse=True)
def _no_real_requests(request, monkeypatch):
    if request.path.name in LIVE_SCRIPTS:
        return

    class Offline:
        def __init__(self, *args, **kwargs):
            pass

        def get(self, *args, **kwargs):
            # Not an ``Exception``, so no fallback in the library can hide it.
            pytest.fail("This test tried to contact Google. Mock the request.")

        post = get

    monkeypatch.setattr("fast_flights.fetcher.Client", Offline)
