"""Signing in with a passkey (WebAuthn): a third way in besides ORCID and e-mail with password (Ralf 2026-11-27).

A passkey is a key pair made on the person's device or in its key store: the private key stays there and is
released by fingerprint, face recognition, device PIN or a security key; the server keeps the public key and checks
a signature over a one-time value (models.Passkey). The library fido2 reads and checks the browser's answers; the
page talks to the browser with app/static/passkey.js (navigator.credentials), no further script.

What holds (decisions E1 to E11):
- Every account may add passkeys on "Konto > Profil und Anmeldung", at most MAX_PER_ACCOUNT, always in addition to
  ORCID or a password: a passkey never counts as the other way in when one of those is removed.
- Adding one asks for the proof connecting ORCID asks for (auth._link_refused): the current password, and a code
  where a second factor is set up; an account without a password needs a fresh sign-in.
- User verification is required at both steps, so a passkey sign-in stands for two factors: it counts like
  "password+code" (twofactor.VIA_PASSKEY), also for site admins, and as a fresh sign-in.
- The sign-in starts only with the button of the sign-in page: no suggestion in the address field, nothing by
  itself. The one-time value lies in the session (no further cookie), holds CHALLENGE_SECONDS and counts once.
- The passkey belongs to the main address alone (RP ID = its host, the origin must be exactly it): a page of the
  participants' address cannot use it, and Permissions-Policy allows the browser's dialog on researchers' pages only.
- No attestation: neither make nor model of the device is asked for or kept.
- A blocked account does not get in; a new password, a one-time link and "Überall abmelden" leave passkeys as they
  are; site admins can remove all passkeys of an account on its page (admin.account, remove_all).
- The counter of signatures: synchronised passkeys report 0; one that goes back is noted in the security log.

A passkey as proof (stage 2, Ralf 2026-11-27): where a page asks a signed-in account to prove itself (the current
password, a code from the authenticator app, a fresh sign-in), an account with a passkey may confirm with it instead
("Mit Passkey bestätigen", confirm_options and confirm). The answer must belong to a passkey of exactly the signed-in
account, with user verification and the origin as at the sign-in. The one-time value is bound to its purpose
(PURPOSES): a proof for one place counts at no other. "fresh" marks the session as freshly signed in (in place of
signing in again, accounts.need_fresh); "admin" counts as the code before the administration (twofactor.ask); the
others leave a proof in the session that the form sent right after takes once (proved). Never for setting or
changing a password: a passkey must not make a password (accounts.fresh_for_password).
"""
import secrets
import time
from urllib.parse import urlsplit

from flask import jsonify
from flask_login import current_user

from app.extensions import db
from app.lang import de_en
from app.models import Passkey

MAX_PER_ACCOUNT = 10
NAME_LENGTH = 60
CHALLENGE_SECONDS = 300
SIGN_IN_KEY, ADD_KEY = "passkey_get", "passkey_add"  # the one-time value of a sign-in / of adding, in the session
CONFIRM_KEY, PROOF_KEY = "passkey_confirm", "passkey_proof"  # the one-time value of a proof / the proof given
PROOF_SECONDS = 120  # the form that asked for the proof is sent right after it; a proof left lying counts no more
FRESH, ADMIN = "fresh", "admin"
# what a passkey may confirm: a fresh sign-in, the code before the administration, and the forms that ask for the
# current password (deleting the account, connecting and disconnecting ORCID, removing the password, a further passkey)
PURPOSES = (FRESH, ADMIN, "delete", "orcid_link", "orcid_remove", "password_remove", "add")
FRESH_BY = "fresh_by"  # in the session: "passkey" when a passkey proof made the sign-in fresh (accounts.fresh_for_password)


# --- the relying party ---------------------------------------------------------------------------------------------


def origin():
    """The origin a passkey answer must name: the main address of this request's brand, exactly (scheme, host and a
    port other than the scheme's own). The participants' address is another origin and is refused."""
    from app import brand

    parts = urlsplit(brand.public_base())
    host = (parts.hostname or "").lower()
    if parts.port and (parts.scheme, parts.port) not in (("https", 443), ("http", 80)):
        host = f"{host}:{parts.port}"
    return f"{parts.scheme}://{host}"


