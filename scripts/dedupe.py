#!/usr/bin/env python3
"""Finds programmes a school's catalogue holds more than once, and tags batches,
specialisations and flagships, so the dashboard counts unique programmes.

A catalogue row is not always a distinct programme. The same programme turns up
twice when the team's competitor sheet and our capture name it differently
("Chief Strategy Officer Programme (CSO) (Batch 11)" and "IIM Lucknow Chief
Strategy Officer Programme -Batch 10"), when a school lists it on its own site and
a partner's, or when a school renames it and the old name lingers. A batch number
says a programme is being run again, not launched. A specialisation (GSLP CFO,
GSLP CMO) is one track of a parent programme. A flagship is the school's own label.

Two rows of one school are the SAME programme when the evidence says so, and only then
(and never when one name alone carries a level word such as "Advanced" or "Senior"):
  - they open the same programme page (not a listing, calendar or partner index) and
    their names agree (half their words in common, one name inside the other, or the
    same acronym in brackets); or
  - they carry the same acronym in brackets and share some words; or
  - their names are near-identical (80% of words in common) and they publish the same
    fee or the same next start; or
  - one name (of three or more words) sits inside the other, they share 70% of their words
    and publish the same fee, in the same format or with the same next start (a shared fee
    alone proves little: IIM calendars charge one standard fee for many programmes); or
  - their names match word for word and they are sold in the same format.
Everything weaker (same page but different names, or 70% of words in common) is
listed as POSSIBLE for the team to decide. data/duplicates.csv holds those decisions
(decision `same` or `different`); a `different` there overrides the rules above.

Writes outputs/programme_families.csv (one row per catalogue programme: its family,
whether it is the row the dashboard keeps, its role and batch number, and why) and
outputs/duplicate_candidates.csv (every pair found, SAME or POSSIBLE, with evidence).
build_data.py folds each family into its kept row. Nothing here edits a catalogue.
"""
import csv, glob, re, collections, pathlib, sys

R = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R / 'scripts'))
from linkkind import kind  # noqa: E402

rows = []
for f in sorted(glob.glob(str(R / 'data/catalogues/*.csv'))):
    for r in csv.DictReader(open(f, encoding='utf-8')):
        r['programme_name'] = r['programme_name'].strip()
        rows.append(r)
schools = {r['slug']: r for r in csv.DictReader(open(R / 'data/schools.csv', encoding='utf-8'))}

STOP = set('the a an and of for in to with on at by programme program programmes programs course courses certificate '
           'certification executive education online live virtual blended mdp'.split())
BATCH = re.compile(r'[\[(]?\s*\b(?:batch|cohort|intake)\s*[-:#]?\s*(\d{1,3})\b\s*[\])]?', re.I)
ACR = re.compile(r'\(([A-Z][A-Za-z&-]{2,11})\)')
SPEC = re.compile(r'^(.*?)\s*(?:[-–:]\s*)?(?:specialisation|specialization)\s*[:-]?\s*(.*)$|^(.*?)\s*[-–]\s*(.+?)\s+speciali[sz]ation\b', re.I)


def brandless(n, sc):
    s = schools.get(sc, {})
    for b in filter(None, [s.get('school', ''), s.get('label', ''), s.get('label', '').replace('-', ' ')]):
        n = re.sub(re.escape(b), ' ', n, flags=re.I)
    return re.sub(r'\b(iim|isb)\s+(ahmedabad|bangalore|calcutta|indore|kozhikode|lucknow)\b', ' ', n, flags=re.I)


def core(n, sc):
    s = BATCH.sub(' ', brandless(n, sc))
    s = re.sub(r'\b20\d\d(?:[-/]\d{2,4})?\b', ' ', s)
    s = re.sub(r'\(.*?\)|\[.*?\]', ' ', s).lower().replace('&', ' and ')
    s = re.sub(r'\bformally known as\b.*$|\bformerly\b.*$', ' ', s)
    return set(w for w in re.sub(r'[^a-z0-9]', ' ', s).split() if w not in STOP and not w.isdigit())


