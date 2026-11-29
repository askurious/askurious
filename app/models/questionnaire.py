"""The questionnaire itself: blocks, items, assets; contact entries, split sessions and the connections
to outside services.

A part of app/models (its __init__.py names every model; other code imports from app.models)."""
import copy
from datetime import date, datetime
import re
import secrets

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import utcnow
from app.models.surveys import Survey


class Block(db.Model):
    """A logical block of items: the unit for survey flow, randomization, and loops.

    Page break items split a block into pages.
    """

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id"), index=True)
    position: Mapped[int] = mapped_column(default=0)
    # {lang: title}; the title is for researchers and optionally shown as page heading
    titles: Mapped[dict] = mapped_column(JSON, default=dict)
    show_title: Mapped[bool] = mapped_column(default=False)
    randomize_items: Mapped[bool] = mapped_column(default=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)

    survey: Mapped[Survey] = relationship(back_populates="blocks")
    items: Mapped[list["Item"]] = relationship(
        back_populates="block", cascade="all, delete-orphan", order_by="Item.position"
    )

    def pages(self):
        """Items grouped into pages at page breaks (empty pages dropped)."""
        pages, current = [], []
        for item in self.items:
            if item.type == "page_break":
                if current:
                    pages.append(current)
                current = []
            else:
                current.append(item)
        if current:
            pages.append(current)
        return pages

    def title(self, lang=None):
        lang = lang or self.survey.default_language
        return (self.titles or {}).get(lang) or (self.titles or {}).get(self.survey.default_language, "")

    def default_named(self, lang=None):
        """Whether the block still has the name it got when it was made ("Block 3"): that number stays while the
        blocks around it move, so pages that show the block's number leave such a name out."""
        return bool(re.fullmatch(r"Block \d+", self.title(lang).strip()))


_ITEMS = None


def _item_types():
    """app.items (the registry of element types), imported on first use: it imports this module itself. Kept in a
    global so Item.kind and Item.cfg do not run an import statement on every access (performance audit
    2026-10-09b, P1b: 180 000 accesses on the page of quality assurance)."""
    global _ITEMS
    if _ITEMS is None:
        from app import items

        _ITEMS = items
    return _ITEMS


