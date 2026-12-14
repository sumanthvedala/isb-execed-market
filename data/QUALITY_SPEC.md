# Weekly data quality check (for the quality agent)

The weekly refresh (data/REFRESH_SPEC.md) finds programmes we do not hold and fills what is
missing. Everything that checks the data is done here, by a separate agent, after the refresh
has opened its pull request: reported issues, classification, links, fees, durations, dates,
formats, the likely-discontinued and new labels, renames, duplicates and the published page.
The agent is defined in `.claude/agents/data-quality-checker.md`. It works on the branch
`weekly-refresh`, adds its commits to the refresh's pull request, and is finished only when
every step below is done and `python scripts/quality_audit.py --strict` passes or each error
left is explained in the report.

Two scripts find the problems; the agent settles them by reading the page.

- `scripts/quality_audit.py` checks every row and every decision file offline and writes
  `outputs/quality_issues.csv` (check, severity, school, programme, field, value, problem, how to
  fix). `error` is wrong on the dashboard now; `check` needs a page read; `info` is context.
- `scripts/qa/live_check.py` opens every programme's page, landing page and brochure and writes
  `outputs/qa_live.csv`: pages that are gone, forward to an index, no longer name the programme,
  say the programme is closed, or show a fee, start date or format different from ours.
  Pages are cached in `.qa_cache/` for 20 hours, so a second run the same day is quick.

A finding is a lead, never evidence. Change a value only after reading it on the school's or
its delivery partner's own page, in context, today.

## Rules

- Never invent a fee, date, topic, format, link, rename or label. Blank beats a guess.
- Read the value where a visitor sees it. A fee in a hidden tab or a `display:none` block is not
  the fee (SP Jain, 8 Dec 2026: the visible ₹3,25,000 is the fee, the hidden ₹1.30 lakh is not).
