"""The pages of the blog (blueprint "blog"): the public list, an entry, the feed and the images, and the pages of
Administration > Blog. What an entry is, who sees it, its texts and the AI draft stand in app/blog.py, which has no
pages (architecture review 2026-11-29, E5)."""
import os
import secrets
from datetime import date
from xml.sax.saxutils import escape as xml_escape
from flask import (Blueprint, Response, abort, flash, redirect, render_template, request,
                   send_from_directory, url_for)
from flask_login import current_user, login_required
from app import autosave, brand
from app.extensions import db
from app.lang import de_en, english
from app.models import BlogImage, BlogPost, BlogSlug, utcnow
from app.timeutil import fmt, local_to_utc, to_local
from app import storage
from app import blog


bp = Blueprint("blog", __name__)


def any_public():
    """Whether there is anything to read: the footer and the landing page link the blog only then. Once per
    request, and only the brands column (the footer of every page asks)."""
    from flask import g

    from sqlalchemy.exc import SQLAlchemyError

    if "blog_any" not in g:
        try:
            rows = db.session.scalars(db.select(BlogPost.brands).filter(BlogPost.status == BlogPost.PUBLISHED,
                                                                        BlogPost.published_at <= utcnow()))
            key = blog.brand_key()
            g.blog_any = any(not brands or key in brands for brands in rows)
        except SQLAlchemyError:  # the error page of a failing database still shows its footer
            db.session.rollback()
            g.blog_any = False
    return g.blog_any


@bp.route("/blog/")
def index():
    posts = blog.visible_posts()
    page = max(request.args.get("p", 1, type=int), 1)
    pages = max((len(posts) + blog.PER_PAGE - 1) // blog.PER_PAGE, 1)
    page = min(page, pages)
    shown = posts[(page - 1) * blog.PER_PAGE:page * blog.PER_PAGE]
    blog._with_images(shown)
    return render_template("public/blog_list.html", views=[blog.view(p) for p in shown], page=page, pages=pages,
                           drafts=blog._draft_count() if blog.is_admin() else 0)


@bp.route("/blog/<slug>")
def post(slug):
    entry = db.session.scalar(db.select(BlogPost).filter_by(slug=slug))
    if entry is None:
        old = db.session.get(BlogSlug, slug)
        target = db.session.get(BlogPost, old.post_id) if old is not None else None
        # to the new name only while the entry is to be seen: a withdrawn and renamed one gave away its draft's name
        # (audit 2026-10-13, TN-37)
        if target is not None and (blog.public(target) or blog.is_admin()):
            return redirect(url_for("blog.post", slug=target.slug), 301)
        abort(404)
    if not blog.public(entry) and not blog.is_admin():
        abort(404)  # not 403: a draft is not to be found
    posts = blog.visible_posts()
    ids = [p.id for p in posts]
    newer = older = None
    if entry.id in ids:
        i = ids.index(entry.id)
        newer = blog.view(posts[i - 1]) if i > 0 else None
        older = blog.view(posts[i + 1]) if i + 1 < len(posts) else None
    v = blog.view(entry)
    return render_template("public/blog_post.html", v=v, body=blog.render(entry.body_en if v["lang"] == "en" else entry.body_de,
                                                                     entry, v["lang"]),
                           newer=newer, older=older, is_public=blog.public(entry),
                           cover_url=blog.image_url(v["cover"], absolute=True) if v["cover"] else "")


@bp.route("/blog/media/<int:post_id>/<name>")
def media(post_id, name):
    if not blog.NAME_RE.match(name):
        abort(404)
    entry = db.session.get(BlogPost, post_id)
    if entry is None or not (blog.public(entry) or blog.is_admin()):
        abort(404)
    if not db.session.scalar(db.select(BlogImage.id).filter_by(post_id=post_id, filename=name)):
        abort(404)
    if not blog.public(entry):  # an image of a draft: no shared cache keeps it (audit 2026-10-10, A8)
        response = send_from_directory(os.path.join(blog.image_root(), str(post_id)), name, mimetype="image/webp")
        response.headers["Cache-Control"] = "private, no-store"
        return response
    return send_from_directory(os.path.join(blog.image_root(), str(post_id)), name, mimetype="image/webp",
                               max_age=7 * 86400)


@bp.route("/blog/feed.xml")
def feed():
    """Atom feed of the newest entries; ?lang=en: the English texts where there are any."""
    en = request.args.get("lang") == "en"
    base = brand.public_base()
    posts = blog.visible_posts(limit=blog.FEED_SIZE)
    title = de_en("{name}: Neuigkeiten", "{name}: News", name=brand.name()) if not en else f"{brand.name()}: News"
    self_url = base + url_for("blog.feed") + ("?lang=en" if en else "")
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom"'
           f' xml:lang="{"en" if en else "de"}">', f"<title>{xml_escape(title)}</title>",
           f"<id>{xml_escape(self_url)}</id>", f'<link rel="self" href="{xml_escape(self_url)}"/>',
           f'<link rel="alternate" type="text/html" href="{xml_escape(base + url_for("blog.index"))}"/>',
           f"<updated>{blog._iso(max((p.content_changed_at or p.published_at) for p in posts) if posts else utcnow())}</updated>",
           f"<author><name>{xml_escape(brand.name())}</name></author>"]
    for p in posts:
        lang = blog.lang_of(p, en)
        url = base + url_for("blog.post", slug=p.slug)
        entry_title = blog._branded(p.title_en if lang == "en" else p.title_de)
        out += ["<entry>", f"<title>{xml_escape(entry_title)}</title>", f'<link rel="alternate" href="{xml_escape(url)}"/>',
                f"<id>{xml_escape(base)}/blog/{p.id}</id>", f"<published>{blog._iso(p.published_at)}</published>",
                f"<updated>{blog._iso(p.content_changed_at or p.published_at)}</updated>",
                f'<category term="{xml_escape(p.category)}"/>',
                f"<summary>{xml_escape(blog.summary_text(p, lang))}</summary>", "</entry>"]
    out.append("</feed>")
    return Response("\n".join(out), mimetype="application/atom+xml")


