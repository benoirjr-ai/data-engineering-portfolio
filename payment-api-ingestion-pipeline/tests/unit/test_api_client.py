import pytest 
import requests
from unittest.mock import Mock, call

from datetime import datetime, timezone, timedelta
from email.utils import format_datetime

import payment_pipeline.ingestion.api_client as api_client_module
from payment_pipeline.ingestion.api_client import PaymentAPIClient


def test_get_events_page():
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.max_backoff_seconds = 30
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    mock_response = Mock(status_code=200)

    mock_response.json.return_value = {
        "data": [
            {
                "event_id": "EVT001",
                "transaction_id": "TXN100",
                "status": "AUTHORIZED",
                "amount": "500.00",
                "currency": "USD",
                "created_at": "2026-11-24T10:00:00Z",
                "updated_at": "2026-11-24T10:05:00Z",
            }
        ],
        "next_page_token": "page_002",
    }

    client._session = Mock()
    client._session.get.return_value = mock_response

    result = client.get_events_page()

    client._session.get.assert_called_once_with(
        "https://api.example.com/v1/events",
        params={"page_size": 100},
        timeout=(5, 30),
    )

    mock_response.raise_for_status.assert_called_once()

    assert len(result.data) == 1
    assert result.data[0].event_id == "EVT001"
    assert result.data[0].amount == 500
    assert result.next_page_token == "page_002"



def test_get_events_page_with_page_token():
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.backoff_seconds = 30
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    mock_response = Mock(status_code=200)
    mock_response.json.return_value = {
        "data": [],
        "next_page_token": None,
    }

    client._session = Mock()
    client._session.get.return_value = mock_response

    result = client.get_events_page(page_token="page_002")

    client._session.get.assert_called_once_with(
        "https://api.example.com/v1/events",
        params={
            "page_size": 100,
            "page_token": "page_002",
        },
        timeout=(5, 30),
    )

    assert result.data == []
    assert result.next_page_token is None



def test_get_events_page_retries_server_error(monkeypatch):
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.max_backoff_seconds = 30
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    failed_response = Mock(status_code=500)

    success_response = Mock(status_code=200)
    success_response.json.return_value = {
        "data": [],
        "next_page_token": None,
    }

    client._session = Mock()
    client._session.get.side_effect = [
        failed_response,
        success_response,
    ]

    sleep_calls = []

    monkeypatch.setattr(
        "payment_pipeline.ingestion.api_client.time.sleep",
        sleep_calls.append,
    )

    result = client.get_events_page()

    assert result.data == []
    assert client._session.get.call_count == 2
    assert sleep_calls == [0.5]



def test_get_events_page_retries_connection_timeout(monkeypatch):
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.max_backoff_seconds = 30
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    success_response = Mock(status_code=200)
    success_response.json.return_value = {
        "data": [],
        "next_page_token": None,
    }

    client._session = Mock()

    client._session.get.side_effect = [
        requests.Timeout("Connection timed out"),
        success_response,
    ]

    sleep_calls = []

    monkeypatch.setattr(
        "payment_pipeline.ingestion.api_client.time.sleep",
        sleep_calls.append,
    )

    result = client.get_events_page()

    assert result.data == []
    assert client._session.get.call_count == 2
    assert sleep_calls == [0.5]



def test_get_events_page_does_not_retry_unauthorized(monkeypatch):
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.max_backoff_seconds = 30
    settings.token.get_secret_value.return_value = "invalid-token"

    client = PaymentAPIClient(settings)

    unauthorized_response = Mock(status_code=401)
    unauthorized_response.raise_for_status.side_effect = (
        requests.HTTPError("401 Unauthorized")
    )

    client._session = Mock()
    client._session.get.return_value = unauthorized_response

    sleep_calls = []

    monkeypatch.setattr(
        "payment_pipeline.ingestion.api_client.time.sleep",
        sleep_calls.append,
    )

    with pytest.raises(requests.HTTPError, match="401 Unauthorized"):
        client.get_events_page()

    assert client._session.get.call_count == 1
    assert sleep_calls == []