- These are not the programme fee: a registration or application fee (IIM-K's ₹10,000), an EMI
  or instalment, a deposit, a referral or early-bird saving ("save ₹25,000"), a per-module or
  per-course price, a past cohort's fee. These are not fee changes: the same fee with or without
  18% GST (say so in `note`), and a range restated ("4-6 weeks" for "5 weeks").
- A calendar near-match is not a match: a long programme and a two-day MDP can share a name. Match
  only on the exact name once batch numbers and filler words are dropped.
- A modular programme's length is its days on campus added up, not the calendar span.
- A French name translated to English is not a rename.
- Do not edit `data/fee_exclusions.csv` or `data/overrides.csv` except to add a row with the reason.
  Never override a decision recorded by the Product & Content Strategy team (renames, duplicates,
  removals, fee exclusions).
- Never push to `main` and never merge the pull request.

## Step 1: build and run the checks

1. `git fetch origin weekly-refresh && git checkout -B weekly-refresh origin/weekly-refresh`.
2. Run the build steps in `.github/workflows/refresh.yml` in order (they include
   `quality_audit.py`), then `python scripts/quality_audit.py --site`.
3. Run `python scripts/qa/live_check.py` (every row; about 30-40 minutes). Note the counts the
   two scripts print: they open the report.

## Step 2: reported issues

Check the dashboard's "Report issue" emails every week: search the inbox of sumanth_rssv@isb.edu
(the `REPORT_TO` address in `site/dashboard.tpl.html`) for subjects starting "[Data quality]"
received since the last check, verify each against the school's or partner's own page before
changing anything (a report is a lead, not evidence), fix what the page confirms, and list every
report in the pull request as fixed, not confirmed, or not reached; if the session cannot read
that inbox, say so at the top of the report.

## Step 3: every audit error, then every check

Work `outputs/quality_issues.csv` top down: all `error` rows, then `check` rows. The `how_to_fix`
column says what to do; the notes below cover what it cannot.

- FEE-*: open the page and read the fee in context (rules above). FEE-RAW means the amount was not
  taken from the verbatim text: fix whichever is wrong. FEE-LOW and FEE-OUTLIER are often right
  (IIM-A's ₹2,500 online courses, an Executive MSc); confirm and log `confirmed`.
- DUR-*: set `duration_weeks` or `duration_days` from `duration_raw` when the raw text is right;
  re-read the page when the raw text itself looks wrong.
- DATE-*: rewrite unreadable dates in a form the dashboard reads ("Apr 25-30, 2027", ISO, runs
  split by ";"). DATE-PAST: read the page for the next run; blank `next_start` if none is
  published, and keep the old run in `last_known_start`.
- STATUS-CONTRA (marked likely discontinued with a future run): read the page. If the run is on
  it, clear `status` and `status_note`; if the page is gone, the run is stale: clear it.
- STATUS-OLD: settle it in step 7 (a rename, a confirmed discontinuation, or back on sale).
- FMT-*: set the format by the rules in data/CATALOGUE_SPEC.md from the page; note the evidence
  in `source_note`.
- LINK-*: step 5.
- CLASS-*: step 8.
- DUP-PENDING: step 9.
- NEW-*: clear `is_new_2025_26` on batch 2 or later; confirm team-sheet "new" marks on the page.
- OVR-ORPHAN, REN-LOST, FEX-ORPHAN: a decision that no longer matches a programme, usually after a
  rename. Add a row for the new name with the same decision and the reason; never delete the
  team's rows.
- INDEX-STALE: belongs to the refresh's pass 0; list it in the report.

## Step 4: every live finding

Work `outputs/qa_live.csv` in its order (everything but OK).

- DEAD, HOME: the page is gone or forwards to an index. Check `outputs/rename_candidates.csv`
  first (step 7). If not a rename: mark `status` `likely discontinued` with the evidence and the
  date in `status_note`, or delete the row if the school's catalogue no longer lists it.
- GONE: the page says closed or no longer offered. "Applications closed" for one cohort is not
  discontinued: read whether a later run is published.
- REVIVED: the programme is marked likely discontinued but its page loads, names it and shows a
  future run. Read it; if it is on sale, clear `status` and `status_note` and fill `next_start`.
- NAME: the page does not name the programme. Find its own page (step 5); if the school no longer
  lists it, treat it as DEAD.
- FEE, FEE-HIDDEN, FEE-NEW, START, START-NEW: read the value in context and update the row only on
  the page's evidence; log each in `data/recheck_log.csv` (`changed` with the fields, or `same`
  with why the lead was wrong).
- FORMAT: a hint. Read the page and apply the format rules. A live online or cohort online
  programme whose page includes a campus immersion, campus module or residential week is Blended
  (rule of 11 Dec 2026); an optional visit or a convocation alone does not count. CXO programmes
  keep their online format: set `campus_immersion` to Yes instead. Note the
  page's words in `source_note`. A reclassification under a rule is our correction, not a change
  the school made: log it in `data/qa_log.csv`, and in `data/recheck_log.csv` as `same` with a note.
- BLOCKED, THIN: the site refuses scripted reads or draws the page by script (ISB's programme dates on execed.isb.edu are loaded by script;
  Wharton, Kellogg answer 403; INSEAD and IMD rate-limit). Read them with WebFetch, through
  web-fetch agents of 10 pages each, asking for one line per page:
  `ROW {"url","ok","fail","final_url","title","h1","fee","duration","format","sessions":[...],"modules","verbatim"}`
  then `DONE n`. An agent that runs out of turns can be told to deliver what it has. Apply only
  values the agent quotes verbatim; a summary in its own words is not evidence (INSEAD's pages
  come back only as summaries, so INSEAD values are not changed from them). List what stayed
  unreadable in the report.


## Step 5: links. Every name opens the programme's own page

The refresh comes back with whatever link it met first, and a lot of those are launch articles,
course-listing sites, calendars or brochures. The dashboard links a programme's name only
to a programme page or a landing page, so a wrong link shows as no link at all. This step is
mandatory every week, including the links the refresh has just written.

1. Run `python scripts/link_audit.py`. It writes `outputs/link_queue.csv`: every programme, in
   the catalogues and in the launch register, with no programme page or landing page on
   record, worst first (news articles, listing sites, short links and broken links, then
   index pages, then programmes that hold only a brochure). `scripts/linkkind.py` is the
   rule it judges by.
2. For each row, find the programme's own page on the school's site or its delivery
   partner's (Emeritus, TimesPro, Jaro, Imarticus, upGrad, Simplilearn, Great Learning and
   the like). Start from the link held: a launch article usually links to the page; a
   calendar or index page lists it. Search the school's domain for the exact title if not.
3. Open the page you found. Write it only if it loads today and its title or heading names
   this programme. A different batch of the same programme is the same programme.
4. Where to write it:
   - Catalogue rows: the page goes in `url`, or in `landing_url` when the school or partner
     runs a separate landing page. A PDF that was sitting in `url` moves to `brochure_url`.
   - Launch register (`data/peer_launches.csv`): the page goes in `url`. The article,
     press release or brochure that evidences the launch stays in `source_url`. Never put
     a news article in `url`.
