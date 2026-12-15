# Analysis

This page describes the results, the dashboards and the export.

## 13. Results

![Results per hypothesis: test, result, sentence for the report and what the test could detect](img/results-hypotheses.jpg)

**What it is.**
The results of the basis chosen above, live while data come in.
At the top is **Basis and view**: one line says what the figures rest on; the button “Data pool …” opens in a dialog what is saved for the survey (data sources, marked participations, weighting), and the page computes anew after it closes. “This view only” below changes only this page: include marked ones, weighted, split into groups, show only.
The order below is fixed: results per hypothesis, analyses, scales at a glance, scales by groups, then the questions (open at first). Quotas with target and actual are under “Flow” › “Quotas”, no longer here; the PDF results report still contains them.

In detail:

- **Results per hypothesis**, from the research plan: the test and why it was chosen, supported or not, the sentence for the report in APA style, and **what the test could detect** with the actual n (a sensitivity analysis), so that "not supported" is not read as "no effect" when the sample was too small.
- **Per element**: n, M, SD, median, confidence intervals, distributions; for scales Cronbach's α and McDonald's ω with intervals, and an item analysis.
- **Scales at a glance**: all scale scores with α, ω and their correlations, as a table for manuscripts (Word, German or English).
- **Split into groups**, e.g. by experimental condition; with random assignment the difference can be read as an effect. Every group carries a letter in the tables (A, B, C …); a letter at a share, median or mean names the group the value lies significantly above. The comparison is pairwise: shares with the z test of two proportions, means with Welch's t-test, ordered answers with Mann-Whitney U; the pairwise comparisons of a row are adjusted after Holm, the overall test per question stays uncorrected. The **level of the letters** (90, 95 or 99%, default 95%) is under “This view only”. The weighted view and dashboards have no letters, nor do groups with fewer than 5 answers. “Download cross tables (Excel)” makes an Excel file with up to three group variables side by side and a column “Total”: per question base, count and column percentage per answer (multiple choice per option with the base “asked”), for numbers and scales n, M and SD, below them the row “significantly higher than”; a sheet of contents with the notes, a sheet with all group variables side by side and one per group variable. Small groups keep their counts there, without percentages and tests. The same file is in the tab “Export” under “Cross tables”.
- **Analyses**: every question of the conjoint family is listed here with its state and opens its own page (see “Conjoint analysis” below).
- **Choice models** (on the page of the conjoint analysis): counts, aggregate logit and hierarchical Bayes (HB) per person, importance and part-worths, willingness to pay, segments (latent class), interactions between attributes, a market simulator.
- **Longitudinal analysis over the waves** (with linked waves, on a page of its own): means per wave, measurement invariance over time, growth curves and the cross-lagged panel model (from three waves the RI-CLPM), computed on a button over all linked people; visible with read access to every wave.
- **Categorising open answers** (experimental, button “Categorise” at the question): the order of your own categories decides the keys 1 to 9, the results and the columns in the export; change it at the handle ⋮⋮ by dragging (with a finger on the handle) or with Alt+↑ and Alt+↓ on the handle. It counts at once, the codes stay, “Other” and “not usable” stay last. Dragged onto the middle of another category, a dialog asks whether to merge the two; without a mouse this works as before with “Merge or split categories”. **Undo** takes reordering and merging back (in the message or above the categories) as long as the categories were not changed since; assignments set anew in the meantime stay as they are.

![Scales at a glance: scale scores with α, ω and correlations](img/results-overview.jpg)