@bp.route("/sitemap.xml")
def sitemap():
    base = brand.public_base()
    pages = [(url_for("public.index"), None), (url_for("blog.index"), None)]
    pages += [(url_for("public.features"), None), (url_for("public.privacy"), None)]
    pages += [(url_for("blog.post", slug=p.slug), p.content_changed_at or p.published_at) for p in blog.visible_posts()]
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, changed in pages:
        out.append(f"<url><loc>{xml_escape(base + path)}</loc>"
                   + (f"<lastmod>{to_local(changed).date().isoformat()}</lastmod>" if changed else "") + "</url>")
    out.append("</urlset>")
    return Response("\n".join(out), mimetype="application/xml")


def _admin(view_func):
    from functools import wraps

    @wraps(view_func)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        from app import twofactor_web

        stop = twofactor_web.gate()  # as for every page of the administration (security audit 2026-10-04, H5)
        return stop or view_func(*args, **kwargs)

    return wrapper


def _post_or_404(post_id):
    entry = db.session.get(BlogPost, post_id)
    if entry is None:
        abort(404)
    return entry


@bp.route("/admin/blog")
@_admin
def admin_list():
    posts = db.session.scalars(db.select(BlogPost).order_by(BlogPost.status, BlogPost.published_at.desc(),
                                                            BlogPost.updated_at.desc())).all()
    drafts = [p for p in posts if p.status == BlogPost.DRAFT]
    published = [p for p in posts if p.status == BlogPost.PUBLISHED]
    return render_template("admin/blog.html", drafts=drafts, published=published, now=utcnow(),
                           brands=dict(blog.brand_choices()))


@bp.route("/admin/blog/new", methods=["POST"])
@_admin
def admin_new():
    entry = BlogPost(slug=f"entwurf-{secrets.token_hex(4)}", status=BlogPost.DRAFT, created_by_id=current_user.id,
                     updated_by_id=current_user.id)
    db.session.add(entry)
    db.session.commit()
    return redirect(url_for("blog.admin_edit", post_id=entry.id))


