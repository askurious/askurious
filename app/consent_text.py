"""The wording of the consent: the sentences of its standard text, the sentence on who runs the study, and the
sections of a text (heads, folding, joining). Pure text: no survey, no database; the element type
(app/items/consent.py) puts the parts together for a survey (design pattern review 2026-12-18, E5)."""
import re

from app.ui_i18n import tr


def people_text(researchers):
    """The people of the standard sentence on who runs the study: "Name (institution), Name"."""
    return ", ".join(r["name"] + (f" ({r['affiliation']})" if r["affiliation"] else "") for r in researchers)


def run_by_sentence(lang, people):
    """The standard sentence on who runs the study, in every survey language (catalog)."""
    return tr(lang, "Die Studie verantwortet {people}.", "The study is run by {people}.",
              people=people or tr(lang, "[Namen und Einrichtung]", "[names and institution]"))


# One person of that sentence that is not one of the known entries: a name with its institution in brackets (the
# institution may hold a bracket of its own, "RWTH (HCIC)"), or a name without a full stop. A name with a full stop
# ("Dr. Anna Beispiel", "Anna B. Beispiel") is only certain as a known entry or before its institution: otherwise the
# full stop could as well end the sentence.
_BRACKETED = re.compile(r"[^,()\n]+? \((?:[^()\n]|\([^()\n]*\))*\)")


_PLAIN = re.compile(r"[^,()\n.]+")


class RunBy:
    """Where the standard sentence on who runs the study stands in a text (start, end, group(0) as re.Match has)."""

    def __init__(self, body, start, end):
        self._body, self._start, self._end = body, start, end

    def start(self):
        return self._start

    def end(self):
        return self._end

    def group(self, _index=0):
        return self._body[self._start:self._end]


def _entries(inner, known, pos=0):
    """How `inner` (what the sentence names) splits into people: a list of "known", "bracketed" and "plain", or None
    when it is not such a list. Known entries go first; the result is the first split found."""
    rest = inner[pos:]
    for entry in known:
        if rest.startswith(entry):
            after = _after_entry(inner, known, pos + len(entry))
            if after is not None:
                return ["known", *after]
    for kind, pattern in (("bracketed", _BRACKETED), ("plain", _PLAIN)):
        found = pattern.match(inner, pos)
        if found:
            after = _after_entry(inner, known, found.end())
            if after is not None:
                return [kind, *after]
    return None


def _after_entry(inner, known, pos):
    """The rest of the split after an entry that ends at `pos`: [] at the end, the next entries after ", "."""
    if pos == len(inner):
        return []
    return _entries(inner, known, pos + 2) if inner.startswith(", ", pos) else None


def _sentence_ends(lang):
    """Starts of the standard sentences that may follow the sentence on who runs the study in its paragraph."""
    ask = tr(lang, "Bei Fragen erreichen Sie uns unter {email}.", "If you have questions, contact us at {email}.",
             email="\x00")
    starts = [ask.split("\x00")[0]]
    for sentence in (JOINT, JOINT_NO_EMAIL):
        starts.append(tr(lang, *sentence, institutions="\x00", email="\x00").split("\x00")[0])
    return [s for s in starts if s.strip()]


def _at_boundary(lang, body, end):
    """Whether the sentence ending at `end` ends its paragraph or a known standard sentence follows it."""
    rest = body[end:].lstrip(" \t")
    return not rest or rest.startswith("\n") or any(rest.startswith(s) for s in _sentence_ends(lang))


def run_by_match(lang, body, known=()):
    """The standard sentence on who runs the study in `body` (RunBy or None), only where it is certain what it names.
    `known`: how the sentence names people of the survey ("Name (institution)" and "Name"), which may hold full stops.
    The sentence is the shortest that names only known entries; otherwise the shortest that is a list of people
    at all, and that only if it cannot end earlier: its last person is in brackets or known, or nothing but the end of
    the paragraph or another standard sentence follows. A full stop in an unknown name without institution
    ("Die Studie verantwortet Dr. Anna Beispiel.") leaves it uncertain: None, the text stays (check_warnings)."""
    head, tail = run_by_sentence(lang, "\x00").split("\x00")
    known = sorted({k for k in known if k}, key=len, reverse=True)
    for begin in [m.end() for m in re.finditer(re.escape(head), body)] if head else []:
        found = _sentence_from(lang, body, begin, tail, known)
        if found:
            return RunBy(body, begin - len(head), found)
    return None


