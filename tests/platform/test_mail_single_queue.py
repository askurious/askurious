"""Single mails of the researchers' side wait in mail_outbox like the mails of a series (architecture review
2026-11-29, E7, step 2): before, each went out in a thread of the web process and was lost when that process ended
first. They go first in a pass and beside the rate of the series."""
from datetime import timedelta

from app import mail, mailqueue
from app.extensions import db
from app.models import MailOutbox, utcnow
from tests.conftest import mail_on


def _queued(app, monkeypatch):
    """Mail on as on the server: nothing within the request; the sending thread is left out and started by hand."""
    sent = mail_on(app)
    app.config["MAIL_SYNC"] = False
    kicks = []
    monkeypatch.setattr(mailqueue, "kick", lambda: kicks.append(1))
    return sent, kicks


def test_a_single_mail_waits_in_the_queue_until_a_pass_sends_it(app, monkeypatch):
    sent, kicks = _queued(app, monkeypatch)
    with app.app_context():
        assert mail.send("a@example.org", "Betreff", "Text mit Link", reply_to="r@example.org") is None
        row = db.session.scalar(db.select(MailOutbox))
        assert (row.kind, row.to, row.subject, row.reply_to, row.sent_at) == ("notice", "a@example.org", "Betreff",
                                                                               "r@example.org", None)
        assert kicks == [1] and sent == []                 # the page does not wait for the mail server
        assert mailqueue.send_some(60) == 1
        assert [m["To"] for m in sent] == ["a@example.org"] and sent[0]["Reply-To"] == "r@example.org"
        db.session.expire_all()
        row = db.session.scalar(db.select(MailOutbox))
        assert (row.to, row.subject, row.body) == ("", "", "") and row.sent_at is not None   # nothing kept but the time


def test_mail_switched_off_queues_nothing(app, monkeypatch):
    app.config["MAIL_SYNC"] = False
    with app.app_context():
        assert mail.send("a@example.org", "s", "t") is None
        assert mailqueue.waiting() == 0


def test_single_mails_go_before_a_series_and_beside_its_rate(app, monkeypatch):
    sent, _ = _queued(app, monkeypatch)
    with app.app_context():
        for i in range(3):
            mailqueue.enqueue(f"p{i}@example.org", "Einladung", "Text", kind="links")
        now = utcnow()                                      # the minute's two mails of the series are used up
        for _ in range(2):
            db.session.add(MailOutbox(to="", subject="", body="", kind="links", claimed_at=now, sent_at=now))
        db.session.commit()
        mail.send("link@example.org", "Anmelden", "Link")
        assert mailqueue.send_some(2) == 1
        assert [m["To"] for m in sent] == ["link@example.org"]
        assert mailqueue.waiting() == 3 and mailqueue.notices_waiting() == 0
        db.session.execute(db.delete(MailOutbox).where(MailOutbox.sent_at.is_not(None)))
        db.session.commit()
        mail.send("zwei@example.org", "Hinweis", "Text")
        assert mailqueue.send_some(2) == 3                 # the single mail first, then two of the series
        assert [m["To"] for m in sent][1:] == ["zwei@example.org", "p0@example.org", "p1@example.org"]


def test_a_single_mail_nobody_could_send_goes_after_a_week(app, monkeypatch):
    _queued(app, monkeypatch)
    with app.app_context():
        mail.send("alt@example.org", "s", "t")
        mail.send("neu@example.org", "s", "t")
        mailqueue.enqueue("serie@example.org", "s", "t", kind="links")
        db.session.commit()
        old = utcnow() - timedelta(days=mailqueue.UNSENT_DAYS, minutes=1)
        db.session.execute(db.update(MailOutbox).where(MailOutbox.to.in_(("alt@example.org", "serie@example.org")))
                           .values(created_at=old))
        db.session.commit()
        assert mailqueue.drop_old_notices(utcnow()) == 1
        db.session.commit()
        assert sorted(db.session.scalars(db.select(MailOutbox.to))) == ["neu@example.org", "serie@example.org"]


def test_the_page_of_background_work_counts_the_waiting_single_mail(app, monkeypatch):
    from app import background

    _queued(app, monkeypatch)
    with app.app_context():
        mail.send("a@example.org", "s", "t")
        assert background.mails()["waiting"] == 1
