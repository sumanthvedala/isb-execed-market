# ISB Exec Ed Market Map: live dashboard

Static dashboard + a weekly refresh. No server, no licence, no database.

## Get it live in ~15 minutes

1. Create an **empty private repo** on GitHub named `isb-execed-theme-map`.
2. Push this folder:
   ```bash
   git init && git add -A && git commit -m "Initial theme map"
   git branch -M main
   git remote add origin https://github.com/<you>/isb-execed-theme-map.git
   git push -u origin main
   ```
3. **Settings → Pages → Source: GitHub Actions.**
4. **Actions tab → Refresh theme map → Run workflow.** It builds and deploys.
5. Your URL: `https://<you>.github.io/isb-execed-theme-map/`

> A **private** repo needs GitHub Team or Enterprise for Pages. On the free plan Pages
> is public, meaning anyone with the URL can read it. Everything in this repo is scraped
> from public catalogues, so that is a judgement call, not a breach — but **never commit
> ISB enrolment, revenue or feedback data.** Join those in Power BI inside the tenant.

## To gate it to isb.edu only (recommended)

Use **Azure Static Web Apps** with Entra ID sign-in instead of Pages. Same repo, same
Action; swap the deploy step for `Azure/static-web-apps-deploy@v1` and add a
`staticwebapp.config.json` requiring authentication. ISB is already on Microsoft 365, so
people sign in with the account they have and nobody outside the tenant gets in.

## What is in it

ISB against 15 schools (IIM-A, B, C, I, K, L, SP Jain; HBS, HEC, IMD, INSEAD, Kellogg, LBS,
Stanford, Wharton) and 4 platforms (Emeritus, Imarticus, Jaro, TimesPro), listed in
`data/schools.csv`. A platform listing carrying a school's brand is counted under the
school, with the platform as partner. Coursera and edX courses are out of scope; IIMBx, IIM-B's
digital arm, is in scope for the certificates it sells on its own sites (iimbx.iimb.ac.in,
online.iimbx.edu.in), though not for its edX MOOCs.

The team's competitor sheet (the Power BI source) is merged in with
`scripts/import_team_sheet.py`; see `data/REFRESH_SPEC.md`.

## What runs each week

Every Monday at 02:00 UTC, and on any push that touches the data or scripts:

`build_taxonomy.py` → `apply_renames.py` → `classify.py` → `check_classification.py` → `analyse.py` → `demand_index.py` → `refresh_queue.py` → `link_audit.py`
→ `coverage_audit.py` → `what_changed.py` → `rename_candidates.py` → `dedupe.py` → `quality_audit.py` → `build_data.py` → `build_feeds.py` → `build_site.py` → `check_drift.py`

`check_drift.py` fails the build if any school's product count moved more than 10% against
last month's snapshot, so a broken capture cannot silently rewrite the numbers. Changes on
What changed is measured over whatever period the reader picks, from the change history.

## What the dashboard shows

Search across every programme; a tab each for Indian schools and global schools, with one
tile per school that opens its whole portfolio (CXO programmes first, then blended, live
online, campus, self-paced) under the same filters as the search page; Programme types; new
launches by other schools, by theme and level; a test for a programme idea; and What changed.

Programme types has a tab for every programme type: topic-focused (TFP), C-suite (CXO), blended,
live online, on campus and self-paced. Its default view is a grid: themes down the side, schools across, ISB pinned first, Indian and
global schools under separate buttons because their fees differ about ninefold. Cells show the
number of programmes, the median fee or new launches; a search box narrows the grid; a theme or
a cell opens in place with its sub-themes, most-sold topics and programmes, each with its next
run. "By school" gives the same type as a table, one row a school, with the school's next run.
"By start date" is a calendar: schools down the side, the next 12 months across, each cell the
runs that start that month, and the list of those runs below; programmes with no future date
published count under "No date".

Dates come from the catalogues' `next_start`, `last_known_start` and `end_date`, read by
`runs()` in `scripts/build_data.py`, which takes every way schools write a date ("Apr 25-30,
2027", "Nov 30-Dec 4, 2026", "10-02-2027" day first, "Jan 2027", several runs split by ";" or
"&") and drops any date without a year. A programme with no future run shows when it last ran.
The class pattern (weekends, evenings, hours a week) comes from the catalogue's `schedule`
column, which the weekly re-check fills from each page, or failing that from what the
duration or audience text says. ISB's cell reads "none" only when no ISB programme
of that type has the theme as its main or second topic, and says how many ISB sells in other
formats; it is outlined in coral when, on top of that, the Indian schools run 20 or more
(`PT_GAP` in `site/dashboard.tpl.html`).