@bp.route("/admin/blog/<int:post_id>", methods=["GET", "POST"])
@_admin
@autosave.aware
def admin_edit(post_id):
    entry = _post_or_404(post_id)
    if request.method == "GET":
        return render_template("admin/blog_edit.html", p=entry, categories=blog.CATEGORIES, brand_choices=blog.brand_choices(),
                               used=blog.used_images(entry), rich_text=True, ai_ready=blog.ai_ready(),
                               published_on=to_local(entry.published_at).date().isoformat() if entry.published_at else "",
                               image_vars=[{"title": de_en("Bilder dieses Eintrags", "Images of this entry"), "kind": "image",
                                            "items": [{"name": f"bild{img.id}",
                                                       "text": de_en("Bild: {alt}", "Image: {alt}", alt=img.alt_de or img.filename)}
                                                      for img in entry.images]}])
    _save_form(entry, request.form)
    db.session.commit()
    if not autosave.wanted():
        flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(url_for("blog.admin_edit", post_id=entry.id))


@bp.route("/admin/blog/<int:post_id>/preview")
@_admin
def admin_preview(post_id):
    """The entry as everyone will see it, at its address of now (it follows the title while it is a draft)."""
    return redirect(url_for("blog.post", slug=_post_or_404(post_id).slug))


@bp.route("/admin/blog/<int:post_id>/publish", methods=["POST"])
@_admin
def admin_publish(post_id):
    entry = _post_or_404(post_id)
    missing = blog._missing_for_publish(entry)
    if missing:
        flash(de_en("Noch nicht veröffentlicht. Es fehlt: {what}.", "Not published yet. Missing: {what}.",
                    what=", ".join(missing)), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    if entry.published_at is None:
        entry.published_at = utcnow()
    entry.status = BlogPost.PUBLISHED
    entry.updated_at, entry.updated_by_id = utcnow(), current_user.id
    db.session.commit()
    if entry.published_at > utcnow():
        flash(de_en("Veröffentlicht; der Eintrag erscheint am {day}.", "Published; the entry appears on {day}.",
                    day=fmt(entry.published_at, False, "en" if english() else "de")), "success")
    else:
        flash(de_en("Veröffentlicht.", "Published."), "success")
    return redirect(url_for("blog.admin_edit", post_id=entry.id))


@bp.route("/admin/blog/<int:post_id>/withdraw", methods=["POST"])
@_admin
def admin_withdraw(post_id):
    entry = _post_or_404(post_id)
    entry.status = BlogPost.DRAFT
    entry.updated_at, entry.updated_by_id = utcnow(), current_user.id
    db.session.commit()
    flash(de_en("Zurückgezogen: Der Eintrag ist wieder ein Entwurf und nicht mehr öffentlich.",
                "Withdrawn: the entry is a draft again and no longer public."), "success")
    return redirect(url_for("blog.admin_edit", post_id=entry.id))


@bp.route("/admin/blog/<int:post_id>/delete", methods=["POST"])
@_admin
def admin_delete(post_id):
    entry = _post_or_404(post_id)
    title = entry.title_de or de_en("(ohne Titel)", "(untitled)")
    db.session.delete(entry)
    db.session.commit()
    storage.rmtree(os.path.join(blog.image_root(), str(post_id)), ignore_errors=True)
    flash(de_en("„{title}“ gelöscht.", "“{title}” deleted.", title=title), "success")
    return redirect(url_for("blog.admin_list"))


@bp.route("/admin/blog/<int:post_id>/images", methods=["POST"])
@_admin
def admin_image_add(post_id):
    entry = _post_or_404(post_id)
    upload = request.files.get("image")
    if upload is None or not upload.filename:
        flash(de_en("Bitte ein Bild auswählen.", "Please choose an image."), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id) + "#bilder")
    try:
        img = blog.store_image(entry, upload)
    except ValueError as e:
        flash(str(e), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id) + "#bilder")
    img.alt_de = blog._one_line(request.form.get("alt_de"), 300)
    img.alt_en = blog._one_line(request.form.get("alt_en"), 300)
    if request.form.get("as_cover") == "1":
        db.session.flush()
        entry.cover_image_id = img.id
    entry.updated_at, entry.updated_by_id = utcnow(), current_user.id
    db.session.commit()
    flash(de_en("Bild hochgeladen. Mit „Bild einfügen“ im Textfeld setzen Sie es in den Text.",
                "Image uploaded. Use “Insert image” in the text field to put it into the text."), "success")
    return redirect(url_for("blog.admin_edit", post_id=entry.id) + "#bilder")


