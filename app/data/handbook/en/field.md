# Fieldwork

This page describes what happens during data collection: participation links and invitations, quality assurance and what participants see.
How a whole study with a panel provider runs is under [Guides](guides.md#panel-study-with-quotas).

## 11. Data collection

![Data collection: the participation link with QR code, short name, links per group and panel connection](img/field-links.jpg)

**What it is.**
Everything about being in the field:

- **Testing**: preview, pretest links, test runs and **dummy data** (simulated people that go through the real flow, to test analysis scripts before fieldwork).
- **Status of the survey**: the key figures (since when, until when, completed against the target, per day in the field, completion time), the **timeline** of participations per day (each day's bar from the bottom: completed, still running, broken off after 24 hours without a new page, ended by the flow through screen-out, quota full, exclusion or declined consent; completed ones count on the day they were completed, the others on the day they began), who is in the survey right now, and the buttons to start, pause, close and archive.
- **Participation link**: one link for everyone, a short name (`/s/mensa-studie`), a QR code, own links per person or group (e.g. per course, to see how many take part through each; people can be put into groups with a target, and a link “Status for everyone” shows everyone the status of each group and person, see "Seminar with own links per person"), and the **panel connection** (identifiers from the link, completion links for complete, screen-out and quota full).
- **Invitations by email** (when the platform sends email): an address list, a personal link for each person, reminders. The list does not limit who takes part while “Take part only with a personal link” is off: the general link keeps working, and a personal link passed on sets the state of the invited person. With the tick the survey takes only people with a personal link, each link for one participation.
- **Quotas** in short.
- **Paper questionnaire**: print numbered sheets with QR code, upload the scans, check and accept them; beside it the **questionnaire for paper as Word**, without number and scanning, to adapt (under Export › Documentation until November 2026, which now links here).

Whoever started before fieldwork ended (end of fieldwork, closing, a pause) can still finish for 24 hours; after that the survey shows “ended”, and the participation stays “started”. An archived survey takes nothing any more.

![Testing: pretest links and dummy data](img/field.jpg)

**Why.**
"Data collection" is the name of the tab; "in the field" is the state of a running survey (glossary).
Every participation carries its source (real, test, dummy), and only real ones count for quotas, balancing and automatic closing (decision of 2026-09-26), so testing can never spoil the data.

### Panel connection {kind:survey}

IDs from the link, completion links, rules per provider, signed links and the quota state for the provider: the whole study with a panel provider is described in the guide [Panel study with quotas](guides.md#panel-study-with-quotas).

The **completion code** is a fixed code that some participant pools and panels ask for as proof. Only those who complete the survey see it on the end page under the thank-you text, with a button to copy it and the same in every language; it does not appear at a screen-out, a full quota, an exclusion, a declined consent or a closed survey, nor in the short surveys of a diary study. If the completion link “completed” redirects at once, nobody sees the code; the pre-launch check points this out. Like the signature key, the completion code stays with the survey: a survey file and a copy (Duplicate) do not contain it; enter it there again here.

"Apply template …" fills in the panel connection for a participant pool or platform (Prolific, SurveyCircle, SurveySwap, Clickworker): parameters, completion links or the completion code, nothing already there without a question; see the guide [Recruiting participants through participant pools](guides.md#recruiting-participants-through-participant-pools).

---

## 12. Quality assurance

![Quality assurance: basis of the analysis and completion times with the speeder threshold](img/quality.jpg)

**What it is.**
Checks of data quality, each with the participations it marks:

- **Basis of the analysis**: which sources and states count (data pool), whether marked participations are left out, and weighting.
  The same basis applies to results, dashboards, exports and the methods section.
- **Completion times and speeders**: a histogram of completion times with an adjustable threshold, by total duration (faster than a share of the median, default 50%; Leiner, 2019) or by Relative Speed Index (per page).
- **Response patterns**: straightlining, long strings of identical answers, low variation within a person.
- **Patterns over the sample** (after Meade & Craig, 2012), as soon as the questionnaire has scales: the **Mahalanobis distance** over all statements of the scales (conspicuous at p < .001; only participations with every statement answered, and only from as many such participations as statements + 10) and the **psychometric synonyms** (pairs of statements related at r > .60 in the sample; conspicuous when they do not fit together for a person, only from 5 such pairs). Where the data are not enough it says “too few”. Both count only when you tick them under “Marking”.
- **Missing values** (folded): per question the share that is missing, the most frequent patterns of left-out questions and **Little’s MCAR test** (Little, 1988) over the metric questions shown to everyone, as an APA-style sentence. Only what a person was shown counts: what a filter or jump skipped is not missing. Counts under 5 read “< 5”, patterns of fewer than 5 participations are only counted. Askurious imputes no missing values.
- **Attention checks**, **bots and AI agents**, **speed per page**.
- A paragraph **for the methods section**.

The page computes its figures once and keeps them until participations, data pool, threshold, marking rule or questionnaire change; every such change applies at the next visit. From 5000 participations on, the first computation runs in a process of its own: until it is done a waiting page says “The report is being prepared”, then the page opens by itself.

| Choice | Trade-off |
|---|---|
| Total duration or Relative Speed Index | The total duration is easy to explain but penalises questionnaires with paths of different length; the RSI compares each page with its own median and is more precise, but needs page times. |
| Which participations count | Results apply to real, completed participations. Including broken-off ones raises the number of cases but biases results if certain people break off more often. |
| Leave out marked participations or only mark them | Leaving out protects the results from careless answers; keeping them avoids excluding careful but fast people. The page shows both, and the exclusions are fixed best before data collection. |

**Why.**
Nothing is stored and nothing is removed by this page: it marks, the researcher decides, and the methods section reports the rule and the number.
Some checks only report from a minimum number of cases, so that one odd person does not look like a pattern.

---

## 16. What participants see

![The consent page in the preview](img/preview-consent.jpg)

1. **Consent** (block 0): a structured text that always states voluntariness, anonymity and the right to stop, plus what the survey collects; explicit check boxes are needed to agree, not to decline.
   Anyone who declines leaves no data: nothing is stored except a counter without time.
   Answers given before the consent (e.g. a screening) are discarded on a decline.
2. **Pages**: the order is fixed on the server once per person; "Next" checks required answers (red) and reminders (amber), always with a text, never colour alone.
   A session lasts seven days, so people can pause and come back.
3. **Live feedback** (optional): participants can see where they stand compared with everyone so far, e.g. as a figure in a crowd or on a bell curve; this raises satisfaction with the survey (Kühne & Kroh, 2018).
   Every participation that has already answered the question counts, also those still under way (for instance when a group waits together before a code word), without one's own; shown only from 5 answers. Without the tick “also count participations still under way” on the feedback element only completed ones count; it can be changed during data collection, too.
   If the feedback fixes the answers, they stay visible on going back but can no longer be changed; an answer that cannot be piped as text (map, image marking, Q-sort) is also given in words below it.
   A started timed task (IAT, assignment, discounting) stops when the tab is hidden or someone chooses “Stop task”, not merely because a system notification briefly takes the focus.
   Even on a screen 320 px wide with double text size, left to right or right to left, everything stays on the page: long words wrap, and 2-D positioning then puts the name of the vertical axis above the field.
4. **End page**: thanks, the deletion code with a copy button, a link to the privacy page, results if the survey shows them.

![Live feedback: the participant as a figure in the crowd of earlier participants](img/crowd.jpg)

The participant pages are anonymous by default, use no external fonts or trackers, and work with keyboard and screen reader.
Every survey has a privacy page, an accessibility statement and a complaint form that need no account.