def acr(n):
    m = ACR.findall(n)
    return {a.upper() for a in m if a.upper() not in {'CXO', 'AI', 'ESG', 'HR', 'GST'}}


def urlkey(u):
    u = (u or '').strip()
    if kind(u) != 'page':
        return ''
    u = re.sub(r'#.*$', '', u)
    # tracking parameters are noise; an id in the query names the page (programme-details.php?id=...)
    u = re.sub(r'[?&](utm_[a-z]+|gclid|gad_source|_gl|src_trk|gclsrc)=[^&]*', '', u)
    return re.sub(r'^https?://(www\.)?', '', u.rstrip('/?').lower())


FMT = lambda f: {'Campus': 'campus', 'Blended': 'blended', 'Live Online': 'online', 'Online': 'online',
                 'Self-paced Online': 'selfpaced'}.get((f or '').split(';')[0].strip(), (f or '').lower())


def fee(r):
    try:
        return (r['fee_currency'], float(r['fee_amount'])) if r['fee_amount'] else None
    except ValueError:
        return None


def same_fee(a, b):
    x, y = fee(a), fee(b)
    return bool(x and y and x[0] == y[0] and abs(x[1] - y[1]) <= 0.02 * max(x[1], y[1]))


# the team's decisions on pairs: same or different
decided = {}
if (R / 'data/duplicates.csv').exists():
    for d in csv.DictReader(open(R / 'data/duplicates.csv', encoding='utf-8')):
        k = (d['school_slug'], *sorted([d['name_a'].strip(), d['name_b'].strip()]))
        decided[k] = d['decision'].strip().lower()

by = collections.defaultdict(list)
for r in rows:
    by[r['school_slug']].append(r)

pairs = []
for sc, lst in by.items():
    # a page three or more rows share is a listing or calendar, not one programme's page (as in build_data.py)
    shared = collections.Counter(urlkey(r['url']) for r in lst)
    uk = lambda u: (lambda k: k if k and shared[k] < 3 else '')(urlkey(u))
    info = [(r, core(r['programme_name'], sc), acr(r['programme_name']), uk(r['url']), uk(r.get('landing_url', ''))) for r in lst]
    for i in range(len(info)):
        for j in range(i + 1, len(info)):
            (a, ca, aa, ua, la), (b, cb, ab, ub, lb) = info[i], info[j]
            if not ca or not cb:
                continue
            jac = len(ca & cb) / len(ca | cb)
            inside = len(min(ca, cb, key=len)) >= 2 and (ca <= cb or cb <= ca)
            page = bool((ua and (ua == ub or ua == lb)) or (la and (la == ub or la == lb)))
            sacr = bool(aa & ab)
            names_agree = jac >= 0.5 or inside or sacr
            ev = []
            if page: ev.append('same programme page')
            if sacr: ev.append('same acronym ' + '/'.join(sorted(aa & ab)))
            if same_fee(a, b): ev.append('same fee')
            if a['next_start'] and a['next_start'] == b['next_start']: ev.append('same next start')
            if FMT(a['format']) == FMT(b['format']): ev.append('same format')
            ev.append(f'{round(100 * jac)}% of name words shared' + (' (one name inside the other)' if inside else ''))
            sstart = bool(a['next_start'] and a['next_start'] == b['next_start'])
            same = ((page and names_agree) or (sacr and jac >= 0.25)
                    or (jac >= 0.8 and (same_fee(a, b) or sstart))
                    or (inside and len(min(ca, cb, key=len)) >= 3 and jac >= 0.7 and same_fee(a, b) and (sstart or FMT(a['format']) == FMT(b['format'])))
                    or (jac == 1.0 and FMT(a['format']) == FMT(b['format'])))
            # a level word in one name only marks a different programme ("Certificate" and
            # "Advanced Certificate" in Corporate Governance), whatever else matches
            lvl = {'advanced', 'senior', 'foundation', 'foundations', 'essentials', 'introduction', 'leading'}
            if (ca ^ cb) & lvl and not sacr:
                same = False
            possible = page or jac >= 0.7
            if not (same or possible):
                continue
            k = (sc, *sorted([a['programme_name'], b['programme_name']]))
            dec = decided.get(k, '')
            verdict = 'SAME' if (dec == 'same' or (same and dec != 'different')) else 'DIFFERENT' if dec == 'different' else 'POSSIBLE'
            pairs.append(dict(school_slug=sc, name_a=a['programme_name'], name_b=b['programme_name'], verdict=verdict,
                              decided='team' if dec else 'rules', evidence='; '.join(ev),
                              fee_a=a['fee_raw'][:40], fee_b=b['fee_raw'][:40], format_a=a['format'], format_b=b['format'],
                              provenance_a=a.get('provenance', ''), provenance_b=b.get('provenance', '')))

