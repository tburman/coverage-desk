#!/usr/bin/env python3
"""Take a screenshot of each linked article, for build_desk.py --shots.

  python3 capture_shots.py coverage.json -o shots [--minutes 8] [--retry]

Opens each link once in this workspace's own browser: no screenshot service is involved.
Finished pages are kept, so running it again carries on where it stopped (exit code 4
means there is more to do). A page that refuses an automated browser is recorded as
refused and left alone; the browser never disguises itself. --retry tries failures again.
"""
import argparse, asyncio, hashlib, io, ipaddress, json, os, re, shutil, sys, time
from urllib.parse import urlparse

W, H = 1000, 750
WALL = re.compile(r'just a moment|access denied|attention required|are you (a )?(human|robot)|verify you|captcha|unusual (activity|traffic)|temporarily restricted|forbidden|error 40\d|page not found|\b404\b', re.I)
REJECT = re.compile(r'^\s*(reject( all)?( cookies)?|decline( all)?|(accept |use )?(only )?(necessary|essential)( cookies)?( only)?|continue without accepting)\s*$', re.I)
SOCIAL = ('instagram.com', 'facebook.com', 'fb.watch', 'x.com', 'twitter.com', 'linkedin.com', 'lnkd.in', 'threads.net', 'threads.com', 'tiktok.com')
FILES = ('we.tl', 'wetransfer.com', 'dropbox.com')
# Pages that wrap a scanned clipping: take the scan itself, not the viewer around it.
SCANS = ('drive.google.com', 'myimpact.in')
on = lambda u, sites: any((urlparse(u).hostname or '').lower() == d or (urlparse(u).hostname or '').lower().endswith('.' + d) for d in sites)
name_of = lambda u: hashlib.sha1(u.encode()).hexdigest()[:16] + '.jpg'

def allowed(u):
    """Public web pages only: a spreadsheet link must not reach this machine or its network."""
    p = urlparse(u); h = (p.hostname or '').lower()
    if p.scheme not in ('http', 'https') or '.' not in h or h.endswith(('.local', '.internal', '.localhost', '.lan')): return False
    try: return ipaddress.ip_address(h).is_global
    except ValueError: return True

def skip(u):
    """Links not worth opening, and why."""
    return 'not a public web page' if not allowed(u) else 'social posts need a login' if on(u, SOCIAL) else 'a file download, not a page' if on(u, FILES) else ''

LOGIN = """()=>{const seen=e=>{const r=e.getBoundingClientRect();return r.width>80&&r.height>12&&getComputedStyle(e).visibility!=='hidden'};
 if([...document.querySelectorAll('input[type=password]')].some(seen))return true;
 return [...document.querySelectorAll('[role=dialog],dialog[open]')].some(d=>seen(d)&&/\\b(log ?in|sign ?(in|up)|join now)\\b/i.test(d.innerText||''))}"""
# The first picture shaped like an article; a thin strip across the top is only a front-page pointer to it.
PICK = """()=>{const every=[...document.images].filter(i=>i.src),all=every.filter(i=>i.complete&&i.naturalWidth>300&&i.naturalHeight>100);
 document.querySelectorAll('[data-scan]').forEach(e=>e.removeAttribute('data-scan'));
 const best=all.find(i=>i.naturalHeight/i.naturalWidth>=.35)||all[0];if(!best)return null;
 const same=all.filter(i=>i.src===best.src).sort((a,b)=>b.getBoundingClientRect().width-a.getBoundingClientRect().width)[0];same.setAttribute('data-scan','1');
 return {src:best.src,seen:same.getBoundingClientRect().width>250,done:every.every(i=>i.complete)}}"""
