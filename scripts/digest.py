#!/usr/bin/env python3
"""The weekly market digest: a one-page PDF and the same content as an HTML email.

Sent after each weekly refresh is merged (.github/workflows/digest.yml). It reads the
change history (data/history/changes.csv) and keeps only what the schools changed
(basis 'school'), not our own corrections, for the days after --since up to --until:

    New programmes      a programme newly listed on the school's own listing
    Discontinued        marked likely discontinued, or no longer listed
    Renamed             a rename confirmed on the school's evidence (data/renames.csv)
    Fee                 the fee on the school's page moved
    Curriculum          modules, topics taught, length or format moved

Each section has two halves, Indian schools on the left and global on the right; every
programme links to its own page so a reader can check it. Long sections are cut to fit
one page, with a count of the rest and a link to the dashboard's What changed tab.

    python scripts/digest.py --since 2026-12-07 --until 2026-12-14
writes outputs/digest/digest.pdf, digest.html and subject.txt (not committed).

    python scripts/digest.py --since 2026-12-07 --until 2026-12-14 --publish
also publishes it on the dashboard site, where Power Automate picks it up and emails it
(the flow is described in README.md, "The weekly digest email"):
    site/digest/<until>.pdf, <until>.html, <until>.json   this digest, kept
    site/digest/latest.pdf, latest.html                    the newest, at a fixed address
    site/digest/feed.xml                                    an Atom feed, one entry per digest, newest first;
                                                            the entry's content is the email body
The Action runs it with --publish when it builds a merged "Weekly refresh" pull request.
"""
import argparse, collections, csv, datetime, html, io, pathlib, re, sys

R = pathlib.Path(__file__).resolve().parent.parent
DASH = 'https://sumanthvedala.github.io/isb-execed-market/'
L = lambda p: list(csv.DictReader(open(R / p, encoding='utf-8'))) if (R / p).exists() else []

SCHOOLS = {r['slug']: r for r in L('data/schools.csv')}
SECTIONS = [('new', 'New programmes launched'), ('gone', 'Discontinued'), ('renamed', 'Renamed'),
            ('fee', 'Fee changes'), ('curriculum', 'Curriculum, length and format')]
SYM = {'INR': '₹', 'USD': '$', 'EUR': '€', 'GBP': '£', 'CHF': 'CHF ', 'SGD': 'S$', 'CNY': '¥'}
INK, BLUE, ISB, MUTED, LINE, BAND = '#2e3b42', '#245bff', '#192890', '#5d6f7a', '#e6ebee', '#f4f8fa'


def money(v):
    m = re.match(r'([A-Z]{3})\s*([\d.]+)', v or '')
    if not m:
        return v
    cur, a = m.group(1), float(m.group(2))
    if cur == 'INR':
        s = f'{a:,.0f}'
        if a >= 1e5:                       # Indian grouping: 4,75,000
            whole = f'{int(a)}'
            s = re.sub(r'(\d)(?=(\d\d)+\d$)', r'\1,', whole[:-3]) + ',' + whole[-3:]
        return '₹' + s
    return SYM.get(cur, cur + ' ') + f'{a:,.0f}'


def pct(b, a):
    mb, ma = re.match(r'([A-Z]{3})\s*([\d.]+)', b or ''), re.match(r'([A-Z]{3})\s*([\d.]+)', a or '')
    if mb and ma and mb.group(1) == ma.group(1) and float(mb.group(2)):
        return 100 * (float(ma.group(2)) / float(mb.group(2)) - 1)
    return None