def test_get_events_page_fails_after_retries_exhausted(monkeypatch):
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.max_backoff_seconds = 30
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    failed_response = Mock(status_code=500)
    failed_response.raise_for_status.side_effect = (
        requests.HTTPError("500 Server Error")
    )

    client._session = Mock()
    client._session.get.return_value = failed_response

    sleep_calls = []

    monkeypatch.setattr(
        "payment_pipeline.ingestion.api_client.time.sleep",
        sleep_calls.append,
    )

    with pytest.raises(requests.HTTPError, match="500 Server Error"):
        client.get_events_page()

    assert client._session.get.call_count == 4
    assert failed_response.raise_for_status.call_count == 1
    assert sleep_calls == [0.5, 1.0, 2.0]


def test_get_events_page_retries_rate_limit(monkeypatch):
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.max_backoff_seconds = 30
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    rate_limit_response = Mock(status_code=429)

    success_response = Mock(status_code=200)
    success_response.json.return_value = {
        "data": [],
        "next_page_token": None,
    }

    client._session = Mock()
    client._session.get.side_effect = [
        rate_limit_response,
        success_response,
    ]

    sleep_calls = []

    monkeypatch.setattr(
        "payment_pipeline.ingestion.api_client.time.sleep",
        sleep_calls.append,
    )

    result = client.get_events_page()

    assert result.data == []
    assert client._session.get.call_count == 2
    assert sleep_calls == [0.5]



def test_get_events_page_respects_retry_after(monkeypatch):
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.max_backoff_seconds = 30
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    rate_limit_response = Mock(status_code=429)
    rate_limit_response.headers = {
        "Retry-After": "5"
    }

    success_response = Mock(status_code=200)
    success_response.json.return_value = {
        "data": [],
        "next_page_token": None,
    }

    client._session = Mock()
    client._session.get.side_effect = [
        rate_limit_response,
        success_response,
    ]

    sleep_calls = []

    monkeypatch.setattr(
        "payment_pipeline.ingestion.api_client.time.sleep",
        sleep_calls.append,
    )

    result = client.get_events_page()

    assert result.data == []
    assert client._session.get.call_count == 2
    assert sleep_calls == [5.0]



def test_get_retry_delay_supports_http_date(monkeypatch):
    settings = Mock()
    settings.max_backoff_seconds = 30
    settings.backoff_factor = 0.5

    client = PaymentAPIClient(settings)

    fixed_now = datetime(
        2026, 11, 29, 12, 0, 0,
        tzinfo=timezone.utc,
    )

    retry_at = datetime(
        2026, 11, 29, 12, 0, 10,
        tzinfo=timezone.utc,
    )

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now

    monkeypatch.setattr(
        api_client_module,
        "datetime",
        FixedDateTime,
    )

    response = Mock()
    response.headers = {
        "Retry-After": format_datetime(retry_at, usegmt=True)
    }

    delay = client._get_retry_delay(0, response)

    assert delay == 10.0


def test_get_retry_delay_respects_maximum_backoff():
    settings = Mock()
    settings.max_backoff_seconds = 120
    settings.backoff_factor = 0.5

    client = PaymentAPIClient(settings)

    response = Mock()
    response.headers = {
        "Retry-After": "120"
    }

    delay = client._get_retry_delay(0, response)

    assert delay == 120



def test_get_events_page_stops_when_retry_after_exceeds_limit(monkeypatch):
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.max_backoff_seconds = 30
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    rate_limit_response = Mock(status_code=429)
    rate_limit_response.headers = {
        "Retry-After": "120"
    }
    rate_limit_response.raise_for_status.side_effect = (
        requests.HTTPError("429 Too Many Requests")
    )

    client._session = Mock()
    client._session.get.return_value = rate_limit_response

    sleep_calls = []

    monkeypatch.setattr(
        "payment_pipeline.ingestion.api_client.time.sleep",
        sleep_calls.append,
    )

    with pytest.raises(requests.HTTPError, match="429"):
        client.get_events_page()

    assert client._session.get.call_count == 1
    assert sleep_calls == []


def test_close_closes_http_session():
    settings = Mock()
    settings.token.get_secret_value.return_value = "test-token"
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30

    client = PaymentAPIClient(settings)

    mock_session = Mock()
    client._session = mock_session

    client.close()

    mock_session.close.assert_called_once()

