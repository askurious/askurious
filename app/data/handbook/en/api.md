# Program access (interface)

With program access a script or program loads surveys, data sets, interviews and metadata straight from Askurious, without downloading by hand each time. The interface lives under `/api/v1`, speaks JSON and gives the same files as the buttons under “Export”. Its description is machine-readable at [/api/v1/openapi.json](/api/v1/openapi.json) (OpenAPI 3.1) and below as a reference; both are made from the same list of requests.

## 1. Creating a token

Under Account › Connections › **Program access (MCP)**, “Create token” opens a dialog: a name (what for), the validity (90 days by default, at most 365), the **scopes** and the surveys (all or only chosen ones). You also confirm that data leave the platform through the token and that you are responsible for the program. Creating one needs a recent sign-in.

Under each token, **Recent calls** unfolds the last 20 requests and tool calls from the access log: time, kind, survey and scope or tool.

The token (it starts with `askpt_`) is shown exactly once; Askurious stores only a checksum. Keep it as an environment variable, for example `ASKURIOUS_TOKEN` in the file `.Renviron`, not in the script. Next to the token the notice gives what a program needs besides it: the address for AI agents (`…/mcp`), the address for scripts (`…/api/v1`) and the header `Authorization: Bearer <token>`, and to copy an MCP configuration as JSON, the command for Claude Code and a request with curl, each with the token in it.

A token stands for you: it reads what you may read, and never more. Your role in each survey is checked at every request. The token ends when it expires, when it is revoked, when you change your password, with “Sign out everywhere”, when the account is blocked or its period ends, when the account is deleted and when the admins of your organisation switch program access off.

## 2. Scopes

A scope says what a token may do, not through which door: the same scopes hold for scripts through `/api/v1` and for AI agents through the agent interface (MCP). In the dialog they stand as a table: surveys, data, interviews and audio recordings, each with “read”, “edit” and “create” where that exists; below it two ticks of their own for what leaves the platform or costs (“generate images”, “pass answers and interviews to AI”) and, for admins, “read monitoring”. Only “read surveys” is ticked at the start.

| Scope | allows | Role in the survey |
|---|---|---|
| `surveys:read` | list, details, questionnaire, columns, metadata (DDI, CDIF), state of fieldwork, participation link, check before the start, reading translations; what the editor shows an agent | View (questionnaire as file: Edit) |
| `surveys:write` | edit drafts: translations, blocks, elements, constructs, flow, settings, languages, image style, guide topics and questions, questions and slides of live polls, undo and redo, dummy data | Edit |
| `surveys:create` | create new drafts: read in survey files and interview guides; empty drafts of every kind (questionnaire, diary study, guide, live poll); includes `surveys:write` and `surveys:read`; only in tokens not limited to surveys | Edit (and the right to create surveys) |
| `data:read` | data set (JSON, CSV, .rds, .sav, .dta), codebook, results tables, results per question in numbers (`results/summary`; numbers under 5 as “< 5”), model results in numbers (`results/models`: part-worths and importances of the HB estimates, fit of the structural equation model, counts of the quality assurance, as far as the page “Results” computed them; under 5 persons “< 5”), cross tables with significance letters (`results/crosstabs`, tool `get_crosstabs`: up to three group variables side by side with “Total”, unweighted; numbers under 5 as “< 5”) | Edit |
| `interviews:read` | interviews, transcripts, analyses “Coding interviews” | Edit |
| `interviews:write` | upload transcripts of interviews | Edit |
| `audio:read` | audio recordings of interviews | Edit |
| `audio:write` | upload audio recordings of interviews | Edit |
| `images` | generate pictures for image elements; the prompt goes to the platform’s image model; only together with `surveys:write` | Edit |
| `texts:ai` | “pass answers and interviews to AI”: through MCP read the data set (with `data:read`), open answers, checked transcripts and codings (with `interviews:read`), masked, with `audio:read` also recordings unmasked, and suggest codings; the data go to the program’s AI provider, often outside the EU; a tick of its own with a confirmation, can be switched off by the organisation, see [AI in Askurious](ai.md) | Edit |
| `links:write` | “manage participation links”: make own links for people with names (also during fieldwork), rename them, put them into groups, set the target per person and the maximum per link, make dashboards per link and the link “Status for everyone”; read the links with their addresses, dashboard addresses and numbers (under 5 as “< 5”). The names go to the program and its AI provider. Removing a link is only possible in the interface | Admin |
| `monitoring:read` | use as counts (`GET /api/v1/monitoring`: 31 days, 168 hours, 96 quarter hours, participations running, the same day a week ago until the same time; for the whole platform also the open feedback per kind and the new feedback of the last 7 days, only as counts) and the state of the services, for instance for a desk display, with the organisations the person administers: site admins see the whole platform (with `?org=` one organisation), admins of an organisation their organisation; only in tokens of their own, never through OAuth; when it is made, the page shows once a QR code that sets up the Android app “Askurious Dashboard” | none (admin of the platform or of an organisation) |