def collect(since, until):
    cat = {}
    for f in sorted((R / 'data/catalogues').glob('*.csv')):
        for r in csv.DictReader(open(f, encoding='utf-8')):
            cat[(r['school_slug'], r['programme_name'])] = r
    state = {(r['school_slug'], r['key']): r for r in L('data/history/state.csv')}
    gone = {(r['school_slug'], r.get('key', '')): r for r in L('data/history/removed.csv')}

    def link(c):
        row = cat.get((c['school_slug'], c['name']))
        if row:
            return row['landing_url'] or row['url'] or row['brochure_url']
        s = state.get((c['school_slug'], c['key'])) or gone.get((c['school_slug'], c['key'])) or {}
        return s.get('link', '')

    # a rename counts only when data/renames.csv confirms it (a French name now listed in English is not one)
    renamed_ok = {(r['school_slug'], r['old_name'], r['new_name']) for r in L('data/renames.csv') if r['decision'] == 'renamed'}
    out = {k: {'India': [], 'Global': []} for k, _ in SECTIONS}
    curr = collections.OrderedDict()
    # one entry per programme and field over the window: first 'before' to last 'after'; a change
    # that comes back to where it started in the same window is no change
    net = collections.OrderedDict()
    for c in L('data/history/changes.csv'):
        if not (since < c['date'] <= until) or c['basis'] != 'school' or c['school_slug'] not in SCHOOLS:
            continue
        k = (c['school_slug'], c['key'], c['field'], c['kind'] if c['field'] in ('listed', 'status') else 'changed')
        if k in net:
            net[k] = dict(c, before=net[k]['before'])
        else:
            net[k] = dict(c)
    for c in net.values():
        if c['field'] not in ('listed', 'status') and c['before'].split('|')[0] == c['after'].split('|')[0]:
            continue
        sc = SCHOOLS[c['school_slug']]
        side, label = sc['region'], sc['label']
        item = dict(school=label, name=c['name'], url=link(c), isb=c['school_slug'] == 'isb')
        f, k = c['field'], c['kind']
        if f == 'listed' and k == 'added':
            row = cat.get((c['school_slug'], c['name']), {})
            bits = [row.get('format', ''), money(f"{row.get('fee_currency', '')} {row.get('fee_amount', '')}") if row.get('fee_amount') else '',
                    ('starts ' + row['next_start'].split(';')[0]) if row.get('next_start') else '']
            item['detail'] = ' · '.join(b for b in bits if b and b != 'Unknown')
            out['new'][side].append(item)
        elif (f == 'status' and k == 'discontinued') or (f == 'listed' and k == 'removed'):
            item['detail'] = 'no longer listed' if f == 'listed' else 'likely discontinued'
            out['gone'][side].append(item)
        elif f == 'listed' and k == 'renamed' and (c['school_slug'], c['before'], c['name']) not in renamed_ok:
            continue
        elif f == 'listed' and k == 'renamed':
            item['detail'] = 'was ' + (c['before'] or '')
            out['renamed'][side].append(item)
        elif f == 'fee' and k == 'changed':
            p = pct(c['before'], c['after'])
            item['detail'] = f"{money(c['before'])} → {money(c['after'])}" + (f" ({p:+.0f}%)" if p is not None else '')
            item['sort'] = -abs(p) if p is not None else 0
            out['fee'][side].append(item)
        elif f in ('modules', 'topics', 'duration', 'format') and k == 'changed':
            key = (c['school_slug'], c['name'])
            b, a = (c['before'] or '').split('|')[0], (c['after'] or '').split('|')[0]
            word = {'modules': 'modules', 'topics': 'topics taught', 'duration': 'length', 'format': 'format'}[f]
            txt = f'{word}: {b[:40]} → {a[:40]}' if f != 'topics' else 'topics taught revised'
            if key not in curr:
                curr[key] = dict(item, detail=txt, side=side)
            else:
                curr[key]['detail'] += '; ' + txt
    for v in curr.values():
        out['curriculum'][v.pop('side')].append(v)
    for side in ('India', 'Global'):
        out['fee'][side].sort(key=lambda x: x.get('sort', 0))
    return out