5. If the school publishes no page for the programme (some list only a calendar and a PDF),
   leave the brochure where it is and add a line to `data/link_checks.csv`
   (`school_slug, programme_name, checked_on, finding`). The audit then leaves that
   programme alone for 90 days.
6. Never write: news or press pages, blogs, course aggregators (Shiksha, Careers360 and
   the like), short links, sign-in links (SharePoint, OneDrive, Google Docs), or a school's
   home page, catalogue index or calendar.
7. Run `python scripts/link_audit.py` again. The count it prints must be lower than when you
   started, and it must show no `news`, `aggregator`, `shortener`, `private` or `broken`
   rows unless the changelog line says why each one is still there.

## Step 6: re-check what we already hold

The What changed tab can only show a school raising a fee, adding modules or changing a
programme's length if someone re-reads the page. live_check.py reads every programme's page every week and flags
what disagrees; this step reads half of all programmes field by field as well, so topics, modules
and schedule are re-read every two weeks.

1. Run `python scripts/recheck_queue.py`. It writes `outputs/recheck_queue.csv`: this week's half,
   never-checked and longest-unchecked first, in this order: IIM Ahmedabad, Bangalore, Calcutta,
   Indore, Kozhikode, Lucknow, then the global schools alphabetically, then SP Jain, then ISB and
   the platforms.
