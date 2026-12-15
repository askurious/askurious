# Files of one installation

The public code of Askurious carries no operator of its own. An installation puts its own files here, over the code,
without changing it. The authors of the code are not operators of other installations; whoever runs an installation
is its operator.

Duties of an operator:

* Fill the overlay templates with the operator's own details: legal notice (`public/_operator_imprint.html` and
  `_en`), controller and data protection officer (`public/_owner.html`), legal basis, authority, accessibility and
  enforcement (`public/_operator_*.html`, `participant/_operator*.html`), the defaults for the privacy page of every
  survey (`participant/_controller.html`, `_dpo.html`, `_authority.html`) and section 1 of the terms
  (`terms/_operator.md`, `terms/_operator_en.html`); the list below names them all.
* Check and adapt the terms of use (`licence.md`, the template of askurious.de) and the privacy page to its own
  installation, and add its own entries to the privacy concept (`privacy_concept.json`).
* Keep an operations manual of its own (servers, backups, updates, security, contacts); the code carries none.

The files:

- `templates/`: a template here takes the place of the template of the same name in `app/templates/`. Meant for the
  operator's paragraphs, which the code keeps neutral: `public/_operator_imprint.html` (and `_en`), `public/_owner.html`
  (controller and data protection officer), `public/_operator_legal_basis.html`, `public/_operator_authority.html`,
  `public/_operator_a11y.html`, `public/_operator_enforcement.html`, `participant/_operator.html`,
  `participant/_operator_a11y.html`, `participant/_operator_enforcement.html`, on the privacy page of every survey
  the controller, the data protection officer and the supervisory authority where the researchers entered none
  (`participant/_controller.html`, `participant/_dpo.html`, `participant/_authority.html`), and for section 1 of the terms
  `terms/_operator.md` and `terms/_operator_en.html`. The paths are the same as below `app/templates/`.
- `privacy_concept.json`: what the installation adds to the privacy concept (Administration > Datenschutz,
  app/privacy_concept.py, `overlay()`): per processing activity its name in the operator's catalogue and the legal
  basis the operator relies on, `{"activities": {"<key>": {"catalog": "...", "basis": "..."}}}`; a text is a string or
  `{"de": "...", "en": "..."}`, the keys are those of `ACTIVITY_META`.
- `protected_nets.txt`: the operator's own networks (its campus, its hospital), one per line, which web services in
  the flow and typed AI endpoints may never reach; `PROTECTED_NETS` in the `.env` adds further ones (config.py).
  The public code protects none of its own.

- `instruments.json`: the wording of the scales of others in the construct toolbox (GESIS/ZIS short scales, TAM,
  KUT, GDMS, ATI; the licensed constructs of the construct catalogue, app/construct_catalog.py), which the public code
  does not carry because their licences do not allow passing them on: `{"instruments": {"<key>": {"question":
  {"<lang>": "..."}, "statements": [{"<lang>": "..."}, ...]}}}`, one statement per item of the catalogue's structure, in
  its order. Without it these constructs are left out of the toolbox; the study template "Technikakzeptanz" then goes
  without them.

- `wordings/<key>/<lang>.json`: the same wordings one file per construct and language, items named by their codes,
  in the format of the wording files of the construct catalogue (askurious-constructs, `schema/wording.schema.json`):
  `{"for": "ask:bfi10@4.0", "question": "...", "items": {"BFI_1": "...", ...}}`. Where a construct has such files they
  count, else its entry in `instruments.json`, which stays readable until every installation has the folder. JSON
  instead of the catalogue's YAML: the code reads no YAML (no further library); the fields are the same, and
  `python tools/hash.py --wording <file>.json` of the catalogue gives the hash. `INSTRUMENT_WORDINGS_DIR` in the
  `.env` can name another folder. At the start the log names the constructs without a wording and those whose
  wording differs from the documented hash. A wording is used only where its SHA-256 matches the hash the catalogue documents for that language
  (askurious-constructs, `python tools/hash.py --wording`); a differing one leaves its construct out, with a warning in
  the log. `INSTRUMENT_WORDING_CHECK=0` in the `.env` switches that check off (default on).

The construct catalogue itself comes from the signed releases of askurious-constructs (app/construct_sync.py): the
installation takes the newest one every night and on "Jetzt abgleichen" under Administration › Konstrukte. In the
`.env`: `CONSTRUCTS_SOURCE=off` fetches nothing (the snapshot in the code and uploaded manifests only), a folder or a
`manifest.json` on the server (with `manifest.json.sig` next to it) instead of GitHub; `CONSTRUCTS_PIN=2026.11.0`
stays on that release. The installation checks before an export
  that none of these texts went into the code: `python tools/public_export.py --check --instruments instruments.json`.
  `INSTRUMENT_WORDINGS` in the `.env` can name another file.

- `static/instance.css`: the installation's own look for the pages anyone may open without sign-in (the start page,
  the feature list, imprint, privacy, accessibility, sources, the news; `INSTANCE_CSS_PAGES` in
  app/factory/static.py). base.html links it after the code's style sheets, at
  `/instance.css?v=<hash of its content>`, so its rules win and a changed file gets a new address. The researchers'
  pages and the surveys keep the code's look. A brand on the same installation (`data-site` on `<html>`, app/brand.py)
  gets the same file: rules meant only for the installation's own name start with `html:not([data-site])`. The file
  is loaded from the installation's own address, so it may reach no other server (fonts, images) without a change to
  the privacy texts.

- `status_dot.json`: the colours of the dot beside "Status" in the footer, which the status page draws by the state of
  the whole (app/status_node.py, `/dot.svg`): `{"ok": "#57AB27", "down": "#CC071E", "none": "#9C9E9F"}` for everything
  runs, disrupted and not known yet, each optional and written as `#rrggbb`. Only for the installation's own name; a
  further brand on it keeps the code's colours.

Settings that are plain values (imprint name and address) stay in the `.env`.

Only this README is part of the code; everything else in this folder is ignored by git (`.gitignore`). The private
repository of an installation copies its files here before the Docker build (`deploy/docker/Dockerfile` copies the
folder into the image), or sets `INSTANCE_OVERLAY` to a folder of its own.

Updates from Administration > Server ("Aktualisierung", deploy/docker/update_service.py) bring a release in on the
server itself, without the private repository at hand. There the installation's files lie in `~/askurious-env/overlay/`
(the same layout as this folder: `templates/`, `protected_nets.txt`, `privacy_concept.json`, `instruments.json`,
`wordings/`, `static/`, `status_dot.json`), and add-on modules as wheels in `~/askurious-env/modules/` with a `requirements.txt` naming each as
`./modules/<file>.whl --hash=sha256:<sum>` (what deploy-docker.sh builds from `MODULES_SRC`). A server with
`~/askurious-env/overlay-required` refuses an update without `~/askurious-env/overlay/templates`, and one whose wheels
do not match their sums or name an interface (`ASKURIOUS_API`) the release does not offer.