def rp_id():
    return urlsplit(origin()).hostname or ""


def _server():
    from fido2.server import Fido2Server
    from fido2.webauthn import PublicKeyCredentialRpEntity

    from app import brand

    expected = origin()
    server = Fido2Server(PublicKeyCredentialRpEntity(id=rp_id(), name=brand.name() or "Askurious"), attestation="none",
                         verify_origin=lambda given: given == expected)
    server.timeout = CHALLENGE_SECONDS * 1000
    return server


def _state(kept):
    """The library's state for the one-time value kept in the session, or None once it is too old or missing."""
    from fido2.webauthn import UserVerificationRequirement

    if not isinstance(kept, dict) or not kept.get("c") or time.time() - float(kept.get("at") or 0) > CHALLENGE_SECONDS:
        return None
    return {"challenge": kept["c"], "user_verification": UserVerificationRequirement.REQUIRED}


def _encode(data):
    from fido2.utils import websafe_encode

    return websafe_encode(bytes(data))


def _decode(text):
    from fido2.utils import websafe_decode

    return websafe_decode(text)


def _credential(row):
    """The stored passkey as the library checks a signature against it (no make or model: the all-zero AAGUID)."""
    from fido2 import cbor
    from fido2.cose import CoseKey
    from fido2.webauthn import Aaguid, AttestedCredentialData

    return AttestedCredentialData.create(Aaguid.NONE, _decode(row.credential_id),
                                         CoseKey.parse(cbor.decode(_decode(row.public_key))))


def _descriptor(row):
    from fido2.webauthn import PublicKeyCredentialDescriptor, PublicKeyCredentialType

    return PublicKeyCredentialDescriptor(type=PublicKeyCredentialType.PUBLIC_KEY, id=_decode(row.credential_id))


# --- the account's passkeys ----------------------------------------------------------------------------------------


def of(user):
    """The passkeys of the account, the oldest first."""
    return db.session.scalars(db.select(Passkey).filter_by(user_id=user.id).order_by(Passkey.created_at, Passkey.id)).all()


def count(user):
    return db.session.scalar(db.select(db.func.count(Passkey.id)).filter_by(user_id=user.id)) or 0


def clean_name(text):
    return " ".join(str(text or "").split())[:NAME_LENGTH]


def _handle(user):
    """The account's random id for the device: the one its passkeys carry, or a new one (32 bytes)."""
    rows = of(user)
    return rows[0].user_handle if rows else _encode(secrets.token_bytes(32))


def keep(user, credential_id, key, handle, sign_count, name, backed_up):
    """A new passkey of the account. The caller commits."""
    db.session.add(Passkey(user_id=user.id, credential_id=credential_id, public_key=key, user_handle=handle,
                           sign_count=sign_count, name=clean_name(name), backed_up=backed_up))


def rename(row, name):
    """A passkey's new name (already cleaned). The caller commits."""
    row.name = name


def remove(row):
    """One passkey removed. The caller commits."""
    db.session.delete(row)


def remove_all(user, by=None):
    """Remove every passkey of the account (a site admin on the account's page; accounts.delete). Returns how many
    went; the caller commits."""
    gone = db.session.execute(db.delete(Passkey).where(Passkey.user_id == user.id)
                              .execution_options(synchronize_session=False)).rowcount or 0
    if gone:
        _event("passkey_removed", account=user.id, by=getattr(by, "id", None), kind="all")
    return gone


def _event(name, **fields):
    """The security log (app/security_log.py): numbers and fixed words only, never a key or a name."""
    from app import security_log

    security_log.event(name, **fields)


