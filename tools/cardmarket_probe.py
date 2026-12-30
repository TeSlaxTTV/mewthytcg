import json, urllib.request, os
BASE = 'https://downloads.s3.cardmarket.com/productCatalog/'
urls = {
  'products': BASE + 'productList/products_singles_6.json',
  'prices': BASE + 'priceGuide/price_guide_6.json',
  'expansions': BASE + 'productList/expansions_6.json',
}
out = {}
for k, u in urls.items():
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=120) as r:
            raw = r.read()
        d = json.loads(raw)
        info = {'url': u, 'bytes': len(raw), 'type': type(d).__name__}
        if isinstance(d, dict):
            info['keys'] = list(d.keys())
            for kk, vv in d.items():
                if isinstance(vv, list):
                    info['list_key'] = kk; info['count'] = len(vv); info['sample'] = vv[:5]
                    if k == 'products':
                        info['sylveon'] = [p for p in vv if 'Sylveon' in str(p.get('name', '')) and 'EX' in str(p.get('name', ''))][:12]
                    if k == 'prices':
                        info['ids'] = [p for p in vv if p.get('idProduct') in (288530, 288470, 288461)]
                    break
                else:
                    info.setdefault('scalars', {})[kk] = vv
        out[k] = info
    except Exception as e:
        out[k] = {'url': u, 'error': repr(e)}
os.makedirs('data', exist_ok=True)
json.dump(out, open('data/cm-probe.json', 'w'), indent=1, ensure_ascii=False, default=str)
