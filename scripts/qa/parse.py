"""Reading fees, dates and names out of a page or a catalogue field. Shared by
scripts/quality_audit.py and scripts/qa/live_check.py. Nothing here decides a value:
it only lists what a page shows, for the quality agent to read in context."""
import datetime, re, sys, pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from dates import runs  # noqa: E402

TODAY = datetime.date.today()
ISO = TODAY.isoformat()

# the words that make an amount something other than the programme fee
PART_FEE = re.compile(r'registration|application fee|\bemi\b|per month|/\s*month|instal+ment|deposit|'
                      r'\bsave\b|discount|scholarship|early.?bird|per module|per course|refundable|'
                      r'learners|alumni|participants|salary|ctc|package|award|grant', re.I)

CURRENCY = [(r'₹|\bINR\b|\bRs\.?(?=\s?\d)', 'INR'), (r'S\$|\bSGD\b', 'SGD'), (r'US\$|\bUSD\b|(?<![A-Z])\$', 'USD'),
            (r'€|\bEUR\b|\beuros?\b', 'EUR'), (r'£|\bGBP\b', 'GBP'), (r'\bCHF\b', 'CHF'), (r'\bCNY\b|\bRMB\b', 'CNY')]
_CUR = '|'.join(f'(?:{p})' for p, _ in CURRENCY)
_AMT = r"\d{1,3}(?:[,\s.'’]\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d+)?"
_MULT = r'(?:\s*(?:lakhs?|lacs?|crores?|cr\b|k\b|million\b))?'
FEE_AT = re.compile(rf'(?P<c1>{_CUR})\s?(?P<a1>{_AMT}){_MULT}|(?P<a2>{_AMT}){_MULT}\s?(?P<c2>{_CUR})', re.I)


def fee_numbers(raw):
    """every amount written in a fee text, as numbers; '3.25 lakh' gives 325000, '3 100 €' 3100"""
    s = (raw or '').replace(' ', ' ').replace(' ', ' ')
    s = re.sub(r"(?<=\d)[ .'’](?=\d{3}(?!\d))", '', s)
    out = []
    for m in re.finditer(r'(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|l\b|crores?|cr\b|k\b|m\b|million)?', s, re.I):
        try:
            v = float(m.group(1).replace(',', ''))
        except ValueError:
            continue
        mult = (m.group(2) or '').lower()
        v *= 1e5 if mult.startswith(('lakh', 'lac', 'l')) else 1e7 if mult.startswith('cr') else \
            1e3 if mult == 'k' else 1e6 if mult.startswith('m') else 1
        out.append(v)
    return out


def currency_of(s):
    for p, c in CURRENCY:
        if re.search(p, s, re.I):
            return c
    return ''


def page_fees(txt):
    """[(currency, amount, is_part, context)] for every amount with a currency on the page"""
    out = []
    for m in FEE_AT.finditer(txt or ''):
        cur = currency_of(m.group('c1') or m.group('c2') or '')
        ns = fee_numbers(m.group(0))
        if not cur or not ns or ns[0] < 100:
            continue
        ctx = txt[max(0, m.start() - 90): m.end() + 40].replace('\n', ' ')
        out.append((cur, ns[0], bool(PART_FEE.search(ctx)), ctx.strip()))
    return out


def same_amount(a, b):
    """equal, or one is the other with 18% GST"""
    return abs(a - b) < 1.5 or abs(a * 1.18 - b) < 2 or abs(b * 1.18 - a) < 2


_MON = re.compile(r'\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b', re.I)


def page_starts(txt, horizon_days=800):
    """the future start dates a page shows, as ISO, from lines that carry a month and a year"""
    out = set()
    hi = (TODAY + datetime.timedelta(days=horizon_days)).isoformat()
    for line in (txt or '').split('\n'):
        if len(line) > 300 or not _MON.search(line) or not re.search(r'\b20\d\d\b', line):
            continue
        for st, _en, precise in runs(line):
            if precise and ISO <= st <= hi:
                out.add(st)
    return sorted(out)


# a CXO programme, as scripts/build_data.py decides it: named for a C-suite role or filed under C-suite
CXO_NAME = re.compile(r'\bchief\b|\bc[- ]?suite\b|\bcxos?\b|\b(ceo|cfo|cto|cmo|chro|coo|cio)s?\b', re.I)
CXO_CAT = re.compile(r'c[- ]?suite|\bcxo', re.I)


def is_cxo(r):
    return bool(CXO_NAME.search(r.get('programme_name', '')) or CXO_CAT.search(r.get('school_category') or ''))


STOP = set('the and for of in to a an with on at by from programme program course certificate executive '
           'online batch cohort de la le les et des du en pour une un'.split())


def tokens(s):
    s = re.sub(r'\(.*?\)|\[.*?\]', ' ', (s or '').lower())
    s = re.sub(r'batch[\s\-]*\d+|cohort\s*\d+|\b20\d\d\b', ' ', s)
    return [w for w in re.findall(r'[a-z0-9àâäçéèêëîïôöùûüœ]+', s) if len(w) > 2 and w not in STOP]


def name_score(name, hay):
    """share of the programme name's words found in hay (0..1)"""
    t = tokens(name)
    if not t:
        return 1.0
    h = ' ' + ' '.join(tokens(hay)) + ' '
    return sum(1 for w in t if f' {w} ' in h or (len(w) > 5 and w[:-1] in h)) / len(t)
