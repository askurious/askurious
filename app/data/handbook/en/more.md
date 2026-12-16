# Other pages

Pages outside a survey: constructs, groups, designs, sample size, account, element types and the function search, plus the learning aids.

## 20. Pages outside a survey

### Constructs

![Constructs: validated scales and standard questions, with filters by type, source and topic](img/constructs.jpg)

The pool of validated scales and standard questions (e.g. BFI-10, technology acceptance), searchable by name, author, year and wording, with filters by type, source (e.g. GESIS ZIS, APA PsycTests) and discipline.
Starred constructs appear in the editor's sidebar.
“Insert into a survey” on each card leads to the choice of draft and block. Short and long versions of one instrument are linked: the card names the other versions, the construct's page compares them under “Versions” (admins set the family under Administration › Constructs).
Researchers can suggest new constructs.

**Catalogue (Administration › Constructs).**
The constructs come from the open catalogue [askurious-constructs](https://github.com/askurious/askurious-constructs). Every night the installation fetches the newest signed release and lays it out for approval under Administration › Constructs › Catalogue (“waits for approval”); the platform admins look at the changes and take it. Then new constructs are added, corrected ones get their new version, withdrawn ones can no longer be inserted but stay in the surveys that use them. Surveys always keep the version they have.
The section “Catalogue” shows the version, source, last sync and the list of changes. “Sync now” fetches the newest release and first shows what changes; “Upload manifest file” takes the manifest and signature of a release for installations without network. “Back to …” restores the version before and pins it until “Release pin” lets the sync go on.
Licensed scales (e.g. GESIS/ZIS) have only their structure and a hash of their wording in the catalogue; the installation uses its own wording only where it matches that hash.
Constructs of the catalogue are changed in the catalogue, not on the installation. If one was changed here anyway, it is listed under “Changed here”: a sync does not overwrite it; “Keep as a construct of its own” stores the change as a copy under a key of its own, “Take the catalogue's version” discards it. Families (short and long versions) come from the catalogue as well; a family set here comes first, and “Families as a file for the catalogue” gives them for a pull request.

**Constructs of your organisation (Management › Constructs).**
Admins of an organisation create constructs with “Create construct” that only the organisation's members find in “Constructs” and in the questionnaire editor, with the organisation's name at the entry. The basis is a linked element; the dialog asks for a description, the source, the scoring, the licence of the wording and the confirmation of the rights of use. Members propose one of their own linked elements on its page with “Propose to the organisation”; the admins accept or reject it. Such constructs do not go into the platform's pooled analysis. “Edit” changes the name, texts, source, licence and the English details (the questions themselves stay those of the linked element); “Remove” (or “Hide” when surveys use it) takes it out of “Constructs”, surveys keep it, and “Show again” under “Hidden” undoes it.
“As a file for a pull request” gives a ZIP with the construct.yaml for the construct repository askurious-constructs (with the wording where the licence is open), so that every installation can get it; accepted submissions under Administration › Constructs have the same.

**Why.**
Reusing validated instruments is better science than writing new questions, and every survey that uses a construct adds to its pooled reliability across studies.
The pooled data are pseudonymous per study and person, and the terms of use name this use.

### Groups

![Groups: share surveys and designs with a team](img/groups.jpg)

A group is a list of people one works with regularly (a chair, a project).
It shares surveys and designs all at once instead of person by person.
A group owns nothing: anyone who leaves loses only what was shared through the group (decision of 2026-10-01).

“New group …” opens the same dialog everywhere: under Groups, under Management > Groups and under Administration > Groups. Everyone enters a name and a description; whoever creates the group leads it. Admins of the organisation also see in the same dialog who leads the group (they then do not become a member themselves), whether everyone who joins gets “Create”, and whether the group is a course (user type and end for new accounts). The group belongs to the organisation of the page, under Groups to one’s own home organisation.

The lead adds members under “Add a person”: existing accounts with the search, people without an account with “Invite by email …” (when the platform sends emails), with the same rules as for the people involved in a survey: link valid for 14 days and once, password or ORCID equal, and whoever may not invite sees the reason. Whoever is added to a group or involved in a survey by someone else sees a short notice once on their next page, with the name, the role and a link; whoever joins themselves by a join link or an invitation does not.

**Places of the organisation (Management › People).**
Every account whose home is the organisation takes a place.
The top of the page shows how many places the organisation has and how many are free; invitations by link only work while places are free.
“Request more places …” asks for a short reason and sends the request to the platform admins, by Slack too where it is set up.
Site admins see open requests under Administration › Organisations and on the organisation's page under “Places”; there they grant the request with a new number (twice as many is suggested, -1 means no limit) or refuse it.
The decision then stays next to the places for 30 days.

### Designs

![Designs of the platform, own designs and shared designs](img/designs.jpg)

Saved appearances for participant pages: designs of the platform (e.g. "Askurious dark", "Paper", "Sage"), own designs and designs shared with the person.
A survey always gets its own copy, so changing a design later changes no running survey.

### Sample size

![The sample size calculator](img/sample-size.jpg)

Found in the menu “Help and tools” of the header, from the research plan and from the start of a survey. A calculator for rough planning: what to compare (two groups, correlation, proportions, …), effect size, α, power, group ratio, one- or two-sided, expected exclusions.
It answers "how many participants do I need?" and can take the result over as the sample target of a survey.

### Account

![Account, page “Profile and sign-in”: details from ORCID, sign-in, sessions](img/account.jpg)

The account has four pages, all in the menu at the name under the heading **Account**; above the title of each of them a small “Account” shows. **Profile and sign-in**: details, access, sign-in and security (password, second factor, sessions), experimental features; “Delete account” comes last. **Connections**: everything with a stored key or token: the program access (tokens for scripts, programs and AI agents, created with the button “Create token” in a dialog with name, validity, scopes and surveys; see [Program access](api.md)), Zenodo, Coscine, the own AI access and the AI agent interface. **Display and language**: light or dark, style, text size and language of the interface, emails, learning aids. **AI usage**: whether generative AI is used, your own AI calls and the platform's models. Designs and groups stand above in the menu, under “My collections”: designs are for surveys, the display only for your own screen.
Every account knows two ways to sign in it rests on: ORCID, and email address with password. Depending on how one joined, one or the other is active first; under **Sign-in** the second can be added. Once connected with ORCID, name and institution come from the public ORCID record; the iD can be disconnected again as long as email address and password are added, and email address and password can be removed as long as ORCID is connected. Surveys, groups and shares belong to the account, not to the way of signing in, and stay. Someone added by ORCID iD before ever signing in appears as “not signed in yet” in the lists until the first sign-in. Whoever is connected with ORCID and has forgotten the password signs in again with ORCID and sets a new one under “Forgotten your password?”, without the old one. A second factor can be switched on as well. When the home organisation asks every account for one under Management › People › **Second factor** (off by default), the password alone no longer signs in: whoever has no factor yet signs in once with ORCID, a passkey or a one-time link and sets one up, browsers already signed in on the next page; it then cannot be switched off. Signing in with ORCID or a passkey needs no code.
A third way is the **passkey**: signing in with fingerprint, face recognition, device PIN or a security key, without a password. Under **Sign-in**, “Add passkey …” opens a dialog with a name for the passkey and the current password (with a second factor set up also a code; without a password a fresh sign-in is enough); then the browser asks for fingerprint, face, PIN or key. The list shows for each passkey its name, the date it was added, when it was last used and whether it is synchronised or kept on one device only, with “Rename …” and “Remove”; an account has at most ten. A passkey is always an addition: ORCID or email address and password stay, and a new password or “End all other sessions” leave the passkeys as they are. On the sign-in page the box “With a passkey” is for this; the sign-in starts only with the button “Sign in with a passkey”. It counts like password and code, also for platform admins, who then need no code from the authenticator app. When a device is lost, its passkey is removed here; platform admins can remove all passkeys of a person on the page of the account.
Whoever has a passkey can also confirm with it: where a page asks for the current password, a code from the authenticator app or a fresh sign-in (deleting the account, connecting or disconnecting ORCID, removing email address and password, adding a further passkey, the code before the administration, actions of admins), the button “Confirm with passkey” stands beside it. In a form the confirmation replaces the password field, and the action itself is then started with its own button; where an action asks for a fresh sign-in, a page “Confirm” leads back to the action with the passkey or a new sign-in. Platform admins who are asked for the code before the administration after signing in with ORCID get through with the passkey, also without an authenticator app set up. A password cannot be set or changed with a passkey: that still takes the current password or a fresh sign-in with ORCID.
After the first sign-in, whether with ORCID, through an invitation link or through an admin's link, a **setup assistant** leads once through four steps: details and language, second way to sign in, own AI access (as under Connections) and learning aids. Every step can be skipped, “End setup” ends it altogether; everything is on the account pages afterwards as well.

What admins of an organisation and of the platform do with other people's accounts is described under [Management](#management) and [Administration](#administration).

### Element types

![All element types with what each can do, filterable by design](img/itemtypes.jpg)

A catalogue of all 38 element types, filterable by study design (cross-sectional survey, framing experiment, vignette study, choice experiment, real-time Delphi, …), each with what it can do and how many of one's surveys use it.

### Function search

The **magnifier** on the left of the header opens the function search; **Ctrl K** (on a Mac **⌘ K**) is quicker, also from inside a field, and so is **/** when no field has the cursor. It finds what you can do in Askurious:

- **Pages** such as My surveys, Constructs, Designs or Profile and sign-in; Administration and the organisation management only for those who may open them, experimental features only for those who have them.
- In an open survey its **tabs**, the **blocks** of its settings (“logo”, for example, finds the appearance) and **elements**: single controls such as “Copy participation link” and, for whoever may edit, the element types of the questionnaire. Outside a survey these functions are listed once (“in a survey”); picking one asks next, in the same field, for the survey to open it in, among your own that have it (Esc goes back). Also the join link of every group you lead and the invitation link of every organisation you manage.
- Your own **surveys** as well (your own, shared ones and those open to you through groups, as on “My surveys”), the **constructs** the Constructs page shows (by name, short form, variable name, authors, year and the wording of their items; a hit in the wording names the item on the second line) and, in an open survey, its **questions** with question text and variable name.

Upper and lower case do not matter, “ae” finds “ä”, one typo is forgiven from five letters on, and the German names find a function too. Each group shows three results, “show more” unfolds the rest. Choose with ↑ ↓, open with Enter, in a new tab with Ctrl + Enter; Esc closes. A block of the settings opens unfolded, an element is outlined briefly.

With nothing typed, the search shows what is picked most often in your organisation. For that it counts only which function was picked, per organisation, without the person and without a time; surveys, constructs and questions are never counted.

### Management

The admins of an organisation reach its management in the menu at the name under “Organisation management”, with one entry per organisation. Its tabs: Surveys and Constructs, People, Groups and User types, Design.

Admins of an organisation find “Delete account …” on the page of an account under Management > People: the account is blocked at once and deleted after 30 days; until then it can be taken back. Surveys and designs that belong to this person alone pass to a person of the organisation or are deleted (one preset for all, each row changeable). If the person also belongs to another organisation, they are removed with × in the list instead.
Anyone who has an account already does not become a member at once through “Add person” under Management > People: the admin sees an invitation link once (valid for 14 days, for this account only) and gives it to the person, who joins themselves with “Join” while signed in; a guest gets the organisation as home with it. Below the list are the open invitations: ORCID iDs let in without an account, iDs entered before their first sign-in (as admin or in a group) and still valid one-time links of accounts without ORCID, each with its date, who invited and its end; the red bin withdraws an invitation (an account without ORCID stays, only its link ends). Accounts with roles beyond the organisation (admin or member of another organisation, in its groups or surveys) are managed by a platform admin; admins of the organisation can neither block, change or delete them nor take them over by a one-time link, but can remove them from the organisation with ×. Without sending of email, requests “Forgot your password?” of accounts the admins of the organisation manage stand above the list under “Forgotten passwords” (the number on the tab “People” counts them, and the person carries the mark “forgot password” in the list): “Create one-time link” answers the request: the link appears once. “Done” closes the request without a link. For an account that already has a password, admins of the organisation create no one-time link without sending of email; such requests are answered by the platform admins. With email the one-time link goes only to the account’s address by email and is never shown. The platform admins see every request under Administration › People. Likewise the lead of a course makes one-time links only for course accounts without roles beyond the course. When admins of the organisation change a type under Management > User types, it applies only to accounts they manage: “Carry over to the accounts” leaves out admins of the organisation, accounts at home elsewhere and accounts with roles beyond it, and the platform does not delete such accounts by itself after their end (they are listed as “deletion due” for the platform admins); the type's page gives their number.
Admins of an organisation appoint further admins under Management > People: the star in the row of a person of the organisation makes them an admin after a confirmation, the same button in the row of an admin takes the admin rights back; the person stays a member. Another admin takes your own rights back, the last admin of the organisation stays, and only platform admins change the role of a platform admin (Administration > Organisations). Both need a fresh sign-in and are in the security log.
If an account has a user type with supervision, admins of the organisation choose people of the organisation on its page under **Supervisors**; each becomes admin of every survey the person newly creates. At first this is only a request (shown as “asked” in the list, taken back with ×), whether the admin chooses themself or someone else: the person sees “… would like to supervise you” on “Account” under **Access** and decides with “Confirm …” (Accept or Decline); with emails switched on they get a message. Only after accepting is the chosen person in their new surveys. If a platform admin chooses, the supervision holds at once.
Under Management > People the block **People from outside** sets who may bring people who do not belong to the organisation yet into it, its groups and surveys: everyone who may create surveys (the default), only admins of the organisation or only platform admins. Platform admins set the loosest level under Administration > Organisations › Limits and switches; the organisation's admins can only make it stricter. Everyone may still add people of the organisation. Whoever may no longer bring anyone in sees “Create link” and “Invite an address list …” greyed out with the reason; their open join links and invitations by email rest, and “Withdraw all” ends them.

“Add person” under Administration > Researchers and Management > People has three ways: “Allow an ORCID iD”, “Send a link, the person chooses” and “Create an account with an email address”. Permissions, user type and period are the same for all three.
With the **link for one person** the person chooses: ORCID or an email address and a new password, both equal.
The link is shown once, works once and only for a new account, and can be withdrawn under “Open invitations”.

Under Management > People the block **Program access** switches off the tokens of the accounts at home in the organisation: switched off, their tokens stop working and no new ones can be created (see [Program access](api.md)).

Under Management > Design an organisation's admins set, besides the logo, the **organisation design**, light and optionally dark: uploaded as a design file, taken over from a colour scheme or one of their designs, or shaped with “Edit” directly in the design editor, with preview and contrast check. It is the organisation's standard: new surveys start with it; with a dark one as well they switch after the device's setting. All members find it at the top of the appearance of their surveys; they can only change their copy. “Download” gives each side as a design file.
On the same page, “Survey types” holds one of four levels per type: “Off” (the type appears nowhere), “View” (shared surveys at most viewed), “Edit” (works on shared surveys, creates none of its own) and “Create” (also creates own surveys of the type). Whoever has “Create” for any type also creates groups and own designs. “Create everywhere” and “Create nowhere” switch all types at “Edit” at once. A group with ““Create” on joining” gives this level once when someone joins; whoever leaves the group keeps it.

### Administration

Platform admins reach Administration through “Administration” in the header. Its tabs stand in three groups: Contents, People and organisations, Operation.

Platform admins create a link under Administration > Researchers in the block **Invitation links** with “Create invitation link …” through which a chosen number of new people register with ORCID (1 to 250 or without a limit), also while sign-in needs an invitation: in the window they choose organisation, user type (the list shows only the types of the chosen organisation), period of the accounts (as the user type, 30, 60, 90 or 180 days, 12 months, until a date or without end), how long the link is valid (1 to 90 days or without an end) and a note. A link without a limit and without an end is open sign-up into one particular organisation. The period starts with the registration. The link is shown once to copy; the list shows per link organisation, type and period, “3 of 20” used, the end and the accounts that came by it, and “Revoke”. The link changes no existing account and keeps to the organisation's maximum number of accounts. Above it the block **Sign-in with ORCID** has one switch: “only with an invitation” (registration link, “Add person”, survey or group) or “anyone with an ORCID iD” (new accounts go into the main organisation). Anyone who signed in while everyone could still gets in after switching; to take access away, block the account. People added with ORCID who have not signed in yet are listed under Management > People among the **open invitations** of their organisation and can be withdrawn there.

Under Administration > Organisations, platform admins create a **founding link** with “Create founding link …”: a new person names their organisation, signs in with ORCID and is then its admin.
The link works for 28 days by default, only for people without an account and until the organisation is created.
The organisation starts with at most 100 accounts and only its admins bring in people from outside; platform admins change both on its page.

Administration > **Invitations** lists all open invitations of the platform, separated into organisations, groups and people, each part with 10, 20 or 50 rows.
The page only lists; “Manage” leads to where an invitation can be withdrawn.
Under Administration > Organisations › Limits and switches platform admins set whether the members of an organisation see each other by **name**: visible (the default), hidden or “organisation admins decide” (then under Management > People in the block **Names of members**). Hidden means: whoever is at home in the organisation appears to other researchers everywhere as “Member 12” (a fixed number per organisation; outside it with its short name), without ORCID iD and without email address, and cannot be found by name in the people search. Names are seen by the person themselves, admins of the organisation and of the platform and the leads of their groups in the organisation; “Account” says which member others see. Participants still see the people responsible for a survey by name, and so does the pre-registration at the start of fieldwork.
Site admins give an account another home organisation on its page under Administration > Researchers (“Change the home”): its admins then manage it, the former home stays a membership, a user type of the former organisation becomes the one of the same name in the new one (else its default type); period, survey types and the right to create stay within the new organisation's limits.
Site admins create a new organisation under Administration > Organisations with the button “New organisation …”, which opens a window like “Add person …”: short name, optionally a full name, a description and a first admin (ORCID iD or email address of an account). An existing group becomes an organisation under Administration > Groups with “Make an organisation …”. The organisations are listed there as a table (search, sorting, 10, 20 or 50 rows): “People” counts accounts, anyone entered who has never signed in stands next to it as “invited”; then home, groups, surveys and admins. The pencil opens the organisation's page in blocks: names, admins (also by ORCID iD or email address, without an account), limits and switches with “Delete organisation” (only when empty), and last “Institution design”.
Under **Institution design** site admins can upload one design file (JSON) each for light and for dark as a suggested design, so that the organisation's admins do not start from nothing; this is optional. If the organisation has no design of that side yet, the suggestion becomes its organisation design; otherwise its admins see “Accept the suggested design”.

Under Administration > Server the link **Programs with sign-in (OAuth)** leads to the programs that may ask people for a program access: platform admins register them with name, redirect addresses and allowed scopes and switch them off; below that they allow domains whose programs (AI agents, for example) may sign in through a metadata document without registration (see [Program access](api.md)).

Under Administration > AI usage the block **AI agents' tools** shows how often AI agents called which tool of the agent interface in the chosen period, how often one was refused (role, scope, limit or a wrong value) and how often an error of the server came in between. It counts per day and tool, without account, token, survey or content; who called what stays in the access log as before. The figures are kept for a little over a year.

#### Background work

Admins of the platform see under Administration > Background work what the server is doing in the background right now: running estimations and large reports per survey (since when, last sign of life, progress, whether the compute node or this server computes), waiting emails and account requests, background jobs (messages to Slack, uploads to Coscine, media files from Coscine, checks and timestamps of the seal chains: what waits, runs or failed within the last 30 days), running transcriptions and whether housekeeping runs. What no longer gives a sign of life is shown in bold. The page only shows; surveys whose researchers hide them from the admins appear without a title. Below are the state of the compute node, the check whether the server lets processes of their own live, and the transcription server; these blocks used to be under Administration > Server.

#### Server: Update

At the top of Administration > Server stands the section “Update” (Docker setup only). It says which release of the platform runs (“Running”: a release or a state after a release, with commit and time) and whether there is a newer one (“New”, with a link to the changes). With it come the path there (several skipped releases go step by step), what the database gets (migrations, whether they roll), the pause to expect and whether new terms of use or a new transcription image come. Only a signed release that is newer than the running state and contains it is offered, never an older one. A service on the server asks GitHub for the list once a day and reports a new release once in Slack; with `UPDATE_CHECK=0` in the .env it never asks. There is no banner and nothing goes in by itself.

With `UPDATE_FROM_WEB=1` set on the server, platform admins (from the configuration, after a fresh sign-in) can leave a request with “Check”: within a minute the service checks, without changing anything, the signature and checksum of each package on the way, whether the release contains the running state, the free space, whether the migrations can roll, the PostgreSQL version, add-on modules and installation files, whether a restart is under way and how many background jobs run. The list then stands in the section, with the protocol of the last runs below.

Once the check has passed, “Update …” appears with the tick “Back up first (database and uploads)”, on by default. A dialog sums up what happens (backup, migrations, pause, new terms of use, the way back); only “Update now” leaves the request. The service checks once more, backs up if wanted and then brings in release after release: a new code folder with the server's installation files and modules, a restart as in a deploy (researchers see the maintenance page for about a minute, the two participants' containers one after the other), and a check that the new state runs. The steps stand in the section while it runs. If a step fails before a migration, the service goes back to the state before by itself; once a migration has run, it halts and reports in Slack which backup is the way back. Every run is in the protocol (who, when, from, to, backup, result, duration).

---

## 21. Learning aids

![An open "Why?" fold on an element: the trade-off of answer modes with its source](img/learning-aid.jpg)

**What it is.**
Small "Why?" folds next to methodological decisions, among others on answer mode, scale points, attention checks, quotas, sample size, conjoint tasks, jump or condition and the choice of test; they are arranged by the phases Plan, Collect and Analysis.
Each fold names the trade-off in two or three sentences and gives the source.
Every help ("Why?", "More", "How is it computed?", "What is counted here?") stands as a link with a small "i"; a click opens it as a popup below, a long explanation that would be taller than about half the window as a side panel on the right, on a phone as a sheet from below. A click beside it, Esc or × closes it; printed pages show them written out.
The **glossary of statistics** explains every figure (n, M, SD, CI, α, ω, d, r, p, RSI, part-worth, …) with an example; the question marks next to figures lead there. Below it every “Why?” is listed as “Decisions”, in the groups Plan, Collect and Analysis.
Elements that are hard to build (side-by-side matrix, drill-down, cloze, IAT, delay discounting, association, mark an image) explain how they are built under “How it works” in the editor, with a small example.
On an input field the question mark stands beside the label, not inside it, so the field keeps its name for screen readers.

![The glossary of statistics](img/stats-glossary.jpg)

**Why.**
Askurious is also a teaching tool: students learn the reasons where they make the decision, not in a separate manual.
The aids are on for new accounts and can be switched off on Account › Display and language once they are no longer needed (decision of 2026-10-05).