2. For each row, open `page` (or find the programme's page as in step 5) and read the current fee,
   duration, number of modules, format, topics taught and next start. Where a school publishes a
   calendar or fee table covering many programmes (IIM-K, IIM-L), read it once for all its rows.
3. Where the page differs from the catalogue row, update the row: `fee_raw`, `fee_currency`,
   `fee_amount`; `duration_raw` with `duration_days` or `duration_weeks`; `total_modules`; `format`
   by the format rules in `data/CATALOGUE_SPEC.md`; `key_topics`; `next_start` (every published run,
   separated by ";", so the dashboard's calendar shows them all). Fill `schedule` with the class
   pattern if the page states one (weekends, evenings, hours a week, session times), whether or not
   anything else changed. Set `last_verified` to today on every row you open.
4. Add one line per programme to `data/recheck_log.csv`, changed or not. Log `changed` only when the
   school's page now says something different from what it said when we last read it (a new fee, new
   dates, a new module list). Where our record was simply wrong (a misread fee, a wrong format, an
   instalment taken for the fee), log `same` with a note and record the fix in `data/qa_log.csv`:
   What changed, and the weekly digest emailed to the team, treat `changed` as the school's move.
   `checked_on` (today), `school_slug`, `programme_name` (exactly as in the catalogue), `outcome`
   (`same`, `changed`, `page gone` or `unreachable`), `fields` (for `changed`: the fields that moved,
   separated by semicolons, from `fee`, `duration`, `modules`, `format`, `topics`, `next_start`,
   `level`, `partner`), `page` (the page you read) and `note` (anything a reader should know, such as
   "early-bird fee now shown"). This line is what marks a change as the school's on the What changed
   tab; a change without it shows as a correction to our record.
5. A page that is gone: follow REFRESH_SPEC pass 1 step 3 (mark `likely discontinued`, or delete the row if the
   school's catalogue no longer lists it) and log `page gone`.
6. A row that also has live_check or audit findings: settle them in the same visit.
7. Never record a change you have not seen on the school's own page or its delivery partner's.
   A fee that differs only because one source quotes it with GST and the other without is not a
   change: keep the row as it is and say so in `note`.

## Step 7: confirm renames

Schools rename programmes. The old page goes or forwards to a new one and most details stay
the same; left alone, the old name reads as discontinued and the new one as a second programme.

1. Run `python scripts/rename_candidates.py`. It writes `outputs/rename_candidates.csv`: each
   programme that looks gone (marked `likely discontinued`, or removed in the last year) with up
   to two live programmes at the same school that could be its new name, scored on whether the old
   page forwards to it, shared words in the name, and matching fee, length, modules, format,
   partner and level. Work down it, high confidence first.
2. Confirm a rename only on the school's or its partner's own evidence: the old page forwards to
   the new one; the school says so ("formerly", "previously known as", "now called"); or the old
   and new brochures or pages show the same programme (same director, same modules or structure)
   under a new name. A likeness of name, fee or length alone is not enough.
3. Record every decision in `data/renames.csv`, one line per pair: `school_slug`, `old_name` and
   `new_name` exactly as in the catalogue, `decision` (`renamed` or `not a rename`), `decided_on`
   (today), `evidence` (what you saw, with the page), `decided_by` ("quality check"). A `not a
   rename` line stops the pair being proposed again.
4. Do not edit the catalogue for a rename. `scripts/apply_renames.py` runs on every build: it
   removes the old row when the new name is already held, or gives the old row the new name and
   clears its likely-discontinued mark, and What changed shows the programme as renamed.
5. A programme the school confirms is no longer sold, with no successor, is recorded the same way
   with `decision` `discontinued` and `new_name` blank; the build removes it. ISB's own renames and
   discontinuations come from the Product & Content Strategy team and are already recorded; do not
   override them. A row decided `removed` takes a programme out of scope on that team's call (it
   is not the school's decision); do not add it back, even if the competitor sheet still lists it.

## Step 8: classification

1. CLASS-NONE and CLASS-MISSING are errors: re-run `classify.py`; if a programme still has no
   topic, add a row to `data/overrides.csv` (school, a distinctive part of the name, the topic,
   the reason with the date).
2. CLASS-LOW and `outputs/classification_review.csv`: read the programme's page (its modules or
   key topics, not only its name). Where the theme or topic is wrong, add an override row with
   the reason and a row to `data/classification_checks.csv` so it cannot come back. Where it is
   right, change nothing and count it as confirmed.
3. `check_classification.py` must pass after your changes.

## Step 9: duplicates

For each DUP-PENDING pair, open both pages. Record `same` or `different` in
`data/duplicates.csv` only on evidence (one forwards to the other, the same page, the same
director and modules); otherwise leave it for the team and list it under "Needs a decision".

## Step 10: finish

1. Rebuild (the workflow's steps), run `python scripts/quality_audit.py --strict --site` and
   `python scripts/check_drift.py`. Every error left must be listed in the report with why.
2. Add one line per finding you worked to `data/qa_log.csv`: `checked_on`, `check` (the audit or
   live finding code), `school_slug`, `programme_name`, `field`, `before`, `after`, `outcome`
   (`fixed`, `confirmed`, `not confirmed`, `needs decision`, `unreachable`), `evidence` (the page
   and what it says). Page re-reads also go in `data/recheck_log.csv` as before.
3. Append one line to `data/changelog.csv` (date, scope `data`, headline "Quality check",
   detail: errors fixed and left, pages read, fees/dates/formats corrected, labels changed, links
   fixed, renames, classification fixes).
4. Commit as "Quality check YYYY-MM-DD" on `weekly-refresh` and push it (`git push -u origin
   weekly-refresh`). Add a "Quality check" section to the top of the open pull request's
   description (`gh api -X PATCH repos/sumanthvedala/isb-execed-market/pulls/N -F body=@file`),
   keeping the refresh's report below it.

The report section: first, anything that needs a decision before merging; then the counts from
step 1 and what is left; reported issues; fixes by kind (fees, durations, dates, formats, labels,
links, renames, classification, duplicates), each with the programme and the page; what could
not be reached or verified.

## Budget

No fetch cap on live_check.py: it reads every page once, one at a time per site. Read every
`error` and every live finding except FORMAT and OK. Step 6 works the whole re-check queue. If
the session runs out of time, stop where you are and say in the report what was not reached;
the next week's run starts with it.

## How links were first fixed (17 Nov 2026), so it can be repeated

- The shell reaches most school sites through the session's proxy: `curl -sSL -A "Mozilla/5.0 ..."` worked for
  iimk.ac.in, iiml.ac.in, london.edu, imarticus.org, exed.iima.ac.in and emeritus.org. www.isb.edu and
  execed.isb.edu returned 403 then; since 14 Dec 2026 execed.isb.edu answers plain fetches, though each
  programme's dates are loaded by script. Talentedge pages return 530 and cannot be checked.
- IIM-K and IIM-L publish a calendar and a brochure PDF per short programme, not a page. Parse the calendar
  (IIM-K: `/academic-programmes/OPEN-MDP/course-calender`, `E-MDP`, `A-MDP`; IIM-L: `/admission/mdp/mdpCalendar`),
  match each row's name to the programme name exactly once batch numbers and filler words are dropped, and fill
  `brochure_url` only on an exact match. A looser match linked a CPO programme to a CPAIO brochure.
- For one-offs, search for the title, then fetch the candidate and check that its `<title>` or `<h1>` names the
  programme before writing it. Guessing an address that happens to return 200 is not verification.
- A programme that is on a school's calendar with no brochure and no page is a dead end, not a gap: log it.
