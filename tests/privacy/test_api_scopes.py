"""One set of scopes for /api/v1 and the MCP endpoint (concept "Bereiche der Programmzugänge vereinheitlichen",
E1-E5, Ralf 2026-12-12; app/api_tokens.py): the names of before stay aliases for exactly what they allowed, a token
is stored in today's names, the dialog, the consent page and Administration › Programme show the same table."""
import pathlib
import secrets
from datetime import timedelta

from app import api_tokens, hosts
from app.extensions import db
from app.models import ApiToken, once_hash, utcnow
from tests.conftest import experiments_on
from tests.privacy.test_api import _create, _get

BEFORE = {  # what each name of before allowed, in today's names
    "agent:read": {"surveys:read"},
    "agent:edit": {"surveys:read", "surveys:write"},
    "agent:create": {"surveys:read", "surveys:write", "surveys:create"},
    "drafts:write": {"surveys:create", "surveys:write", "interviews:write", "audio:write"},
    "agent:images": {"images"},
    "agent:data": {"texts:ai"},
}


def test_every_name_of_before_stands_for_what_it_allowed():
    assert set(api_tokens.ALIASES) == set(BEFORE)
    for old, new in BEFORE.items():
        assert api_tokens.expand([old]) == new, old
        assert all(s in api_tokens.SCOPES for s in api_tokens.ALIASES[old])
    assert api_tokens.expand(["surveys:read", "nonsense"]) == {"surveys:read"}           # unknown names left out
    assert api_tokens.normalised(["agent:edit", "data:read"]) == ["surveys:read", "surveys:write", "data:read"]
    assert api_tokens.has(["agent:create"], "surveys:write") and not api_tokens.has(["agent:read"], "surveys:write")


def test_the_table_covers_every_scope_once():
    cells = [s for *_, columns in api_tokens.MATRIX for s in columns if s]
    assert len(cells) == len(set(cells))
    assert set(cells) | set(api_tokens.EXTRAS) | {api_tokens.MONITORING_SCOPE} == set(api_tokens.SCOPES)


def _stored(app, scopes):
    """A token as one made before this change would lie in the database."""
    token = api_tokens.PREFIX + secrets.token_urlsafe(32)
    with app.app_context():
        db.session.add(ApiToken(user_id=1, name="alt", token_hash=once_hash(token), scopes=scopes,
                                expires_at=utcnow() + timedelta(days=30)))
        db.session.commit()
    return token


def test_a_token_of_before_reads_through_both_doors(app, client, survey):
    token = _stored(app, ["agent:read"])
    api = app.test_client()
    assert _get(api, "/me", token).get_json()["token"]["scopes"] == ["surveys:read"]               # named in today's names
    assert _get(api, "/surveys", token).status_code == 200                                # /api/v1 too, since E1
    assert _get(api, "/surveys/1/data", token).status_code == 403                         # but not more


def test_a_new_token_is_stored_in_todays_names(app, client, survey):
    _, token = _create(client, scopes=("surveys:create",))
    assert token
    with app.app_context():
        assert db.session.scalar(db.select(ApiToken.scopes)) == ["surveys:read", "surveys:write", "surveys:create"]


def test_images_need_editing(app, client, survey):
    _, token = _create(client, scopes=("surveys:read", "images"))
    with app.app_context():
        assert db.session.scalar(db.select(ApiToken.scopes)) == ["surveys:read"]          # images left out


def test_the_dialog_shows_the_table(app, client, survey):
    page = client.get("/account/connections").get_data(as_text=True)
    assert 'class="scope-matrix' in page and "Befragungen" in page and "Tonaufnahmen" in page
    for s in ("surveys:read", "surveys:write", "surveys:create", "data:read", "interviews:write", "audio:write",
              "images"):
        assert f'value="{s}"' in page, s
    assert 'value="texts:ai"' not in page and "agent:" not in page                         # without the feature
    experiments_on(client, "agent")
    assert 'value="texts:ai"' in client.get("/account/connections").get_data(as_text=True)


def test_interviewer_links_have_no_tokens():
    """Interviewer links (hosts.LINK_BLUEPRINTS) open their pages with the code of the link, not with a token of the
    program access: renaming the scopes leaves them as they are."""
    root = pathlib.Path(__file__).resolve().parents[2] / "app"
    files = [root / "interviewer.py", root / "interviewer_page.py", *(root / "interview").glob("*.py"),
             *(root / "transcript_coding").glob("*.py")]
    assert files and "interviewer" in hosts.LINK_BLUEPRINTS
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert "api_tokens" not in text and "ApiToken" not in text, f.name