def _sentence_from(lang, body, begin, tail, known):
    """The end of the sentence whose people start at `begin`, or None (run_by_match)."""
    line_end = body.find("\n", begin)
    line_end = len(body) if line_end < 0 else line_end
    ends = []
    for m in re.finditer(re.escape(tail), body[:line_end]):
        stop = m.end()
        if m.start() > begin and (stop == len(body) or body[stop].isspace()):
            ends.append((stop, _entries(body[begin:m.start()], known)))
    parsed = [(stop, kinds) for stop, kinds in ends if kinds]
    for stop, kinds in parsed:
        if set(kinds) == {"known"}:
            return stop
    if not parsed:
        return None
    stop, kinds = parsed[0]
    if kinds[-1] != "plain" or _at_boundary(lang, body, stop):
        return stop
    # the first full stop may belong to a name: certain only when a later end closes with a known person
    return next((s for s, k in parsed[1:] if k[-1] == "known"), None)


def has_run_by(lang, body):
    """Whether `body` holds the beginning of the standard sentence on who runs the study."""
    head = run_by_sentence(lang, "\x00").split("\x00")[0]
    return bool(head) and head in body


def responsible_head(lang, body, known=()):
    """The paragraph "Kontakt" that names who runs the study (a text of before 2026-12-08) becomes "Verantwortlich",
    as in the standard text, when another paragraph "Kontakt" follows or it holds nothing but that sentence (the
    address then comes as a paragraph "Kontakt" of its own, shown_body)."""
    contact = tr(lang, "**Kontakt**", "**Contact**").rstrip("*")
    parts = body.split("\n\n")
    heads = [n for n, part in enumerate(parts) if part.lstrip().startswith(contact)]
    found = run_by_match(lang, parts[heads[0]], known) if heads else None
    part = parts[heads[0]] if heads else ""
    alone = found and not part[found.end():].strip() and part[:found.start()].strip().rstrip("*:： ") == contact
    if found and (len(heads) > 1 or alone):
        parts[heads[0]] = part.replace(contact, tr(lang, "**Verantwortlich**", "**Responsible**").rstrip("*"), 1)
    return "\n\n".join(parts)


def default_confirmation(key, lang, config):
    if key == "age":
        age = config.get("min_age") or 18  # without a minimum age the field shows the usual one, never "None" (UI/UX audit 2026-10-16)
        return tr(lang, "Ich bin mindestens {age} Jahre alt.", "I am at least {age} years old.", age=age)
    if key == "voluntary":
        return (tr(lang, "Ich nehme freiwillig teil und weiß, dass ich jederzeit ohne Nachteile abbrechen kann.", "I take part voluntarily and know that I can stop at any time without disadvantage."))
    if key == "data":
        if config.get("open_data"):
            return tr(lang, "Ich bin einverstanden, dass meine anonymen Antworten gespeichert, ausgewertet und veröffentlicht "
                      "werden.", "I agree that my anonymous answers are stored, analysed, and published.")
        return tr(lang, "Ich bin einverstanden, dass meine anonymen Antworten gespeichert und für wissenschaftliche Zwecke "
                  "ausgewertet werden.", "I agree that my anonymous answers are stored and analysed for scientific purposes.")
    if key == "special":
        return tr(lang, "Ich willige ausdrücklich ein, dass meine Angaben zu besonders geschützten Daten (etwa Gesundheit, "
                  "religiöse oder politische Überzeugungen, sexuelle Orientierung) für diese Studie verarbeitet werden "
                  "(Art. 9 Abs. 2 lit. a DSGVO).", "I expressly consent to my details on specially protected data (such as "
                  "health, religious or political beliefs, sexual orientation) being processed for this study "
                  "(Art. 9(2)(a) GDPR).")
    if key == "audio":
        return tr(lang, "Ich bin einverstanden, dass meine Stimme aufgenommen und gespeichert wird, wenn ich eine "
                  "Sprachnachricht aufnehme.", "I agree that my voice is recorded and stored when I record a voice message.")
    if key == "ai_chat":
        return tr(lang, "Ich bin einverstanden, dass meine Nachrichten an den KI-Assistenten und seine Antworten "
                  "gespeichert und für die Studie ausgewertet werden.", "I agree that my messages to the AI assistant "
                  "and its answers are stored and analysed for the study.")
    if key == "commitment":
        return (tr(lang, "Ich werde die Fragen aufmerksam und ehrlich beantworten.", "I will answer the questions carefully and honestly."))
    return ""


