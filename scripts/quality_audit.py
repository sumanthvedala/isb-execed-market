#!/usr/bin/env python3
"""Checks every data point the dashboard shows, offline, and lists what looks wrong.

The weekly refresh writes the catalogues; the data quality check (data/QUALITY_SPEC.md)
then makes sure what was written is right. This script is the first half of that
check: it reads every catalogue row and every hand-kept decision file and flags
anything that is malformed, inconsistent or contradicts itself. It fetches nothing.
The second half, scripts/qa/live_check.py, opens the pages.

Writes
  outputs/quality_issues.csv   one row per finding: check, severity, school, programme,
                               field, value, problem, how to fix
  outputs/quality_summary.json counts by check and by school, for the Data quality page

Severity
  error   the dashboard shows something wrong or contradictory; fix it this week
  check   needs a person or the quality agent to read the page before deciding
  info    worth knowing; no action unless it grows

Run after classify.py and dedupe.py, before build_data.py. It never fails the build:
the Action keeps publishing while the agent works the list. `--strict` exits 1 when
any error is left, which is how the agent knows it has finished.
`--site` also checks site/data.json against the catalogues; run it after build_site.py.
"""
import collections, csv, datetime, glob, json, pathlib, re, sys

R = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R / 'scripts'))
from linkkind import kind, LABEL          # noqa: E402
from dates import runs, _iso_end, NO_DATE  # noqa: E402
from classifier import Classifier          # noqa: E402
from qa.parse import fee_numbers, is_cxo   # noqa: E402

TODAY = datetime.date.today()
ISO = TODAY.isoformat()
L = lambda p: list(csv.DictReader(open(R / p, encoding='utf-8'))) if (R / p).exists() else []
NUM = re.compile(r'\d+(\.\d+)?')

FORMATS = {'Campus', 'Blended', 'Live Online', 'Online', 'Self-paced Online'}
LEVELS = {'Unknown', 'Mid-career', 'Mixed', 'C-suite/Senior', 'Functional specialist', 'Senior', 'Board', 'Early/Emerging', ''}
PROVENANCE = {'catalogue-capture', 'catalogue-backfill', 'team-sheet', 'isb-product-sheet'}
YESNO = {'', 'Yes', 'No'}
STATUS = {'', 'likely discontinued'}
OUTCOMES = {'same', 'changed', 'page gone', 'unreachable'}
RECHECK_FIELDS = {'fee', 'duration', 'modules', 'format', 'topics', 'next_start', 'level', 'partner', 'schedule', 'link'}
RENAME_DECISIONS = {'renamed', 'not a rename', 'discontinued', 'removed'}
STALE_DAYS = 120
SYMBOL = [(re.compile(r'₹|\bINR\b|\bRs\.?\s?\d|\blakh|\blac\b|\bcrore', re.I), 'INR'),
          (re.compile(r'S\$|\bSGD\b'), 'SGD'),
          (re.compile(r'(?<![SA-Z])\$|\bUSD\b|\bUS\$'), 'USD'),
          (re.compile(r'€|\bEUR\b|\beuros?\b', re.I), 'EUR'),
          (re.compile(r'£|\bGBP\b'), 'GBP'),
          (re.compile(r'\bCHF\b'), 'CHF'),
          (re.compile(r'\bCNY\b|\bRMB\b|¥'), 'CNY')]
PART_FEE = re.compile(r'registration|application fee|\bemi\b|per month|/\s*month|instal+ment|deposit|'
                      r'\bsave\b|discount|scholarship|early.?bird|per module|per course|refundable', re.I)
TRACKING = re.compile(r'[?&](utm_[a-z]+|_gl|gclid|fbclid|src_trk|mc_cid|mc_eid|_hs[a-z]+)=', re.I)
BATCH = re.compile(r'\b(?:batch|cohort|intake)\s*[-:#]?\s*(\d{1,3})\b', re.I)
DATED = re.compile(r'\b20\d\d\b|\b\d{1,2}\s+[a-z]{3}|\b[a-z]{3}[a-z]*\s+\d{1,2}\b', re.I)