@bp.route("/admin/blog/<int:post_id>/images/<int:image_id>/delete", methods=["POST"])
@_admin
def admin_image_delete(post_id, image_id):
    entry = _post_or_404(post_id)
    img = db.session.get(BlogImage, image_id)
    if img is None or img.post_id != entry.id:
        abort(404)
    if entry.cover_image_id == img.id:
        entry.cover_image_id = None
    blog._remove_file(img)
    db.session.delete(img)
    entry.updated_at, entry.updated_by_id = utcnow(), current_user.id
    db.session.commit()
    flash(de_en("Bild entfernt. Wo es im Text stand, steht jetzt nichts mehr.",
                "Image removed. Its place in the text is now empty."), "success")
    return redirect(url_for("blog.admin_edit", post_id=entry.id) + "#bilder")


@bp.route("/admin/blog/draft", methods=["GET", "POST"])
@_admin
def admin_draft():
    """"Entwurf aus den Neuerungen": the AI writes a draft in German and English from the developers' log (log.md
    from a day on; the admin sees and may shorten what it gets). The draft stays a draft until someone publishes it."""
    from app import ai

    if request.method == "GET":
        try:
            since = date.fromisoformat(request.args.get("seit", ""))
        except ValueError:
            since = blog.draft_start()
        return render_template("admin/blog_draft.html", since=since.isoformat(), source=blog.log_since(since),
                               has_log=storage.exists(blog.log_path()), ai_ready=blog.ai_ready(), focus="")
    source =blog._clean(request.form.get("source"), blog.LOG_LIMIT).strip()
    focus = blog._clean(request.form.get("focus"), blog.FOCUS_LIMIT).strip()
    if not source:
        flash(de_en("Bitte die Grundlage angeben: die Einträge des Entwicklungsprotokolls oder eigene Stichpunkte.",
                    "Please give the basis: the entries of the development log or notes of your own."), "error")
        return redirect(url_for("blog.admin_draft"))
    try:
        instructions = blog.draft_instructions() + ("\n\n" + blog.FOCUS_INSTRUCTIONS if focus else "")
        data = ai.json_answer(ai.generate_text(instructions, blog.draft_prompt(source, focus), purpose="blog_draft",
                                               schema=blog.DRAFT_SCHEMA))
    except ai.AIError as e:
        flash(str(e), "error")
        return redirect(url_for("blog.admin_draft"))
    entry = BlogPost(slug=f"entwurf-{secrets.token_hex(4)}", status=BlogPost.DRAFT, created_by_id=current_user.id,
                     updated_by_id=current_user.id,
                     category=data.get("category") if data.get("category") in blog.CATEGORIES else "feature",
                     title_de=blog._one_line(data.get("title_de"), 200), title_en=blog._one_line(data.get("title_en"), 200),
                     summary_de=blog._clean(data.get("summary_de"), 1000).strip(),
                     summary_en=blog._clean(data.get("summary_en"), 1000).strip(),
                     body_de=blog._clean(data.get("body_de"), 100_000).strip(), body_en=blog._clean(data.get("body_en"), 100_000).strip())
    db.session.add(entry)
    db.session.flush()
    if entry.title_de:
        entry.slug = blog.unique_slug(blog.slugify(entry.title_de), entry.id)
    db.session.commit()
    flash(de_en("Entwurf geschrieben. Bitte lesen und anpassen, bevor Sie ihn veröffentlichen.",
                "Draft written. Please read and adjust it before you publish it."), "success")
    return redirect(url_for("blog.admin_edit", post_id=entry.id))


