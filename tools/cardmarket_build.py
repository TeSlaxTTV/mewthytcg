"""Dagelijks: koppelt elke kaart aan het juiste Cardmarket-product en bewaart de officiële Cardmarket-prijzen.
Bronnen: Cardmarket productcatalogus + prijslijst (openbaar) en de open TCGdex-kaartendatabase."""
import json, re, glob, os, sys, urllib.request, collections, datetime

BASE = 'https://downloads.s3.cardmarket.com/productCatalog/'
TCG = sys.argv[1] if len(sys.argv) > 1 else '/tmp/tcgdex'

def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=180) as r:
        return json.loads(r.read())

products = get(BASE + 'productList/products_singles_6.json')['products']
guide = get(BASE + 'priceGuide/price_guide_6.json')
prices = {p['idProduct']: p for p in guide['priceGuides']}
prod = {p['idProduct']: p for p in products}

def base_name(n):  # "Sylveon EX [Dress Up | Precious Ribbon]" -> "sylveonex"
    n = re.sub(r'\[.*?\]|\(.*?\)', '', n or '')
    return re.sub(r'[^a-z0-9]', '', n.lower().replace('é', 'e'))

def num_key(lid):
    m = re.match(r'^([A-Za-z-]*)(\d+)([A-Za-z]*)$', lid)
    return (m.group(1).upper(), int(m.group(2)), m.group(3)) if m else (lid, 0, '')

# --- TCGdex-kaarten inlezen ---
cards = []
setid_cache = {}
for f in glob.glob(os.path.join(TCG, 'data', '*', '*', '*.ts')):
    setfile = os.path.dirname(f) + '.ts'
    if setfile not in setid_cache:
        try:
            m = re.search(r'\bid:\s*"([^"]+)"', open(setfile, encoding='utf-8').read())
            setid_cache[setfile] = m.group(1) if m else None
        except OSError:
            setid_cache[setfile] = None
    sid = setid_cache[setfile]
    if not sid:
        continue
    t = open(f, encoding='utf-8').read()
    nm = re.search(r'name:\s*\{[^}]*?en:\s*(["\'])(.+?)\1', t, re.S)
    cm = re.search(r'thirdParty:\s*\{[^}]*?cardmarket:\s*(\d+)', t, re.S)
    cards.append({'set': sid, 'lid': os.path.basename(f)[:-3], 'name': nm.group(2) if nm else '', 'cm': int(cm.group(1)) if cm else None})

by_id = collections.defaultdict(list)
for c in cards:
    if c['cm']:
        by_id[c['cm']].append(c)

# --- welke Cardmarket-uitbreiding hoort bij welke TCGdex-set (meerderheid van de zekere koppelingen) ---
votes = collections.defaultdict(collections.Counter)
for pid, group in by_id.items():
    if len(group) == 1 and pid in prod:
        votes[group[0]['set']][prod[pid]['idExpansion']] += 1
set_exp = {s: v.most_common(1)[0][0] for s, v in votes.items()}
exp_products = collections.defaultdict(list)
for p in products:
    exp_products[p['idExpansion']].append(p)

result = {}
stats = collections.Counter()
used = set()
def assign(c, pid, how):
    result.setdefault(c['set'], {})[c['lid']] = pid
    used.add(pid); stats[how] += 1

# 1. zekere koppelingen: product hoort bij precies één kaart
for pid, group in by_id.items():
    if len(group) == 1 and pid in prod:
        assign(group[0], pid, 'zeker')

# 2. hetzelfde nummer bij meerdere kaarten: versies binnen dezelfde set en kaarttekst op volgorde zetten
for pid, group in by_id.items():
    if len(group) < 2:
        continue
    if pid not in prod:
        stats['onbekend product'] += len(group); continue
    meta = prod[pid]['idMetacard']
    for sid, sgroup in collections.defaultdict(list, {s: [c for c in group if c['set'] == s] for s in {c['set'] for c in group}}).items():
        exp = set_exp.get(sid)
        cands = sorted([p['idProduct'] for p in exp_products.get(exp, []) if p['idMetacard'] == meta], key=int)
        sgroup = sorted(sgroup, key=lambda c: num_key(c['lid']))
        # alleen als het aantal versies exact klopt met het aantal kaarten met die tekst in deze set
        same_text = [c for c in cards if c['set'] == sid and c['cm'] and c['cm'] in prod and prod[c['cm']]['idMetacard'] == meta]
        same_text = sorted({(c['lid']): c for c in same_text}.values(), key=lambda c: num_key(c['lid']))
        if exp and len(cands) == len(same_text) and len(cands) >= len(sgroup):
            order = {c['lid']: i for i, c in enumerate(same_text)}
            for c in sgroup:
                assign(c, cands[order[c['lid']]], 'volgorde')
        else:
            stats['dubbel, niet zeker'] += len(sgroup)

# 3. kaarten zonder Cardmarket-nummer: enkel als er in die set precies één ongebruikt product met die naam is
for c in cards:
    if c['cm'] or c['set'] in result and c['lid'] in result[c['set']]:
        continue
    exp = set_exp.get(c['set'])
    if not exp:
        stats['geen nummer, set onbekend'] += 1; continue
    bn = base_name(c['name'])
    cands = [p['idProduct'] for p in exp_products[exp] if base_name(p['name']) == bn and p['idProduct'] not in used]
    if len(cands) == 1:
        assign(c, cands[0], 'naam')
    else:
        stats['geen nummer, niet zeker'] += 1

# --- prijzen van de gekoppelde producten ---
def r2(v):
    return None if v is None else round(float(v), 2)
pr = {}
for s in result.values():
    for pid in s.values():
        g = prices.get(pid)
        if g:
            pr[pid] = [r2(g.get('trend')), r2(g.get('avg1')), r2(g.get('avg7')), r2(g.get('avg30')), r2(g.get('avg')),
                       r2(g.get('trend-holo')), r2(g.get('avg7-holo')), r2(g.get('avg30-holo'))]

os.makedirs('data', exist_ok=True)
out = {'updated': guide.get('createdAt'), 'fields': ['trend', 'avg1', 'avg7', 'avg30', 'avg', 'trendHolo', 'avg7Holo', 'avg30Holo'],
       'ids': result, 'prices': {str(k): v for k, v in pr.items()}}
json.dump(out, open('data/cm.json', 'w'), separators=(',', ':'))

def show(s, l):
    pid = result.get(s, {}).get(l)
    return {'kaart': s + ' ' + l, 'product': pid, 'naam': prod.get(pid, {}).get('name'), 'prijs': pr.get(pid)}
report = {'gemaakt': datetime.datetime.utcnow().isoformat() + 'Z', 'prijslijst': guide.get('createdAt'), 'kaarten': len(cards),
          'gekoppeld': sum(len(v) for v in result.values()), 'met prijs': len(pr), 'details': dict(stats),
          'voorbeelden': [show('g1', 'RC21'), show('g1', 'RC32'), show('svp', '200'), show('mep', '040'), show('sv03.5', '199'), show('hgss1', '4'), show('hgss1', '123')]}
json.dump(report, open('data/cm-report.json', 'w'), indent=1, ensure_ascii=False)
print(json.dumps(report, indent=1, ensure_ascii=False))