![Results of an online experiment: Welch's t-test for the hypothesis and the distribution of answers](img/results-experiment-a.jpg)

![Results of a conjoint: importance of the attributes and part-worths](img/results-conjoint-a.jpg)

| Choice | Trade-off |
|---|---|
| Which test | Follows from the level of measurement: Pearson for two metric variables, Spearman when one is only ordered; Welch's t-test or Welch's ANOVA for groups, which do not assume equal spreads (Delacre et al., 2017); rank tests for ordinal points; χ² for two nominal variables. |
| Aggregate logit or HB | The logit describes the sample as a whole in seconds; HB estimates values per person, which shows how different preferences are and feeds the simulator, but takes thousands of draws. Importances can differ markedly when people rate an attribute in opposite ways. |
| Chains and convergence with HB | Every HB estimation runs four independently started chains side by side, each with the full burn-in (default 5,000 iterations) and a quarter of the iterations (default 5,000 each); together it keeps as many draws as one chain did before. Converged means: R̂ over all chains under 1.01 and ESS from 400; the lines of the chains in the course of the log-likelihood then lie on top of each other. Otherwise “Estimate again with double length”. Older estimates with one chain stay valid and are judged as before. |
| Prior of the spread in HB | Chosen per question in the HB block; the default is the wide prior, so that a first estimate matches the defaults of common HB programs. The fixed prior pulls the spread between people towards a fixed value with small samples; the hierarchical prior (Huang & Wand, 2013) learns it from the data, for a conjoint per attribute; the wide prior (scale = degrees of freedom × prior covariance, Rossi et al., 2005) allows larger differences and shrinks the values less towards the mean, but tends to overfit with few tasks per person (Hein et al., 2019). A change estimates anew; the results usually differ only slightly. |
| HB part-worths raw or rescaled | Switch above the part-worths of CBC and ACBC, rescaled by default. Raw values are on the logit scale; people who choose very consistently have larger values there and pull the means more. Rescaled multiplies all utilities of a person by one factor so that their ranges add up to 100 × number of attributes: every person counts the same. Display only; importance, simulator and estimation stay the same, and the export gets the rescaled columns as well (`…_hb_norm_…`). |
| Interactions between attributes | Block below the HB block of CBC and ACBC, “Start search”. For every pair of attributes a test in the pooled logit (“p simple”) and, with a current HB estimation, with each person's HB utility as the base (“p after HB”); Holm corrects over all pairs (Holm, 1979). Pairs below 0.05 are checked: on holdout tasks, otherwise by default “every task once” (cross-validation, every task of every person held out once; Stone, 1974; confirmed with a positive gain per person and a one-sided t-test over persons p < .05) or faster in 3 or 5 random divisions (Picard & Cook, 1984; confirmed if the interaction predicts better on average and mostly). “Table” shows the values per combination of levels with a “?” for reading each table and a suggested wording for the results section (with a copy button; also in the methods text and report); a confirmed pair can be “applied to the HB model” (a fixed parameter for everyone, then estimate again). Simulator, export (`…_hb_ww_…`) and report include it, the importances do not. The search table is available as CSV. |
| Number of segments | The BIC suggests a number; also choose by content: segments that differ clearly, can be named and predict holdout tasks better. |
| HB utilities per segment | Fold below the segments of CBC, ACBC and MaxDiff, as soon as there is a current HB estimation of the same people. Each person counts in their most likely segment (like the data set column `…_lk`); per segment the mean, the standard deviation (in brackets) and n in the column head. The part-worths follow the display of the HB block (rescaled or raw values), MaxDiff shows the probability scores. At the end of the table, if the question has them, the price coefficient (linear price) and the constant “None of these” (for ACBC the threshold “out of the question”), on the same scale. Below them the HB importances per attribute and segment. The fold helps with naming; the segments themselves come from the latent class model, and the hard assignment blurs differences somewhat. Also in the PDF report and in the results tables (`segmente_parameter.csv`, art `hb_mittel`, `hb_preis`, `hb_konstante` and `hb_wichtigkeit`, both scales there). |
| What is weighted | Shares, means and their intervals are weighted; counts, reliability, scale scores and choice models stay unweighted. |

**Why.**
Results should be correct by default and readable by someone who is not a statistician: the test is chosen from the plan, every figure has a question mark that leads to the glossary of statistics, and every page lists its references.
Reliability is reported as α and ω with intervals (Hayes & Coutts, 2020), because α alone assumes that all statements measure equally well.

### Conjoint analysis

Every question of the conjoint family (conjoint, ACBC, adaptive conjoint, ratings-based conjoint, MaxDiff, paired comparison) has its analysis on a page of its own below “Results”.
The section **Analyses** of the results page leads there (one line per question with its state: HB current, out of date, running or not estimated yet, number of segments), and so does the button “To the conjoint analysis” at the question itself; the question keeps the line on people and tasks and the importance as bars.

The page has flat sections in a fixed order, depending on what the procedure has:

- **Importance and part-worths**: with a current HB estimation the individual utilities, otherwise the aggregate logit model; here you start the HB estimation, run it longer and choose the prior. Below them the interactions between attributes.
- **Market simulator** (for MaxDiff “Choice among statements”) with “Optimise product” and saved scenarios.
- **Reach (TURF)** for MaxDiff, below “Choice among statements”: which selection of statements reaches the most people. “Reached” means either a utility above the threshold of the anchor question, among the person’s k highest utilities (k = 1 to 3) or a weighted probability; the computation runs over the draws of the HB estimation, per person their share, then over the people, with a 95% interval. Statements can be put into the own selection, held or excluded. “Compute reach” shows the own selection, the best selection of the chosen size with almost equally good others and the ladder of the best selection per size from 1 to 10 with its gain; up to 200,000 combinations are all computed, above that the search goes step by step with exchanges (the page names the way). Weighting and segments apply as in the simulator; scenarios can be saved and appear in the Word table, the results tables and the results report; “Download (CSV)” takes the computation shown. For a **multiple choice** question the button “Reach (TURF)” below the question on the results page opens the same as a dialog: a person is reached who ticked at least one option of the selection. Reach counts preferences, not purchases.
- **Segments**: state, solutions and size, part-worths per segment; willingness to pay, HB utilities per segment, “Describe segments” and covariates are one fold each.
- **Model quality**: holdout tasks, fit per person, convergence of the chain.
- **Details**: counts and the aggregate logit model in detail.
- **Download**: the long format of the question, scenarios as a Word table, the table of interactions.

Data pool and view apply as on the results page; the line under the heading names the basis and leads back there to change it.
Buttons compute in place with a progress bar, the page does not load again. Addresses of the results page that used to lead to a place in the conjoint analysis are forwarded to the new page.

### Models on pages of their own

The **structural equation model** (without hypotheses: the measurement model of all scales), the **longitudinal analysis over the waves** and the **vignettes** each have a page of their own below “Results” too, and are lines of the section **Analyses** of the results page with their state (for example “Version 3 · current”, “running”, “not estimated yet”) and the button “Open”.
“Results per hypothesis” stays on the results page as a short table.

- **Structural equation model**: estimation and model fit, step 1 (measurement model), step 2 (structural model with the path diagram, paths, moderations, indirect effects, competing model, measurement invariance), details (versions of the model, how the estimate was computed, lavaan syntax, predictive power) and download (Word tables, construct scores). Bootstrap and estimation run in the background, the page shows the bar.
- **Longitudinal analysis over the waves**: means per wave, measurement invariance over time, growth curves and the cross-lagged panel model; “Compute longitudinal analysis” starts the computation, the Word tables are at the end.
- **Vignettes**: per loop and question the means per level and the regression with standard errors clustered by person; the long format as CSV at the end.

Addresses of the results page that used to lead to a place in these sections (for example `#sem-versions`) are forwarded to the new page.

---

## 14. Dashboards

![Dashboards: a field report, a results report or an empty one](img/dashboards.jpg)

**What it is.**
Pages with results, quotas and key figures of the data collection that can be passed on by link, without an account: to a client, a project partner or a lecture hall.
Templates: field report (participations, course and quotas), results report (all questions), empty.

**Why.**
A dashboard shows only summarised figures: no free texts, no answers of individual people, results only from 10 answers (adjustable per dashboard), and answers named fewer than 5 times are combined.
While the survey runs, a link shows new figures only after every 5 further participations, so that one new participation cannot be read off the change.
The trade-off is less detail for the reader in exchange for protecting the participants.

---

## 15. Export and open data

![Export: data pool, export of the answers, methods section, formats](img/export.jpg)

**What it is.**
Everything that leaves the platform. How metadata, archiving and publication fit together is described in the chapter [Metadata, archiving and publication](metadata.md).

- **Answers** as CSV (comma or semicolon), SPSS/JASP (.sav), jamovi (.omv), R (.rds), with a **codebook**; optionally with scale scores.
- A sentence at the top of the card links to the **paper questionnaires for printing** under Data collection › Paper questionnaire, where the questionnaire for paper is also available as Word; constructs and **references** (.bib, .ris).
- **Data flow** as Word: from consent to deletion, per step the data, measures and people responsible, filled from the settings of the survey (identifiers, separate details, paradata, AI coding, outside services, periods, open data); for the record of processing activities or the data protection officer.
- **Survey file** (.json/.zip) to move or share the whole survey; from the role “Edit” on, as duplicating.
- **Results report** as PDF, made without AI, after APA 7: all computed results of the saved data pool with the data basis, contents, sample, numbered figures and tables per question (number and title above, note below), quotas, hypotheses of the research plan, scales, choice experiments with segments and market simulator, structural equation and panel models and the cited references; free texts are not in it. Beside it **Tables (ZIP)**: the same results for programs, as CSV files in long format for R, Python and Excel, unrounded and with fixed file and column names (frequencies, descriptive statistics, scales, choice models with hierarchical Bayes and interactions, segments), plus in the folder `wie_angezeigt` every table of the results page as it stands there; `README.txt` explains every file. And **Tables (Excel)**: the same tables as one Excel file (.xlsx) with a sheet per table; the sheets are named as the files of the ZIP, numbers are written as numbers and unrounded, the first sheet `Übersicht` names the survey and the data basis and leads as a table of contents to every sheet with one click, the sheet `README` explains all sheets and columns, the sheet `tabellen` lists them for programs.
- **Model values per person**: the values of hierarchical Bayes (part-worths, importances, RLH) and the segment membership are columns of the data set (`…_hb_…`, `…_lk…`) while the estimate is current. The line under the data pool names what is included right now and which estimate is out of date; after new participations estimate again on the results page.
- **Survey material** as PDF, made without AI: part 1 shows the questionnaire as participants see it, numbered; part 2 the same with coloured notes beside each element (display logic and conditions, randomisation, required answers and quality checks, variable names, sources), with what a condition or randomisation holds indented below it. For a randomised survey, part 1 shows one variant, the first level of each randomisation, and says how many variants there are; part 3 shows all conditions, how they are assigned and which values they have in the data, and compares them: what all versions share stands once, what differs is marked, the prompts of AI images too. You need no base version for this; the comparison comes from the versions themselves. When downloading you choose the view: full with the differences highlighted (preselected), full without highlighting, columns or inline. From five conditions on, the columns become marked versions one below the other. Packages and the pre-registration always hold the full version without highlighting. Experimental, switched on by an admin: “Also one PDF per variant” gives a ZIP with the survey material and, for each combination of conditions, a PDF of what a person in that variant saw. From 51 variants on the page warns of the time and size; above 250 variants the download is not available for now. Images stand in the PDF, AI images with prompt and model; in the public version an image appears only with declared rights for the public archive, prompt and model always. The PDF carries the logo and accent colour of the survey's design, such as an organisation design; the colours of the notes always stay the same. The pre-registration freezes it too; Zenodo and Coscine get it without protected instrument wording.
- **DDI Lifecycle 4.0** as XML, for data archives and catalogues: the survey after the standard of the Data Documentation Initiative (4.0 public review draft), with the team and description, field period and mode, the questionnaire with its blocks, conditions and randomisation, the questions in all languages, the answer codes and every variable of the data set. Mode, time method and sampling procedure appear as terms of the DDI Alliance's controlled vocabularies, as far as the research plan and the settings name them, as are the population, country, region and the details of the sample; an open field stays empty. The flow is machine-readable: conditions as an expression over the variables (e.g. `gender == 1`, beside the words), “else” as its opposite, randomisations as a split, loops as loops. Values Askurious works out from other columns (calculated values, reverse-coded statements, the weight) come with their calculation, as do the planned sample and, for a panel, the other waves with their study number. No answers, so also with the role “View”.
- **DDI Codebook 2.5 (CESSDA)** as XML: the same details in the version the CESSDA Data Catalogue, its validator and the European Question Bank read, after their profiles: study number (the survey's fixed id), DOI once the survey is published on Zenodo, team with organisation and ORCID, as publisher the organisation of the person who created the survey (without one, their name), funding, conditions of use from the licence, the publications from “Publications”, data collection, sample (with its planned size), for a panel the waves as a series and every variable with question text and answer codes, the condition under which it is asked and, for calculated values, the calculation (for a battery the statement as the question and the stem before it), the validated construct it comes from, and in the Zenodo and Coscine package the other files as further material. The same details are now also in the DDI Lifecycle 4.0 file. No answers.
- **CDIF** as JSON-LD, for catalogues across disciplines: the data set after the Cross-Domain Interoperability Framework (CDIF 1.1 by CODATA) with title, team and ORCID, licence, period, country, mode and every column as a variable with its answer codes. The Zenodo and Coscine packages hold all three files, both DDI versions and CDIF, without protected instrument wording and only with the columns the package has.
- **Pre-registration**, frozen and time-stamped at the start of data collection: survey file, questionnaire, codebook, survey material and checksums; its checksum is also in the seal chain. Below it the comparison shows whether the questionnaire in the field has changed since it was frozen, and what.
- **Seal chain** as a ZIP with a stand-alone verification program, and a check code with a public page that anyone can open without an account, for example [the demo survey's chain](https://askurious.de/verify/42-6-f5997ff3715b31a9): 5 cases, one of them deleted with a deletion record.
- **Open data**: upload to Zenodo (as a draft; publishing is a separate, confirmed step) or Coscine (create project and resource, store, check each upload in Coscine, on request with SHA-256, see all folders of the survey in the resource, invite co-researchers into the Coscine project and request publication). In the editor, images of an element and tables (drill-down, “Paste a list”) can be taken from a Coscine resource with “choose from Coscine”; they are copied, “take again” takes the file anew. With the experiment “Take video and sound from Coscine” this also works on the element “Video / audio”; the file is loaded in the background. When creating “from a file”, a survey file (.json, .zip) can be chosen from Coscine; it goes through the same preview as an upload.
- **Deletion requests** from participants who contact the researchers directly.

**How the page is laid out.**
At the top is “Data pool and format”: data sources, how marked participations are handled, appended scale scores, the separator and whether the CSV data set holds the answers as codes or as labels (for a multiple choice then also a column with the chosen options), all in view, with one line on the export selection below. Then cards in two columns: **Answers**, **Documentation**, **Sharing** (survey file, program access: a pointer to “Account › Connections”, see [Program access](api.md); for admins of the survey webhooks that notify programs of events), **Evidence** (pre-registration, seal chain, saved states), **Archive and publish** (Zenodo, Coscine, image rights, publications) and **Data protection** (retention, deleting answers, separate section). Each content has one row with its formats as buttons; the “i” explains it in more detail, and whatever needs more than a button (earlier tokens, seal chain, Zenodo, waves) opens in a dialog. Live poll, interview guide and diary survey show the same cards where they fit.

![The methods section: field period, people, times, demographics and validated instruments from the survey's own figures](img/methods.jpg)

The **methods section** collects the facts of the survey (field period, people, exclusions, completion times, demographics, validated instruments with α and ω, hypotheses and tests) and writes a draft in German or English, as a Word file, with or without AI.

While a report is being prepared, its waiting page names the survey and the last confirmed update. After a connection failure it checks the same job again; “Check progress” checks immediately. Links return to Field and Export, including when the calculation fails.

**Why.**
Open data should be a few clicks, not a project.
The export always contains the source column, recodes reverse-keyed statements, reports randomised orders as `*_order` columns and never includes previews (decision of 2026-09-26).
The page says whether something has been deleted since the last download, so that a published file can be replaced.