def window_text(since, until):
    a = datetime.date.fromisoformat(since) + datetime.timedelta(days=1)
    b = datetime.date.fromisoformat(until)
    return f"{a:%-d %b} – {b:%-d %b %Y}" if a.year == b.year else f"{a:%-d %b %Y} – {b:%-d %b %Y}"


# ------------------------------------------------------------------ PDF
def pdf(data, since, until, cap):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer
    from reportlab.lib.units import mm

    buf = io.BytesIO()
    pages = []
    font, bold = 'Helvetica', 'Helvetica-Bold'
    try:                                    # DejaVu has the rupee sign; GitHub's Ubuntu runners ship it
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        d = '/usr/share/fonts/truetype/dejavu/'
        pdfmetrics.registerFont(TTFont('DV', d + 'DejaVuSans.ttf')); pdfmetrics.registerFont(TTFont('DVB', d + 'DejaVuSans-Bold.ttf'))
        from reportlab.lib.fonts import addMapping
        addMapping('DV', 0, 0, 'DV'); addMapping('DV', 1, 0, 'DVB'); addMapping('DV', 0, 1, 'DV'); addMapping('DV', 1, 1, 'DVB')
        font, bold = 'DV', 'DVB'
    except Exception:
        pass
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=10 * mm, bottomMargin=10 * mm,
                            title='Executive education market: what changed', author='ISB Executive Education')
    st = lambda **k: ParagraphStyle('x', **{**dict(fontName=font, fontSize=7.3, leading=9, textColor=colors.HexColor(INK)), **k})
    h1 = ParagraphStyle('h1', fontName=bold, fontSize=15, leading=18, textColor=colors.HexColor(ISB))
    sub = st(textColor=colors.HexColor(MUTED), fontSize=8, leading=10)
    sec = ParagraphStyle('s', fontName=bold, fontSize=9, leading=11, textColor=colors.white)
    side_h = ParagraphStyle('sh', fontName=bold, fontSize=7.5, leading=9, textColor=colors.HexColor(ISB))
    item_s, more_s = st(), st(textColor=colors.HexColor(MUTED), fontSize=6.8)
    esc = lambda s: html.escape(s or '', quote=True)

    def cell(items, side):
        n = len(items)
        flow = [Paragraph(f"{'Indian schools' if side == 'India' else 'Global schools'} · {n}", side_h)]
        if not items:
            flow.append(Paragraph('None this period.', more_s))
        for it in items[:cap]:
            name = f'<a href="{esc(it["url"])}" color="{BLUE}"><u>{esc(it["name"])}</u></a>' if it['url'] else esc(it['name'])
            flow.append(Paragraph(f'<b>{esc(it["school"])}</b> · {name}' + (f'<br/><font color="{MUTED}">{esc(it["detail"])}</font>' if it.get('detail') else ''), item_s))
        if n > cap:
            flow.append(Paragraph(f'<a href="{DASH}#/changes" color="{BLUE}">+{n - cap} more on the dashboard</a>', more_s))
        return flow

    counts = {k: sum(len(v) for v in data[k].values()) for k, _ in SECTIONS}
    story = [Paragraph('Executive education market: what changed', h1),
             Paragraph(f'{window_text(since, until)} · from the weekly refresh of ISB and {len(SCHOOLS) - 1} peer schools and platforms · '
                       f'changes the schools made, each linked to its page · '
                       f'<a href="{DASH}#/changes" color="{BLUE}">open the dashboard</a>', sub), Spacer(1, 4)]
    tiles = Table([[Paragraph(f'<font size="13"><b>{counts[k]}</b></font><br/>{t}', st(alignment=1)) for k, t in SECTIONS]],
                  colWidths=[doc.width / 5] * 5)
    tiles.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(BAND)), ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor(LINE)),
                               ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.white), ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]))
    story += [tiles, Spacer(1, 5)]
    for k, title in SECTIONS:
        t = Table([[Paragraph(f'{title} · {counts[k]}', sec), ''], [cell(data[k]['India'], 'India'), cell(data[k]['Global'], 'Global')]],
                  colWidths=[doc.width / 2] * 2)
        t.setStyle(TableStyle([('SPAN', (0, 0), (1, 0)), ('BACKGROUND', (0, 0), (1, 0), colors.HexColor(ISB)),
                               ('VALIGN', (0, 1), (-1, -1), 'TOP'), ('LINEAFTER', (0, 1), (0, 1), 0.6, colors.HexColor(LINE)),
                               ('TOPPADDING', (0, 0), (-1, -1), 2.5), ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
                               ('LEFTPADDING', (0, 0), (-1, -1), 5), ('RIGHTPADDING', (0, 0), (-1, -1), 5)]))
        story += [t, Spacer(1, 4)]
    story.append(Paragraph('Only changes the schools made are shown; corrections to our own records are left out. '
                           'Programmes the refresh could not read this week are not covered. ISB Executive Education, Product & Content Strategy.', more_s))
    doc.build(story, onFirstPage=lambda c, d: pages.append(1), onLaterPages=lambda c, d: pages.append(1))
    return buf.getvalue(), len(pages)