class Item(db.Model):
    id: Mapped[int] = mapped_column(primary_key=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("block.id"), index=True)
    position: Mapped[int] = mapped_column(default=0)
    type: Mapped[str] = mapped_column(String(40))
    # Variable name in the export, unique within a survey (e.g. BFI_1, gender)
    code: Mapped[str] = mapped_column(String(64))
    # optional | nudge (highlight missing answers once, then allow skipping) | required
    answer_mode: Mapped[str] = mapped_column(String(10), default="optional", server_default="optional")
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    texts: Mapped[dict] = mapped_column(JSON, default=dict)

    block: Mapped[Block] = relationship(back_populates="items")
    assets: Mapped[list["Asset"]] = relationship(back_populates="item", cascade="all, delete-orphan")

    ANSWER_MODES = ("optional", "nudge", "required")

    @staticmethod
    def answer_mode_labels():
        """Name and description of each answer mode: the same in the element's form and in the editor's badge."""
        from app.lang import de_en

        return {"optional": (de_en("Freiwillig", "Optional"), de_en("Kann übersprungen werden", "Can be skipped")),
                "nudge": (de_en("Nachfragen", "Request"),
                          de_en("Fehlt eine Antwort, wird die Frage einmal markiert; ein zweiter Klick auf „Weiter“ geht "
                                "ohne Antwort weiter.",
                                "If an answer is missing, the question is marked once; a second click on “Next” continues "
                                "without an answer.")),
                "required": (de_en("Pflicht", "Required"),
                             de_en("Ohne Antwort geht es nicht weiter", "No moving on without an answer"))}

    @property
    def required(self):
        return self.answer_mode == "required"

    @property
    def nudge(self):
        return self.answer_mode == "nudge"

    @property
    def survey(self):
        return self.block.survey

    @property
    def kind(self):
        return _item_types().get(self.type)

    @property
    def cfg(self):
        """The config for reading (templates, analysis): what the item stores, over the defaults of its kind for the
        settings it lacks (a row from before a setting existed). Only for reading: a change goes to `config`.

        The copies of the missing defaults are made once per object and type (performance audit 2026-10-09b, P1b:
        quality assurance asked 67 000 times and made a deep copy each time). The stored settings are read anew on
        every call, so a new `config` or one changed in place is always what comes back; only the defaults it lacks
        are shared between the calls of one object."""
        config = self.config or {}
        defaults = _item_types().stable_defaults(self.type)
        missing = [k for k in defaults if k not in config]
        if not missing:
            return config
        memo = self.__dict__.get("_cfg_defaults")
        if memo is None or memo[0] != self.type:
            memo = (self.type, {})
            self.__dict__["_cfg_defaults"] = memo
        copies = memo[1]
        for k in missing:
            if k not in copies:
                copies[k] = copy.deepcopy(defaults[k])
        return {**{k: copies[k] for k in missing}, **config}

    def resolved(self, lang=None):
        """(texts, origin) in `lang`: the texts as shown and the language each one is written in (app/item_texts.py).

        Kept on the object while its stored texts stay the same objects (N-2 of the audit 2026-10-09): templates ask
        for one text per option, and each call resolved the whole tree again (editor of a list of 3000 options:
        2.5 s). A new `texts` (every change assigns one; also loading it again after a commit) or a new dict of a
        language resolves anew. The result is shared between the calls: read it, never change it."""
        from app import item_texts

        default, texts = self.block.survey.default_language, self.texts
        langs = tuple((texts or {}).values()) if isinstance(texts, dict) else ()
        memo = getattr(self, "_resolved_memo", None)
        if memo is None or memo[0] is not texts or len(memo[1]) != len(langs) \
                or any(a is not b for a, b in zip(memo[1], langs)):
            memo = (texts, langs, {})
            self._resolved_memo = memo
        key = (self.type, default, lang or default)
        if key not in memo[2]:
            memo[2][key] = item_texts.resolve(self.kind, texts, default, lang)
        return memo[2][key]

    def t(self, lang=None):
        """All texts for a language: its own texts; a text it lacks falls back to the default language, a standard
        wording (buttons of the consent, federal states, "Keine davon", ...) comes in this language (S9, W44)."""
        return self.resolved(lang)[0]

    def lang_texts(self, lang=None):
        """The texts written in `lang` (own and standard wordings), without fallbacks to the default language: the
        fields of the editor in that language."""
        from app import item_texts

        lang = lang or self.block.survey.default_language
        texts, origin = self.resolved(lang)
        return item_texts.only(texts, origin, lang)

    def text(self, key, lang=None):
        return self.t(lang).get(key, "")

    def text_lang(self, key, lang=None, *path):
        """The language a shown text is written in: `lang` when it has its own text or a standard wording of its
        own, else the default language it falls back to (W45: such a text gets its own lang and dir). `path`: an
        entry of a group of texts, e.g. text_lang("options", "ar", "a1b2")."""
        from app import item_texts

        lang = lang or self.block.survey.default_language
        return item_texts.origin_of(self.resolved(lang)[1], (key, *path), lang)


class Asset(db.Model):
    """A file used by an item: an uploaded image or a generated one.

    `key` identifies the combination of variables the asset belongs to
    (canonical JSON, "" for items without variables). Generated assets must be
    approved by a researcher before a survey can start.
    """

    PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id"), index=True)
    key: Mapped[str] = mapped_column(String(500), default="")
    filename: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(10), default="upload")  # upload | ai
    prompt: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(60), default="")
    status: Mapped[str] = mapped_column(String(10), default=APPROVED)
    style: Mapped[str] = mapped_column(String(40), default="", server_default="")  # image_styles.style_id at generation
    rights: Mapped[dict | None] = mapped_column(JSON)  # documented image rights; explicit public-archive confirmation
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    item: Mapped[Item] = relationship(back_populates="assets")


