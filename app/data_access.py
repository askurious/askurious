"""Data access for R and Python: read tokens per survey and person (export page, "Datenzugang für R und Python").

Who analyses every day during fieldwork used to download the data by hand each time. A read token lets a script fetch
the data set as CSV or .rds and the codebook, the same files as the buttons of the export page (surveys.csv_body,
surveys.rds_body): the survey's saved data pool with the marking of the quality assurance, and the choices the export
page offers as parameters of the address (sep=semicolon, source=real|test|dummy, all=1, drop=1, scales=1, standard=1).

The token goes in the header "Authorization: Bearer …", never in the address: addresses end up in access logs and
browser histories, and a request that carries one there is refused. Only the hash of the token is stored
(models.once_hash, SHA-256 like the other one-time links); it is shown once, right after it was made. It works while
it has not expired (DEFAULT_DAYS, at most MAX_DAYS), and while its person may download the data of the survey: role
"Bearbeiten" or "Admin" (as for the download buttons, surveys.required_role), an account that is not blocked and may
sign in. This is checked at every request, so losing the right stops the token at once; the row goes with the survey
and with the account. The admins of a survey see and revoke every token of it, the others their own.

Every download with a token is in the access log ("Protokoll") like a download by hand, with the token's name, and so
are making and revoking one: a token is a way to the raw data. Downloads per token and wrong tokens per sender are
limited (app/limits.py). The addresses belong to the researchers' side (app/hosts.py).
"""
from datetime import timedelta

from flask import abort, current_app, flash, request, url_for

from app import brand, limits
from app.extensions import db
from app.lang import de_en
from app.models import DataToken, User, once_hash, utcnow

PREFIX = "askdt_"       # tells a token apart in a script or a secret scanner
DEFAULT_DAYS = 90
MAX_DAYS = 365
PER_PERSON = 10         # valid tokens of one person per survey
KEEP_EXPIRED_DAYS = 30  # an expired token stays listed (as expired) this long, then it goes
QUERY_NAMES = ("token", "access_token", "api_key", "key", "bearer")  # never accepted in the address


def _hash(token):
    return once_hash(token or "")


def offered(survey):
    """The section is on the export page of this survey (not for a live vote: its export is another one)."""
    return survey.live is None


def owner_may(owner, survey):
    """May the person of a token still download the data of this survey: role "Bearbeiten" or "Admin", an account
    that is not blocked and may sign in (as auth.load_user asks for a sign-in)."""
    from app import accounts, auth

    if owner is None or survey is None or not offered(survey) or accounts.is_blocked(owner):
        return False
    if not current_app.config["DEV_LOGIN"] and not auth.may_sign_in(owner.orcid):
        return False
    return survey.can(owner, "editor")


def sweep():
    """Tokens expired more than KEEP_EXPIRED_DAYS ago go (before every listing)."""
    gone = db.session.execute(db.delete(DataToken).where(
        DataToken.expires_at < utcnow() - timedelta(days=KEEP_EXPIRED_DAYS))).rowcount
    if gone:
        db.session.commit()  # commit: job


def listing(survey, user):
    """The tokens this person sees on the export page: all of the survey for its admins, else the own ones. Each as
    {"row", "owner" (name for admins, None for the own), "state": "active" | "expired" | "dormant"}; "dormant": its
    person may not download the data now (role, blocked), so it does not work."""
    if not offered(survey):
        return []
    sweep()
    query = db.select(DataToken).where(DataToken.survey_id == survey.id).order_by(DataToken.created_at.desc())
    admin = survey.can(user, "admin")
    if not admin:
        query = query.where(DataToken.user_id == user.id)
    rows = list(db.session.scalars(query))
    owners = {u.id: u for u in db.session.scalars(db.select(User).where(User.id.in_({r.user_id for r in rows})))}
    now = utcnow()
    out = []
    for row in rows:
        owner = owners.get(row.user_id)
        state = "expired" if row.expires_at < now else ("active" if owner_may(owner, survey) else "dormant")
        name = None
        if admin and row.user_id != user.id:
            name = owner.display_name if owner is not None else de_en("Konto gelöscht", "account deleted")
        out.append({"row": row, "owner": name, "state": state})
    return out


def addresses(survey):
    """The full addresses of the downloads, and the snippets for R and Python that use them (plain text: the page
    escapes them, also in the attribute of the copy chip). R needs no package: download.file sends headers since
    R 3.6; the token comes from the environment (.Renviron), never from the script."""
    base = brand.public_base()
    urls = {kind: base + url_for(f"data_access.api_{kind}", survey_id=survey.id) for kind in ("csv", "rds", "codebook", "results")}
    rds, csv = urls["rds"], urls["csv"]
    urls["r"] = "\n".join((
        'token <- Sys.getenv("ASKURIOUS_TOKEN")',
        'file <- tempfile(fileext = ".rds")',
        f'download.file("{rds}", file, mode = "wb", quiet = TRUE,',
        '              headers = c(Authorization = paste("Bearer", token)))',
        'data <- readRDS(file)'))
    urls["python"] = "\n".join((
        'import io, os',
        'import pandas as pd',
        'import requests',
        '',
        f'r = requests.get("{csv}",',
        '                 headers={"Authorization": "Bearer " + os.environ["ASKURIOUS_TOKEN"]}, timeout=300)',
        'r.raise_for_status()',
        'data = pd.read_csv(io.BytesIO(r.content), encoding="utf-8-sig")'))
    return urls
