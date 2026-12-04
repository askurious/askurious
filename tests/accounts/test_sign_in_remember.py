"""One "Angemeldet bleiben" on the sign-in page (Ralf 2026-12-04): a single box above the three ways instead of one
in each card; every form carries a hidden copy that sign_in.js keeps in step, and only "1" keeps a person signed in."""


def test_the_sign_in_page_has_one_box_and_a_copy_in_every_form(app):
    app.config["ORCID_CLIENT_ID"] = "configured-client"
    page = app.test_client().get("/auth/sign-in").get_data(as_text=True)
    assert page.count("Angemeldet bleiben") == 1 and page.count("data-remember-all") == 1
    assert page.count('<input type="hidden" name="remember" value="0" data-remember-copy>') == 3
    assert 'type="checkbox" name="remember"' not in page
    assert page.index("data-remember-all") < page.index("Mit ORCID")  # chosen before any way is taken
    assert "sign_in.js" in page


def test_only_a_ticked_box_keeps_the_password_sign_in(app):
    c = app.test_client()
    c.post("/auth/sign-in", data={"email": "nobody@example.org", "password": "x", "remember": "0"})
    with c.session_transaction() as s:
        assert s.get("remember_signin") is False
    c.post("/auth/sign-in", data={"email": "nobody@example.org", "password": "x", "remember": "1"})
    with c.session_transaction() as s:
        assert s.get("remember_signin") is True