Tokens created before 12 December 2026 and programs with sign-in keep everything they could do: a scope with an old name counts as the new ones it stands for (`agent:read` as `surveys:read`; `agent:edit` as `surveys:write`; `agent:create` as `surveys:create`; `drafts:write` as `surveys:create`, `interviews:write` and `audio:write`; `agent:images` as `images`; `agent:data` as `texts:ai`). The list under Account › Connections and `GET /api/v1/me` give the new names.

The AI agent interface (MCP) takes the same tokens with the same scopes; the reference below names the tool beside the request that answers the same question. With `surveys:write` an agent changes draft questionnaires and interview guides; every change is a step in the history with the token’s name, and the tool `undo` takes back the last step while it was made by this token, in a questionnaire as in a guide. `redo` makes a step taken back that way again, as long as nothing was changed after it. Steps of people are taken back in the editor or on the guide page; an agent does not change running guides. With `surveys:create`, `create_survey` creates a questionnaire, with `kind` also a diary study (`diary`), an interview guide (`interview_guide`) or a live poll (`live_poll`), as the page “New” of that kind does. With `texts`, `create_survey` makes a guide for analysing existing texts, as the start card “Analyse existing texts” does; `upload_text` (`POST …/interviews/texts`, scope `interviews:write`, with the confirmation of legal basis and pseudonymisation) then adds an interview with a checked transcript per text, and `create_coding` creates the analysis. Of a live poll an agent adds questions and slides and changes, moves and deletes them (`add_item`, `update_item`, `move_item`, `delete_item`, `apply_changes`, `undo`, `redo`; `list_element_types` names the types), but not while a run is on, that is while a question is on the screen or a block is running: then the interface refuses every change, and reading still works. With `apply_changes` an agent makes up to 50 changes of a questionnaire at once: all or nothing, and in the history one step that `undo` takes back as a whole. For a test run `generate_dummies` fills a draft with dummy participations in the background (like “Create dummy data” on the page Data collection, with the same limits); `dummy_progress` says how far it is. With `add_language` an agent adds a language to a draft (role Admin, like the settings), which it then fills with `set_translation`. An agent does not read the wording of instruments without a general publication permission, and it sees small numbers of participations in breakdowns as “< 5”. An agent changes a survey at most 300 times an hour, all tokens together. Besides the tools the interface offers resources (the handbook and the glossary in your language, the element types, the questionnaire and the codebook of a survey under `askurious://surveys/{id}/questionnaire` and `/codebook`, with the same checks as the tools) and five templates of instructions: check questionnaire, translate, guide from research question, summarise results, hypotheses from research question (suggests hypotheses for the research question and the questionnaire and enters them only once you agree).

