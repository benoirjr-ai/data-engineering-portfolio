
import json
import os
import re
import tempfile

from pathlib import Path
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote
from uuid import UUID

from payment_pipeline.ingestion.api_models import PaymentEvent


@dataclass(frozen=True)
class DLQWriteResult:
    uri: str
    created: bool


class DeadLetterQueue:

    def __init__(self, root: Path):
        self._root = root

    def write_anomaly(
        self,
        run_id: UUID,
        account_id: str,
        event: PaymentEvent,
        existing_payload_hash: str,
        incoming_payload_hash: str,
    ) -> DLQWriteResult:

        if not account_id.strip():
            raise ValueError("account_id cannot be empty.")

        if not event.event_id.strip():
            raise ValueError("event_id cannot be empty.")

        if not re.fullmatch(r"[a-f0-9]{64}", existing_payload_hash):
            raise ValueError("Invalid existing payload hash.")

        if not re.fullmatch(r"[a-f0-9]{64}", incoming_payload_hash):
            raise ValueError("Invalid incoming payload hash.")

        safe_account = quote(account_id, safe="")
        safe_event = quote(event.event_id, safe="")

        destination = (
            self._root
            / "payments"
            / f"id-{safe_account}"
            / f"id-{safe_event}"
            / f"{incoming_payload_hash}.json"
        )

        record = {
            "account_id": account_id,
            "event_id": event.event_id,
            "run_id": str(run_id),
            "reason": "PAYLOAD_CHANGED",
            "existing_payload_hash": existing_payload_hash,
            "incoming_payload_hash": incoming_payload_hash,
            "detected_at": datetime.now(timezone.utc).isoformat(),
            "payload": event.model_dump(mode="json"),
        }

        payload = json.dumps(
            record,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")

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
                existing_record = json.loads(
                    destination.read_bytes()
                )

                expected_identity = (
                    existing_record.get("account_id") == account_id
                    and existing_record.get("event_id") == event.event_id
                    and existing_record.get("reason") == "PAYLOAD_CHANGED"
                    and existing_record.get("existing_payload_hash")
                    == existing_payload_hash
                    and existing_record.get("incoming_payload_hash")
                    == incoming_payload_hash
                )

                if not expected_identity:
                    raise RuntimeError(
                        "Existing DLQ record does not match the anomaly."
                    )

                created = False

            return DLQWriteResult(
                uri=destination.resolve().as_uri(),
                created=created,
            )

        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
