"""The request's side of account_access: saying on the page what an account may not do."""
from app.lang import de_en


def tell(names):
    """The note to the person whose connections `revoke` removed (only to themselves, never to an admin who blocks)."""
    from flask import flash, g

    blocked = g.pop("interviewers_blocked", 0)
    if blocked:
        flash(de_en("Aus Sicherheitsgründen wurden auch die von Ihnen angelegten Interviewlinks gesperrt ({n}). Unter "
                    "„Interviews“ des Leitfadens geben Sie sie mit einem Klick wieder frei.",
                    "For security, the interview links you created were blocked as well ({n}). Unblock them with one "
                    "click under “Interviews” of the guide.", n=blocked), "warning")
    if not names:
        return

    flash(de_en("Aus Sicherheitsgründen wurden auch diese Verbindungen getrennt: {names}. Verbinden Sie sie unter "
                "„Konto › Verbindungen“ neu, wenn Sie sie weiter brauchen. Beim Anbieter bleiben die alten Schlüssel gültig, bis sie "
                "dort widerrufen werden oder ablaufen.",
                "For security, these connections were removed as well: {names}. Connect them again under “Account › Connections” if "
                "you still need them. At the provider the old keys stay valid until they are revoked there or expire.",
                names=", ".join(names)), "warning")
