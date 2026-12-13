"""A server of the researchers does not start without TOKEN_KEY (security check 2026-12-13): its stored secrets would
otherwise be locked with a key derived from SECRET_KEY, which every container holds. The participants' and
interviewers' containers have no TOKEN_KEY on purpose and start as before, and so does the developer's computer."""
import pytest

from tests.platform.test_local_request import _start

KEY = "Q7w-Rt5_zK9pL2mN8bV4cX6jH3gF1dS0aYx8Lp2Mn4Bv6Cx"
SERVER = {"PUBLIC_BASE_URL": "https://survey.example", "SECRET_KEY": KEY}


def test_a_researchers_server_without_token_key_does_not_start(tmp_path):
    for side in ("", "researcher"):
        with pytest.raises(RuntimeError, match="TOKEN_KEY is missing"):
            _start(tmp_path, SIDE=side, TOKEN_KEY="", **SERVER)


def test_with_token_key_and_on_other_sides_it_gets_past_the_check(tmp_path):
    from app.factory import checks

    class App:
        def __init__(self, **config):
            self.config = {"PUBLIC_BASE_URL": "https://survey.example", **config}

    checks._token_key(App(SIDE="researcher", TOKEN_KEY=KEY), local=False)
    checks._token_key(App(SIDE="participant", TOKEN_KEY=""), local=False)
    checks._token_key(App(SIDE="interviewer", TOKEN_KEY=""), local=False)
    checks._token_key(App(SIDE="", TOKEN_KEY=""), local=True)