def _random_id():
    return secrets.token_hex(16)


class ContactEntry(db.Model):
    """E-mail address and/or comment left after the questionnaire, deliberately unlinkable:
    no reference to a response, no timestamp, a random key, and a table without rowid, so
    neither columns nor storage order reveal which participant it belongs to."""

    __table_args__ = {"sqlite_with_rowid": False}

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_random_id)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), default="")  # legacy contact form
    comment: Mapped[str] = mapped_column(Text, default="")        # legacy contact form
    answers: Mapped[dict | None] = mapped_column(JSON)            # answers of the separated section


class SplitSession(db.Model):
    """A participant's way through the separated section (after the main part was finalized).

    Holds no reference to the response and no timestamps; its random id lives only in the
    participant's session cookie. When the section ends, the answers go into a ContactEntry
    and this row is deleted. It quacks like a Response for runtime.step.
    """

    __table_args__ = {"sqlite_with_rowid": False}
    ACTIVE, COMPLETED = "active", "completed"
    is_preview = True  # never counted, never balances anything
    completed_at = None
    last_active_at = None

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_random_id)
    survey_id: Mapped[int] = mapped_column(ForeignKey("survey.id"), index=True)
    language: Mapped[str] = mapped_column(String(8), default="de")
    layout: Mapped[dict | None] = mapped_column(JSON)
    answers: Mapped[dict | None] = mapped_column(JSON)
    position: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(10), default="active")
    # counts the changes of the row, as Response.version: of two requests that overlap (the last page sent twice) the
    # one that stores second is refused (StaleDataError), so the answers become one contact entry, not two (code
    # review 2026-10-15, F5)
    version: Mapped[int] = mapped_column(default=1, server_default="1")

    __mapper_args__ = {"version_id_col": version}


class CoscineConnection(db.Model):
    """A researcher's personal Coscine API token (app/coscine.py), stored encrypted: Coscine offers no
    OAuth for other applications (coscine-konzept.md, C1). Deleted with "trennen" and with the account."""

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), unique=True)
    token: Mapped[str] = mapped_column(Text)  # encrypted
    name: Mapped[str] = mapped_column(String(300), default="")  # the name Coscine knows the person by
    expires_at: Mapped[datetime | None]  # read from the token
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AiAccess(db.Model):
    """A researcher's own AI access (experimental "own_ai_key", app/ai_access.py): provider, base URL, the key
    (encrypted with app/secrets_box) and the chosen text model. One row per person; deleted with "Entfernen" and with
    the account. The key is never shown again, only its last four characters."""

    __tablename__ = "ai_access"

    # no foreign key, like group_join_link: the row goes in code with the account (accounts.delete)
    user_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    provider: Mapped[str] = mapped_column(String(20))          # kiconnect | openai | custom
    base_url: Mapped[str] = mapped_column(String(300))
    key_enc: Mapped[str] = mapped_column(Text)                  # encrypted
    key_hint: Mapped[str] = mapped_column(String(8), default="")
    text_model: Mapped[str] = mapped_column(String(120), default="")
    models: Mapped[list | None] = mapped_column(JSON)            # the ids /models listed at the last save or check
    valid_until: Mapped[date | None]
    checked_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(40))  # a short code: 401, 403, 404, 429, unreachable …
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ZenodoConnection(db.Model):
    """A researcher's OAuth connection to Zenodo (or its sandbox). Tokens are stored encrypted."""

    __table_args__ = (UniqueConstraint("user_id", "target"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    target: Mapped[str] = mapped_column(String(10))  # sandbox | zenodo
    access_token: Mapped[str] = mapped_column(Text)   # encrypted
    refresh_token: Mapped[str] = mapped_column(Text, default="")  # encrypted
    expires_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
