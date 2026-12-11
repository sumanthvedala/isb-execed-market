#!/usr/bin/env python3
"""Fetches school pages for the data quality check, with a cache.

curl through the session's proxy reaches most school sites; the cache (.qa_cache/,
not committed) means a page is downloaded once per run however many checks read it.
A 000 (no answer) or 429 (rate limited) is retried with back-off and never cached.

    python scripts/qa/fetch.py URL [URL ...]     status, final address, title, heading

Sites that refuse curl (execed.isb.edu answers 403; INSEAD and IMD rate-limit) are
reported as blocked: the quality agent reads those with WebFetch or the browser.
"""
import hashlib, html, json, os, pathlib, re, subprocess, sys, time

R = pathlib.Path(__file__).resolve().parent.parent.parent
CACHE = pathlib.Path(os.environ.get('QA_CACHE', R / '.qa_cache'))
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'
MAX_AGE = float(os.environ.get('QA_MAX_AGE_HOURS', '20')) * 3600


def _clean(s):
    return html.unescape(re.sub(r'<[^>]+>|\s+', ' ', s or '')).strip()


def _path(u):
    return CACHE / hashlib.md5(u.encode()).hexdigest()


def get(u, head_only=False):
    """(meta, html) for a URL. meta: url, code, final, title, h1, err, at.
    head_only fetches the first 4 KB (enough to see a PDF or a page is there)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    p = _path(u + ('#head' if head_only else ''))
    meta = p.with_suffix('.json')
    if meta.exists():
        m = json.loads(meta.read_text())
        if time.time() - m.get('at', 0) < MAX_AGE:
            return m, (p.with_suffix('.html').read_text(errors='ignore') if p.with_suffix('.html').exists() else '')
    body = p.with_suffix('.html')
    code, eff, err = '000', u, ''
    for attempt in range(3):
        cmd = ['curl', '-sSL', '-A', UA, '--max-time', '40', '--compressed', '-o', str(body),
               '-w', '%{http_code} %{url_effective}', u]
        if head_only:
            cmd[1:1] = ['-r', '0-4095']
        r = subprocess.run(cmd, capture_output=True, text=True)
        code, _, eff = (r.stdout or '000 ').partition(' ')
        err = (r.stderr or '').strip()[-200:]
        if code not in ('000', '429'):
            break
        time.sleep(4 * (attempt + 1) if code == '000' else 20 * (attempt + 1))
    t = body.read_text(errors='ignore') if body.exists() else ''
    ti = re.search(r'<title[^>]*>(.*?)</title>', t, re.S | re.I)
    h1 = re.search(r'<h1[^>]*>(.*?)</h1>', t, re.S | re.I)
    og = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', t, re.I)
    m = dict(url=u, code=code, final=eff or u, title=_clean(ti.group(1) if ti else ''), h1=_clean(h1.group(1) if h1 else ''),
             og=_clean(og.group(1) if og else ''), err=err, at=time.time(), bytes=len(t))
    if code not in ('000', '429'):
        meta.write_text(json.dumps(m))
    return m, t


def text(raw):
    """the readable text of a page, one block per line"""
    t = re.sub(r'(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>', ' ', raw or '')
    t = re.sub(r'(?i)<br\s*/?>|</(p|div|li|h\d|tr|td|th|section|span)>', '\n', t)
    t = html.unescape(re.sub(r'<[^>]+>', ' ', t))
    return re.sub(r'[ \t\r\f\v ]+', ' ', re.sub(r'\n\s*\n+', '\n', t)).strip()


def hidden_text(raw):
    """text inside elements hidden with display:none or the hidden attribute. A fee or date found
    only there is not what the visitor sees (SP Jain's old fee, 8 Dec 2026)."""
    out = []
    for m in re.finditer(r'<(\w+)[^>]*(?:style="[^"]*display\s*:\s*none[^"]*"|\shidden[\s>])[^>]*>(.*?)</\1>', raw or '', re.S | re.I):
        out.append(text(m.group(2)))
    return '\n'.join(out)


if __name__ == '__main__':
    for u in sys.argv[1:]:
        m, _ = get(u)
        print(m['code'], m['final'], '|', m['title'][:90], '|', m['h1'][:90], m['err'][:80])