**Research plan.** `get_study_plan` (`GET …/plan`) reads the research plan of a survey in the outline of “study_plan” of the survey file: research question, goals, design, sample, hypotheses with their variable names, exclusion rules, Holm correction, the settings of the models and the deviations after the start (without the names of the people who made them). What Askurious computes from it stands apart under `computed`: per hypothesis the labels of its variables, the suggested method, the sample size it needs and what is still missing; for the whole plan the largest sample size needed with and without the expected exclusions, the findings of the check before the start and the state of the power simulations. The drawing of the model is not given out. `list_preregistrations` (`GET …/preregistrations`) names the pre-registrations frozen at the start with version, time, SHA-256, whether the timestamp is there and what has changed since; a program fetches the ZIP file with `GET …/preregistrations/{snapshot}`, an AI agent gets it only as a link fetched once, and not for licensed instruments. `start_power_simulation` (`POST …/plan/simulation`, role Edit, scope `surveys:write`) starts the power simulation as “Check power by simulation” on the page Research plan does, for the structural equation model (`sem`) or the panel model (`panel`), also after the start, since it does not change the plan; at most 20 starts per person and day. In a draft `update_study_plan` (`PATCH …/plan`), `add_hypothesis` (`POST …/plan/hypotheses`), `update_hypothesis` and `delete_hypothesis` (`PATCH` and `DELETE …/plan/hypotheses/{hid}`) change the plan (role Edit, scope `surveys:write`): only what is given, by the same rules as the survey file; a variable name the plan cannot name is refused with the list of possible ones. Each change is a step that `undo` takes back, and all four also go into `apply_changes`. The sample target is `sample.target`. After the start the plan changes only on the page Research plan, where every change is listed as a deviation from the pre-registration. `get_hypothesis_results` (`GET …/results/hypotheses`, with “read data”, role Edit) gives the results of the hypotheses as the results page tests them for the saved data pool: per hypothesis the verdict, method, n, p and Holm-adjusted p, effect, Bayes factor BF10, equivalence test, the groups compared and the sentence in APA style; hypotheses added after the start are marked explorative. Groups under 5 participations come as “< 5” without figures. Large surveys are computed in the background as for `get_results`.

Never through the interface: contact data of participants, IP addresses, keys and tokens, deletion codes, the people behind interviewer links. **Editing at the same time.** Every read of a draft, element, interview guide, dashboard or quota names its version (`version`; through `/api/v1` also as the header `ETag`, for the questionnaire and the guide only there), and every answer of a change names the new one. Every writing tool that names a survey takes the version it builds on: as the MCP argument `if_version`, through `/api/v1` as the header `If-Match` (or in the JSON object). It always means the most specific thing the call names: dashboard, quota, element, otherwise the survey. If that changed in the meantime, for instance because someone saved in the editor, nothing changes: `/api/v1` answers 412 with the current version in the member `version` and in the `ETag`, MCP with an error that names it (also under `_meta`, `de.askurious/version`). Then read again and decide. Without a version the change is made as before.

**Repeating safely.** Every writing call takes a key of your choice for this one change, such as a UUID: through `/api/v1` the header `Idempotency-Key`, through MCP the argument `idempotency_key`. If the same key comes again from the same token within 24 hours with the same arguments, for instance because the first answer got lost, Askurious gives the stored first answer (with `"replayed": true`) and changes nothing a second time; the same key with other arguments is refused (422). A refusal and a dry run are not stored, and the key of a new webhook is only in the first answer. Without a key every call works as before.

**Dry run.** Every writing tool and each of its requests takes `dry_run: true` (in the JSON object, as an MCP argument or as `?dry_run=true`, which also works for `DELETE`): the same function runs with the same checks, then everything is rolled back. Nothing stays, no undo step is made, nothing is started, and the log names the call a “dry run” (Probelauf). The answer is the one the change would give, with `"dry_run": true` and, where it concerns a survey, under `changes` the places of the questionnaire (as `get_survey` reads it) that would change, each with `path`, `before` and `after` (at most 200). A refusal comes as 422 as usual. The tools that start something outside the database themselves have no dry run: dummy data, generating images, AI suggestions of the coding help and duplicating.

Starting or ending fieldwork, deleting, the consent and the people involved stay in the user interface.

## 3. Authentication, limits, errors

The token goes in the header `Authorization: Bearer askpt_…`. A token in the address is refused (400), and so is a request from a web page of another address (403). The interface reads no cookies.