def _save_form(entry, f):
    """Takes the fields of the edit page into `entry` (not committed): texts, category, brands, alternative texts,
    cover, address and date of publication. Also used by the AI buttons, which work on what is in the fields now,
    not on what the autosave last stored."""
    before = (entry.title_de, entry.title_en, entry.summary_de, entry.summary_en, entry.body_de, entry.body_en)
    entry.title_de, entry.title_en = blog._one_line(f.get("title_de"), 200), blog._one_line(f.get("title_en"), 200)
    entry.summary_de, entry.summary_en = blog._clean(f.get("summary_de"), 1000).strip(), blog._clean(f.get("summary_en"), 1000).strip()
    entry.body_de, entry.body_en = blog._clean(f.get("body_de"), 100_000), blog._clean(f.get("body_en"), 100_000)
    if f.get("category") in blog.CATEGORIES:
        entry.category = f.get("category")
    keys = {k for k, _ in blog.brand_choices()}
    picked = [k for k in f.getlist("brands") if k in keys]
    if "brands_sent" in f:
        entry.brands = None if not picked or set(picked) == keys else picked
    images = {img.id: img for img in entry.images}
    for img in entry.images:
        if f"alt_de_{img.id}" in f:
            img.alt_de = blog._one_line(f.get(f"alt_de_{img.id}"), 300)
            img.alt_en = blog._one_line(f.get(f"alt_en_{img.id}"), 300)
    if "cover" in f:
        cover = f.get("cover", type=int)
        entry.cover_image_id = cover if cover in images else None
    if entry.published_at is None:  # the address follows the German title until the first publication
        if entry.title_de:
            blog._set_slug(entry, blog.unique_slug(blog.slugify(entry.title_de), entry.id))
    elif "slug" in f:
        slug = f.get("slug", "").strip().lower()
        if not blog.SLUG_RE.match(slug) or len(slug) > 100:
            flash(de_en("Die Adresse darf nur aus kleinen Buchstaben, Ziffern und Bindestrichen bestehen.",
                        "The address may only contain lower-case letters, digits and hyphens."), "error")
        elif blog._taken(slug, entry.id):
            flash(de_en("Diese Adresse hat schon ein anderer Eintrag.", "Another entry already has this address."), "error")
        else:
            blog._set_slug(entry, slug)
    if f.get("published_on") and entry.published_at is not None:
        try:
            day = date.fromisoformat(f.get("published_on"))
        except ValueError:
            day = None
        if day is not None and day != to_local(entry.published_at).date():
            entry.published_at = local_to_utc(day, to_local(entry.published_at).time())
    after = (entry.title_de, entry.title_en, entry.summary_de, entry.summary_en, entry.body_de, entry.body_en)
    if entry.status == BlogPost.PUBLISHED and after != before:
        entry.content_changed_at = utcnow()
    entry.updated_at, entry.updated_by_id = utcnow(), current_user.id