# Sentences of the standard text as (German, English); the other languages through the catalog (tr).
# The sentence on anonymity up to 2026-10-20: "anonym" promised too much where people name themselves in free texts.
FORMER_ANONYMOUS = ("Ihre Antworten werden anonym gespeichert. Wir speichern keine IP-Adressen und keine Angaben, die Sie "
                    "identifizieren.", "Your answers are stored anonymously. We do not store IP addresses or any "
                    "information that identifies you.")


ANONYMOUS = ("Ihre Antworten werden ohne Namen und ohne IP-Adresse gespeichert; wir speichern keine Angaben, die Sie "
             "unmittelbar identifizieren.", "Your answers are stored without your name and without your IP address; we "
             "store no information that directly identifies you.")


FREE_TEXT = ("Nennen Sie in Textfeldern bitte keine Namen und keine anderen Angaben, an denen man Sie erkennen könnte.",
             "Please do not give names or other details in text fields by which you could be recognised.")


FORMER_USE = ("Die Daten werden ausschließlich für wissenschaftliche Zwecke verwendet und nicht an Dritte weitergegeben.",
              "The data are used for scientific purposes only and are not passed on to third parties.")


USE = ("Die Daten werden ausschließlich für wissenschaftliche Zwecke verwendet.",
       "The data are used for scientific purposes only.")


# the paragraph "Datenverarbeitung und Ihre Rechte" (Consent.rights_paragraph)
RECIPIENTS = ("Die Antworten liegen auf dem Server der Plattform; deren Betreiber verarbeitet sie nur im Auftrag der "
              "Verantwortlichen der Befragung.", "The answers lie on the server of the platform; its operator processes "
              "them only on behalf of those responsible for the survey.")


KEPT = ("Ohne festgelegte Frist werden die Antworten aufbewahrt, solange sie für die Studie und die Überprüfung ihrer "
        "Ergebnisse gebraucht werden, nach den Regeln guter wissenschaftlicher Praxis in der Regel zehn Jahre, und danach "
        "gelöscht.", "Without a set period, the answers are kept as long as they are needed for the study and for checking "
        "its results, under the rules of good scientific practice usually ten years, and then deleted.")


# with the switch for special categories (Art. 9 GDPR; L8): the explicit consent with a tick of its own
SPECIAL = ("Die Befragung fragt auch nach besonders geschützten Angaben, etwa zur Gesundheit, zu religiösen oder "
           "politischen Überzeugungen oder zur sexuellen Orientierung. Für diese Angaben ist Grundlage Ihre ausdrückliche "
           "Einwilligung (Art. 9 Abs. 2 lit. a DSGVO), die Sie mit einem eigenen Häkchen geben.", "The survey also asks "
           "for specially protected details, such as on health, religious or political beliefs or sexual orientation. "
           "For these details the legal basis is your explicit consent (Art. 9(2)(a) GDPR), which you give with a tick "
           "of its own.")


# open data with voice messages (L9): the recordings stay on the platform (app/zenodo.py publishes none)
VOICE_NOT_PUBLISHED = ("Tonaufnahmen werden nicht veröffentlicht, nur anonyme Daten.",
                       "Voice recordings are not published, only anonymous data.")


LEGAL_BASIS = ("Grundlage ist Ihre Einwilligung (Art. 6 Abs. 1 lit. a DSGVO).",
               "The legal basis is your consent (Art. 6(1)(a) GDPR).")


# up to 2026-11-12 "by stopping the survey": stopping keeps what was sent; FORMER_WITHDRAWAL upgrades drafts
FORMER_WITHDRAWAL = ("Sie können Ihre Einwilligung jederzeit mit Wirkung für die Zukunft widerrufen, indem Sie die Befragung "
                     "abbrechen oder Ihre Antworten löschen. Die Rechtmäßigkeit der Verarbeitung bis zum Widerruf bleibt davon "
                     "unberührt.",
                     "You can withdraw your consent at any time with effect for the future by stopping the survey or deleting your "
                     "answers. This does not affect the lawfulness of the processing up to the withdrawal.")


# from 2026-11-12 up to 2026-12-19: "werden auch sie gelöscht" left open what "sie" were (Ralf 2026-12-19);
# upgrade_body gives drafts the sentence of WITHDRAWAL instead
WITHDRAWAL_2026_11 = ("Sie können Ihre Einwilligung jederzeit mit Wirkung für die Zukunft widerrufen. Brechen Sie die "
                      "Befragung ab, werden keine weiteren Antworten erhoben; was Sie bis dahin gesendet haben, bleibt "
                      "gespeichert und kann ausgewertet werden. Löschen Sie Ihre Antworten, solange die Befragung bei Ihnen "
                      "geöffnet ist, werden auch sie gelöscht. Die Rechtmäßigkeit der Verarbeitung bis zum Widerruf bleibt "
                      "davon unberührt.",
                      "You can withdraw your consent at any time with effect for the future. If you stop the survey, no "
                      "further answers are collected; what you have sent until then stays stored and may be analysed. If you "
                      "delete your answers while the survey is open on your device, they are deleted too. This does not "
                      "affect the lawfulness of the processing up to the withdrawal.")