async def scan(page, path):
    """Save the clipping inside a viewer page: full width from the top, where the headline is."""
    from PIL import Image
    got = None
    for n in range(30):
        got = await page.evaluate(PICK)
        if got and (got['done'] or n > 20): break
        await page.wait_for_timeout(700)
    if not got: return "the clipping didn't load"
    raw = b''
    if got['src'].startswith('http') and allowed(got['src']):  # the picture itself, without the viewer's buttons over it
        r = await page.context.request.get(got['src'], timeout=20000)
        if r.ok and r.headers.get('content-type', '').startswith('image/'): raw = await r.body()
    if not raw:
        if not got['seen']: return "the clipping didn't load"
        await page.wait_for_timeout(700)
        raw = await page.locator('[data-scan]').first.screenshot(type='png', timeout=20000, animations='disabled')
    im = Image.open(io.BytesIO(raw)).convert('RGB')
    out = Image.new('RGB', (W, H), '#f4ecd8')
    if im.height / im.width >= H / W: im = im.resize((W, round(im.height * W / im.width)), Image.LANCZOS); out.paste(im, (0, 0))
    else: im = im.resize((W, round(im.height * W / im.width)), Image.LANCZOS); out.paste(im, (0, (H - im.height) // 2))
    out.save(path, quality=88)
    return ''

async def shoot(ctx, url, path):
    """'' when the picture was saved, otherwise why not."""
    from PIL import Image, ImageStat
    page = await ctx.new_page()
    try:
        r = await page.goto(url, wait_until='domcontentloaded', timeout=30000)
        if r and r.status in (401, 403, 429, 451): return f'the site refused ({r.status})'
        if r and r.status >= 400: return f'the page is missing or broken ({r.status})'
        await page.wait_for_timeout(2500)
        if not allowed(page.url): return 'not a public web page'
        if on(url, SCANS): return await scan(page, path)
        if WALL.search(await page.title() or ''): return 'the site refused'
        if urlparse(url).path.strip('/') and not urlparse(page.url).path.strip('/') and not urlparse(page.url).query and not urlparse(page.url).fragment: return 'the link now goes to the home page'
        try:
            b = page.get_by_role('button', name=REJECT).first
            if await b.is_visible(): await b.click(timeout=1500); await page.wait_for_timeout(400)
        except Exception: pass
        # Tall adverts can push the story out of the picture: bring the headline up.
        await page.evaluate("()=>{const h=[...document.querySelectorAll('h1')].find(e=>e.offsetHeight&&e.innerText.trim().length>15);const t=h?h.getBoundingClientRect().top:0;if(t>420)scrollBy({top:t-260,behavior:'instant'})}")
        await page.wait_for_timeout(900)
        if await page.evaluate(LOGIN): return 'needs a login'
        raw = await page.screenshot(type='jpeg', quality=85, timeout=20000, animations='disabled')
        im = Image.open(io.BytesIO(raw)).convert('RGB')
        if ImageStat.Stat(im.convert('L')).stddev[0] < 6: return 'the page came up blank'
        im.save(path, quality=85)
        return ''
    except Exception as e:
        return 'took too long' if 'Timeout' in type(e).__name__ else "couldn't be opened"
    finally:
        try: await page.close()
        except Exception: pass

async def run(urls, out, log, minutes):
    from playwright.async_api import async_playwright
    end, q = time.time() + minutes * 60, list(urls)
    hosts, no = {}, {}
    async with async_playwright() as p:
        px = os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy')
        kw = {'proxy': {'server': px}} if px else {}
        try: b = await p.chromium.launch(**kw)
        except Exception:
            exe = shutil.which('google-chrome') or shutil.which('chromium') or shutil.which('chromium-browser')
            if not exe: raise SystemExit('No browser here to take screenshots with. Build without --shots.')
            b = await p.chromium.launch(executable_path=exe, **kw)
        async def worker():
            while q and time.time() < end:
                # At most two pages of one site at a time.
                u = next((x for x in q if hosts.get(urlparse(x).hostname, 0) < 2), None)
                if u is None: await asyncio.sleep(.3); continue
                q.remove(u); h = urlparse(u).hostname
                # A site that has refused three times and never said yes has made itself clear.
                if no.get(h, 0) >= 3: log[u] = 'the site refused'; continue
                hosts[h] = hosts.get(h, 0) + 1
                ctx = await b.new_context(viewport={'width': W, 'height': H}, accept_downloads=False, permissions=[])
                try: why = await asyncio.wait_for(shoot(ctx, u, os.path.join(out, name_of(u))), 70)
                except asyncio.TimeoutError: why = 'took too long'
                finally: await ctx.close(); hosts[h] -= 1
                log[u] = why
                if not why: no[h] = -10 ** 6
                elif 'refused' in why or why == 'needs a login': no[h] = no.get(h, 0) + 1
                with open(os.path.join(out, 'log.json'), 'w', encoding='utf-8') as f: json.dump(log, f, ensure_ascii=False, indent=1)
        await asyncio.gather(*[worker() for _ in range(4)])
        await b.close()
    return len(q)

def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('coverage'); a.add_argument('-o', '--out', default='shots'); a.add_argument('--minutes', type=float, default=8); a.add_argument('--retry', action='store_true')
    a = a.parse_args()
    with open(a.coverage, encoding='utf-8') as f: rows = json.load(f)['rows']
    os.makedirs(a.out, exist_ok=True)
    lp, log = os.path.join(a.out, 'log.json'), {}
    if os.path.exists(lp):
        with open(lp, encoding='utf-8') as f: log = json.load(f)
    if a.retry: log = {u: w for u, w in log.items() if not w}
    urls = list(dict.fromkeys(r['u'] for r in rows if r.get('u')))
    for u in urls:
        if skip(u): log[u] = skip(u)
    todo = [u for u in urls if u not in log or (not log[u] and not os.path.exists(os.path.join(a.out, name_of(u))))]
    left = asyncio.run(run(todo, a.out, log, a.minutes)) if todo else 0
    good = sum(1 for r in rows if r.get('u') and log.get(r['u']) == '')
    nolink = sum(1 for r in rows if not r.get('u'))
    print(f'Screenshots: {good} of {len(rows)} articles')
    if nolink: print(f'  no link in the file: {nolink}')
    why = {}
    for u in urls:
        if log.get(u): why.setdefault(log[u], {}).setdefault(urlparse(u).hostname, []).append(u)
    for w, hs in sorted(why.items(), key=lambda x: -sum(map(len, x[1].values()))):
        print(f'  {w}: ' + ', '.join(f'{h} ({len(v)})' for h, v in sorted(hs.items(), key=lambda x: -len(x[1]))[:10]))
    if left: print(f'NOT FINISHED: {left} links still to open. Run the same command again.'); sys.exit(4)

if __name__ == '__main__': main()
