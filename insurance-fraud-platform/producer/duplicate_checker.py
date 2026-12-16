
seen_claim_ids = set()


def is_duplicate(claim_id):
    """
    Check whether a claim ID has already been processed.

    A new claim ID is added to the in-memory state.

    Returns:
        True: claim ID has already been seen.
        False: claim ID is new.
    """

    if not claim_id:
        raise ValueError("claim_id is required")

    if claim_id in seen_claim_ids:
        return True

    seen_claim_ids.add(claim_id)

    return False

def forget_claim(claim_id):
    """Forget a claim ID so the same claim can be processed again.

    Used when a claim was marked as seen but could not be delivered.
    """

    seen_claim_ids.discard(claim_id)

def reset_seen_claims():
    """Clear all remembered claim IDs."""

    seen_claim_ids.clear()