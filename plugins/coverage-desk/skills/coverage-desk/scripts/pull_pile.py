#!/usr/bin/env python3
"""Turn the piles a user made on their desk back into articles.

  python3 pull_pile.py coverage-desk.html --layout layout.json                      list the piles
  python3 pull_pile.py coverage-desk.html --layout layout.json --pile "Client slide" -o picks
  python3 pull_pile.py coverage-desk.html --layout layout.json --selected -o picks

The page is the desk itself: the built file, or the artifact's index.html as downloaded.
layout.json is the user's saved "layout" document from the artifact's storage, in whatever
wrapping the storage tool gave it. Writes picks/picks.json (the articles, in the order they
were picked) and one picture each: full size from --shots if it's still around, otherwise
the small one from the desk. picks.json also works as input to capture_shots.py.
"""
import argparse, base64, hashlib, io, json, os, re, sys

TONE = {'neg': 'Negative', 'neu': 'Neutral', 'pos': 'Positive'}
def stop(m): sys.exit('STOPPED: ' + m)

def find_layout(text):
    """The newest saved layout in the text: bare JSON, a wrapped document, or one document per line."""
    found = []
    def look(v):
        if isinstance(v, dict):
            if isinstance(v.get('pos'), dict) and 'by' in v: found.append(v)
            else: [look(x) for x in v.values()]
        elif isinstance(v, list): [look(x) for x in v]
    try: look(json.loads(text))
    except ValueError:
        for line in text.splitlines():
            if line.strip().startswith(('{', '[')):
                try: look(json.loads(line))
                except ValueError: pass
    if not found: stop('no saved desk in the layout file. The user may not have changed anything on the desk yet.')
    return max(found, key=lambda v: v.get('at') or 0)

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('page'); p.add_argument('--layout', required=True)
    p.add_argument('--pile', action='append', default=[]); p.add_argument('--selected', action='store_true')
    p.add_argument('--shots'); p.add_argument('-o', '--out', default='picks')
    a = p.parse_args()
    with open(a.page, encoding='utf-8') as f: m = re.search(r'<script type="application/json" id="data">(.*?)</script>', f.read(), re.S)
    if not m: stop('that page is not a coverage desk')
    desk = json.loads(m[1]); rows = {r['id']: r for r in desk['rows']}
    with open(a.layout, encoding='utf-8') as f: lay = find_layout(f.read())
    gone = set(lay.get('out') or [])
    live = lambda ids: [i for i in ids or [] if i in rows and i not in gone]
    piles = [(q['name'], live(q['ids'])) for q in lay.get('piles') or []]
    piles = [q for q in piles if q[1]]; sel = live(lay.get('sel'))
    if not a.pile and not a.selected:
        print(f"{desk['name']}: {len(rows)} articles" + (f', {len(gone & set(rows))} removed by the user' if gone & set(rows) else ''))
        for n, ids in piles: print(f'  Pile "{n}": {len(ids)}')
        print(f'  Selected now: {len(sel)}' if sel else '  Nothing selected now'); return
    ids = []
    for want in a.pile:
        hit = [q for q in piles if q[0].lower() == want.strip().lower()] or [q for q in piles if want.strip().lower() in q[0].lower()]
        if len(hit) != 1: stop(('no pile' if not hit else 'more than one pile') + f' called "{want}". Piles: ' + (', '.join(f'"{n}"' for n, _ in piles) or 'none'))
        ids += hit[0][1]
    if a.selected:
        if not sel: stop('nothing is selected on the desk')
        ids += sel
    ids = list(dict.fromkeys(ids))
    os.makedirs(a.out, exist_ok=True)
    pics, sheets, out = desk.get('shots'), {}, []
    for n, i in enumerate(ids, 1):
        r = {k: v for k, v in rows[i].items() if k not in ('p', 'w')}
        file, kind = os.path.join(a.out, f'{n:02}.jpg'), None
        full = os.path.join(a.shots, hashlib.sha1(r['u'].encode()).hexdigest()[:16] + '.jpg') if a.shots and r.get('u') else ''
        if full and os.path.exists(full):
            with open(full, 'rb') as s, open(file, 'wb') as d: d.write(s.read())
            kind = 'full'
        elif pics and 'p' in rows[i]:
            from PIL import Image
            per = pics['across'] * pics['down']; s, k = divmod(rows[i]['p'], per)
            if s not in sheets: sheets[s] = Image.open(io.BytesIO(base64.b64decode(pics['sheets'][s].split(',', 1)[1]))).convert('RGB')
            w, h = sheets[s].width // pics['across'], sheets[s].height // pics['down']; x, y = k % pics['across'] * w, k // pics['across'] * h
            sheets[s].crop((x, y, x + w, y + h)).save(file, quality=90); kind = 'small'
        if kind: r['picture'], r['size'] = file, kind
        elif rows[i].get('w'): r['no_picture'] = rows[i]['w']
        out.append(r)
        tone = TONE.get(r.get('s') or r.get('g'), '') + ('' if r.get('s') else ' (judged by Claude)')
        print(f"{n}. {r['t']}\n   " + ' | '.join(x for x in (r.get('o'), r.get('d'), f"reach {r['r']:,}" if 'r' in r else '', tone, f"picture: {kind}" if kind else 'no picture: ' + r.get('no_picture', 'none on the desk'), r.get('u')) if x))
    with open(os.path.join(a.out, 'picks.json'), 'w', encoding='utf-8') as f: json.dump({'name': ', '.join(a.pile) or 'Selected', 'from': desk['name'], 'rows': out}, f, ensure_ascii=False, indent=1)
    print(f"\n{len(out)} articles in {a.out}/picks.json")
    small = sum(r.get('size') == 'small' for r in out)
    if small: print(f'{small} pictures are the small desk copies. For a slide, run capture_shots.py {a.out}/picks.json -o shots, then this again with --shots shots.')

if __name__ == '__main__': main()
