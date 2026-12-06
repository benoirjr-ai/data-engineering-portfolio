
import os
import tempfile
import json
import hashlib

from pathlib import Path
from dataclasses import dataclass
from urllib.parse import quote

from payment_pipeline.ingestion.api_models import PaymentEvent


@dataclass(frozen=True)
class BronzeWriteResult:
    uri: str
    payload_hash: str
    created: bool


class BronzePayloadConflictError(RuntimeError):

    def __init__(
        self,
        account_id: str,
        event_id: str,
        existing_hash: str,
        incoming_hash: str,
    ):
        self.account_id = account_id
        self.event_id = event_id
        self.existing_hash = existing_hash
        self.incoming_hash = incoming_hash

        super().__init__(
            f"Bronze payload conflict for event {event_id} "
            f"belonging to {account_id}."
        )


class BronzeStorage:

    def __init__(self, root: Path):
        self._root = root

    def _serialize_event(self, event: PaymentEvent) -> bytes:
        payload = event.model_dump(mode="json")

        serialized = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )

        return serialized.encode("utf-8")

    def _calculate_payload_hash(self, payload: bytes) -> str:
        return hashlib.sha256(payload).hexdigest()

    def _get_event_path(
        self,
        account_id: str,
        event_id: str,
    ) -> Path:

        if not account_id.strip():
            raise ValueError("account_id cannot be empty.")

        if not event_id.strip():
            raise ValueError("event_id cannot be empty.")

        safe_account = f"id-{quote(account_id, safe='')}"
        safe_event = f"id-{quote(event_id, safe='')}"

        return (
            self._root
            / "payments"
            / safe_account
            / f"{safe_event}.json"
        )

    def write_event(
        self,
        account_id: str,
        event: PaymentEvent,
    ) -> BronzeWriteResult:

        payload = self._serialize_event(event)

        payload_hash = self._calculate_payload_hash(payload)

        destination = self._get_event_path(
            account_id=account_id,
            event_id=event.event_id,
        )

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temp_path = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=destination.parent,
                prefix=f".{destination.name}.",
                suffix=".tmp",
                delete=False,
            ) as temp_file:

                temp_path = Path(temp_file.name)

                temp_file.write(payload)
                temp_file.flush()
                os.fsync(temp_file.fileno())

            try:
                os.link(temp_path, destination)
                created = True

            except FileExistsError:
                existing_payload = destination.read_bytes()

                existing_hash = self._calculate_payload_hash(
                    existing_payload
                )

                if existing_hash != payload_hash:
                    raise BronzePayloadConflictError(
                        account_id=account_id,
                        event_id=event.event_id,
                        existing_hash=existing_hash,
                        incoming_hash=payload_hash,
                    )

                created = False

            return BronzeWriteResult(
                uri=destination.resolve().as_uri(),
                payload_hash=payload_hash,
                created=created,
            )

        finally:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink()
