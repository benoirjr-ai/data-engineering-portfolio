import time
import requests
from typing import Self

from collections.abc import Iterator


from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from payment_pipeline.config.api import APISettings
from payment_pipeline.ingestion.api_models import (
    PaymentEvent,
    PaymentEventsPage,
)



class PaymentAPIClient:

    def __init__(self, settings: APISettings):
        self._settings = settings
        self._session = requests.Session()

        self._session.headers.update({
            "Authorization": (
                f"Bearer {settings.token.get_secret_value()}"
            ),
            "Accept": "application/json",
        })

        self._timeout = (
            settings.connect_timeout_seconds,
            settings.read_timeout_seconds,
        )


    def get_events_page(
            self, 
            page_token: str | None = None,
            updated_since: datetime | None = None,
    ) -> PaymentEventsPage:

        url = f"{str(self._settings.base_url).rstrip('/')}/v1/events"

        params = {
            "page_size": self._settings.page_size,
        }

        if updated_since is not None:
            if updated_since.tzinfo is None or updated_since.utcoffset() is None:
                raise ValueError("Updated since must be timezone-aware")

            params["updated_since"] = (
                updated_since.astimezone(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
            )

        if page_token is not None:
            params["page_token"] = page_token

        response = self._get_with_retries(url, params)

        return PaymentEventsPage.model_validate(response.json())


    def _get_with_retries(self, url: str, params: dict[str, int | str]) -> requests.Response:
        for attempt in range(self._settings.max_retries + 1):

            try:
                response = self._session.get(
                    url,
                    params=params,
                    timeout=self._timeout,
                )

            except (
                requests.ConnectionError,
                requests.Timeout,
            ):
                if attempt == self._settings.max_retries:
                    raise

                delay = self._get_retry_delay(attempt)

                time.sleep(delay)
                continue

            if (
                response.status_code == 429
                or 500 <= response.status_code < 600
            ):
                if attempt == self._settings.max_retries:
                    response.close()
                    response.raise_for_status()

                delay = self._get_retry_delay(attempt, response)

                if delay > self._settings.max_backoff_seconds:
                    response.close()
                    response.raise_for_status()

                response.close()
                time.sleep(delay)
                continue

            response.raise_for_status()
            return response

        raise RuntimeError("Unexpected retry loop termination.")


    def _get_retry_delay(self, attempt: int, response: requests.Response | None = None, ) -> float:

        retry_after = None

        if response is not None:
            retry_after = response.headers.get("Retry-After")

        if isinstance(retry_after, str) and retry_after.strip():
            try:
                delay = max(0.0, float(retry_after))

            except ValueError:
                try:
                    retry_at = parsedate_to_datetime(retry_after)

                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=timezone.utc)

                    delay = max(
                        0.0,
                        (retry_at - datetime.now(timezone.utc)).total_seconds(),
                    )

                except (TypeError, ValueError, OverflowError):
                    delay = None

            if delay is not None:
                return delay

        return min(
            self._settings.backoff_factor * (2 ** attempt),
            self._settings.max_backoff_seconds,
        )


    
    def iter_events(self, updated_since: datetime | None = None,) -> Iterator[PaymentEvent]:
        page_token = None
        seen_tokens: set[str] = set()

        while True:
            page = self.get_events_page(
                page_token=page_token,
                updated_since=updated_since,
                )

            yield from page.data

            next_token = page.next_page_token

            if next_token is None:
                break

            if next_token in seen_tokens:
                raise RuntimeError(
                    f"Payment API repeated pagination token: {next_token}"
                )

            seen_tokens.add(next_token)
            page_token = next_token



    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> Self:
        return self


    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()