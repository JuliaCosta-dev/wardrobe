from datetime import UTC, datetime
from email.utils import format_datetime

import httpx
import pytest

from app.core.config import settings
from app.integrations.weather import met_no_client


def install_mock_transport(monkeypatch, handler):
    transport = httpx.MockTransport(handler)
    httpx_client = httpx.Client

    def create_client(**kwargs):
        return httpx_client(transport=transport, **kwargs)

    monkeypatch.setattr(met_no_client.httpx, "Client", create_client)


def test_fetch_forecast_sends_required_headers_and_rounded_coordinates(monkeypatch):
    requests = []
    expires = format_datetime(datetime(2030, 1, 1, tzinfo=UTC), usegmt=True)

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={"properties": {}},
            headers={"Last-Modified": "Mon, 01 Jan 2029 00:00:00 GMT", "Expires": expires},
        )

    install_mock_transport(monkeypatch, handler)

    result = met_no_client.fetch_forecast(10.123456, -20.987654)

    assert len(requests) == 1
    assert requests[0].url.params["lat"] == "10.1235"
    assert requests[0].url.params["lon"] == "-20.9877"
    assert requests[0].headers["user-agent"] == settings.met_no_user_agent
    assert result.status_code == 200
    assert result.payload == {"properties": {}}
    assert result.expires_at == datetime(2030, 1, 1, tzinfo=UTC)


def test_fetch_forecast_reuses_last_modified_on_not_modified_response(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(304)

    install_mock_transport(monkeypatch, handler)

    result = met_no_client.fetch_forecast(
        10,
        20,
        last_modified="Mon, 01 Jan 2029 00:00:00 GMT",
    )

    assert requests[0].headers["if-modified-since"] == "Mon, 01 Jan 2029 00:00:00 GMT"
    assert result.status_code == 304
    assert result.payload is None
    assert result.last_modified == "Mon, 01 Jan 2029 00:00:00 GMT"


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        (90.1, 0),
        (-90.1, 0),
        (0, 180.1),
        (0, -180.1),
    ],
)
def test_fetch_forecast_rejects_out_of_range_coordinates(latitude, longitude):
    with pytest.raises(ValueError, match="inválida"):
        met_no_client.fetch_forecast(latitude, longitude)


def test_fetch_forecast_raises_http_errors(monkeypatch):
    def handler(request):
        return httpx.Response(503)

    install_mock_transport(monkeypatch, handler)

    with pytest.raises(httpx.HTTPStatusError):
        met_no_client.fetch_forecast(10, 20)