# what each check means, in one line, for the Data quality page and the agent's report
CHECKS = {
    'ID-NAME': 'a row with no programme name', 'ID-SPACE': 'stray spaces in a programme name',
    'ID-FILE': 'a row in another school\'s file', 'ID-SCHOOL': 'a school not in schools.csv',
    'ID-REGION': 'region differs from schools.csv', 'ID-DUP': 'the same name twice in one school\'s catalogue',
    'FMT-MISSING': 'format not recorded', 'FMT-INVALID': 'not one of the five formats',
    'FMT-ISB-SP': 'ISB programme marked self-paced', 'FMT-SP-DATED': 'self-paced but with a dated cohort start',
    'FMT-CAMPUS-ONLINE': 'campus, but the duration mentions online study',
    'FMT-IMMERSION': 'online, but the row records a campus immersion',
    'FEE-NUM': 'fee amount is not a plain number', 'FEE-CUR': 'amount and currency do not come as a pair',
    'FEE-FX': 'currency with no exchange rate', 'FEE-SYMBOL': 'currency differs from the one in the fee text',
    'FEE-RAW': 'amount is not a number in the verbatim fee text', 'FEE-NORAW': 'amount with no verbatim fee text',
    'FEE-LOW': 'under ₹5,000: a registration fee, EMI or a genuinely low price', 'FEE-HIGH': 'over ₹1.5 crore',
    'FEE-OUTLIER': 'over six times, or under a sixth of, the school\'s median for the format',
    'FEE-PART': 'fee text mentions a registration fee, EMI, instalment or discount',
    'FEE-UNFILLED': 'fee text has a number but no amount was filled',
    'DUR-NUM': 'length is not a plain number', 'DUR-DAYS': 'days disagree with the duration text',
    'DUR-WEEKS': 'weeks disagree with the duration text', 'DUR-NORAW': 'length with no verbatim duration text',
    'DUR-CAMPUS': 'over 60 days on campus', 'DUR-LONG': 'over three years', 'DUR-MISMATCH': 'weeks far below the days',
    'DATE-PARSE': 'a date the dashboard cannot read', 'DATE-PAST': 'every run on record is over',
    'DATE-FAR': 'a run more than two years out', 'DATE-ORDER': 'a run that ends before it starts',
    'STATUS-VALUE': 'unknown status', 'STATUS-NOTE': 'likely discontinued with no reason',
    'STATUS-UNDATED': 'likely discontinued, the reason gives no date',
    'STATUS-CONTRA': 'likely discontinued but a future run is on record',
    'STATUS-NEW-GONE': 'marked new and likely discontinued', 'STATUS-OLD': 'likely discontinued for over 60 days, not settled',
    'STATUS-MISSING': 'note says the page is gone, row not marked',
    'VER-NONE': 'never confirmed on a live page', 'VER-FORMAT': 'last_verified is not a date',
    'VER-FUTURE': 'last_verified in the future', 'VER-STALE': f'not confirmed in {STALE_DAYS} days', 'VER-PROV': 'unknown provenance',
    'LINK-KIND': 'name links to a news item, listing site, short or sign-in link',
    'LINK-INDEX': 'name links to an index or calendar page', 'LINK-PDF': 'a brochure held as the page',
    'LINK-NONE': 'no link at all', 'LINK-LANDING': 'landing page is not a programme page',
    'LINK-BROCHURE': 'brochure link is not the school\'s document', 'LINK-TRACKING': 'link carries tracking parameters',
    'LINK-SHARED': 'two programmes share one page',
    'FIELD-LEVEL': 'unknown level', 'FIELD-YESNO': 'not Yes, No or blank', 'FIELD-MODULES': 'modules not a whole number',
    'NEW-VALUE': 'new mark not Y or blank', 'NEW-BATCH': 'batch 2 or later marked as a new launch',
    'NEW-UNVERIFIED': 'marked new on the team sheet only',
    'CLASS-NONE': 'no theme or topic', 'CLASS-LOW': 'filed with low confidence', 'CLASS-FORMAT': 'tagged with an unknown format',
    'CLASS-MISSING': 'in the catalogue but not classified', 'CLASS-REVIEW': 'filed on a broad keyword, or an override the rules disagree with',
    'CLASS-CHECK-ORPHAN': 'a settled classification for a programme no longer held',
    'OVR-ORPHAN': 'a topic override that matches no programme', 'FEX-ORPHAN': 'a fee exclusion that matches no programme',
    'REN-VALUE': 'unknown rename decision', 'REN-UNAPPLIED': 'rename decided but the old name is still held',
    'REN-LOST': 'renamed to a name no longer held', 'REN-EVIDENCE': 'a rename decision with no evidence',
    'DUP-ORPHAN': 'a duplicate decision for a name no longer held', 'DUP-PENDING': 'possible duplicate waiting for a decision',
    'LINKCHK-OLD': 'a dead-end link check over 90 days old',
    'LOG-OUTCOME': 'unknown re-check outcome', 'LOG-FIELDS': 'a re-check with missing or unknown fields',
    'LOG-DATE': 'a re-check with no date', 'LOG-GONE': 're-check found the page gone, row not marked',
    'LAUNCH-SCHOOL': 'launch for an unknown school', 'LAUNCH-DATE': 'launch date cannot be read',
    'LAUNCH-UNDATED': 'launch with no date', 'LAUNCH-FUTURE': 'launch dated in the future',
    'LAUNCH-LINK': 'launch links to something other than the programme page', 'LAUNCH-EVIDENCE': 'launch with no evidence',
    'INDEX-STALE': 'a school listing not opened in 35 days', 'FX-STALE': 'exchange rate over 90 days old',
    'SCHOOL-NOFILE': 'a school with no catalogue file',
    'SITE-COUNT': 'published programme count does not add up', 'SITE-SCHOOL': 'published programme for an unknown school',
    'SITE-ASOF': 'published data not built today', 'SITE-MISSING': 'classified but missing from the published page',
}

issues = []


def add(check, sev, r, field, value, problem, fix):
    issues.append(dict(check=check, severity=sev, school_slug=r.get('school_slug', ''),
                       programme_name=r.get('programme_name', r.get('programme', '')), field=field,
                       value=str(value)[:200], problem=problem, how_to_fix=fix))


def num(v):
    v = (v or '').strip()
    return float(v) if re.fullmatch(r'\d+(\.\d+)?', v) else None


def day(v):
    try:
        return datetime.date.fromisoformat((v or '').strip()[:10])
    except ValueError:
        return None