# ------------------------------------------------------------------ HTML email
def email_html(data, since, until, cap):
    e = lambda s: html.escape(s or '', quote=True)
    counts = {k: sum(len(v) for v in data[k].values()) for k, _ in SECTIONS}
    F = "font-family:Helvetica,Arial,sans-serif;"

    def col(items, side):
        rows = [f'<div style="{F}font-size:12px;font-weight:bold;color:{ISB};margin:0 0 6px">{"Indian schools" if side == "India" else "Global schools"} · {len(items)}</div>']
        if not items:
            rows.append(f'<div style="{F}font-size:12px;color:{MUTED}">None this period.</div>')
        for it in items[:cap]:
            name = f'<a href="{e(it["url"])}" style="color:{BLUE}">{e(it["name"])}</a>' if it['url'] else e(it['name'])
            det = f'<br><span style="color:{MUTED}">{e(it.get("detail", ""))}</span>' if it.get('detail') else ''
            rows.append(f'<div style="{F}font-size:12px;line-height:1.4;color:{INK};margin:0 0 6px"><b>{e(it["school"])}</b> · {name}{det}</div>')
        if len(items) > cap:
            rows.append(f'<div style="{F}font-size:11px"><a href="{DASH}#/changes" style="color:{BLUE}">+{len(items) - cap} more on the dashboard</a></div>')
        return ''.join(rows)

    tiles = ''.join(f'<td style="{F}background:{BAND};text-align:center;padding:8px 4px;border:2px solid #fff;color:{INK};font-size:11px">'
                    f'<div style="font-size:20px;font-weight:bold;color:{ISB}">{counts[k]}</div>{t}</td>' for k, t in SECTIONS)
    secs = ''.join(f'<tr><td colspan="2" style="{F}background:{ISB};color:#fff;font-weight:bold;font-size:13px;padding:6px 10px">{t} · {counts[k]}</td></tr>'
                   f'<tr><td valign="top" width="50%" style="padding:8px 10px;border-right:1px solid {LINE}">{col(data[k]["India"], "India")}</td>'
                   f'<td valign="top" width="50%" style="padding:8px 10px">{col(data[k]["Global"], "Global")}</td></tr>'
                   f'<tr><td colspan="2" style="height:8px"></td></tr>' for k, t in SECTIONS)
    return (f'<!doctype html><html><body style="margin:0;background:#fff">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:760px;margin:0 auto">'
            f'<tr><td colspan="2" style="{F}padding:14px 10px 4px;font-size:20px;font-weight:bold;color:{ISB}">Executive education market: what changed</td></tr>'
            f'<tr><td colspan="2" style="{F}padding:0 10px 10px;font-size:12px;color:{MUTED}">{window_text(since, until)} · changes the schools made, each linked to its page · '
            f'<a href="{DASH}#/changes" style="color:{BLUE}">open the dashboard</a> · the same page is attached as a PDF</td></tr>'
            f'<tr><td colspan="2" style="padding:0 6px 10px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{tiles}</tr></table></td></tr>'
            f'{secs}'
            f'<tr><td colspan="2" style="{F}padding:4px 10px 16px;font-size:11px;color:{MUTED}">Only changes the schools made are shown; corrections to our own records are left out. '
            f'Programmes the refresh could not read this week are not covered.</td></tr></table></body></html>')


