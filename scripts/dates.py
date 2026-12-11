#!/usr/bin/env python3
"""Reading the free-text date fields in the catalogues (next_start, end_date).

Shared by build_data.py, which puts the runs on the dashboard, and quality_audit.py,
which checks them. Nothing here guesses: a date without a year is left out."""
import datetime, re

MONTHS = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}
TODAY = datetime.date.today()


def first_date(raw, future=False):
    """First date in a catalogue's free-text start field, as ISO. Catalogues write
    "Apr 25-30, 2027", "03-Jan-2027", "2 Nov 2026" or ISO; anything else, or a
    date already past when future=True, comes back blank rather than guessed."""
    s = (raw or '').strip()
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', s)
    y = re.search(r'\b(20\d\d)\b', s)
    if m:
        d = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    else:
        m1 = re.search(r'\b([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})\b', s)          # Apr 25
        m2 = re.search(r'\b(\d{1,2})[\s-]+([A-Za-z]{3})[a-z]*\b', s)          # 2 Nov / 03-Jan
        if m2 and m2.group(2).lower() in MONTHS and (not m1 or m2.start() < m1.start()):
            day, mon = int(m2.group(1)), MONTHS[m2.group(2).lower()]
        elif m1 and m1.group(1).lower() in MONTHS:
            day, mon = int(m1.group(2)), MONTHS[m1.group(1).lower()]
        else:
            return ''
        if not y:
            return ''
        d = (int(y.group(1)), mon, day)
    try:
        dt = datetime.date(*d)
    except ValueError:
        return ''
    return '' if future and dt < TODAY else dt.isoformat()


_MON = r'jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec'


def _dates(seg):
    """the dates in one stretch of text, in order, as [day or None, month, year or None]; a
    range is two dates. '15-18 Feb 2027' gives [15,2,None], [18,2,2027]: the missing parts
    are filled from the neighbours by runs()"""
    out, cur = [], {}
    for tok in re.findall(r'\d{4}|\d{1,2}|[a-z]+|-', seg):
        if tok == '-':
            if cur:
                out.append(cur); cur = {}
        elif len(tok) == 4 and tok.isdigit():
            if cur:
                cur['y'] = int(tok)
            elif out and 'y' not in out[-1]:
                out[-1]['y'] = int(tok)
        elif tok.isdigit():
            if 'd' in cur:
                out.append(cur); cur = {}
            cur['d'] = int(tok)
        elif tok[:3] in MONTHS and re.fullmatch(r'(?:%s)[a-z]*' % _MON, tok):
            if 'm' in cur:
                out.append(cur); cur = {}
            cur['m'] = MONTHS[tok[:3]]
    if cur:
        out.append(cur)
    return out


def runs(raw):
    """Every run a free-text date field names, as (start, end, precise) with ISO dates; a run
    given only as a month ("Jan 2027") has start 'YYYY-MM' and precise False. Catalogues write
    "Apr 25-30, 2027", "Nov 30-Dec 4, 2026", "05 October - 18 December 2026", "10-02-2027"
    (day first), "Jan 2027" or several runs split by ';' or '&'. Anything without a year is
    left out rather than guessed."""
    s = (raw or '').lower().replace('–', '-').replace('—', '-')
    s = re.sub(r'\(.*?\)|module\s*\d+\s*:|modular', ' ', s)
    s = re.sub(r'(\d)(st|nd|rd|th)\b', r'\1', s)
    s = re.sub(r'\b(\d{4})-(\d\d)-(\d\d)\b', lambda m: f'{int(m[3])} {list(MONTHS)[int(m[2]) - 1]} {m[1]}'
               if 1 <= int(m[2]) <= 12 else m[0], s)
    s = re.sub(r'\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b', lambda m: f'{int(m[1])} {list(MONTHS)[int(m[2]) - 1]} {m[3]}'
               if 1 <= int(m[2]) <= 12 else m[0], s)
    s = re.sub(r'\b(\d{1,2})-([a-z]{3,})-(\d{4})\b', r'\1 \2 \3', s)
    s = re.sub(r'\bto\b', '-', s)
    segs = [_dates(x) for x in re.split(r';|\s&\s|\sand\s', s)]
    for i in range(len(segs) - 2, -1, -1):          # "Jan 30 & Feb 6, 2027": the year comes last
        if segs[i] and not any('y' in d for d in segs[i]):
            y = next((d['y'] for later in segs[i + 1:] for d in later if 'y' in d), None)
            if y:
                segs[i][-1]['y'] = y
    out = []
    for ds in segs:
        for i, d in enumerate(ds):                    # month and year from the nearest neighbour
            for k in ('m', 'y'):
                if k not in d:
                    src = next((x[k] for x in ds[i + 1:] if k in x), None) or \
                          next((x[k] for x in reversed(ds[:i]) if k in x), None)
                    if src:
                        d[k] = src
        ds = [d for d in ds if 'm' in d and 'y' in d]
        if not ds:
            continue
        iso = lambda d: (f"{d['y']:04d}-{d['m']:02d}-{d['d']:02d}" if 'd' in d else f"{d['y']:04d}-{d['m']:02d}")
        try:
            for d in ds:
                if 'd' in d:
                    datetime.date(d['y'], d['m'], d['d'])
        except ValueError:
            continue
        a, b = ds[0], ds[-1]
        if len(ds) > 1 and iso(a) > iso(b) and a.get('y') == b.get('y'):
            a['y'] -= 1                               # "Dec 28 - Jan 3, 2027"
        out.append((iso(a), iso(b) if len(ds) > 1 else '', 'd' in a))
    return sorted(set(out))


def _iso_end(r):
    """a run's end date for comparison; a month-only date counts to the month's end"""
    e = r[1] or r[0]
    return e if len(e) == 10 else e + '-31'


# what a start field says when it gives no date
NO_DATE = [(r'rolling|any ?time|enrol immediately|flexible|self.paced|on.demand', 'Enrol any time'),
           (r'to be announced|\btba\b|\btbh\b|\btbd\b|to be confirmed', 'Dates to be announced'),
           (r'multiple|several|every month|monthly|quarterly', 'Several runs a year')]