WITHDRAWAL = ("Sie können Ihre Einwilligung jederzeit mit Wirkung für die Zukunft widerrufen. Brechen Sie die Befragung ab, "
              "werden keine weiteren Antworten erhoben; was Sie bis dahin gesendet haben, bleibt gespeichert und kann "
              "ausgewertet werden. Löschen Sie Ihre Antworten dagegen, solange die Befragung bei Ihnen geöffnet ist, werden "
              "auch die bereits gesendeten Antworten gelöscht und nicht ausgewertet. Die Rechtmäßigkeit der Verarbeitung "
              "bis zum Widerruf bleibt davon unberührt.",
              "You can withdraw your consent at any time with effect for the future. If you stop the survey, no further "
              "answers are collected; what you have sent until then stays stored and may be analysed. If, instead, you "
              "delete your answers while the survey is open on your device, the answers you have already sent are deleted "
              "as well and are not analysed. This does not affect the lawfulness of the processing up to the withdrawal.")


RIGHTS = ("Wer im Sinne der DSGVO verantwortlich ist, wie Sie die Datenschutzbeauftragte erreichen und welche Rechte Sie "
          "haben, etwa auf Auskunft, Löschung oder Beschwerde bei einer Aufsichtsbehörde, steht auf der Datenschutzseite "
          "dieser Befragung.", "Who is the controller under the GDPR, how to reach the data protection officer and which "
          "rights you have, such as access, erasure or a complaint to a supervisory authority, is set out on the privacy "
          "page of this survey.")


# the sentence of the privacy page (participant/privacy.html) on the AI help in coding free texts, word for word
AI_CODING = ("Antworten auf offene Fragen (Freitexte) können für die Auswertung an den KI-Dienst von OpenAI übermittelt "
             "werden, der Vorschläge für Kategorien macht. Übermittelt werden nur die Antworttexte, ohne weitere Angaben zu "
             "Ihrer Teilnahme; OpenAI speichert sie nicht für spätere Abrufe und verwendet sie nicht zum Training. Zur "
             "Missbrauchskontrolle bewahrt OpenAI sie bis zu 30 Tage auf. Haben die Forschenden einen eigenen KI-Zugang "
             "eingetragen (z. B. KI:connect.nrw), gehen die Texte stattdessen an diesen Anbieter, und es gelten dessen "
             "Bedingungen.",
             "Answers to open questions (free text) may be sent to the AI service of OpenAI for the analysis, which "
             "suggests categories. Only the answer texts are sent, without any other details of your participation; "
             "OpenAI does not store them for later retrieval and does not use them for training. To monitor abuse, OpenAI "
             "keeps them for up to 30 days. If the researchers have entered their own AI access (e.g. KI:connect.nrw), "
             "the texts go to that provider instead, under its terms.")


# the deletion code before the end: the link at the foot of the participant pages (participate.page, erase_link)
EARLY_CODE = ("Schon während der Befragung zeigt der Link „Meine Angaben löschen“ unten auf jeder Seite Ihren Löschcode.",
              "During the survey, the link “Delete my answers” at the bottom of every page already shows your deletion "
              "code.")


# after the sentence that names an own AI access: the provider is the researchers' choice and may sit outside the EU
# an AI agent of the researchers (MCP, scope texts:ai; MCP concept E9): confirmed as the recipient ai_access.AGENT
AI_CODING_AGENT = ('Antworten auf offene Fragen (Freitexte) können für die Auswertung auch an einen KI-Agenten übermittelt werden, den die Forschenden gewählt haben, und von dort an dessen KI-Anbieter, der seinen Sitz auch außerhalb der EU, etwa in den USA, haben kann; die Texte werden dann dorthin übermittelt. Er macht Vorschläge für Kategorien; die Entscheidung treffen die Forschenden. Übermittelt werden nur die Antworttexte, ohne weitere Angaben zu Ihrer Teilnahme und mit unkenntlich gemachten E-Mail-Adressen, Telefonnummern und Webadressen; es gelten die Bedingungen dieses Anbieters.',
                   'Answers to open questions (free text) may also be sent, for the analysis, to an AI agent the researchers chose, and from there to its AI provider, which may be based outside the EU, for instance in the USA; the texts are then transferred there. It suggests categories; the researchers decide. Only the answer texts are sent, without any other details of your participation and with e-mail addresses, phone numbers and web addresses made unrecognisable; the terms of this provider apply.')