What changed shows, school by school, what moved over a period the reader picks (last week,
two weeks, month, quarter, six months or year), under an Indian and a Global button, in the
same tile layout as the schools tabs. Each tile gives the count of programmes changed, a
sentence saying what the school did, counts by kind (new programmes, gone or likely
discontinued, fees raised and cut with the median move, duration, modules, format, topics
taught) and the three changes worth seeing first. A school's page lists every change with
the value before in the body colour, the value after in red, and the size of the change.
`scripts/what_changed.py` compares the catalogues with the last run on every build and logs
what moved, dated, to `data/history/changes.csv` (history from 30 Sep 2026, rebuilt from the
repository by `scripts/backfill_history.py`). A change counts as the school's only when the
weekly re-check logged that programme as changed (`data/recheck_log.csv`), or when a
programme is newly listed or gone; a value we filled in or corrected is ours and hidden
unless the reader includes corrections. Step 6 of the weekly quality check re-reads half of all
programmes each week (`scripts/recheck_queue.py`: IIMs first, then the global schools, then
SP Jain, then ISB and the platforms). The hand-written log sits at the bottom of the tab. Changes are placed by when the school made
them, not when we recorded them: each carries the days between the last check that saw the old
state on the school's page and the first that saw the new one (or the school's own date, for a
launch), and counts in a period when that window, at most 35 days, overlaps it. Changes we
cannot narrow that far are listed as found in the period we found them.

Renamed programmes: when a school renames a programme, the old name reads as discontinued
and the new one as a second programme. `scripts/rename_candidates.py` scores every programme
that looks gone against the live programmes at its school (old page forwarding to it, shared
name words, matching fee, length, modules, format, partner and level) and writes
`outputs/rename_candidates.csv`; step 7 of the weekly quality check confirms each on the school's own
pages and records the decision in `data/renames.csv`. `scripts/apply_renames.py` applies the
confirmed ones on every build, and What changed shows them as renamed. The same file records
programmes a school has confirmed discontinued (`decision` `discontinued`), which the build
removes, and programmes we have taken out of scope (`decision` `removed`), which the build
removes and What changed leaves out. `snapshots/ACCEPT_DRIFT` exempts a school from the 10% drift guard, optionally until a
date, when its count moves for a known reason.

Every programme has one programme type, so nothing is counted twice: C-suite (named for a
C-suite role, or filed under C-suite by the school, whatever its format), Blended, Live
online (12 weeks or more online), TFP campus and TFP online (topic-focused programmes, ISB's
term: two weeks or less on campus, or under 12 weeks online), On campus (campus programmes of
more than two weeks; called Long campus before 24 Nov 2026), Self-paced. A campus programme's
type follows its days on campus where the school gives them (14 days or less is a TFP), else its
length in weeks. Tiles and
school pages give the median fee per type. ISB has one tile; its tile and page say how many programmes it delivers itself and how many with partners.
Fee comparisons for a programme idea, and for ISB against its peers, use Indian programmes
only. The rules are in `scripts/build_data.py`.

## Links

A programme's name opens its landing page, else its page in the school's catalogue, else
its brochure. It never opens a news article, a course-listing site, a calendar or a short
link: `scripts/linkkind.py` judges every link from its URL, and `scripts/link_audit.py`
writes `outputs/link_queue.csv`, the list step 5 of the weekly quality check works through
(`data/QUALITY_SPEC.md`).

## Brand

Colours are the ISB colour sheet (`Colour_palette.pdf`, ISB page): Legacy Blue `#192890`,
Innovation Blue `#245bff`, Future Green `#80edd9`, Ivory `#f4f8fa`, the three grays
(`#e6ebee`, `#95a9b4`, `#5d6f7a`, `#2e3b42`). Spirited Coral and Uplift Yellow from the PGP
page mark warnings only. Shape follows silverjubilee.isb.edu. The sheet's printed hex and RGB
disagree on three colours by a few units (Innovation Blue, State Gray, Light Gray); the page
uses the hex.