def norm_name(s):                       # as classify.py, so the two agree on what one programme is
    s = (s or '').lower()
    s = re.sub(r'\(.*?\)', '', s)
    s = re.sub(r'\[.*?\]', '', s)
    s = re.sub(r'batch[\s\-]*\d+|cohort\s*\d+|\b20\d\d\b|\b\d{1,2}(st|nd|rd|th)\b', '', s)
    s = re.sub(r'\bbatch\b', '', s)
    s = re.sub(r'[^a-z0-9 ]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def dur_parts(raw):
    s = (raw or '').lower()
    if ';' in s or ',' in s or ' and ' in s or '+' in s or 'module' in s or 'x' in re.sub(r'[a-wyz]', '', s):
        return None                     # modular or compound: not one span to compare
    m = re.fullmatch(r'\s*(?:about |approx\.? |up to )?(\d+(?:\.\d+)?)(?:\s*(?:-|to)\s*(\d+(?:\.\d+)?))?\s*'
                     r'(days?|weeks?|months?|years?)\b.*', s)
    if not m:
        return None
    lo, hi = float(m.group(1)), float(m.group(2) or m.group(1))
    return lo, hi, m.group(3).rstrip('s')


# ---------------------------------------------------------------- reference data
schools = {r['slug']: r for r in L('data/schools.csv')}
fx = {r['currency']: r for r in L('data/fx.csv')}
cat_files = sorted(glob.glob(str(R / 'data/catalogues/*.csv')))
rows = []
for f in cat_files:
    slug = pathlib.Path(f).stem
    for i, r in enumerate(csv.DictReader(open(f, encoding='utf-8'))):
        r['_file'], r['_line'] = slug, i + 2
        rows.append(r)
CL = Classifier(R)

# ---------------------------------------------------------------- per row
by_school_name = collections.defaultdict(list)
url_rows = collections.defaultdict(list)
for r in rows:
    by_school_name[(r['school_slug'], r['programme_name'].strip().lower())].append(r)
    if r['url'].strip():
        url_rows[r['url'].strip()].append(r)

fee_inr = collections.defaultdict(list)       # (school, format) -> INR fees, for outliers
for r in rows:
    a, c = num(r['fee_amount']), r['fee_currency']
    if a and c in fx and not r['status']:
        fee_inr[(r['school_slug'], r['format'])].append(a * float(fx[c]['inr_per_unit']))

for r in rows:
    name, slug, fmt = r['programme_name'], r['school_slug'], r['format']
    sc = schools.get(slug)
    gone = r['status'] == 'likely discontinued'

    # identity
    if not name.strip():
        add('ID-NAME', 'error', r, 'programme_name', '', f'blank name ({r["_file"]}.csv line {r["_line"]})', 'delete the row or fill the name from the page')
    elif name != name.strip() or '  ' in name:
        add('ID-SPACE', 'error', r, 'programme_name', name, 'stray spaces in the name', 'trim the name (it is the key every decision file matches on)')
    if r['_file'] != slug:
        add('ID-FILE', 'error', r, 'school_slug', slug, f'row sits in {r["_file"]}.csv', 'move the row to its school\'s file or fix school_slug')
    if not sc:
        add('ID-SCHOOL', 'error', r, 'school_slug', slug, 'school not in data/schools.csv', 'fix school_slug')
    elif r['region'] != sc['region']:
        add('ID-REGION', 'error', r, 'region', r['region'], f'schools.csv says {sc["region"]}', f'set region to {sc["region"]}')
    if len(by_school_name[(slug, name.strip().lower())]) > 1:
        add('ID-DUP', 'error', r, 'programme_name', name, 'the same name appears twice in this school\'s catalogue',
            'keep one row (the one verified most recently) and fold the other\'s runs into next_start')

    # format
    if fmt == 'Unknown' or not fmt:
        add('FMT-MISSING', 'check', r, 'format', fmt, 'format not recorded', 'read the page and set it by the format rules in CATALOGUE_SPEC')
    elif fmt not in FORMATS:
        add('FMT-INVALID', 'error', r, 'format', fmt, 'not one of the five formats', 'pick the one format the page supports; note the other in source_note')
    if fmt == 'Self-paced Online' and slug == 'isb':
        add('FMT-ISB-SP', 'error', r, 'format', fmt, 'ISB runs no self-paced programmes', 'set ISB\'s own label from its page')
    if fmt == 'Self-paced Online' and any(x[0] >= ISO[:len(x[0])] for x in runs(r['next_start'])) \
            and not re.search(NO_DATE[0][0], r['next_start'], re.I):
        add('FMT-SP-DATED', 'check', r, 'format', r['next_start'], 'self-paced but has a dated cohort start',
            'a cohort with a start date and deadlines is Online, not Self-paced; read the page')
    if fmt in ('Live Online', 'Online', 'Self-paced Online') and r['campus_immersion'] == 'Yes' and not is_cxo(r):
        add('FMT-IMMERSION', 'check', r, 'format', fmt, 'online, but the row records a campus immersion',
            'read the page: a required campus immersion makes it Blended (rule of 11 Dec 2026); an optional one does not, so set campus_immersion to No')
    if fmt == 'Campus' and re.search(r'\bweeks?\b.*\bonline\b|\bonline\b', r['duration_raw'], re.I):
        add('FMT-CAMPUS-ONLINE', 'check', r, 'format', r['duration_raw'], 'campus, but the duration text mentions online study',
            'if part is online it is Blended; read the page')

    # fee
    a, c, raw = r['fee_amount'].strip(), r['fee_currency'].strip(), r['fee_raw'].strip()
    if a and num(a) is None:
        add('FEE-NUM', 'error', r, 'fee_amount', a, 'not a plain number', 'write the number only, no commas or symbols')
    if a and not c:
        add('FEE-CUR', 'error', r, 'fee_currency', '', 'amount with no currency', 'set the currency from fee_raw')
    if c and not a and c != 'other':
        add('FEE-CUR', 'error', r, 'fee_amount', c, 'currency with no amount', 'fill the amount from fee_raw or clear the currency')
    if c and c not in fx and c != 'other':
        add('FEE-FX', 'error', r, 'fee_currency', c, 'no exchange rate in data/fx.csv', 'add the currency to fx.csv (finance\'s rate) or fix the code')
    if raw and c:
        seen = [cur for rx, cur in SYMBOL if rx.search(raw)]
        if seen and c not in seen:
            add('FEE-SYMBOL', 'error', r, 'fee_currency', f'{c} | {raw}', f'fee_raw is written in {"/".join(seen)}', 'match the currency to fee_raw, or re-read the page')
    if num(a):
        ns = fee_numbers(raw)
        sums = {round(x + y) for i_, x in enumerate(ns) for y in ns[i_ + 1:]} | {round(sum(ns))}
        if raw and ns and not any(abs(v - num(a)) < 1 for v in ns) and round(num(a)) not in sums \
                and not any(abs(v * 1.18 - num(a)) < 2 or abs(v / 1.18 - num(a)) < 2 for v in ns):
            add('FEE-RAW', 'error', r, 'fee_amount', f'{a} | {raw}', 'the amount is not one of the numbers in fee_raw',
                're-read the page; fee_raw is verbatim, the amount must come from it')
        if not raw:
            add('FEE-NORAW', 'check', r, 'fee_raw', a, 'amount with no verbatim fee text', 'copy the fee text from the page into fee_raw')
        if c in fx:
            v = num(a) * float(fx[c]['inr_per_unit'])
            if v < 5000:
                add('FEE-LOW', 'check', r, 'fee_amount', f'{a} {c}', 'under ₹5,000: probably a registration fee, EMI or deposit',
                    'read the page for the full programme fee')
            elif v > 1.5e7:
                add('FEE-HIGH', 'check', r, 'fee_amount', f'{a} {c}', 'over ₹1.5 crore', 'read the page; check the units and the currency')
            peers = fee_inr[(slug, fmt)]
            if len(peers) >= 6 and not gone:
                med = sorted(peers)[len(peers) // 2]
                if v > 6 * med or v < med / 6:
                    add('FEE-OUTLIER', 'check', r, 'fee_amount', f'{a} {c}',
                        f'{v / med:.1f}x the median {fmt} fee at this school (₹{med:,.0f})', 'read the page; check it is the full fee, not a module or an instalment')
    if raw and PART_FEE.search(raw):
        add('FEE-PART', 'check', r, 'fee_raw', raw, 'fee text mentions a registration fee, EMI, instalment, deposit or discount',
            'make sure fee_amount is the full programme fee, not the part')
    if raw and not a and fee_numbers(raw) and not re.search(r'contact|on request|not (published|disclosed)|tbd|tba', raw, re.I):
        add('FEE-UNFILLED', 'check', r, 'fee_amount', raw, 'fee text has a number but no amount was filled', 'fill fee_amount and fee_currency from fee_raw')

    # duration
    for k in ('duration_days', 'duration_weeks'):
        if r[k].strip() and num(r[k]) is None:
            add('DUR-NUM', 'error', r, k, r[k], 'not a plain number', 'write the number only')
    d, w = num(r['duration_days']), num(r['duration_weeks'])
    dp = dur_parts(r['duration_raw'])
    if dp:
        lo, hi, unit = dp
        if unit == 'day' and d and not (lo - 1 <= d <= hi + 1):
            add('DUR-DAYS', 'error', r, 'duration_days', f'{d:g} | {r["duration_raw"]}', 'days disagree with the duration text', 'set duration_days from duration_raw')
        if unit == 'week' and w and not (lo - 0.5 <= w <= hi + 0.5):
            add('DUR-WEEKS', 'error', r, 'duration_weeks', f'{w:g} | {r["duration_raw"]}', 'weeks disagree with the duration text', 'set duration_weeks from duration_raw')
        if unit == 'month' and w and not (lo * 4.33 * 0.75 <= w <= hi * 4.35 * 1.25):
            add('DUR-WEEKS', 'error', r, 'duration_weeks', f'{w:g} | {r["duration_raw"]}', (f'{lo:g} months is about {lo * 4.33:.0f} weeks' if lo == hi else f'{lo:g}-{hi:g} months is about {lo * 4.33:.0f}-{hi * 4.35:.0f} weeks'),
                'set duration_weeks from duration_raw (months x 4.33)')
        if unit == 'year' and w and not (lo * 52 * 0.75 <= w <= hi * 52 * 1.25):
            add('DUR-WEEKS', 'error', r, 'duration_weeks', f'{w:g} | {r["duration_raw"]}', 'weeks disagree with years in the duration text', 'set duration_weeks from duration_raw')
    if (d or w) and not r['duration_raw'].strip():
        add('DUR-NORAW', 'check', r, 'duration_raw', f'{d or ""} days {w or ""} weeks', 'length with no verbatim duration text', 'copy the duration text from the page')
    if fmt == 'Campus' and d and d > 60:
        add('DUR-CAMPUS', 'check', r, 'duration_days', d, 'over 60 days on campus', 'check it is days on campus, not the calendar span')
    if w and w > 156:
        add('DUR-LONG', 'error', r, 'duration_weeks', w, 'over three years', 'check the units')
    if d and w and fmt == 'Campus' and w < d / 7 * 0.5:
        add('DUR-MISMATCH', 'check', r, 'duration_weeks', f'{d:g} days, {w:g} weeks', 'weeks far below the days', 'check which one the page states')

    # dates and status
    ns = r['next_start'].strip()
    rr = runs(ns)
    future = [x for x in rr if _iso_end(x) >= ISO]
    upcoming = [x for x in rr if x[0] >= ISO[:len(x[0])]]
    nodate = any(re.search(p, ns, re.I) for p, _ in NO_DATE)
    if ns and not rr and not nodate:
        add('DATE-PARSE', 'error', r, 'next_start', ns, 'the dashboard cannot read a date from this', 'write dates as "Apr 25-30, 2027" or ISO, runs split by ";"')
    if rr and not future and not gone and not nodate:
        add('DATE-PAST', 'check', r, 'next_start', ns, 'every run on record is over', 'read the page for the next run; blank it if none is published')
    for x in rr:
        if x[0][:4].isdigit() and int(x[0][:4]) > TODAY.year + 2:
            add('DATE-FAR', 'check', r, 'next_start', ns, 'a run more than two years out', 'check the year')
            break
    for x in rr:
        if x[1] and x[1] < x[0]:
            add('DATE-ORDER', 'error', r, 'next_start', ns, 'a run ends before it starts', 'fix the dates from the page')
            break
    if r['end_date'].strip():
        er = runs(r['end_date'])
        if not er and not any(re.search(p, r['end_date'], re.I) for p, _ in NO_DATE):
            add('DATE-PARSE', 'error', r, 'end_date', r['end_date'], 'cannot read a date', 'write the end date as ISO')
    if r['status'] not in STATUS:
        add('STATUS-VALUE', 'error', r, 'status', r['status'], 'unknown status', 'blank, or "likely discontinued"')
    if gone:
        if not r['status_note'].strip():
            add('STATUS-NOTE', 'error', r, 'status_note', '', 'marked likely discontinued with no reason', 'say why and when, from the page')
        elif not DATED.search(r['status_note']):
            add('STATUS-UNDATED', 'check', r, 'status_note', r['status_note'], 'the reason gives no date', 'add the date it was checked')
        if upcoming:
            add('STATUS-CONTRA', 'error', r, 'status', ns, 'marked likely discontinued but a future run is on record',
                'read the page: clear the mark if the run is real, or clear the run if the page is gone')
        if r['is_new_2025_26'] == 'Y':
            add('STATUS-NEW-GONE', 'check', r, 'status', '', 'marked new and likely discontinued', 'read the page; one of the two is wrong')
        m = re.search(r'(20\d\d-\d\d-\d\d)', r['status_note'])
        if m and day(m.group(1)) and (TODAY - day(m.group(1))).days > 60:
            add('STATUS-OLD', 'check', r, 'status', m.group(1), 'marked likely discontinued over 60 days ago',
                'settle it: a rename (pass 4), a confirmed discontinuation (renames.csv) or back on sale')
    elif re.search(r'\b404\b|page (is )?gone|no longer (offered|listed|on)|discontinued|withdrawn', r['status_note'], re.I):
        add('STATUS-MISSING', 'check', r, 'status', r['status_note'], 'the note says the page is gone but the row is not marked',
            'mark it likely discontinued, or clear the note if the programme is on sale')

    # verification
    lv = r['last_verified'].strip()
    if not lv:
        add('VER-NONE', 'check', r, 'last_verified', '', 'never confirmed on a live page', 'open the page and confirm the row')
    elif not day(lv):
        add('VER-FORMAT', 'error', r, 'last_verified', lv, 'not an ISO date', 'write YYYY-MM-DD')
    elif day(lv) > TODAY:
        add('VER-FUTURE', 'error', r, 'last_verified', lv, 'in the future', 'set to the day the page was read')
    elif (TODAY - day(lv)).days > STALE_DAYS:
        add('VER-STALE', 'check', r, 'last_verified', lv, f'not confirmed in {(TODAY - day(lv)).days} days', 're-read the page')
    if r['provenance'] not in PROVENANCE:
        add('VER-PROV', 'error', r, 'provenance', r['provenance'], 'unknown provenance', 'one of ' + ', '.join(sorted(PROVENANCE)))

    # links
    k = kind(r['url'])
    if k in ('news', 'aggregator', 'shortener', 'private', 'broken'):
        add('LINK-KIND', 'error', r, 'url', r['url'], f'the name links to a {LABEL[k]}', 'find the programme\'s own page (QUALITY_SPEC step 5)')
    elif k == 'index':
        add('LINK-INDEX', 'check', r, 'url', r['url'], 'the name links to an index or calendar page', 'find the programme\'s own page, or log a dead end in link_checks.csv')
    elif k == 'brochure' and not r['brochure_url'].strip():
        add('LINK-PDF', 'check', r, 'url', r['url'], 'a brochure sits in url', 'move it to brochure_url and find the page')
    elif k == 'none' and not r['landing_url'].strip():
        add('LINK-NONE', 'check', r, 'url', '', 'no link at all', 'find the programme\'s own page')
    if r['landing_url'].strip() and kind(r['landing_url']) not in ('page',):
        add('LINK-LANDING', 'check', r, 'landing_url', r['landing_url'], f'landing_url is a {LABEL[kind(r["landing_url"])] or "blank"}', 'landing_url holds a programme page only')
    if r['brochure_url'].strip() and kind(r['brochure_url']) in ('news', 'aggregator', 'private', 'broken', 'shortener'):
        add('LINK-BROCHURE', 'check', r, 'brochure_url', r['brochure_url'], f'brochure_url is a {LABEL[kind(r["brochure_url"])]}', 'replace it with the school\'s own PDF')
    for fld in ('url', 'landing_url'):
        if TRACKING.search(r[fld]):
            add('LINK-TRACKING', 'check', r, fld, r[fld][:120], 'link carries tracking parameters', 'strip them once the clean address is seen to load the same page')
    same = [x for x in url_rows.get(r['url'].strip(), []) if x is not r and x['school_slug'] == slug]
    if same and len(url_rows[r['url'].strip()]) <= 2 and kind(r['url']) == 'page':
        add('LINK-SHARED', 'info', r, 'url', r['url'], f'same page as "{same[0]["programme_name"]}"', 'a duplicate, a specialisation, or one of them holds the wrong link')

    # other fields
    if r['level'] not in LEVELS:
        add('FIELD-LEVEL', 'check', r, 'level', r['level'], 'unknown level', 'one of ' + ', '.join(sorted(x for x in LEVELS if x)))
    for fld in ('capstone', 'campus_immersion', 'industry_visit', 'alumni_status'):
        if r[fld] not in YESNO:
            add('FIELD-YESNO', 'error', r, fld, r[fld], 'not Yes, No or blank', 'Yes, No or blank')
    if r['total_modules'].strip() and not re.fullmatch(r'\d+', r['total_modules'].strip()):
        add('FIELD-MODULES', 'error', r, 'total_modules', r['total_modules'], 'not a whole number', 'the number of modules only')
    if r['is_new_2025_26'] not in ('', 'Y'):
        add('NEW-VALUE', 'error', r, 'is_new_2025_26', r['is_new_2025_26'], 'not Y or blank', 'Y or blank')
    m = BATCH.search(name)
    if r['is_new_2025_26'] == 'Y' and m and int(m.group(1)) >= 2:
        add('NEW-BATCH', 'error', r, 'is_new_2025_26', name, f'batch {m.group(1)} cannot be a new launch', 'clear is_new_2025_26')
    if r['is_new_2025_26'] == 'Y' and r['provenance'] == 'team-sheet' and not lv:
        add('NEW-UNVERIFIED', 'check', r, 'is_new_2025_26', '', 'marked new on the team sheet only', 'confirm on the page that it is new')

# ---------------------------------------------------------------- classification
tagged = L('programmes_tagged.csv')
tag_keys = {(t['school_slug'], norm_name(t['programme_name'])) for t in tagged}
for t in tagged:
    if not t['theme'] or not t['topic_id']:
        add('CLASS-NONE', 'error', t, 'theme', t['theme'], 'no theme or topic', 'add a row to data/overrides.csv with the topic and the reason')
    elif t['match_confidence'] == 'low':
        add('CLASS-LOW', 'check', t, 'topic', f'{t["theme"]} / {t["topic"]}', 'filed with low confidence: ' + t['match_why'][:120],
            'read the programme page; if the topic is wrong add an override row with the reason')
    if t['format'] and t['format'] not in FORMATS and t['format'] != 'Unknown':
        add('CLASS-FORMAT', 'error', t, 'format', t['format'], 'tagged with a format the dashboard does not know', 'fix the catalogue row')
for r in rows:
    if r['programme_name'].strip() and (r['school_slug'], norm_name(r['programme_name'])) not in tag_keys and not CL.excluded(r):
        add('CLASS-MISSING', 'error', r, 'programme_name', r['programme_name'], 'in the catalogue but not classified', 're-run classify.py; if it persists the name normalises to blank')
for t in L('outputs/classification_review.csv'):
    add('CLASS-REVIEW', 'info', t, 'topic', f'{t["theme"]} / {t["topic"]}', t['reason'][:160], 'read the page; confirm or override')
names = {(r['school_slug'], r['programme_name'].strip()) for r in rows}
for c in L('data/classification_checks.csv'):
    if (c['school_slug'], c['programme_name']) not in names:
        add('CLASS-CHECK-ORPHAN', 'info', c, 'programme_name', c['programme_name'], 'a settled classification for a programme no longer held', 'leave it, or remove it if the programme was renamed')

# ---------------------------------------------------------------- decision files
lower_names = collections.defaultdict(list)
for r in rows:
    lower_names[r['school_slug']].append(r['programme_name'].lower())
for o in L('data/overrides.csv'):
    if o['name_contains'].strip() and not any(o['name_contains'].lower() in n for n in lower_names[o['school_slug']]):
        add('OVR-ORPHAN', 'check', dict(school_slug=o['school_slug'], programme_name=o['name_contains']), 'overrides.csv', o['topic'],
            'an override that matches no programme', 'the programme was renamed or removed: point the override at the new name (add a row) or leave it')
for o in L('data/fee_exclusions.csv'):
    if o['name_contains'].strip() and not any(o['name_contains'].lower() in n for n in lower_names[o['school_slug']]):
        add('FEX-ORPHAN', 'check', dict(school_slug=o['school_slug'], programme_name=o['name_contains']), 'fee_exclusions.csv', o['reason'][:80],
            'a fee exclusion that matches no programme', 'tell the team; this file is theirs')
for x in L('data/renames.csv'):
    rr_ = dict(school_slug=x['school_slug'], programme_name=x['old_name'])
    if x['decision'] not in RENAME_DECISIONS:
        add('REN-VALUE', 'error', rr_, 'decision', x['decision'], 'unknown decision', 'one of ' + ', '.join(sorted(RENAME_DECISIONS)))
    if x['decision'] in ('renamed', 'discontinued', 'removed') and (x['school_slug'], x['old_name']) in names:
        add('REN-UNAPPLIED', 'error', rr_, 'renames.csv', x['decision'], 'decided, but the old name is still in the catalogue', 'run apply_renames.py; if it stays, the name in renames.csv does not match exactly')
    if x['decision'] == 'renamed' and (x['school_slug'], x['new_name']) not in names:
        add('REN-LOST', 'check', rr_, 'renames.csv', x['new_name'], 'renamed to a name the catalogue no longer holds', 'the programme may have been renamed again or dropped')
    if x['decision'] != 'removed' and not x['evidence'].strip():
        add('REN-EVIDENCE', 'error', rr_, 'renames.csv', '', 'a decision with no evidence', 'add what was seen, with the page')
for x in L('data/duplicates.csv'):
    for k_ in ('name_a', 'name_b'):
        if x.get(k_) and (x['school_slug'], x[k_]) not in names:
            add('DUP-ORPHAN', 'info', dict(school_slug=x['school_slug'], programme_name=x[k_]), 'duplicates.csv', x.get('decision', ''),
                'a duplicate decision for a name no longer held', 'leave it, or update it after a rename')
for x in L('outputs/duplicate_candidates.csv'):
    if x['verdict'] == 'POSSIBLE':
        add('DUP-PENDING', 'check', dict(school_slug=x['school_slug'], programme_name=x['name_a']), 'duplicates.csv', x['name_b'],
            'possible duplicate: ' + x['evidence'][:120], 'open both pages; record same or different in data/duplicates.csv with the evidence')
for x in L('data/link_checks.csv'):
    if day(x['checked_on']) and (TODAY - day(x['checked_on'])).days > 90:
        add('LINKCHK-OLD', 'info', x, 'link_checks.csv', x['checked_on'], 'a dead end logged over 90 days ago', 'look again: the school may have published a page')
for x in L('data/recheck_log.csv'):
    if x['outcome'] not in OUTCOMES:
        add('LOG-OUTCOME', 'error', x, 'recheck_log.csv', x['outcome'], 'unknown outcome', 'one of ' + ', '.join(sorted(OUTCOMES)))
    if x['outcome'] == 'changed' and not x['fields'].strip():
        add('LOG-FIELDS', 'error', x, 'recheck_log.csv', x['checked_on'], 'changed, but no fields named', 'name the fields that moved')
    bad = [f_ for f_ in x['fields'].split(';') if f_.strip() and f_.strip() not in RECHECK_FIELDS]
    if bad:
        add('LOG-FIELDS', 'error', x, 'recheck_log.csv', ';'.join(bad), 'unknown field names', 'use ' + ', '.join(sorted(RECHECK_FIELDS)))
    if not day(x['checked_on']):
        add('LOG-DATE', 'error', x, 'recheck_log.csv', x['checked_on'], 'not an ISO date', 'write YYYY-MM-DD')
latest = {}
for x in L('data/recheck_log.csv'):
    latest[(x['school_slug'], x['programme_name'])] = x
for (s_, n_), x in latest.items():
    hit = [r for r in rows if r['school_slug'] == s_ and r['programme_name'] == n_]
    if x['outcome'] == 'page gone' and hit and hit[0]['status'] != 'likely discontinued':
        add('LOG-GONE', 'check', hit[0], 'status', x['checked_on'], 'last re-check found the page gone, but the row is not marked',
            'mark it likely discontinued, or log a newer re-check that found it')
launch_names = set()
for x in L('data/peer_launches.csv'):
    launch_names.add((x['school_slug'], x['programme']))
    if x['school_slug'] not in schools:
        add('LAUNCH-SCHOOL', 'error', x, 'school_slug', x['school_slug'], 'school not in schools.csv', 'fix the slug')
    ld = runs(x['launch_date']) or ([(x['launch_date'],)] if re.fullmatch(r'20\d\d(-\d\d)?(-\d\d)?', x['launch_date']) else [])
    if not x['launch_date'].strip():
        add('LAUNCH-UNDATED', 'info', x, 'launch_date', '', 'launch with no date', 'add the announcement date if one is found')
    elif not ld:
        add('LAUNCH-DATE', 'error', x, 'launch_date', x['launch_date'], 'cannot read the launch date', 'write it as ISO')
    elif ld[0][0] > ISO:
        add('LAUNCH-FUTURE', 'check', x, 'launch_date', x['launch_date'], 'launch dated in the future', 'use the announcement date')
    if kind(x['url']) not in ('page', 'none'):
        add('LAUNCH-LINK', 'check', x, 'url', x['url'], f'the launch links to a {LABEL[kind(x["url"])]}', 'put the programme page in url and the article in source_url')
    if not x['evidence'].strip() and not x['source_url'].strip():
        add('LAUNCH-EVIDENCE', 'error', x, 'evidence', '', 'a launch with no evidence', 'add the announcement or the page that says it is new')
for x in L('data/catalogue_index.csv'):
    lc = day(x['last_checked'])
    if not lc or (TODAY - lc).days > 35:
        add('INDEX-STALE', 'check', dict(school_slug=x['school_slug'], programme_name=''), 'catalogue_index.csv', x['listing_url'],
            f'listing not opened since {x["last_checked"] or "ever"}', 'the refresh opens it in pass 0')
for cur, x in fx.items():
    if day(x['set_on']) and (TODAY - day(x['set_on'])).days > 90:
        add('FX-STALE', 'info', dict(school_slug='', programme_name=''), 'fx.csv', f'{cur} {x["inr_per_unit"]} set {x["set_on"]}',
            'exchange rate over 90 days old', 'ask finance for the current planning rate')
for slug in schools:
    if not (R / f'data/catalogues/{slug}.csv').exists():
        add('SCHOOL-NOFILE', 'info', dict(school_slug=slug, programme_name=''), 'catalogues', slug, 'school with no catalogue file', 'add the file or remove the school')

# ---------------------------------------------------------------- the published data
if '--site' in sys.argv and (R / 'site/data.json').exists():
    D = json.load(open(R / 'site/data.json', encoding='utf-8'))
    shown = {(p['sc'], p['n']) for p in D['progs']}
    folded = D.get('quality', {}).get('folded', 0)
    if len(D['progs']) + folded != len(tagged):
        add('SITE-COUNT', 'error', dict(school_slug='', programme_name=''), 'data.json', f'{len(D["progs"])} + {folded} folded',
            f'programmes_tagged.csv has {len(tagged)}', 'rebuild; if it persists, build_data drops or adds rows')
    sc_set = {s['s'] for s in D['schools']}
    for p in D['progs']:
        if p['sc'] not in sc_set:
            add('SITE-SCHOOL', 'error', dict(school_slug=p['sc'], programme_name=p['n']), 'data.json', p['sc'], 'programme for a school the page does not list', 'fix schools.csv')
    if D.get('asof', '')[:10] != ISO:
        add('SITE-ASOF', 'info', dict(school_slug='', programme_name=''), 'data.json', D.get('asof', ''), 'data.json was not built today', 'run the build')
    for t in tagged:
        if (t['school_slug'], t['programme_name']) not in shown and not any(
                a for p in D['progs'] if p['sc'] == t['school_slug'] for a in p.get('aka', []) if a == t['programme_name']):
            add('SITE-MISSING', 'check', t, 'data.json', '', 'classified but not on the dashboard and not folded into another row', 'check build_data and dedupe')

# ---------------------------------------------------------------- write
SEV = {'error': 0, 'check': 1, 'info': 2}
GROUP = {s: (0 if v['group'] == 'ISB' else 1 if v['group'] == 'India' else 2 if v['group'] == 'Global' else 3) for s, v in schools.items()}
issues.sort(key=lambda i: (SEV[i['severity']], GROUP.get(i['school_slug'], 9), i['school_slug'], i['check'], i['programme_name']))
out = R / 'outputs/quality_issues.csv'
with open(out, 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=list(issues[0]) if issues else ['check'], quoting=csv.QUOTE_ALL, lineterminator='\n')
    w.writeheader(); w.writerows(issues)
by_check = collections.OrderedDict()
for i in issues:
    b = by_check.setdefault(i['check'], {'severity': i['severity'], 'n': 0, 'problem': CHECKS.get(i['check'], i['problem']), 'fix': i['how_to_fix']})
    b['n'] += 1
by_school = collections.defaultdict(lambda: {'error': 0, 'check': 0, 'info': 0})
for i in issues:
    by_school[i['school_slug'] or '-'][i['severity']] += 1
summary = {'asof': ISO, 'rows': len(rows), 'errors': sum(1 for i in issues if i['severity'] == 'error'),
           'checks': sum(1 for i in issues if i['severity'] == 'check'), 'info': sum(1 for i in issues if i['severity'] == 'info'),
           'by_check': by_check, 'by_school': by_school}
json.dump(summary, open(R / 'outputs/quality_summary.json', 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
print(f'quality_audit: {len(rows)} rows; {summary["errors"]} errors, {summary["checks"]} to check, {summary["info"]} info -> outputs/quality_issues.csv')
for k_, v in by_check.items():
    print(f'  {v["severity"]:5} {k_:18} {v["n"]:4}  {v["problem"][:70]}')
if '--strict' in sys.argv and summary['errors']:
    sys.exit(1)