# the same agent with the whole data set, masked (ai_access.AGENT_DATA; app/api/tools_page.py, Ralf 2026-12-12)
AI_DATA_AGENT = ('Ihre Antworten (der Datensatz, auch Freitexte) können für die Auswertung auch an einen KI-Agenten übermittelt werden, den die Forschenden gewählt haben, und von dort an dessen KI-Anbieter, der seinen Sitz auch außerhalb der EU, etwa in den USA, haben kann; die Daten werden dann dorthin übermittelt. Übermittelt werden sie ohne Teilnahmenummer, Zeitpunkte, technische Angaben, Standort, Postleitzahl, persönlichen Code und Sprachaufnahmen und mit unkenntlich gemachten E-Mail-Adressen, Telefonnummern und Webadressen; es gelten die Bedingungen dieses Anbieters.',
                 'Your answers (the data set, free text included) may also be sent, for the analysis, to an AI agent the researchers chose, and from there to its AI provider, which may be based outside the EU, for instance in the USA; the data are then transferred there. They are sent without your participation number, times, technical details, location, postcode, personal code and voice recordings, and with e-mail addresses, phone numbers and web addresses made unrecognisable; the terms of this provider apply.')


THIRD_COUNTRY = ("Sitzt dieser Anbieter außerhalb der EU, etwa in den USA, werden die Texte dorthin übermittelt.",
                 "If this provider is based outside the EU, for instance in the USA, the texts are transferred there.")


# researchers of several institutions (Art. 26 (2) GDPR): all institutions and one point of contact
JOINT = ("Die beteiligten Einrichtungen ({institutions}) sind gemeinsam für die Verarbeitung verantwortlich (Art. 26 "
         "DSGVO). Anlaufstelle für alle Anliegen, auch zu Ihren Rechten, ist {email}.", "The institutions involved "
         "({institutions}) are joint controllers of the processing (Art. 26 GDPR). The point of contact for all "
         "matters, including your rights, is {email}.")


JOINT_NO_EMAIL = ("Die beteiligten Einrichtungen ({institutions}) sind gemeinsam für die Verarbeitung verantwortlich "
                  "(Art. 26 DSGVO). Ihre Rechte können Sie bei jeder von ihnen geltend machen.", "The institutions "
                  "involved ({institutions}) are joint controllers of the processing (Art. 26 GDPR). You can exercise "
                  "your rights with each of them.")


def joint_sentence(lang, institutions, email):
    """The sentence on joint controllers for the paragraph "Kontakt"; "" for one institution."""
    if not institutions:
        return ""
    listed = ", ".join(institutions)
    return tr(lang, *JOINT, institutions=listed, email=email) if email else tr(lang, *JOINT_NO_EMAIL, institutions=listed)


# since 2026-10-21 the AI coding help runs only over the researchers' own access (app/coding_ai.py): the provider named
AI_CODING_OWN = ("Antworten auf offene Fragen (Freitexte) können für die Auswertung an den KI-Dienst {to} übermittelt "
                 "werden, der Vorschläge für Kategorien macht. Übermittelt werden nur die Antworttexte, ohne weitere "
                 "Angaben zu Ihrer Teilnahme; es gelten die Bedingungen dieses Anbieters.",
                 "Answers to open questions (free text) may be sent to the AI service {to} for the analysis, which "
                 "suggests categories. Only the answer texts are sent, without any other details of your participation; "
                 "the terms of this provider apply.")


def anonymous_sentence(lang):
    return tr(lang, *ANONYMOUS) + " " + tr(lang, *FREE_TEXT)


def use_sentence(lang, passed_on):
    """"Verwendung der Daten" without open data: "not passed on to third parties" only where nothing goes anywhere
    else (pooled constructs, a web service, another website, the AI help)."""
    return tr(lang, *USE) if passed_on else tr(lang, *FORMER_USE)


def passes_on(f):
    """Whether something goes to a recipient outside the platform: a web service, another website, the AI help for
    coding, the KI-Chat's model or the AI that reads the handwriting of paper questionnaires."""
    return bool(f.get("web_service") or f.get("external_website") or f.get("ai_coding") or f.get("ai_chat")
                or f.get("ai_handwriting"))