# families: union of SAME pairs
parent = {}


def find(x):
    while parent.setdefault(x, x) != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


for p in pairs:
    if p['verdict'] == 'SAME':
        parent[find((p['school_slug'], p['name_a']))] = find((p['school_slug'], p['name_b']))
ev_of = collections.defaultdict(list)
for p in pairs:
    if p['verdict'] == 'SAME':
        ev_of[(p['school_slug'], p['name_a'])].append(f"same as {p['name_b']}: {p['evidence']}")
        ev_of[(p['school_slug'], p['name_b'])].append(f"same as {p['name_a']}: {p['evidence']}")

fam = collections.defaultdict(list)
for r in rows:
    fam[find((r['school_slug'], r['programme_name']))].append(r)


def keep_rank(r):
    """the row the dashboard keeps: on sale, captured from the school's page rather
    than the team sheet, with a future run, a fee, most recently verified"""
    return (0 if not r.get('status') else 1, 0 if r.get('provenance') != 'team-sheet' else 1,
            0 if r['next_start'] else 1, 0 if r['fee_amount'] else 1, '~' if not r.get('last_verified') else
            ''.join(chr(255 - ord(c)) for c in r['last_verified']), r['programme_name'])


out = []
for k, lst in fam.items():
    lst.sort(key=keep_rank)
    keep = lst[0]
    for r in lst:
        n = r['programme_name']
        m = BATCH.search(n)
        sp = SPEC.match(n)
        role = 'specialisation' if sp else 'flagship' if re.search(r'flagship', r.get('school_category', ''), re.I) else 'programme'
        parent_name = ''
        if sp:
            parent_name = (sp.group(1) or sp.group(3) or '').strip(' -–:')
        out.append(dict(school_slug=r['school_slug'], programme_name=n, family=keep['programme_name'],
                        kept='Y' if r is keep else '', family_size=len(lst), role=role, parent=parent_name,
                        batch=m.group(1) if m else '', why='; '.join(ev_of.get((r['school_slug'], n), []))[:600]))

with open(R / 'outputs/programme_families.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, list(out[0].keys()), quoting=csv.QUOTE_ALL, lineterminator='\n')
    w.writeheader(); w.writerows(sorted(out, key=lambda x: (x['school_slug'], x['family'], x['kept'] != 'Y')))
cols = ['school_slug', 'verdict', 'decided', 'name_a', 'name_b', 'evidence', 'fee_a', 'fee_b', 'format_a', 'format_b', 'provenance_a', 'provenance_b']
with open(R / 'outputs/duplicate_candidates.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, cols, quoting=csv.QUOTE_ALL, lineterminator='\n')
    w.writeheader(); w.writerows(sorted(pairs, key=lambda p: (p['verdict'] != 'SAME', p['verdict'], p['school_slug'], p['name_a'])))

folded = sum(1 for o in out if not o['kept'])
c = collections.Counter(p['verdict'] for p in pairs)
print(f"dedupe: {len(rows)} catalogue rows -> {len(rows) - folded} unique programmes; {folded} duplicate rows folded "
      f"({c['SAME']} same pairs, {c['POSSIBLE']} possible for review, {c['DIFFERENT']} ruled different); "
      f"{sum(1 for o in out if o['batch'])} carry a batch number; {sum(1 for o in out if o['role'] == 'specialisation')} specialisations; "
      f"{sum(1 for o in out if o['role'] == 'flagship')} flagships")
