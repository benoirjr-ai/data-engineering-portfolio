import time
import httpx
import logging

from jobpipe import config

log = logging.getLogger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}

class HNClient:
    def __init__(
            self, 
            base_url=config.HN_API_BASE,
            delay=config.REQUEST_DELAY,
            max_retries=config.MAX_RETRIES,
            transport=None
        ):
        self.base_url = base_url
        self.delay = delay
        self.max_retries = max_retries
        self.http = httpx.Client(
            headers={"User-Agent": config.USER_AGENT},
            timeout=config.TIMEOUT,
            transport=transport,
        )

    def get_json(self, path):
        url = f"{self.base_url}/{path}.json"
        for attempt in range(1, self.max_retries + 1):
            time.sleep(self.delay)
            try:
                response = self.http.get(url)
                if response.status_code in RETRYABLE_STATUS:
                    raise httpx.HTTPStatusError(
                        f"status {response.status_code}",
                        request=response.request, response=response
                    )
                response.raise_for_status()
                return response.json()
            
            except (httpx.TransportError, httpx.HTTPStatusError, ValueError) as exc:  # ValueError: invalid JSON
                permanent = (isinstance(exc, httpx.HTTPStatusError)
                             and exc.response.status_code not in RETRYABLE_STATUS)
                if permanent or attempt == self.max_retries:
                    raise
                wait = 2 ** attempt
                log.warning("%s failed (%s), retry %d in %ds", url, exc, attempt, wait)
                time.sleep(wait)

    def item(self, item_id):
        return self.get_json(f"item/{item_id}")

    def user(self, username):
        return self.get_json(f"user/{username}")

    def close(self):
        self.http.close()