def funding_line(funder, grant, survey=None):
    """The line the consent names: "Deutsche Forschungsgemeinschaft, Förderkennzeichen 123456789"."""
    if not funder:
        return grant
    if not grant:
        return funder
    en = survey is not None and (survey.default_language or "de").split("-")[0] != "de"
    return f"{funder}, {'grant number' if en else 'Förderkennzeichen'} {grant}"


# the facts on publishing the data; fixed after the first real consent (apply_facts)
OPEN_DATA_FACTS = ("open_data", "repository", "license")


DEFAULT_TEXTS = {
    "de": {
        "question": "Einwilligungserklärung",
        "agree": "Weiter",
        "disagree": "Ich möchte nicht teilnehmen",
        "agree_note": "Mit „Weiter“ bestätigen Sie, dass Sie die Informationen gelesen haben und der Teilnahme "
                      "zustimmen.",
        "compensation": "",
        "body": "",
    },
    "en": {
        "question": "Informed consent",
        "agree": "Next",
        "disagree": "I do not want to take part",
        "agree_note": "By clicking “Next” you confirm that you have read the information and agree to take part.",
        "compensation": "",
        "body": "",
    },
}


# the standard wordings before the step got one name on every page ("Weiter", UI/UX audit W53): consents made with
# them still count as unchanged, so a language switched on later shows its own standard wording (Item.t, W44)
FORMER_TEXTS = {
    "de": {"agree": "Fortsetzen",
           "agree_note": "Mit „Fortsetzen“ bestätigen Sie, dass Sie die Informationen gelesen haben und der Teilnahme "
                         "zustimmen."},
    "de-du": {"agree": "Fortsetzen",
              "agree_note": "Mit „Fortsetzen“ bestätigst du, dass du die Informationen gelesen hast und der Teilnahme "
                            "zustimmst."},
    "en": {"agree": "Continue",
           "agree_note": "By clicking “Continue” you confirm that you have read the information and agree to take part."},
}


# words with which a text of its own speaks of the deletion code (pre-launch check; ConsentType.shown_body)
ERASE_WORDS = ("löschcode", "lösch-code", "code zum löschen", "deletion code", "code to delete")


FOLD = "fold_sections"  # config: the participant page shows the core open and folds the rest at its end (folded_body)


# Ralf 2026-12-14/15 (layered notice, WP260 of the Art. 29 group, taken over by the EDPB): everything needed to decide
# stays in view up to "Kontakt"; only the details of what is also recorded and the separate details fold, after it.
# A one-sentence paragraph joins an open one instead of folding: (paragraph, the paragraphs it joins, in their order)
JOINED = ((("**Ethische Prüfung**", "**Ethics review**"), (("**Worum geht es?**", "**What is this study about?**"),)),
          (("**Vergütung**", "**Compensation**"), (("**Ablauf und Dauer**", "**Procedure and duration**"),)),
          (("**Gleiche Fragen in mehreren Befragungen**", "**The same questions in several surveys**"),
           (("**Verwendung der Daten**", "**Use of the data**"), ("**Open Data**", "**Open data**"))))


FOLDED_HEADS = (("**Getrennte Angaben**", "**Separate details**"),)


PRIVACY_HEADS = (("**Anonymität und Datenschutz**", "**Anonymity and data protection**"),
                 ("**Pseudonymität und Datenschutz**", "**Pseudonymity and data protection**"))


USE_HEADS = (("**Verwendung der Daten**", "**Use of the data**"), ("**Open Data**", "**Open data**"))


RIGHTS_HEADS = (("**Datenverarbeitung und Ihre Rechte**", "**Data processing and your rights**"),)


RESPONSIBLE_HEADS = (("**Verantwortlich**", "**Responsible**"), ("**Kontakt**", "**Contact**"))


WITHDRAW_HEAD = ("**Widerruf und Löschen**", "**Withdrawal and deletion**")


RECORDED_HEAD = ("Was zusätzlich erfasst wird", "What else we record")


# the open line in the paragraph on anonymity that names what the folded section tells in detail (E5): one phrase per
# key of Consent.recorded, in its order
RECORDED_LINE = ("Außer Ihren Antworten erfassen wir {items}; Einzelheiten stehen am Ende unter „{head}“.",
                 "Besides your answers we record {items}; the details are at the end under “{head}”.")


