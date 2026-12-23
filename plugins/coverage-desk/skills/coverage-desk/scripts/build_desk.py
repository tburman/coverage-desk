#!/usr/bin/env python3
"""Put the articles into the desk template and check the finished page is whole.

  python3 build_desk.py coverage.json -o coverage-desk.html [--ratings ratings.json] [--shots shots]

ratings.json holds Claude's own judgements for the articles the file doesn't rate,
by group id from "to_judge": {"j1": "neu", "j2": "pos", ...}. The build stops if any
are missing, and never lets one replace a rating from the file.

--shots is the folder from capture_shots.py. The pictures are packed into the page, so
the finished desk loads nothing from the web.
"""
import argparse, base64, hashlib, io, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
MARK = '__COVERAGE_DATA__'
WORDS = {'neg': 'neg', 'negative': 'neg', 'neu': 'neu', 'neutral': 'neu', 'pos': 'pos', 'positive': 'pos'}
def stop(msg): sys.exit('NOT BUILT: ' + msg)

def add_ratings(cov, ratings):
    groups = {g['id']: g for g in cov.get('to_judge', [])}
    bad = [k for k in ratings if k not in groups]
    if bad: stop('unknown ids in the ratings: ' + ', '.join(bad[:8]))
    odd = [f'{k}={v}' for k, v in ratings.items() if str(v).lower() not in WORDS]
    if odd: stop('ratings must be neg, neu or pos: ' + ', '.join(odd[:8]))
    missing = [k for k in groups if k not in ratings]
    if missing: stop(f"{len(missing)} of {len(groups)} unrated headlines still need Claude's judgement: " + ', '.join(missing[:12]))
    for k, v in ratings.items():
        for i in groups[k]['rows']:
            if 's' in cov['rows'][i]: stop(f'{k} would replace a rating from the file')
            cov['rows'][i]['g'] = WORDS[str(v).lower()]

def with_ids(rows):
    """Ids come from the article itself, so a rebuilt desk keeps the user's saved arrangement."""
    seen, out = {}, []
    for r in rows:
        h = hashlib.sha1('|'.join((r['t'], r.get('o', ''), r.get('d', ''), r.get('u', ''))).encode()).hexdigest()[:10]
        seen[h] = n = seen.get(h, 0) + 1
        out.append({'id': h + (f'-{n}' if n > 1 else ''), **{k: v for k, v in r.items() if k != 'at'}})
    return out

def embed(data):
    """JSON that can't close the script tag it sits in, whatever a cell contains."""
    s = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    s = re.sub('[\ud800-\udfff\ufffd]', '', s)  # broken characters, which the artifact publisher refuses
    return s.replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')

PAGE_LIMIT = 14_000_000  # an artifact page can be 16 MiB
def add_shots(rows, folder):
    """Pack the pictures many to a sheet; r['p'] is an article's place, r['w'] why it has none."""
    from PIL import Image
    with open(os.path.join(folder, 'log.json'), encoding='utf-8') as f: log = json.load(f)
    path = lambda u: os.path.join(folder, hashlib.sha1(u.encode()).hexdigest()[:16] + '.jpg')
    place = {}
    for r in rows:
        u = r.get('u')
        if not u: continue
        if log.get(u) == '' and os.path.exists(path(u)): r['p'] = place.setdefault(u, len(place))
        else: r['w'] = log.get(u) or 'not captured'
    if not place: return None
    urls, across, down = list(place), 4, 6
    for w, q in ((480, 72), (480, 58), (400, 58), (320, 58), (260, 55), (200, 50)):
        h, sheets = w * 3 // 4, []
        if len(urls) * w * h > 66_000_000 and w > 200: continue  # total picture area: keeps big desks light to draw
        for i in range(0, len(urls), across * down):
            sheet = Image.new('RGB', (w * across, h * down), '#e8dfca')
            for k, u in enumerate(urls[i:i + across * down]):
                with Image.open(path(u)) as im: sheet.paste(im.convert('RGB').resize((w, h), Image.LANCZOS), (k % across * w, k // across * h))
            b = io.BytesIO(); sheet.save(b, 'JPEG', quality=q, optimize=True, progressive=False)
            sheets.append('data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode())
        if sum(map(len, sheets)) < PAGE_LIMIT: return {'across': across, 'down': down, 'sheets': sheets}
    stop('the screenshots are too large for one page')

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('coverage'); p.add_argument('-o', '--out', default='coverage-desk.html'); p.add_argument('--ratings'); p.add_argument('--shots')
    p.add_argument('--template', default=os.path.join(HERE, '..', 'assets', 'desk-template.html'))
    a = p.parse_args()
    with open(a.coverage, encoding='utf-8') as f: cov = json.load(f)
    if not cov.get('rows'): stop('there are no articles in ' + a.coverage)
    ratings = {}
    if a.ratings:
        with open(a.ratings, encoding='utf-8') as f: ratings = json.load(f)
    add_ratings(cov, ratings)
    with open(a.template, encoding='utf-8') as f: page = f.read()
    if page.count(MARK) != 1: stop(f'the template should hold {MARK} once')
    data = {'name': cov['name'], 'rows': with_ids(cov['rows']), 'cols': cov['cols'], 'total': cov['total'], 'dup': cov['dup']}
    if a.shots:
        pics = add_shots(data['rows'], a.shots)
        if pics: data['shots'] = pics
        else:
            print('No screenshots could be used, so this desk has none.')
            for r in data['rows']: r.pop('w', None)
    before, after = page.split(MARK)
    raw = (before + embed(data) + after).encode('utf-8')
    with open(a.out, 'wb') as f: f.write(raw)
    # Read it back: the whole page has to be there, with every article in it.
    with open(a.out, 'rb') as f: back = f.read()
    text = back.decode('utf-8')
    m = re.search(r'<script type="application/json" id="data">(.*?)</script>', text, re.S)
    if back != raw or not text.startswith('<!DOCTYPE html>') or not text.rstrip().endswith('</html>') or not m: stop('the written page is incomplete')
    n = len(json.loads(m[1])['rows'])
    if n != len(cov['rows']) or len({r['id'] for r in data['rows']}) != n: stop(f"the page holds {n} articles, not {len(cov['rows'])}")
    mine = sum('s' not in r for r in cov['rows'])
    shot = sum('p' in r for r in data['rows'])
    if shot: print(f'  with a screenshot: {shot}, words only: {n - shot}')
    print(f'Built {a.out}\n  clippings: {n} (rated by the file: {n - mine}, judged by Claude: {mine})\n  bytes: {len(back)}\n  sha256: {hashlib.sha256(back).hexdigest()}')

if __name__ == '__main__': main()