def mail_changed(user, added):
    """With mail on, a mail to the account's sign-in address that a passkey was added or removed: whoever did not do
    it learns at once (as twofactor._mail_factor_on)."""
    from app import brand, lang, mail, passwords

    row = passwords.login_row(user)
    if not mail.enabled() or row is None or not row.email:
        return
    with mail.in_language(lang.of(user)):
        if added:
            subject = de_en("Askurious: Passkey hinzugefügt", "Askurious: passkey added")
            text = de_en("Guten Tag {name},\n\nfür Ihr Konto in Askurious wurde soeben ein Passkey hinzugefügt: Mit ihm "
                         "kann man sich bei Ihrem Konto anmelden. Waren Sie das nicht, entfernen Sie ihn unter „Konto › "
                         "Profil und Anmeldung“ und melden Sie sich bitte sofort bei den Admins der Plattform.\n\n{link}",
                         "Hello {name},\n\na passkey has just been added to your account in Askurious: it can be used "
                         "to sign in to your account. If this was not you, remove it under “Account › Profile and "
                         "sign-in” and please tell the platform admins at once.\n\n{link}",
                         name=user.name, link=brand.public_base() + "/account/")
        else:
            subject = de_en("Askurious: Passkey entfernt", "Askurious: passkey removed")
            text = de_en("Guten Tag {name},\n\nvon Ihrem Konto in Askurious wurde soeben ein Passkey entfernt: Mit ihm kann "
                         "man sich nicht mehr anmelden. Waren Sie das nicht, melden Sie sich bitte sofort bei den Admins "
                         "der Plattform.\n\n{link}",
                         "Hello {name},\n\na passkey has just been removed from your account in Askurious: it can no "
                         "longer be used to sign in. If this was not you, please tell the platform admins at once."
                         "\n\n{link}", name=user.name, link=brand.public_base() + "/account/")
        mail.send(row.email, subject, text + mail.signature())


# --- answers to the script -----------------------------------------------------------------------------------------


def _answer(payload, status=200):
    response = jsonify(payload)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def _refused(text, status=400):
    return _answer({"ok": False, "error": text}, status)


def _options(options):
    """The options for navigator.credentials as JSON (bytes as base64url, as the library writes them)."""
    return _answer({"ok": True, "publicKey": dict(options)["publicKey"]})


NOT_POSSIBLE = ("Anmeldung mit Passkey nicht möglich. Bitte erneut versuchen oder einen anderen Weg nehmen.",
                "Sign-in with a passkey is not possible. Please try again or take another way.")


def _assertion(kept, credential, owner=None):
    """(row, authenticator data) of a valid answer to the one-time value `kept`; else (None, why) with a fixed word
    for the security log. owner: the account the passkey must belong to (a proof of the signed-in account)."""
    from fido2.webauthn import AuthenticationResponse

    state = _state(kept)
    if state is None:
        return None, "challenge"
    try:
        answer = AuthenticationResponse.from_dict(credential)
        row = db.session.scalar(db.select(Passkey).filter_by(credential_id=_encode(answer.raw_id)))
        if row is None:
            return None, "unknown"
        if owner is not None and row.user_id != owner.id:
            return None, "other"
        handle = answer.response.user_handle
        if handle and _encode(handle) != row.user_handle:
            return None, "handle"
        _server().authenticate_complete(state, [_credential(row)], answer)
    except Exception:  # noqa: BLE001 - whatever the browser sent that does not read or check: one answer for all
        return None, "invalid"
    return row, answer.response.authenticator_data


def _used(row, found):
    """Note a valid use of the passkey: counter, backup state, time. The caller commits."""
    from app.models import utcnow

    if (found.counter or row.sign_count) and found.counter <= row.sign_count:
        # the counter went back or stood still: a copy of the key may be in use. Noted, the higher value stays
        _event("passkey_counter", account=row.user_id)
    else:
        row.sign_count = found.counter
    row.backed_up, row.last_used_at = bool(found.is_backed_up()), utcnow()


# --- a passkey as proof of the signed-in account ---------------------------------------------------------------------


def offered(user=None):
    """Whether pages offer "Mit Passkey bestätigen" to this account (the signed-in one): it has a passkey."""
    user = current_user if user is None else user
    return bool(getattr(user, "is_authenticated", False) and count(user))


def _full():
    return _refused(de_en("Ein Konto kann höchstens {n} Passkeys haben. Bitte entfernen Sie zuerst einen.",
                          "An account can have at most {n} passkeys. Please remove one first.", n=MAX_PER_ACCOUNT))


def known(credential_id):
    """Whether a passkey with this credential is already stored, for any account."""
    return db.session.scalar(db.select(Passkey.id).filter_by(credential_id=credential_id)) is not None