RECORDED_WORDS = {
    "technical": ("Gerät und Browser in groben Klassen", "device and browser in coarse classes"),
    "page_times": ("die Zeit je Seite", "the time per page"),
    "block_load": ("eine kurze Zwischenspeicherung Ihrer Antworten in diesem Tab",
                   "a brief copy of your answers in this browser tab"),
    "media_playback": ("wie Sie Video oder Ton abspielen", "how you play the video or audio"),
    "focus_paste": ("wie oft Sie Fenster oder Tab wechseln und Text einfügen",
                    "how often you switch window or tab and paste text"),
    "focus_inputs": ("die Zahl der Eingaben in Textfeldern", "the number of inputs in text fields"),
    "automation_check": ("eine für Menschen unsichtbare Prüfung auf automatisch ausgefüllte Antworten",
                         "a check, invisible to people, for automatically filled-in answers"),
    "repeat_marker": ("ein Cookie gegen doppelte Teilnahme ({days} Tage)", "a cookie against taking part twice ({days} days)"),
    "ip_region": ("Land und Bundesland aus Ihrer IP-Adresse, nicht die Adresse selbst",
                  "country and federal state from your IP address, not the address itself"),
    "display_mode": ("ob Sie die helle oder dunkle Darstellung sahen", "whether you saw the light or dark display"),
}


# the sentences of the standard text on deleting (shown_body swaps the first two): with WITHDRAWAL they make the
# paragraph "Widerruf und Löschen" of the participant page (E8)
DELETE_CODE = ("Sie können Ihre Antworten nachträglich selbst löschen: Am Ende der Befragung erhalten Sie dafür "
               "einen Löschcode, der nur Ihnen angezeigt wird; eingelöst wird er auf der Datenschutzseite dieser "
               "Befragung. Ohne diesen Code lassen sich Ihre Antworten nicht mehr Ihnen zuordnen. Was bis dahin "
               "ausgewertet oder veröffentlicht wurde, lässt sich nicht zurückholen.", "You can delete your answers "
               "yourself later: at the end of the survey you are given a deletion code for this, shown to you only; you "
               "use it on the privacy page of this survey. Without this code your answers can no longer be linked to "
               "you. What has been analysed or published by then cannot be taken back.")


DELETE_BROWSER = ("In dem Browser, in dem Sie teilnehmen, können Sie Ihre Antworten bis 15 Minuten nach der "
                  "Teilnahme über die Datenschutzseite dieser Befragung selbst löschen. Danach lassen sie sich "
                  "Ihnen nicht mehr zuordnen und deshalb nicht mehr einzeln löschen.", "In the browser you take "
                  "part with, you can delete your answers yourself on the privacy page of this survey for up to "
                  "15 minutes after taking part. After that they can no longer be linked to you and therefore cannot "
                  "be deleted individually.")


DIARY_LEAVE = ("In der App können Sie die Studie jederzeit verlassen und alle Ihre Antworten löschen.",
               "In the app you can leave the study at any time and delete all your answers.")


# the words of the standard text that become the link to the privacy page of the survey (E6)
PRIVACY_PAGE = ("Datenschutzseite dieser Befragung", "privacy page of this survey")


_HEAD = re.compile(r"\*\*(.+?)\*\*[ \t]*\n?")


def head_label(head):
    """A heading of the standard text without its bold marks and closing colon ("**Vergütung:**" → "Vergütung")."""
    return head.replace("**", "").strip().rstrip(":：").strip()


def fold(summary, text):
    return f"<details>\n<summary>{summary}</summary>\n\n{text.strip()}\n\n</details>"


def _labels(lang, heads):
    return {head_label(tr(lang, *h)) for h in heads}


def _head_of(part):
    """The heading of a paragraph and the text after it: ("Vergütung", "Für die …"), or ("", part)."""
    m = _HEAD.match(part.lstrip())
    return (head_label(m.group(1)), part.lstrip()[m.end():]) if m else ("", part)


def find_part(parts, labels):
    """The index of the first paragraph whose heading is one of `labels`, in the order of `labels`, or None."""
    for label in labels:
        at = next((n for n, p in enumerate(parts) if _head_of(p)[0] == label), None)
        if at is not None:
            return at
    return None


def append_to(part, text):
    return part.rstrip() + " " + " ".join(text.split())


def without_sentences(part, sentences):
    for s in sentences:
        part = part.replace(" " + s, "").replace(s, "")
    return part


def join_short(lang, parts):
    """E2-E4: ethics, compensation and the same questions as sentences of the open paragraph they belong to; one
    whose paragraph is missing stays where it is, open."""
    for head, targets in JOINED:
        at = find_part(parts, [head_label(tr(lang, *head))])
        to = find_part(parts, [head_label(tr(lang, *t)) for t in targets])
        rest = _head_of(parts[at])[1].strip() if at is not None else ""
        if at is None or to is None or not rest:
            continue
        parts[to] = append_to(parts[to], rest)
        del parts[at]
    return parts


