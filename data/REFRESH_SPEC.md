# Weekly refresh (for the Claude refresh session)

The GitHub Action runs every Monday and recomputes everything from `data/catalogues/*.csv`.
It cannot read school websites. This task is the part that does. It makes two passes, in
this order, then hands over to the data quality check (data/QUALITY_SPEC.md).

## Checking is done by the quality agent

This refresh finds programmes we do not hold (pass 0) and fills what is missing (pass 1). Every
check of the data, including reported issues, links, the re-check of every page, renames,
classification and labels, is done after the refresh by the data quality agent, following
`data/QUALITY_SPEC.md`. The refresh hands over once its pull request is open.


## Pass 0: find programmes we do not hold yet

The dashboard can only show programmes that are in the catalogues, so every refresh starts here.

1. Run `python scripts/coverage_audit.py` and work down `outputs/coverage_queue.csv` first: for each school
   with no listing, and each site that sells a school's programmes with no listing recorded on it, find
   the listing page and add it to `data/catalogue_index.csv`. A school sells on more than one site: its
   executive-education site, its own digital arm (IIMBx for IIM-B, online.iima.ac.in for IIM-A, ISB Online),
   and partner storefronts (Emeritus, Jaro, TimesPro, Imarticus, Talentedge, upGrad and the like). Record
   every one; one listing per school is how IIM-B's IIMBx programmes were missed until 30 Nov 2026.
   For each `launch not in catalogue` row, find the programme on the school's or partner's site, add it
   (or, if we hold it under another name, note that in `source_note`), and record that site's listing.
2. The audit only sees sites we already hold a programme from. On the first refresh of each month, also
   open each Indian school's home page and its executive-education and online-learning menus, and search
   the web for "<school> online certificate programme" and "<school> executive programme"; record any
   site that sells the school's programmes and has no listing yet.
3. For each school in `data/catalogue_index.csv`, open its listing pages (programme finder, calendar,
   "all programmes" page) and record `last_checked`.
4. Compare what is listed with the school's catalogue CSV. For each programme we do not hold, add a row
   with today's `last_verified`, filled from its own page by the format rules in `data/CATALOGUE_SPEC.md`.
   Use `provenance=catalogue-capture`, except for programmes on a listing recorded for the first time in
   this refresh: use `provenance=catalogue-backfill`, so What changed logs them as our catch-up and not
   as launches (the school may have sold them for months). Set `is_new_2025_26` to Y if the page says it
   is new or announces its first cohort.
5. A listed programme we already hold under a slightly different name is the same programme: update its
   name only if the school has renamed it, and say so in `source_note`.
6. Up to 20 fetches for steps 1 and 2 and 40 for the listings. Record `last_checked` for each listing you
   opened. Coverage gaps you do not reach stay in the queue for next week.

## Pass 1: fill what is missing

1. Pull `main`. Run `python scripts/refresh_queue.py`. It writes `outputs/refresh_queue.csv`:
   one row per programme with a missing fee, format, duration or future start date, a
   team-sheet row no live page has confirmed, or a row not verified in 120 days. Rows are
   ordered ISB first, then Indian schools, global schools, platforms.
2. Work down the queue. For each row, open `url` and fill **only** the fields named in
   `fetch`, in that school's catalogue CSV. Do not touch other fields.
   - `fee` → `fee_raw` verbatim, `fee_currency`, `fee_amount` (number, no commas).
   - `format` → Campus | Blended | Live Online | Online | Self-paced Online, by the format rules in
     data/CATALOGUE_SPEC.md. A cohort course with weekly deadlines is Online, never Self-paced. ISB rows take
     ISB's own label from its page; ISB runs no self-paced programmes.
   - For a new programme, read the format from its page, not from the school's listing card.
   - `duration` → `duration_raw` verbatim, plus `duration_days` (campus) or `duration_weeks`.
   - `next_start` → ISO date of the next cohort that has not started yet.
   - Set `last_verified` to today's date on every row you open, whether or not you changed it.
3. A page that is gone or forwards elsewhere may be a rename, not a programme withdrawn: check
   `outputs/rename_candidates.csv` for it first: if it looks like one, leave the row for the quality check (step 7 of QUALITY_SPEC). If it is not a rename and
   the page is gone and the school's catalogue no longer lists the programme, delete the
   row. If you are unsure, keep it: set `status` to `likely discontinued` and say why, with the
   date, in `status_note`; the dashboard marks it. Clear both if the programme turns out to be on sale.
4. New programmes on a school's catalogue page that we do not hold: add a row with
   `provenance=catalogue-capture` and today's `last_verified`.
5. New launches are recorded automatically. For every programme you add in Pass 0, and any you open
   here, set `is_new_2025_26` to Y when its page says it is new, announces its first cohort, or the school
   has announced it. `scripts/update_launches.py` then adds it to `data/peer_launches.csv` on the next
   build, dated by the day it was first seen, and it appears under New launches. If you find the
   announcement date, add it to `status_note`.
6. Never invent a fee, date or topic. Blank beats a guess.

## Passes 2-4: moved

Links (old pass 2), the re-check (old pass 3) and renames (old pass 4) are steps 5-7 of
`data/QUALITY_SPEC.md`, done by the quality agent after the refresh.


## Finish

1. Append one line to `data/changelog.csv` (date, scope isb|peers|data, headline, detail) saying
   what you filled, removed or added. It shows in the Log on the
   dashboard's What changed tab. Programme adds, drops and repricing are detected automatically
   (scripts/what_changed.py); do not log those by hand.
2. Commit as "Weekly gap-fill YYYY-MM-DD" on the branch `weekly-refresh`, push that branch and open
   (or update) a pull request to `main` titled "Weekly refresh YYYY-MM-DD", with this week's report as
   its description. Never push to `main`. Nothing goes live until someone merges the pull request;
   the merge re-runs the Action, which rebuilds the dashboard and the drift check. The scheduled task
   that runs this refresh fires every Monday at 03:34 UTC into one standing cloud session that has
   this repository attached; its instructions give the branch steps.
3. Hand over to the data quality check: start it as its own session on the branch `weekly-refresh`
   (the scheduled task's instructions say how). It adds its commits and a "Quality check" section
   to the same pull request.

## Budget

Spend up to 40 fetches on pass 0. Stop pass 1 after 150 page fetches in one run and leave the rest of the queue for next week.
Every queue is ordered so the programmes that matter most come first.


## Network

The environment running this task must be allowed to reach the schools' domains:
execed.isb.edu, online.isb.edu, exed.iima.ac.in, eep.iimb.ac.in, iimbx.iimb.ac.in, online.iimbx.edu.in,
www.iimcal.ac.in, iimidr.ac.in, iimk.ac.in, www.iiml.ac.in, executive-education.spjain.co.in, www.exed.hbs.edu,
www.hec.edu, www.imd.org, www.insead.edu, www.kellogg.northwestern.edu, www.london.edu,
www.gsb.stanford.edu, executiveeducation.wharton.upenn.edu, *.emeritus.org, timespro.com,
www.jaroeducation.com, imarticus.org.

## Importing a new version of the team's competitor sheet

    python scripts/import_team_sheet.py path/to/Competitor-Power_Bi_Sheet.xlsx

Matches are never overwritten, only blanks are filled. Check
`data/team_sheets/name_matches_to_review.csv` for name matches made on word overlap.
