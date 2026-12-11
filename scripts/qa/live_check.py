#!/usr/bin/env python3
"""Opens every programme's pages and compares what they show with the catalogue.

The second half of the data quality check (data/QUALITY_SPEC.md); quality_audit.py is
the first. For every catalogue row it fetches url, landing_url and brochure_url, and
reports where the page disagrees with the row or cannot be read:

  DEAD        the page answers 404 or 410, or the site does not answer at all
  BLOCKED     the site refuses scripted reads (403, 429, 5xx): read it with WebFetch or the browser
  HOME        the address now forwards to a home, index or calendar page
  NAME        neither the page title nor its text names the programme
  THIN        the page has almost no text: it is drawn by script, read it in the browser
  FEE         the page shows fees in the row's currency, and none is the row's amount
  FEE-HIDDEN  the row's amount is on the page only inside hidden elements
  FEE-NEW     the row has no fee, and the page shows one
  START       the page shows future start dates, and the row's next start is not among them
  START-NEW   the row has no future start, and the page shows one
  GONE        the page says the programme is closed, no longer offered or discontinued
  REVIVED     the row is marked likely discontinued, but its page loads, names it and shows a future run
  FORMAT      the page's wording points to another format (a hint, never proof)
  OK          the page loads, names the programme and agrees with what we hold

A finding is a lead for the quality agent, never a change: the agent opens the page,
reads the value in context and only then edits the catalogue.

    python scripts/qa/live_check.py                 every row
    python scripts/qa/live_check.py iima iimb       some schools
    python scripts/qa/live_check.py --flagged       only rows quality_audit.py listed
    python scripts/qa/live_check.py --workers 8     sites read in parallel (one at a time per site)

Writes outputs/qa_live.csv (one line per finding, OK included, so every row shows it
was read) and prints a count by finding.
"""
import collections, concurrent.futures as cf, csv, glob, pathlib, re, sys, time, urllib.parse

R = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(R / 'scripts'))
sys.path.insert(0, str(R / 'scripts' / 'qa'))
from linkkind import kind                                     # noqa: E402
from dates import runs, _iso_end                              # noqa: E402
from fetch import get, text, hidden_text                       # noqa: E402
from parse import page_fees, same_amount, page_starts, name_score, ISO, is_cxo  # noqa: E402

GONE = re.compile(r'no longer (?:being )?(?:offered|available|accepting)|(?:has been|is) discontinued|'
                  r'not (?:currently )?(?:being )?offered|programme (?:is )?closed|program (?:is )?closed|'
                  r'applications? (?:are |is )?(?:now )?closed|page (?:you .{0,30})?(?:not found|cannot be found|does not exist)|'
                  r'\b404\b.{0,40}not found|this (?:course|programme|program) (?:has been|is) (?:retired|withdrawn)', re.I)
# wording that points away from the format we hold; read only in sentences (6+ words), not menus
CUE = {'Self-paced Online': re.compile(r'\blive (?:online )?(?:sessions?|classes|lectures)\b|\bcohort starts?\b', re.I),
       'Live Online': re.compile(r'\b(?:on|in)[- ]campus (?:module|immersion|visit|component)|\bcampus (?:module|immersion|visit)\b|'
                                 r'\blive online \+ campus|\bresidential (?:module|week)', re.I),
       'Online': re.compile(r'\b(?:on|in)[- ]campus (?:module|immersion|visit|component)|\bcampus (?:module|immersion|visit)\b|'
                            r'\blive online \+ campus|\bresidential (?:module|week)', re.I),
       'Campus': re.compile(r'\b(?:delivered|conducted|held|taught) (?:entirely |fully )?(?:live )?online\b|'
                            r'\bonline (?:mode|programme|program) only\b', re.I)}
FIELDS = ['school_slug', 'programme_name', 'field', 'finding', 'detail', 'code', 'link', 'final_url', 'title',
          'page_fees', 'page_starts', 'checked_on']


def host(u):
    return urllib.parse.urlparse(u).netloc.lower()


def moved_home(u, final):
    if not final or final.rstrip('/') == u.rstrip('/'):
        return False
    return kind(final) == 'index' and kind(u) != 'index'