def fold_heads(lang, parts):
    """The paragraphs of FOLDED_HEADS out of the text, as sections to unfold for its end."""
    folded, kept = [], []
    labels = _labels(lang, FOLDED_HEADS)
    for part in parts:
        label, rest = _head_of(part)
        if label in labels and rest.strip():
            folded.append(fold(label, rest))
        else:
            kept.append(part)
    return kept, folded


def list_words(lang, words):
    """"a, b und c" in `lang` (Chinese 、 and 和, Arabic ، and و)."""
    comma = "、" if lang == "zh-Hans" else "، " if lang == "ar" else ", "
    if len(words) < 2:
        return "".join(words)
    last = "和" if lang == "zh-Hans" else tr(lang, " und ", " and ")
    return comma.join(words[:-1]) + last + words[-1]


def like_part(source, head, text, lang):
    """A paragraph `head` + `text` in the style of `source`: "**Label**" + line break, or compact "**Label:** text"."""
    part = head + "\n" + text
    full = re.match(r"\s*\*\*[^*]+\*\*\n", source)
    return part if full else compact(part, lang)


def compact(part, lang):
    """A paragraph "**Label**" + line break + text of the standard text in the compact style "**Label:** text"."""
    m = re.match(r"\*\*(.+?)\*\*\n", part)
    if not m:
        return part
    label = m.group(1).strip()
    label = label if label.endswith(("?", ":", "？", "：")) else label + ("：" if lang == "zh-Hans" else ":")
    return f"**{label}** " + part[m.end():].replace("\n", " ")


# the paragraph of the former standard text (up to 2026-10-04), also in the compact form "**Label:** text"
LEGACY_POOL = re.compile(r"(?:^|\n\n)\*\*(?:Standardisierte Fragebögen|Standardised questionnaires):?\*\*.*?(?=\n\n|\Z)", re.S)


def strip_legacy_pool(body):
    """The consent text without the paragraph of the former standard text on pooled constructs."""
    return LEGACY_POOL.sub("", body or "").strip("\n")


def pool_text(lang, names):
    """The fixed paragraph on pooled constructs (Consent.pool_notice) in the formatting of the consent text: only
    what consent needs (what, by whom, pseudonymised, legal basis, deletion); the details stand on the privacy page
    of the survey (participant/privacy.html)."""
    return tr(lang, "**Standardisierte Fragebögen**\n"
              "Der Fragebogen enthält standardisierte Elemente ({listed}). Ihre Antworten darauf kann der Betreiber der "
              "Plattform nach Ende der Befragung zusammen mit anderen Befragungen auswerten (Metaanalysen), stets "
              "pseudonymisiert. Grundlage ist Ihre Einwilligung (Art. 6 Abs. 1 lit. a DSGVO); löschen Sie Ihre Antworten, "
              "gilt das auch für diese Auswertung.",
              "**Standardised questionnaires**\n"
              "The questionnaire contains standardised elements ({listed}). After the survey has ended, the platform "
              "operator may analyse your answers to them together with other surveys (meta-analyses), always "
              "pseudonymised. The legal basis is your consent (Art. 6(1)(a) GDPR); if you delete your answers, this "
              "applies to this analysis as well.", listed=", ".join(names))


# The former standard sentence said answers could never be deleted; participants can, in the same browser for 15 minutes
# (UI audit 2026-10-04, R48). Drafts get the new sentence, started surveys keep what participants agreed to.
NO_DELETION = {
    "Weil die Daten anonym sind, können einzelne Antworten nach dem Absenden nicht mehr Ihnen zugeordnet und daher "
    "auch nicht gelöscht werden.":
        "In dem Browser, in dem Sie teilnehmen, können Sie Ihre Antworten bis 15 Minuten nach der Teilnahme über die "
        "Datenschutzseite dieser Befragung selbst löschen. Danach lassen sie sich Ihnen nicht mehr zuordnen und deshalb "
        "nicht mehr einzeln löschen.",
    "Because the data are anonymous, individual answers cannot be linked to you after submission and therefore "
    "cannot be deleted.":
        "In the browser you take part with, you can delete your answers yourself on the privacy page of this survey "
        "for up to 15 minutes after taking part. After that they can no longer be linked to you and therefore cannot be "
        "deleted individually.",
}


def fix_no_deletion(body):
    for old, new in NO_DELETION.items():
        body = body.replace(old, new)
    return body