def publish(out, since, until, subject, counts):
    """copy this digest into site/digest/ and rebuild the feed from every digest kept there"""
    import json, shutil
    d = R / 'site' / 'digest'
    d.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'html'):
        shutil.copyfile(out / f'digest.{ext}', d / f'{until}.{ext}')
        shutil.copyfile(out / f'digest.{ext}', d / f'latest.{ext}')
    (d / f'{until}.json').write_text(json.dumps(dict(since=since, until=until, subject=subject, counts=counts,
                                                     built=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')), indent=1), encoding='utf-8')
    items = sorted((json.loads(f.read_text(encoding='utf-8')) for f in d.glob('20*.json')), key=lambda x: x['until'], reverse=True)[:26]
    ent = []
    for it in items:
        body = (d / f"{it['until']}.html").read_text(encoding='utf-8')
        pdf_url = f"{DASH}digest/{it['until']}.pdf"
        ent.append(f"""<entry>
<title>{html.escape(it['subject'])}</title>
<link rel="alternate" type="application/pdf" href="{pdf_url}"/>
<id>{DASH}digest/{it['until']}</id>
<published>{it['built']}</published>
<updated>{it['built']}</updated>
<summary type="html">{html.escape(body)}</summary>
<content type="html">{html.escape(body)}</content>
</entry>""")
    upd = items[0]['built'] if items else datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    (d / 'feed.xml').write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<title>Executive education market: weekly digest</title>
<subtitle>What the schools changed each week: one page, Indian and global schools side by side</subtitle>
<link href="{DASH}"/>
<link rel="self" href="{DASH}digest/feed.xml"/>
<id>{DASH}digest/feed.xml</id>
<updated>{upd}</updated>
<author><name>ISB Executive Education, Product &amp; Content Strategy</name></author>
{chr(10).join(ent)}
</feed>
""", encoding='utf-8')
    print(f'published site/digest/{until}.pdf and feed.xml ({len(items)} digest(s))')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', required=True, help='last day already covered by the previous digest (exclusive)')
    ap.add_argument('--until', default=datetime.date.today().isoformat())
    ap.add_argument('--out', default=str(R / 'outputs' / 'digest'))
    ap.add_argument('--publish', action='store_true', help='also publish on the dashboard site (site/digest/) for Power Automate')
    a = ap.parse_args()
    data = collect(a.since, a.until)
    out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for cap in (8, 7, 6, 5, 4, 3, 2):                       # the most that still fits on one page
        doc, n = pdf(data, a.since, a.until, cap)
        if n == 1:
            break
    (out / 'digest.pdf').write_bytes(doc)
    (out / 'digest.html').write_text(email_html(data, a.since, a.until, cap), encoding='utf-8')
    counts = {k: sum(len(v) for v in data[k].values()) for k, _ in SECTIONS}
    subj = (f"Exec Ed market, {window_text(a.since, a.until)}: {counts['new']} new, {counts['gone']} discontinued, "
            f"{counts['renamed']} renamed, {counts['fee']} fee changes")
    (out / 'subject.txt').write_text(subj, encoding='utf-8')
    print(subj, f'| {n} page(s), up to {cap} per half', '->', out)
    if a.publish:
        publish(out, a.since, a.until, subj, counts)


if __name__ == '__main__':
    main()