The number of requests per hour is limited per token and per person (by default 1000 per token and 3000 per person). Beyond it the interface answers 429 and names the seconds until the next try in the header `Retry-After`.

Errors come as problem details after RFC 9457 (`application/problem+json`) with `status`, `title` and `detail` in the language of your account: 400 invalid value, 401 no valid token, 403 scope or role missing, 404 not there or outside what the token reaches, 429 too many requests.

## 4. Lists page by page and large requests

Lists come page by page: `{"items": [...], "next": "…"}`. Pass the value of `next` as `cursor` to the next request; when it is `null`, the list is complete. `limit` chooses 1 to 200 entries per page (50 by default).

The server computes the data set of a large survey as a job. With the header `Prefer: respond-async` it answers at once with 202 and an address in the header `Location`, which you ask again until the file is there; without the header the request waits a while. The results per question (`results/summary`, the tool `get_results`) of a large survey are computed in the background: until they are ready the answer says `computed: false`, how far the job is (`job`: `waiting`, `running` or `failed`) and after how many seconds to ask again (`retry_after`).

## 5. Writing

With the writing scopes a program creates drafts and adds to them, through the same ways as the buttons (`surveys:create` to read in, `surveys:write` for translations, `interviews:write` for transcripts, `audio:write` for audio recordings): `POST /api/v1/surveys` reads in a survey file (JSON, as “Export as file” writes it) or a ZIP of survey files as new drafts, interview guides too, and questionnaires from LimeSurvey (.lss), Qualtrics (.qsf) and SoSci Survey (XML, Content-Type `application/xml`), translated as on upload (what was adapted is in `notes`); the title must not belong to another of your surveys (otherwise give one of its own with `?title=`). `GET` and `PUT /api/v1/surveys/{survey_id}/translations/{lang}` read and write the texts of a translation; writing goes into drafts only. With `?format=xlsx` or `?format=xliff`, `GET` delivers the same file as “Export” on the tab Translation (role Edit, `scope=all` for every text); `PUT` takes that file back with its Content-Type, as “Read in” does, and names per row what happens; with `?dry_run=1` it stores nothing, which also works for running surveys. For an interview, `POST …/interviews/{rid}/transcript` uploads a transcript (form field `file`) and `POST …/interviews/{rid}/audio` an audio recording in pieces of at most 4 MB; there `consent=all` confirms that everybody who speaks agreed to the recording and its transfer.

Whatever an AI agent changes in a draft through MCP, a program can change through `/api/v1` as well (section “Surveys” of the reference): `POST /api/v1/drafts` creates an empty draft (`kind`: `survey`, `diary`, `interview_guide`, `live_poll`), and under `/api/v1/surveys/{survey_id}` are blocks (`/blocks`), elements (`/blocks/{block_id}/items`, `/items/{item_id}`), constructs, the flow (`/flow`), title and description (`PATCH`), languages, image style, images, guide topics and questions (`/guide/…`), several changes at once (`/changes`), undo and redo (`/undo`, `/redo`) and dummy data (`/dummies`). Each of these requests takes a JSON object with the arguments of the MCP tool of the same name (except those in the path) and runs the same function with the same checks: scope, list of surveys, role, drafts only, the same limits; a refusal comes as 422 with the reason. Only the rule that the wording of licensed instruments is not passed on holds for MCP alone, as there it goes to an AI model. The other way round, every request of `/api/v1` is an MCP tool as well (the reference names it), with the same checks; a file comes back there as an embedded resource, an upload goes as `content_base64`. A file too large for an answer (over 8 MB) comes as a link under `download` instead of the resource: it holds once and for 15 minutes, only with the same token in the header “Authorization: Bearer …” (`GET /mcp/files/…`), and gives exactly the file the tool would have given, so data about persons masked in the same way; afterwards it is deleted, and the fetch is in the log. What the editor reads (`GET …/items/{item_id}`, `…/element-types`, `/constructs`) and the coding help (`…/coding/…`, scope `texts:ai`) are requests as well. Data about persons (the data set in every format, results tables, transcripts, recordings, codings, category system) are passed on by the tools only with the tick “pass answers and interviews to AI” (`texts:ai`), as through MCP they go to an AI model. Then real participations only, placeholders (`P1`, `P2` …) instead of participation numbers, paradata, IP details, times, URL parameters, location, postcode, personal code and voice answers empty, texts masked (e-mail addresses, phone numbers, web addresses, for interviews also the team’s list of names). The data set goes only once it is confirmed under “Categorise”, for the recipient “AI agent through MCP with the data set”, that the participants were told; transcripts, recordings and codings only when an analysis allows AI suggestions, transcripts only checked ones. A recording cannot be masked: it goes as it is. A large data set that runs as a job through `/api/v1` as well (from 5,000 participations or with a high computing cost) runs as a job through MCP too, with the same checks and the same masking in the job itself: the tool answers `{"job": "running", "retry_after": …}`, and the same call with the same arguments gives the one-time link under `download` once the file is ready. The finished file waits for it at most one hour.