Type: Inter (variable "Inter V", SIL Open Font License) for text and Reckless (Displaay,
variable) for headings, both served from `site/fonts/` as WOFF2, so the page calls no font
host except Google Fonts for the Newsreader fallback. `build_site.py` reads whatever
Reckless and Inter files are in that folder. It ignores macOS `._` stubs and any file with
"trial" in its name: a foundry's trial font is for evaluation, not a public website.

Logos are in `site/brand/`: the white ISB Executive Education lockup in the masthead, and
the colour one for light backgrounds. The band that opens every page carries the "25" of ISB's
silver-jubilee artwork (`site/brand/isb25.webp`, the blue 25 alone, cut out onto a transparent
ground) on the right, hidden on screens narrower than 1,100 pixels.

This repo and its Pages site are public. Anyone can download the font files from either.
Check that ISB's Reckless licence covers that.

## The files a human edits

| File | What it does |
| --- | --- |
| `data/overrides.csv` | Pins a product to the right topic. All ISB products are pinned here, hand-verified, as are the TFP and CXO programmes, Indian and global, that the keyword engine misread (reviewed 23 Nov 2026). Add a row and the fix is permanent. The optional `secondary_topic` records a second theme a programme really teaches, so it is not read as absent from that theme. |
| `data/classification_checks.csv` | Programmes whose theme (and topic) was settled by hand. `scripts/check_classification.py` fails the build if any of them is filed elsewhere, so a fixed mistake cannot come back. Add a row whenever you fix one. |
| `data/fee_exclusions.csv` | Programmes whose fee is shown on their own row and page but left out of every median and fee comparison, because it is not priced as executive education (IIMBx's Rs 2,500 FinTech programme, subsidised by the Government of Karnataka). One row per programme, with the reason and who decided. |
| `data/taxonomy.csv` | The 15 themes / 46 sub-themes / 230 topics and the keywords that match them. Edit via `scripts/build_taxonomy.py`. |

How a programme is filed (`scripts/classifier.py`), first rule that applies wins: a hand
override; a C-suite title, filed under the function it teaches; a sector qualifier ("... for
Healthcare"); then the subject of the title, which is the main title before any colon or dash
with the wrapper ("Executive Programme in ...") and the setting ("... in the Age of AI") taken
off. Topics whose keywords match the subject compete; the one whose keywords cover most of it
wins. If the subject names no topic, the whole title is tried, then the title's domain (finance,
marketing, AI, leadership ...) with the programme's key topics. Keywords match whole words
only. A programme whose subject is AI goes under AI, Data & Digital; AI applied to one function
("AI in Marketing", "HRM in Times of AI") stays with that function and gets an AI second topic.
AI-era strategy (AI strategy, AI-native business models and the like) sits under AI, Data &
Digital from 24 Nov 2026; its topic ids did not change. Each programme's `match_why` in
`programmes_tagged.csv` says which rule filed it, and `outputs/classification_review.csv` lists
the ones filed on a broad keyword and the overrides the rules now disagree with, for a person
to look at.

Both are editable in the GitHub web UI. Every edit is a commit with your name on it, which
is the audit trail.

`refresh_queue.py` writes `outputs/refresh_queue.csv`: only the programmes with a missing
fee, format, duration or future start date, or a row nobody has confirmed on a live page.
A Claude refresh session works through it (`data/REFRESH_SPEC.md`) and opens a pull request from the
branch `weekly-refresh` each Monday, then hands over to the data quality check, which adds its
fixes and report to the same pull request. Merging it re-runs the Action. Nothing from either goes
live until that pull request is merged.

New programmes are found only on the listing pages recorded in `data/catalogue_index.csv`.
`coverage_audit.py` writes `outputs/coverage_queue.csv`: schools with no listing recorded, sites
that sell a school's programmes with no listing recorded on them (a digital arm, a partner
storefront), launches in the Product Team's register that match nothing we hold, and listings not read in 14 days, which means the refresh is not running or not
being published. Pass 0 of the refresh works through it first. Programmes found on a listing read
for the first time carry `provenance` `catalogue-backfill`, and What changed shows them as our
catch-up, not as launches. This was added on 30 Nov 2026, when IIM-B's IIMBx programmes turned
out never to have been captured: the only IIM-B listing recorded was eep.iimb.ac.in.

## Still to build