def test_context_manager_closes_session_after_exception():
    settings = Mock()
    settings.token.get_secret_value.return_value = "test-token"
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30

    client = PaymentAPIClient(settings)

    mock_session = Mock()
    client._session = mock_session

    with pytest.raises(RuntimeError, match="Simulated failure"):
        with client as api_client:
            assert api_client is client
            raise RuntimeError("Simulated failure")

    mock_session.close.assert_called_once()


def test_iter_events_yields_events_from_all_pages():
    settings = Mock()
    settings.token.get_secret_value.return_value = "test-token"
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30

    client = PaymentAPIClient(settings)

    event_1 = Mock()
    event_2 = Mock()
    event_3 = Mock()
    event_4 = Mock()
    event_5 = Mock()

    client.get_events_page = Mock(side_effect=[
        Mock(data=[event_1, event_2], next_page_token="page_002"),
        Mock(data=[event_3, event_4], next_page_token="page_003"),
        Mock(data=[event_5], next_page_token=None),
    ])

    events = list(client.iter_events())

    assert events == [
        event_1,
        event_2,
        event_3,
        event_4,
        event_5,
    ]

    assert client.get_events_page.call_args_list == [
        call(page_token=None, updated_since=None),
        call(page_token="page_002", updated_since=None),
        call(page_token="page_003", updated_since=None),
    ]


def test_iter_events_rejects_repeated_page_token():
    settings = Mock()
    settings.token.get_secret_value.return_value = "test-token"
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30

    client = PaymentAPIClient(settings)

    client.get_events_page = Mock(side_effect=[
        Mock(data=[], next_page_token="page_002"),
        Mock(data=[], next_page_token="page_002"),
    ])

    with pytest.raises(
        RuntimeError,
        match="repeated pagination token",
    ):
        list(client.iter_events())

    assert client.get_events_page.call_count == 2


def test_get_events_page_with_updated_since():
    settings = Mock()

    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30
    settings.max_retries = 3
    settings.backoff_factor = 0.5
    settings.max_backoff_seconds = 30
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    mock_response = Mock(status_code=200)
    mock_response.json.return_value = {
        "data": [],
        "next_page_token": None,
    }

    client._session = Mock()
    client._session.get.return_value = mock_response

    updated_since = datetime(
        2025,
        1,
        1,
        10,
        0,
        tzinfo=timezone(timedelta(hours=2)),
    )

    result = client.get_events_page(
        updated_since=updated_since,
    )

    client._session.get.assert_called_once_with(
        "https://api.example.com/v1/events",
        params={
            "page_size": 100,
            "updated_since": "2025-01-01T08:00:00Z",
        },
        timeout=(5, 30),
    )

    assert result.data == []
    assert result.next_page_token is None

def test_get_events_page_rejects_naive_updated_since():
    settings = Mock()
    settings.base_url = "https://api.example.com/"
    settings.page_size = 100
    settings.token.get_secret_value.return_value = "test-token"

    client = PaymentAPIClient(settings)

    updated_since = datetime(2025, 1, 1, 10, 0)

    with pytest.raises(ValueError, match="timezone-aware"):
        client.get_events_page(updated_since=updated_since)

def test_iter_events_forwards_updated_since_to_every_page():
    settings = Mock()
    settings.token.get_secret_value.return_value = "test-token"
    settings.connect_timeout_seconds = 5
    settings.read_timeout_seconds = 30

    client = PaymentAPIClient(settings)

    updated_since = datetime(2025, 1, 1, 8, 0, 0, tzinfo=timezone.utc)

    client.get_events_page = Mock(side_effect=[
        Mock(data=[Mock()], next_page_token="page_002"),
        Mock(data=[Mock()], next_page_token="page_003"),
        Mock(data=[Mock()], next_page_token=None),
    ])

    list(client.iter_events(updated_since=updated_since))

    assert client.get_events_page.call_args_list == [
        call(page_token=None, updated_since=updated_since),
        call(page_token="page_002", updated_since=updated_since),
        call(page_token="page_003", updated_since=updated_since),
    ]