def check_row(r):
    out = []
    add = lambda field, finding, detail, m=None, link='', fees='', starts='': out.append(dict(
        school_slug=r['school_slug'], programme_name=r['programme_name'], field=field, finding=finding, detail=detail[:300],
        code=(m or {}).get('code', ''), link=link, final_url=(m or {}).get('final', '')[:300],
        title=((m or {}).get('title') or (m or {}).get('h1') or '')[:150], page_fees=fees, page_starts=starts, checked_on=ISO))
    name, gone = r['programme_name'], r['status'] == 'likely discontinued'
    held_runs = runs(r['next_start'])
    held_future = sorted(x[0] for x in held_runs if _iso_end(x) >= ISO and len(x[0]) == 10)
    amt = float(r['fee_amount']) if re.fullmatch(r'\d+(\.\d+)?', r['fee_amount'].strip()) else None
    cur = r['fee_currency']

    pages = [(f, r[f].strip()) for f in ('url', 'landing_url') if r[f].strip() and kind(r[f]) in ('page', 'index')]
    read_any = False
    for field, u in pages:
        m, raw = get(u)
        code = m['code']
        if code in ('404', '410') or (code == '000' and 'resolve' in m['err']):
            add(field, 'DEAD', f'answers {code}' + (f' ({m["err"]})' if m['err'] else ''), m, u)
            continue
        if code in ('000', '401', '403', '429') or code.startswith('5'):
            add(field, 'BLOCKED', f'answers {code}; read with WebFetch or the browser', m, u)
            continue
        if moved_home(u, m['final']):
            add(field, 'HOME', 'forwards to an index or home page: the programme may be gone or renamed', m, u)
            continue
        txt = text(raw)
        hid = hidden_text(raw)
        head = ' '.join([m['title'], m['h1'], m.get('og', '')])
        ts, xs = name_score(name, head), name_score(name, txt[:8000])
        if len(txt) < 400:
            add(field, 'THIN', f'{len(txt)} characters of text: drawn by script, read it in the browser', m, u)
            continue
        if kind(u) == 'index' and xs < 0.6:
            add(field, 'NAME', f'the index page it links to no longer lists it ({xs:.0%} of the name found): gone, renamed or paged by script', m, u)
            continue
        if ts < 0.5 and xs < 0.6:
            add(field, 'NAME', f'title "{head[:90]}" names {ts:.0%} of the programme name; the text {xs:.0%}', m, u)
            continue
        read_any = True
        fees = page_fees(txt)
        fees_s = '; '.join(sorted({f'{c} {a:,.0f}{" (part)" if p else ""}' for c, a, p, _ in fees}))[:300]
        starts = page_starts(txt)
        starts_s = '; '.join(starts[:8])
        g = GONE.search(txt)
        if g:
            add(field, 'GONE', f'page says: "{txt[max(0, g.start() - 60):g.end() + 60].strip()}"', m, u, fees_s, starts_s)
        if gone and starts and not g:
            add(field, 'REVIVED', 'marked likely discontinued, but the page loads, names it and shows ' + starts[0], m, u, fees_s, starts_s)
        same_cur = [(a, p, ctx) for c, a, p, ctx in fees if c == cur]
        if amt is not None and cur:
            if not any(same_amount(amt, a) for a, _, _ in same_cur):
                hid_hit = any(same_amount(amt, a) for c, a, _, _ in page_fees(hid) if c == cur)
                if hid_hit:
                    add(field, 'FEE-HIDDEN', f'{cur} {amt:,.0f} appears only in hidden parts of the page', m, u, fees_s, starts_s)
                elif [a for a, p, _ in same_cur if not p]:
                    add(field, 'FEE', f'we hold {cur} {amt:,.0f}; the page shows ' + fees_s, m, u, fees_s, starts_s)
        elif amt is None and [1 for c, a, p, _ in fees if not p]:
            add(field, 'FEE-NEW', 'no fee on record; the page shows ' + fees_s, m, u, fees_s, starts_s)
        if starts:
            if held_future and not set(held_future) & set(starts):
                add(field, 'START', f'we hold {", ".join(held_future[:3])}; the page shows {starts_s}', m, u, fees_s, starts_s)
            elif not held_future and not gone:
                add(field, 'START-NEW', f'no future run on record; the page shows {starts_s}', m, u, fees_s, starts_s)
        cue = None if is_cxo(r) and r['format'] in ('Live Online', 'Online') else CUE.get(r['format'])
        hit = next((ln for ln in txt[:20000].split('\n') if cue and len(ln.split()) >= 6 and cue.search(ln)), '')
        if hit:
            add(field, 'FORMAT', f'held as {r["format"]}; page says "{hit.strip()[:200]}"', m, u, fees_s, starts_s)
        if not [o for o in out if o['field'] == field and o['finding'] not in ('FORMAT',)]:
            add(field, 'OK', 'loads, names the programme, agrees with the row', m, u, fees_s, starts_s)

    b = r['brochure_url'].strip()
    if b and b.lower().startswith('http'):
        m, _ = get(b, head_only=True)
        if m['code'] in ('404', '410') or (m['code'] == '000' and 'resolve' in m['err']):
            add('brochure_url', 'DEAD', f'brochure answers {m["code"]}', m, b)
        elif m['code'] in ('000', '401', '403', '429') or m['code'].startswith('5'):
            add('brochure_url', 'BLOCKED', f'brochure answers {m["code"]}', m, b)
        elif moved_home(b, m['final']):
            add('brochure_url', 'HOME', 'brochure address forwards to an index page', m, b)
    if not pages and not b:
        add('url', 'NOLINK', 'no page or brochure to read', None, '')
    return out