`data/catalogues/*.csv` are current snapshots, not live scrapers. Five of the eleven sites
(INSEAD, the LBS finder, IMD's programme finder, TimesPro, egmp.iiml.ac.in) need a headless
browser. Add Playwright scrapers under `scripts/scrape_*.py` and a
`- run: playwright install chromium` step. Until then the refresh recomputes from the
committed snapshots — everything downstream is live, the capture is not.

Scraping competitor sites weekly on a schedule is a decision someone senior should take
knowingly. GitHub runners use shared IPs, which sidesteps attribution but not the question.

## The data quality check

The refresh writes data; a separate agent checks it. After the refresh opens its pull request it
starts the data quality agent (`.claude/agents/data-quality-checker.md`) in its own session on
the same branch. The agent follows `data/QUALITY_SPEC.md` and owns every check: reported issues,
links, the re-check of what we hold, renames, classification, the likely-discontinued and new
labels, duplicates and the published data.

Two scripts find the problems:

- `scripts/quality_audit.py` runs on every build (it never fails it) and checks every catalogue
  row and every decision file offline: fees against their verbatim text, currency against the
  symbol, outliers, durations against their text, dates the page cannot read or that are over,
  likely-discontinued rows with a future run, labels, links, provenance, stale verification,
  classification, renames and overrides that no longer match, launches and the exchange rates.
  It writes `outputs/quality_issues.csv` and the counts on the Data quality page.
  `--site` also checks `site/data.json`; `--strict` exits 1 while any error is left.
- `scripts/qa/live_check.py` opens every programme's page, landing page and brochure (cached in
  `.qa_cache/`, one request at a time per site) and writes `outputs/qa_live.csv`: pages that are
  gone, forward to an index, no longer name the programme, say it is closed, or show a fee,
  start date or format other than ours, and pages it could not read (sites that refuse scripted
  reads go to WebFetch). It needs the open web, so it runs in the agent's session, not the Action.

The agent reads each finding on the school's own page before changing anything, logs every one
in `data/qa_log.csv` (fixed, confirmed, not confirmed, needs decision, unreachable), and adds a
"Quality check" section to the pull request. `scripts/dates.py` holds the date reading that
`build_data.py` and the audit share; `scripts/qa/parse.py` the fee, date and name reading.

## The weekly digest email

When a pull request titled "Weekly refresh YYYY-MM-DD" is merged, the Action that rebuilds the
dashboard also builds a one-page digest of what the schools changed since the previous weekly
refresh, and publishes it with the site. A Power Automate flow in ISB's Microsoft 365 picks it up
and emails it: the page as the email body, the PDF attached.

The digest has five sections: new programmes launched, discontinued, renamed, fee changes, and
curriculum, length and format. Each section has Indian schools on the left and global schools on
the right, and every programme links to its own page so a reader can check it.

- `scripts/digest.py --since YYYY-MM-DD --until YYYY-MM-DD [--publish]` reads
  `data/history/changes.csv` and keeps only changes the schools made (basis `school`). It nets each
  programme's field over the window, counts a rename only when `data/renames.csv` confirms it, and
  cuts long sections to fit one page, linking to What changed for the rest. With `--publish` it writes:
  - `site/digest/<until>.pdf` and `site/digest/<until>.html`, one pair per digest;
  - `site/digest/latest.pdf` and `site/digest/latest.html`, always the newest;
  - the feed `site/digest/feed.xml`. Each entry's title is the subject line, its link is that week's
    PDF, and its summary is the email body.
- The Action works out the window itself: from the previous "Weekly refresh" pull request's date to
  this one's. To publish a digest by hand (to resend, or to test the flow), run "Refresh theme map"
  from the Actions tab with `digest_since` and `digest_until`.
- A change counts as the school's only when the weekly re-check logged it as `changed` (see
  `data/QUALITY_SPEC.md`). Our own corrections are logged as `same`, so they stay out of the email.

### The Power Automate flow (built once, in Power Automate under your ISB account)

1. Create an automated cloud flow. For the trigger, choose **RSS → When a feed item is published**:
   - Feed URL: `https://sumanthvedala.github.io/isb-execed-market/digest/feed.xml`
   - Chosen property: PublishDate.
2. Add **OneDrive for Business → Upload file from URL**:
   - Source URL: the trigger's *Primary feed link* (that week's PDF).
   - Destination file path: `/Exec Ed digest/digest.pdf`
   - Overwrite: Yes.
3. Add **OneDrive for Business → Get file content**. File: the *Id* from step 2.
4. Add **Office 365 Outlook → Send an email (V2)**:
   - To: the recipients. They live in the flow, not in this public repository.
   - Subject: the trigger's *Feed title*.
   - Body: the trigger's *Feed summary*.
   - Attachments: Name `Exec-Ed-market-digest.pdf`, Content: the *File content* from step 3.

