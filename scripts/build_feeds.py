#!/usr/bin/env python3
"""Writes Atom feeds of what other schools did, so people can follow a domain or a
school without opening the dashboard: site/feeds/all.xml, one feed per theme
(site/feeds/theme-<slug>.xml) and one per school (site/feeds/school-<slug>.xml).

An entry is a change the school made, as scripts/what_changed.py logged it (a
programme newly listed, gone, renamed or marked discontinued; a fee, duration,
module count, format or topic list changed), or a dated launch in the Product
Team's register. Corrections to our own records are left out, and so are start
dates, which move every week. The last 120 days are kept. Run after build_data.py.
"""
import json, re, hashlib, datetime, pathlib, html

R = pathlib.Path(__file__).resolve().parent.parent
SITE = 'https://sumanthvedala.github.io/isb-execed-market/'
DAYS = 120
D = json.loads((R / 'site/data.json').read_text(encoding='utf-8'))
SC = {s['s']: s for s in D['schools']}
T = {t['id']: t for t in D['topics']}
P = D['progs']
today = datetime.date.today()
since = (today - datetime.timedelta(days=DAYS)).isoformat()
SYM = {'INR': '₹', 'USD': '$', 'EUR': '€', 'GBP': '£', 'SGD': 'S$', 'CHF': 'CHF ', 'CNY': 'CN¥'}
slug = lambda s: re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def money(v):
    m = re.match(r'^(\S+) ([\d.]+)$', v or '')
    if not m:
        return v
    n = float(m.group(2))
    s = f'{n:,.0f}'
    if m.group(1) == 'INR':  # Indian grouping: 1,57,500
        x = str(int(n)); s = x[-3:]; x = x[:-3]
        while x:
            s = x[-2:] + ',' + s; x = x[:-2]
    return SYM.get(m.group(1), m.group(1) + ' ') + s


entries = []
for r in (D.get('wc') or {}).get('rows', []):
    d, sc, tile, i, nm, key, f, kind, b, a, sch, note, sb, sa = r
    if not sch or (sa or d) < since or f not in ('listed', 'status', 'fee', 'duration', 'modules', 'format', 'topics'):
        continue
    p = P[i] if i >= 0 else None
    name = p['n'] if p else (nm or a or b)
    school = SC[sc]['l'] if sc in SC else sc
    th = T[p['t']]['th'] if p and p['t'] in T else ''
    if f == 'listed':
        title = (f'{school} renames {b} as {a}' if kind == 'renamed' else
                 f'{school}: newly listed, {name}' if kind == 'added' else f'{school}: {name} is no longer listed')
    elif f == 'status':
        title = f'{school}: {name} looks discontinued' if kind == 'discontinued' else f'{school}: {name} is listed again'
    elif f == 'fee':
        x, y = re.match(r'^(\S+) ([\d.]+)$', b or ''), re.match(r'^(\S+) ([\d.]+)$', a or '')
        if not (x and y and x.group(1) == y.group(1) and float(x.group(2))):
            continue
        pct = 100 * (float(y.group(2)) - float(x.group(2))) / float(x.group(2))
        title = f"{school} {'raises' if pct > 0 else 'cuts'} the fee of {name}: {money(b)} to {money(a)} ({pct:+.1f}%)"
    else:
        lab = {'duration': 'length', 'modules': 'module count', 'format': 'format', 'topics': 'topics taught'}[f]
        bb, aa = (b or '').split('|')[0], (a or '').split('|')[0]
        title = f'{school} changes the {lab} of {name}' + (f': {bb} to {aa}' if f != 'topics' and len(bb + aa) < 80 else '')
    when = sa or d
    entries.append(dict(date=when, sc=sc, th=th, title=title,
                        link=SITE + (f'#/p/{i}' if p else f'#/changes/{sc}?w=91'),
                        summary=f"{title}. Seen on the school's page by {when}" + (f'; it was not there on {sb}' if sb else '') + '.'))

for r in (D.get('launches') or {}).get('rows', []):
    if not r.get('eff') or r['eff'] < since:
        continue
    school = SC[r['sc']]['l'] if r['sc'] in SC else r['sc']
    entries.append(dict(date=r['eff'], sc=r['sc'], th=r.get('th', ''), title=f"{school} launches {r['n']}",
                        link=r.get('u') or SITE + '#/launches', summary=f"New launch in {r.get('th') or 'an unclassified theme'}"
                        + (f", {r['f']}" if r.get('f') else '') + (f", fee {r['fee']}" if r.get('fee') else '') + f". Evidence: {r.get('ev') or 'launch register'}."))

entries.sort(key=lambda e: e['date'], reverse=True)


def feed(name, title, sub, es):
    upd = (es[0]['date'] if es else today.isoformat()) + 'T00:00:00Z'
    x = ['<?xml version="1.0" encoding="utf-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">',
         f'<title>{html.escape(title)}</title>', f'<subtitle>{html.escape(sub)}</subtitle>',
         f'<link href="{SITE}"/>', f'<link rel="self" href="{SITE}feeds/{name}.xml"/>',
         f'<id>{SITE}feeds/{name}.xml</id>', f'<updated>{upd}</updated>', '<author><name>ISB Executive Education market intelligence</name></author>']
    for e in es:
        eid = hashlib.sha1((e['date'] + e['title']).encode()).hexdigest()[:16]
        x += ['<entry>', f'<title>{html.escape(e["title"])}</title>', f'<link href="{html.escape(e["link"])}"/>',
              f'<id>tag:isb-execed-market,{e["date"]}:{eid}</id>', f'<updated>{e["date"]}T00:00:00Z</updated>',
              f'<summary>{html.escape(e["summary"])}</summary>', '</entry>']
    x.append('</feed>')
    return '\n'.join(x) + '\n'


out = R / 'site/feeds'
out.mkdir(exist_ok=True)
for old in out.glob('*.xml'):
    old.unlink()
n = 0
(out / 'all.xml').write_text(feed('all', 'Market moves: all schools', f'What other schools changed in the last {DAYS} days', entries), encoding='utf-8'); n += 1
for th in D['themes']:
    (out / f'theme-{slug(th)}.xml').write_text(feed(f'theme-{slug(th)}', f'Market moves: {th}', f'What schools changed in {th}', [e for e in entries if e['th'] == th]), encoding='utf-8'); n += 1
for s in D['schools']:
    (out / f"school-{s['s']}.xml").write_text(feed(f"school-{s['s']}", f"Market moves: {s['n']}", f"What {s['n']} changed", [e for e in entries if e['sc'] == s['s']]), encoding='utf-8'); n += 1
print(f'feeds: {n} written to site/feeds/, {len(entries)} entries in the last {DAYS} days')