def main():
    argv = sys.argv[1:]
    args = [a for i, a in enumerate(argv) if not a.startswith('--') and not (i and argv[i - 1] == '--workers')]
    workers = int(next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--workers'), 6))
    rows = []
    for f in sorted(glob.glob(str(R / 'data/catalogues/*.csv'))):
        if args and pathlib.Path(f).stem not in args:
            continue
        rows += [r for r in csv.DictReader(open(f, encoding='utf-8')) if r['programme_name'].strip()]
    if '--flagged' in sys.argv:
        flagged = {(i['school_slug'], i['programme_name']) for i in csv.DictReader(open(R / 'outputs/quality_issues.csv', encoding='utf-8'))
                   if i['severity'] != 'info'}
        rows = [r for r in rows if (r['school_slug'], r['programme_name']) in flagged]
    # one queue per site, read one page at a time so no school is hammered
    by_host = collections.defaultdict(list)
    for r in rows:
        u = r['url'].strip() or r['landing_url'].strip() or r['brochure_url'].strip()
        by_host[host(u)].append(r)
    results, done, t0 = [], 0, time.time()

    def run_host(rs):
        acc = []
        for r in rs:
            try:
                acc += check_row(r)
            except Exception as e:                                      # a bad page never stops the run
                acc.append(dict(school_slug=r['school_slug'], programme_name=r['programme_name'], field='url', finding='ERROR',
                                detail=repr(e)[:300], code='', link=r['url'], final_url='', title='', page_fees='', page_starts='', checked_on=ISO))
            time.sleep(0.7)
        return acc

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for fut in cf.as_completed([ex.submit(run_host, rs) for rs in by_host.values()]):
            results += fut.result()
            done += 1
            print(f'  {done}/{len(by_host)} sites, {len(results)} findings, {time.time() - t0:.0f}s', file=sys.stderr)
    order = {k: i for i, k in enumerate(['DEAD', 'HOME', 'REVIVED', 'GONE', 'FEE', 'FEE-HIDDEN', 'START', 'NAME', 'FEE-NEW',
                                          'START-NEW', 'BLOCKED', 'THIN', 'FORMAT', 'NOLINK', 'ERROR', 'OK'])}
    results.sort(key=lambda x: (order.get(x['finding'], 99), x['school_slug'], x['programme_name']))
    with open(R / 'outputs/qa_live.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, quoting=csv.QUOTE_ALL, lineterminator='\n')
        w.writeheader(); w.writerows(results)
    c = collections.Counter(x['finding'] for x in results)
    print(f'live_check: {len(rows)} rows read on {len(by_host)} sites -> outputs/qa_live.csv')
    for k in sorted(c, key=lambda k: order.get(k, 99)):
        print(f'  {k:11} {c[k]}')


if __name__ == '__main__':
    main()
