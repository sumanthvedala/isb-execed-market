"""Which of each school's sales sites the weekly refresh does not read.

Pass 0 of the weekly refresh finds new programmes only on the listing pages recorded in
data/catalogue_index.csv. A school that sells on a site with no listing recorded can launch
there without our noticing: IIM-B's own digital arm, IIMBx, sold 21 programmes on
iimbx.iimb.ac.in and online.iimbx.edu.in that we did not hold until 30 Nov 2026, because the
only IIM-B listing recorded was eep.iimb.ac.in.

Writes outputs/coverage_queue.csv, one row per gap, for pass 0 to work through first:
  - no listing: the school has no listing page recorded at all;
  - site without a listing: two or more of the school's programmes link to a site on which
    no listing is recorded (a partner storefront, a digital arm, an online-programmes site);
  - launch not in catalogue: a programme in the Product Team's launch register
    (data/peer_launches.csv) that matches nothing we hold (outputs/launches_tagged.csv,
    topic_basis other than catalogue). The register held IIMBx's Emerging Leaders Programme,
    linked to iimbx.iimb.ac.in, from 26 Oct 2026; nothing compared it with the catalogue;
  - listing not read: a recorded listing whose last_checked is blank or more than 14 days
    old, which means pass 0 has not run, or its work has not been published.

Coursera and edX listings are out of scope (README), so their sites are not counted.
A site is matched to a listing by host name, ignoring a leading "www.".
"""
import csv
import datetime
import glob
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

R = Path(__file__).resolve().parent.parent
STALE_DAYS = 14
MIN_PROGRAMMES = 2
OUT_OF_SCOPE = ('edx.org', 'coursera.org')
# link hosts that are not a place a school sells from: shorteners and course-listing sites
NOT_A_SITE = ('tinyurl.com', 'bit.ly', 'shiksha.com', 'vcnow.in', 'iimmanagementcourse.com')


def host(u):
    h = (urlparse(u.strip()).hostname or '') if u and u.strip() else ''
    return h[4:] if h.startswith('www.') else h


def main(today=None):
    today = today or datetime.date.today()
    listings = defaultdict(dict)                         # school -> {host: last_checked}
    for r in csv.DictReader(open(R / 'data' / 'catalogue_index.csv', encoding='utf-8')):
        listings[r['school_slug']]
        h = host(r['listing_url'])
        # a listing on one site can list another site's programmes (Emeritus India's school pages list
        # the programmes sold on iimkozhikode.emeritus.org): the note names them as "covers: a, b"
        cov = re.search(r'covers:\s*([^;|]+)', r.get('note') or '')
        for hh in [h] + ([x.strip() for x in cov.group(1).split(',')] if cov else []):
            if hh:
                prev = listings[r['school_slug']].get(hh, '')
                listings[r['school_slug']][hh] = max(prev, (r.get('last_checked') or '').strip())

    sites = defaultdict(Counter)                          # school -> host -> programmes
    names = defaultdict(lambda: defaultdict(list))
    for p in sorted(glob.glob(str(R / 'data' / 'catalogues' / '*.csv'))):
        slug = os.path.basename(p)[:-4]
        for r in csv.DictReader(open(p, encoding='utf-8')):
            if (r.get('status') or '').strip():
                continue                                  # likely discontinued: not on sale
            h = host(r.get('landing_url') or '') or host(r.get('url') or '')
            if not h or h.endswith(OUT_OF_SCOPE) or h.endswith(NOT_A_SITE):
                continue
            sites[slug][h] += 1
            names[slug][h].append(r['programme_name'])

    out = []
    for slug in sorted(set(listings) | set(sites)):
        recorded = listings.get(slug, {})
        if not recorded:
            out.append(dict(school_slug=slug, issue='no listing', host='', programmes=sum(sites[slug].values()),
                            detail='no listing page recorded: find the school\'s programme finder or calendar'))
        for h, n in sites[slug].most_common():
            if n >= MIN_PROGRAMMES and h not in recorded:
                eg = '; '.join(names[slug][h][:2])
                out.append(dict(school_slug=slug, issue='site without a listing', host=h, programmes=n,
                                detail=f'find and record its listing page (e.g. {eg})'))
        for h, seen in sorted(recorded.items()):
            try:
                age = (today - datetime.date.fromisoformat(seen)).days if seen else None
            except ValueError:
                age = None
            if age is None or age > STALE_DAYS:
                out.append(dict(school_slug=slug, issue='listing not read', host=h, programmes=sites[slug].get(h, 0),
                                detail='never read' if age is None else f'last read {seen}, {age} days ago'))

    # launches the Product Team registered that match nothing we hold
    reg = {(r['school_slug'], r['programme']): r
           for r in csv.DictReader(open(R / 'data' / 'peer_launches.csv', encoding='utf-8'))}
    tagged = R / 'outputs' / 'launches_tagged.csv'
    if tagged.exists():
        for r in csv.DictReader(open(tagged, encoding='utf-8')):
            if r.get('topic_basis') == 'catalogue':
                continue
            x = reg.get((r['school_slug'], r['programme']), {})
            h = host(x.get('url', ''))
            where = (f'on {h}, ' + ('a site with a listing recorded' if h in listings.get(r['school_slug'], {})
                                   else 'a site with no listing recorded')) if h else 'no link in the register'
            out.append(dict(school_slug=r['school_slug'], issue='launch not in catalogue', host=h, programmes=1,
                            detail=f"{r['programme']} (partner {x.get('partner') or 'not named'}; {where})"))

    order = {'no listing': 0, 'site without a listing': 1, 'launch not in catalogue': 2, 'listing not read': 3}
    out.sort(key=lambda x: (order[x['issue']], -int(x['programmes']), x['school_slug'], x['host']))
    path = R / 'outputs' / 'coverage_queue.csv'
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=['school_slug', 'issue', 'host', 'programmes', 'detail'],
                           quoting=csv.QUOTE_ALL, lineterminator='\n')
        w.writeheader()
        w.writerows(out)
    c = Counter(x['issue'] for x in out)
    print(f"coverage queue: {len(out)} gaps -> outputs/coverage_queue.csv; "
          + ', '.join(f'{k} {c[k]}' for k in order if c[k]))
    stale = [x for x in out if x['issue'] == 'listing not read']
    if stale:
        print(f"  warning: {len(stale)} recorded listings not read in {STALE_DAYS} days; "
              "pass 0 is not running or its work is not being published")


if __name__ == '__main__':
    main()