Starting or ending fieldwork, deleting, the consent and the people involved stay in the user interface with these scopes too.

## 6. Webhooks

A webhook tells a program that something happened in a survey, so it need not ask again and again. The admins of a survey create it under “Export › Webhooks”: the program’s address (https only) and the events `response.completed` (participation completed), `survey.closed` (fieldwork ended, also when the sample or quotas are reached) `transcript.done` (transcript ready), `quota.full` (a sub-quota has reached its target), `comment.new` (new comment in the preview) and `report.ready` (a results report computed as a job is ready). Askurious then sends a POST with `{"event", "survey_id", "occurred_at", "delivery"}`, never answers; the program then fetches the data with its token. Several events shortly after each other come as one notification.

Each notification is signed: the header `Askurious-Signature: t=<time>,v1=<checksum>` holds HMAC-SHA256 over `<time>.<body>` with the key shown once when the webhook is created. Check the checksum and discard notifications whose time differs by more than five minutes. If the address does not answer with 2xx, Askurious tries again up to five times with growing pauses. Addresses in the server’s own network are not allowed.

## 7. Programs with sign-in (OAuth)

A program the platform admins registered can send people here to sign in (OAuth 2.1, Authorization Code with PKCE S256, without a secret of the program). The person sees which program would like access with which scopes, unticks scopes it shall not get, chooses the surveys and agrees; the program then gets a token in their name, listed under “Account › Connections” with the program’s name, where it can be revoked. The addresses are in `/.well-known/oauth-authorization-server`: `/oauth/authorize` and `/oauth/token`. There is no token for an organisation without a person, and there are no refresh tokens.

AI agents (MCP clients) sign in in the same way. Without registration this works when the program gives as its identifier the https address of a metadata document about itself (`client_id`, with `client_name` and `redirect_uris`) and this document lies on a domain the platform admins allowed under Administration › Programs. Every scope except `monitoring:read` can be asked as well, also by its old name; `texts:ai` (pass answers and interviews to AI) only while your organisation has not switched it off, and only when the program names it. If the program names the interface with `resource` (`…/mcp` or `…/api/v1`), the token holds only there. How `/mcp` and `/api/v1` describe themselves is in `/.well-known/oauth-protected-resource/mcp` and `…/api/v1`; the answer 401 of `/mcp` names this address and with `scope` the scopes of its tools without the one for coding answer texts. The consent page says that what is fetched goes to the program's provider, for an AI agent also to its AI provider.

## 8. Versions

The address names the version (`/api/v1`). Version 1 only adds: new requests, new parameters with a default, new fields in answers. When something goes away, the headers `Deprecation` and `Sunset` announce it at least six months before.

Agent tokens from before (`askat_…`) are no longer taken by the agent interface; the read tokens of a survey from before no longer exist. New tokens are always program access tokens.

## 9. Examples

R, with the package httr2:

```
library(httr2)
base <- "https://askurious.de/api/v1"
token <- Sys.getenv("ASKURIOUS_TOKEN")
surveys <- request(paste0(base, "/surveys")) |>
  req_auth_bearer_token(token) |>
  req_perform() |>
  resp_body_json()
id <- surveys$items[[1]]$id
file <- tempfile(fileext = ".rds")
request(paste0(base, "/surveys/", id, "/data.rds")) |>
  req_auth_bearer_token(token) |>
  req_perform(path = file)
data <- readRDS(file)
```

Python, with the package requests:

```
import os, requests

base = "https://askurious.de/api/v1"
s = requests.Session()
s.headers["Authorization"] = "Bearer " + os.environ["ASKURIOUS_TOKEN"]
rows, cursor = [], None
while True:
    r = s.get(f"{base}/surveys/12/data", params={"cursor": cursor} if cursor else {}, timeout=300)
    r.raise_for_status()
    page = r.json()
    rows += page["items"]
    cursor = page["next"]
    if not cursor:
        break
```

Replace the address with that of your platform and 12 with the number of your survey (it is in the survey’s address and in `/api/v1/surveys`).

**Connecting an AI agent.** The agent interface has the address `https://askurious.de/mcp` (MCP over Streamable HTTP). In an MCP client that lists servers with an address and headers, the token from Account › Connections goes in as a bearer token:

```
{
  "mcpServers": {
    "askurious": {
      "type": "http",
      "url": "https://askurious.de/mcp",
      "headers": { "Authorization": "Bearer askpt_…" }
    }
  }
}
```

What the fields are called (`mcpServers`, `type`) depends on the client; the address and the header stay the same. Without a token it works by sign-in (OAuth, see [section 7](#7-programs-with-sign-in-oauth)) if the platform admins have allowed the program: then only the address is in the configuration, the client opens the sign-in, and you choose scopes and surveys. The token belongs neither in the address nor in files others can see.

**Loading only some of the tools.** A client that does not need all tools names the groups in the address, for example `https://askurious.de/mcp?tools=read,design`. Then the interface offers only their tools, the resources that belong to them and the prompts whose tools all lie in them; a tool outside is refused. Without `tools` there are all tools the token's scopes allow, as before. The groups only narrow; they grant no right:

| Group | Tools |
|---|---|
| `read` (also `lesen`) | surveys, questionnaire, codebook, state of fieldwork, check, reading translations, results, model results, participation link and QR code, metadata (DDI, CDIF), details of the token, description of the interface, monitoring (admins), planning sample size and power, market simulator (with “read data”), research plan and pre-registrations, results of the hypotheses (with “read data”), results report as PDF (`GET …/results/report.pdf`, with “read data”; through MCP the tool `get_results_report` of the group `daten`) |
| `design` (also `entwerfen`) | editing questionnaire and flow in a draft, element types and constructs, writing translations, image style and images, `apply_changes`, `undo`, `redo`, new draft, reading in a survey file, duplicating a survey, reading and handling the comments of the preview, reading quotas and adding, changing, deleting them in a draft, listing, creating and removing webhooks (admins of the survey), listing, creating, changing and deleting dashboards (public links are made only by a person on the page), starting the power simulation of the research plan, changing the research plan and its hypotheses in a draft |
| `guide` (also `leitfaden`) | reading an interview guide and editing it as a draft |
| `test` (also `testen`) | generating dummy participations and seeing their progress |
| `data` (also `daten`) | coding help: open answers and transcripts; the data set in every format and results tables, masked (own scope) |
| `interviews` (also `gespraeche`) | listing interviews and the parts of their recordings, listing analyses, uploading transcripts and recordings; with the tick “pass answers and interviews to AI” reading transcripts, codings and category system masked, recordings unmasked |
| `links` (also `teilnahmelinks`) | own links for people, their groups, targets, maximum and dashboards (scope “manage participation links”, admins of the survey) |

An agent that edits drafts usually needs `read,design`; `undo` and `redo` belong to `design`, for guides as well. An unknown group name is refused with the list of groups. The token and the sign-in hold for `…/mcp` with any choice.

## 10. Reference

Every request with its scope and its parameters; `{survey_id}` is the number of the survey or interview guide.

{api:reference}