The RSS trigger checks the feed every few minutes and fires once per new digest. If the email body
arrives empty or cut short, take the body from the file instead:
- add another **Upload file from URL** for `https://sumanthvedala.github.io/isb-execed-market/digest/latest.html`;
- add **Get file content** for it;
- use that file content as the body.

## Duplicates, batches and specialisations

`scripts/dedupe.py` finds programmes a school lists more than once (under the team sheet's name and
the school's, on the school's site and a partner's, or under an old name) and folds each into one row
on the dashboard, so counts are of unique programmes. It folds only on evidence: the same programme
page with agreeing names, a shared acronym, or near-identical names with the same fee or start date.
Weaker pairs are listed on the Data quality page (`#/quality`) and in `outputs/duplicate_candidates.csv`;
decide them in `data/duplicates.csv` (`same` or `different`). It also reads batch numbers (a batch of 2
or more is a programme being run again, not a launch), specialisations of a parent programme and the
school's own flagship label. Catalogues are never edited.

## Opportunities, alerts and the idea check

- **Opportunities** (`#/opportunities`): the gap grid. It uses the Programme types tab's classification,
  read from the same code so the two can't drift: the 15 themes as rows, and the six Programme types tabs (TFP,
  CXO, Blended, Live online, On campus, Self-paced) as columns, each split into India and international. A
  programme sits in the column whose Programme types tab lists it. Each cell says where ISB stands against that
  market's schools: Gap (ISB sells none, rivals do), Partial (ISB sells, but misses a topic two or more rivals
  sell), Covered, or Not sold. (Until 11 Dec 2026 the grid followed the team's ISB_Gap_Grid workbook: 14
  domains, a Family business row, and 4 columns with SMP, AGMP and GAMP counted as CXO.) Clicking a theme opens "<theme> at ISB Executive Education": where it stands, then an
  open-space map of every topic by programme type (navy where ISB sells, coral where two or more rivals sell
  and ISB doesn't, darker coral at three or more, grey for one rival), with India and international tabs,
  then ISB's programmes and who sells what. Clicking a cell opens that type and market: counts of open topics,
  then a topic-by-school dot matrix with ISB in the first column ("Open" where ISB is absent), then each
  topic's programmes in a fold that opens from the matrix or from a map cell (`&at=gt-<topic id>`). Rules
  and column definitions are at the top of the opportunities code in `site/dashboard.tpl.html`.
- **Alerts** (`#/alerts`): pick domains and schools; the page lists what they changed and what is new since
  your last visit, keeps the choice in the link so it can be sent to a colleague, and opens a pre-filled email
  digest. `scripts/build_feeds.py` writes Atom feeds of the same changes to `site/feeds/` (all, per theme, per
  school) on every build.
- **Test an idea** now carries a back-test: every programme Indian schools sell is put through the tool as an
  idea, and its suggested fee and length are set against the real ones.

## Market sizing on Test an idea

Test an idea sizes the market for a proposed programme, a year from today, at the Indian schools and
platforms (ISB included). TAM is every programme on sale in the idea's topic (its sub-theme when fewer than
five sit there; the page lets you switch): runs a year x participants per run x published fee. SAM is the
part of TAM of the same programme type, priced between half and twice the idea's fee. SOM is ISB's plan:
runs a year x seats x expected fill x the idea's fee.

Every figure the team types sits in one panel above the table, in two steps: the market today (participants
per run and runs a year of each programme, by programme type) and ISB's plan (runs, seats, fill). Typing
updates the table at once. Runs a year: published dates rarely go past a programme's next intake (of 368 TFP
campus programmes at Indian schools, 7 show a second date in the next 12 months and none a third), so each
range runs from published dates only (low) to the runs a year set for the type (high; 1 until set).
Participants per run are ISB's average cohort by programme type. The team can fix both for everyone in
`COHORT` and `RUNS` in `site/dashboard.tpl.html`; until then what a reader types is kept in their browser,
and "Copy a link to this test" carries it, so a shared link shows the same numbers.

SOM is capacity, not derived from SAM (team decision, 8 Dec 2026), so it can come out bigger than SAM or
TAM. When it does, the page says so in a coral box and says how many runs a year each programme in the SAM
would need for the segment to train as many people as ISB plans to.
