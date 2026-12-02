"""The request's side of passkeys: whether this browser proved itself with one."""
import time

from flask import session
from flask_login import current_user

from app import passkeys


def proved(purpose, user=None):
    """True once: the signed-in account has just confirmed this purpose with a passkey (confirm). The proof is
    taken with the look, whatever it says: for another purpose, another account or too old it counts nowhere."""
    user = current_user if user is None else user
    kept = session.pop(passkeys.PROOF_KEY, None)
    return bool(isinstance(kept, dict) and kept.get("purpose") == purpose and kept.get("user") == user.id
                and time.time() - float(kept.get("at") or 0) <= passkeys.PROOF_SECONDS)