@bp.route("/admin/blog/<int:post_id>/translate", methods=["POST"])
@_admin
def admin_translate(post_id):
    """"Ins Englische übersetzen": title, teaser and text of the German version into English, marks kept. It
    replaces the English version (the button asks first when there is one)."""
    from app import ai

    entry = _post_or_404(post_id)
    if "title_de" in request.form:  # sent from the edit page: the fields as they are now
        _save_form(entry, request.form)
        db.session.commit()
    if not (entry.title_de.strip() or entry.body_de.strip()):
        flash(de_en("Erst den deutschen Text schreiben.", "Write the German text first."), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    prompt = "\n\n".join((f"TITLE:\n{entry.title_de}", f"SUMMARY:\n{entry.summary_de}", f"TEXT:\n{entry.body_de}"))
    try:
        data = ai.json_answer(ai.generate_text(blog.TRANSLATE_INSTRUCTIONS, prompt, purpose="blog_translation",
                                               schema=blog.TRANSLATE_SCHEMA))
    except ai.AIError as e:
        flash(str(e), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    before = (entry.title_en, entry.summary_en, entry.body_en)
    entry.title_en = blog._one_line(data.get("title"), 200)
    entry.summary_en = blog._clean(data.get("summary"), 1000).strip() if entry.summary_de.strip() else ""
    entry.body_en = blog._clean(data.get("body"), 100_000).strip()
    if entry.status == BlogPost.PUBLISHED and before != (entry.title_en, entry.summary_en, entry.body_en):
        entry.content_changed_at = utcnow()
    entry.updated_at, entry.updated_by_id = utcnow(), current_user.id
    db.session.commit()
    flash(de_en("Englische Fassung vorgeschlagen. Bitte lesen und anpassen.",
                "English version suggested. Please read and adjust it."), "success")
    return redirect(url_for("blog.admin_edit", post_id=entry.id))


@bp.app_context_processor
def _blog_globals():
    return {"blog_any_public": any_public, "blog_latest": blog.latest, "blog_view": blog.view,
            "blog_category": blog.category_label, "blog_base": brand.public_base}


@bp.route("/admin/blog/<int:post_id>/article/<lang>", methods=["POST"])
@_admin
def admin_article(post_id, lang):
    """"Aus Stichworten ausformulieren": the notes in the text field (often a list of keywords) become a full article
    for scientists, mostly social scientists, who follow the development and features of the platform
    (ARTICLE_INSTRUCTIONS). Works on the fields as they are now. The text is replaced; title and teaser are only
    filled when empty. A text that is long already is left alone (ARTICLE_LIMIT), so no finished article is lost."""
    from app import ai

    if lang not in blog.PROOFREAD_SPELLING:
        abort(404)
    entry = _post_or_404(post_id)
    if "title_de" in request.form:
        _save_form(entry, request.form)
        db.session.commit()
    title, summary, body = (getattr(entry, f"{field}_{lang}") for field in ("title", "summary", "body"))
    if not body.strip():
        flash(de_en("Erst Stichworte oder Notizen in das Textfeld schreiben.", "First write keywords or notes into the text field."),
              "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    if len(body) > blog.ARTICLE_LIMIT:
        flash(de_en("Der Text ist schon ausführlich. Dieser Knopf macht aus Stichworten einen Artikel und ersetzt den Text; für einen fertigen Text nehmen Sie „Textkorrekturen“.",
                    "The text is long already. This button turns keywords into an article and replaces the text; for a finished text use “Text corrections”."),
              "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    from app.experimental import FEATURES

    instructions = blog.ARTICLE_INSTRUCTIONS.format(language="German" if lang == "de" else "English", spelling=blog.PROOFREAD_SPELLING[lang])
    instructions += "\n\n" + blog.EXPERIMENTAL_INSTRUCTIONS + "\n".join(f"- {label}" for _k, label, _t in FEATURES)
    prompt = "\n\n".join((f"TITLE (may be empty):\n{title}", f"SUMMARY (may be empty):\n{summary}", f"NOTES:\n{body}"))
    try:
        data = ai.json_answer(ai.generate_text(instructions, prompt, purpose="blog_article", schema=blog.ARTICLE_SCHEMA))
    except ai.AIError as e:
        flash(str(e), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    article = blog._clean(data.get("body"), 100_000).strip()
    if not article:
        flash(de_en("Die KI hat keinen Text zurückgegeben; nichts wurde geändert.",
                    "The AI did not return a text; nothing was changed."), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    setattr(entry, f"body_{lang}", article)
    if not title.strip():
        setattr(entry, f"title_{lang}", blog._one_line(data.get("title"), 200))
    if not summary.strip():
        setattr(entry, f"summary_{lang}", blog._clean(data.get("summary"), 1000).strip())
    if entry.status == BlogPost.PUBLISHED:
        entry.content_changed_at = utcnow()
    entry.updated_at, entry.updated_by_id = utcnow(), current_user.id
    db.session.commit()
    flash(de_en("Text aus Ihren Stichworten ausformuliert. Bitte lesen, prüfen und anpassen: die Stichworte sind ersetzt.",
                "Text written from your keywords. Please read, check and adjust it: the keywords are replaced."), "success")
    return redirect(url_for("blog.admin_edit", post_id=entry.id))


@bp.route("/admin/blog/<int:post_id>/proofread/<lang>", methods=["POST"])
@_admin
def admin_proofread(post_id, lang):
    """"Textkorrekturen": a light proofreading of title, teaser and text of one language (de, en) that keeps the
    author's style; only spelling, typing errors, grammar and punctuation (PROOFREAD_INSTRUCTIONS). Works on the fields
    as they are now and names what it corrected, so the author sees every change."""
    from app import ai

    if lang not in blog.PROOFREAD_SPELLING:
        abort(404)
    entry = _post_or_404(post_id)
    if "title_de" in request.form:
        _save_form(entry, request.form)
        db.session.commit()
    title, summary, body = (getattr(entry, f"{field}_{lang}") for field in ("title", "summary", "body"))
    if not (title.strip() or summary.strip() or body.strip()):
        flash(de_en("Hier steht noch kein Text zum Korrigieren.", "There is no text to correct here yet."), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    instructions = blog.PROOFREAD_INSTRUCTIONS.format(language="German" if lang == "de" else "English",
                                                 spelling=blog.PROOFREAD_SPELLING[lang])
    prompt = "\n\n".join((f"TITLE:\n{title}", f"SUMMARY:\n{summary}", f"TEXT:\n{body}"))
    try:
        data = ai.json_answer(ai.generate_text(instructions, prompt, purpose="blog_proofreading", schema=blog.PROOFREAD_SCHEMA))
    except ai.AIError as e:
        flash(str(e), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    new = (blog._one_line(data.get("title"), 200) if title.strip() else title,
           blog._clean(data.get("summary"), 1000).strip() if summary.strip() else summary,
           blog._clean(data.get("body"), 100_000).strip() if body.strip() else body)
    if not all(new[k] or not old.strip() for k, old in enumerate((title, summary, body))):
        # an empty answer for a field that has text: nothing is replaced, nothing is lost
        flash(de_en("Die KI hat keinen vollständigen Text zurückgegeben; nichts wurde geändert.",
                    "The AI did not return a complete text; nothing was changed."), "error")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    if new == (title, summary, body):
        flash(de_en("Keine Korrekturen nötig.", "No corrections needed."), "success")
        return redirect(url_for("blog.admin_edit", post_id=entry.id))
    for field, value in zip(("title", "summary", "body"), new):
        setattr(entry, f"{field}_{lang}", value)
    if entry.status == BlogPost.PUBLISHED:
        entry.content_changed_at = utcnow()
    entry.updated_at, entry.updated_by_id = utcnow(), current_user.id
    db.session.commit()
    changes = [c for c in data.get("changes") or [] if isinstance(c, dict) and c.get("before") != c.get("after")]
    named = "; ".join(de_en("„{a}“ → „{b}“", "“{a}” → “{b}”", a=c.get("before", ""), b=c.get("after", ""))
                      for c in changes[:blog.MAX_CHANGES_SHOWN])
    more = len(changes) - blog.MAX_CHANGES_SHOWN
    flash(de_en("Korrigiert ({n}): {named}{more}. Bitte prüfen: Vor dem Pfeil steht der alte Text.",
                "Corrected ({n}): {named}{more}. Please check: the old text is before the arrow.",
                n=len(changes), named=named, more=de_en(" und {k} weitere", " and {k} more", k=more) if more > 0 else "")
          if changes else de_en("Korrigiert. Bitte prüfen.", "Corrected. Please check."), "success")
    return redirect(url_for("blog.admin_edit", post_id=entry.id))
