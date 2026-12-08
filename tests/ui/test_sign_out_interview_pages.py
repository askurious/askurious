"""Signing out drops the copies of interview pages the offline service worker keeps (app/static/app.js): the header
Clear-Site-Data "cache" does not reach the Cache Storage of a service worker."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "app" / "static"


def test_the_sign_out_form_and_the_page_after_it_drop_the_kept_interview_pages(app, client):
    page = client.get("/dashboard/").get_data(as_text=True)
    assert re.search(r'<form method="post" action="/auth/logout" data-sign-out>', page)
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    worker = (STATIC / "interview-sw.js").read_text(encoding="utf-8")
    pages = re.search(r'var PAGES = "(askurious-iv-pages)-\d+"', worker).group(1)
    assert f"/^{pages}-/" in script and "form[data-sign-out]" in script and "[data-signed-out]" in script
    template = (STATIC.parent / "templates" / "interviewer" / "start.html").read_text(encoding="utf-8")
    assert "data-signed-out" in template
