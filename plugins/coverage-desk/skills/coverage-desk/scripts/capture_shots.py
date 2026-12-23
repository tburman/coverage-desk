#!/usr/bin/env python3
"""Take a picture of each linked article, for build_desk.py --shots.

  python3 capture_shots.py coverage.json -o shots [--minutes 8] [--retry]
  python3 capture_shots.py coverage.json -o shots --add taken.json      # pictures taken in another browser: {link: image file}
  python3 capture_shots.py coverage.json -o shots --refused             # lists the links worth trying there

Opens each link in this workspace's own browser: no screenshot service is involved.
Public social posts are opened as the network's own embed, the version it offers for
showing on other sites, and YouTube links use the thumbnail its embed service gives.
Finished pages are kept, so running it again carries on where it stopped (exit code 4
means there is more to do). A site that refuses an automated browser is recorded as
refused and left alone; the browser never disguises itself. --retry tries the other
failures again.
"""
import argparse, asyncio, hashlib, io, ipaddress, json, os, re, shutil, sys, time
from urllib.parse import parse_qs, quote, urlparse

W, H = 1000, 750
WALL = re.compile(r'just a moment|access denied|attention required|are you (a )?(human|robot)|verify you|captcha|unusual (activity|traffic)|temporarily restricted|forbidden|error 40\d|page not found|\b404\b', re.I)
REJECT = re.compile(r'^\s*(reject( all)?( cookies)?|decline( all)?|(accept |use )?(only )?(necessary|essential)( cookies)?( only)?|continue without accepting)\s*$', re.I)
# Adverts, trackers and video players: slow, and they'd learn which articles were opened.
JUNK = re.compile(r'^https?://([^/?#]+\.)?(doubleclick\.net|googlesyndication\.com|googletagservices\.com|googletagmanager\.com|google-analytics\.com|adservice\.google\.com|amazon-adsystem\.com|adnxs\.com|criteo\.(com|net)|taboola\.com|outbrain\.com|pubmatic\.com|rubiconproject\.com|openx\.net|casalemedia\.com|smartadserver\.com|3lift\.com|teads\.tv|mgid\.com|adsafeprotected\.com|moatads\.com|scorecardresearch\.com|chartbeat\.(com|net)|quantserve\.com|hotjar\.com|clarity\.ms|izooto\.com|onesignal\.com|vdo\.ai|unibots\.in|colombiaonline\.com|connect\.facebook\.net)(:\d+)?/|^[^?#]+\.(mp4|webm|m3u8|mpd|ts|m4s)([?#]|$)')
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

def embed(u):
    """The network's own embed of a public post, or ''."""
    p, n = urlparse(u), lambda rx, t: re.search(rx, t)
    if on(u, ('instagram.com',)):
        m = n(r'/(p|reel|tv)s?/([\w-]+)', p.path); return f'https://www.instagram.com/{m[1]}/{m[2]}/embed/' if m else ''
    if on(u, ('x.com', 'twitter.com')):
        m = n(r'/status(?:es)?/(\d+)', p.path); return f'https://platform.twitter.com/embed/Tweet.html?dnt=true&id={m[1]}' if m else ''
    if on(u, ('linkedin.com',)):
        m = n(r'(activity|share|ugcPost)(?:[-:]|%3A)(\d{15,})', u); return f'https://www.linkedin.com/embed/feed/update/urn:li:{m[1]}:{m[2]}' if m else ''
    if on(u, ('facebook.com', 'fb.watch')) and (p.path.strip('/') or p.query):
        return 'https://www.facebook.com/plugins/post.php?show_text=true&width=500&href=' + quote(u, safe='')
    return ''
SOCIAL = ('instagram.com', 'facebook.com', 'fb.watch', 'x.com', 'twitter.com', 'linkedin.com', 'lnkd.in', 'threads.net', 'threads.com', 'tiktok.com')
def video(u):
    p = urlparse(u)
    return on(u, ('youtu.be',)) and len(p.path) > 5 or on(u, ('youtube.com',)) and bool(re.match(r'/(shorts|live|embed)/.', p.path) or p.path == '/watch' and parse_qs(p.query).get('v'))

def skip(u):
    """Links not worth opening, and why."""
    if not allowed(u): return 'not a public web page'
    if on(u, SOCIAL) and not embed(u): return 'this kind of social link needs a login'
    return 'a file download, not a page' if on(u, FILES) else ''

# Everything in view has arrived: pictures, fonts, and a page that has stopped changing shape.
READY = """()=>{const v=[...document.images].filter(i=>{const r=i.getBoundingClientRect();return r.width>60&&r.height>40&&r.top<innerHeight&&r.bottom>0});
 return [document.readyState!=='loading'&&v.every(i=>i.complete)&&document.fonts.status==='loaded',document.body?Math.round(document.body.innerText.length/400)*400+'/'+v.length+'/'+Math.round((document.querySelector('h1')||document.body).getBoundingClientRect().top):'']}"""
# Is something laid over the story? Looks at a grid of points for a floating layer that isn't the article itself.
# With 'close' it presses that layer's own close button, as a reader would, and nothing that agrees to anything.
COVER = """close=>{const hit=new Map();let n=0;
 for(const x of [.2,.35,.5,.65,.8])for(const y of [.3,.45,.6,.75]){let e=document.elementFromPoint(innerWidth*x,innerHeight*y),f=null;
  for(;e&&e!==document.body&&e!==document.documentElement;e=e.parentElement){const p=getComputedStyle(e).position;if(p==='fixed'||e.matches('dialog[open],[aria-modal=true]'))f=e}
  if(f&&!f.querySelector('article,h1')){n++;hit.set(f,1)}}
 if(n<7)return '';
 const text=[...hit.keys()].map(f=>f.innerText||'').join(' '),login=/\\b(log ?in|sign ?(in|up)|subscribe|register|join now)\\b/i.test(text)||[...hit.keys()].some(f=>f.querySelector('input[type=password]'));
 if(close){const seen=e=>{const r=e.getBoundingClientRect();return r.width>6&&r.height>6&&getComputedStyle(e).visibility!=='hidden'};
  const fixed=[...document.querySelectorAll('button,a,span,div,i,img,svg,[role=button]')].filter(e=>seen(e)&&e.getBoundingClientRect().width<200&&e.getBoundingClientRect().height<90);
  const said=e=>((e.innerText||'').trim()||e.getAttribute('aria-label')||e.title||e.alt||'').trim();
  const layer=e=>{for(;e;e=e.parentElement)if(getComputedStyle(e).position==='fixed')return true;return false};
  const b=fixed.find(e=>/^(close( ad)?|dismiss|skip( ad)?|no,? thanks|not now|maybe later|later|[×✕✖xX])( ?[×✕✖xX])?$/.test(said(e).toLowerCase())&&layer(e))||fixed.find(e=>/(^|[-_ ])(close|dismiss)([-_ ]|btn|button|icon|$)/i.test((e.id||'')+' '+(e.getAttribute('class')||''))&&layer(e)&&!(e.tagName==='A'&&/^http/.test(e.getAttribute('href')||'')));
  if(b){b.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));}}
 return login?'login':'popup'}"""
# A headline, a paragraph or a real picture is in view, not just the site's frame.
STORY = """()=>{const v=e=>{const r=e.getBoundingClientRect();return r.width>120&&r.height>12&&r.bottom>0&&r.top<innerHeight};
 return [...document.querySelectorAll('h1,h2,h3,p,article,[class*=title],[class*=head],td,div')].some(e=>v(e)&&[...e.childNodes].filter(n=>n.nodeType===3).map(n=>n.data.trim()).join(' ').length>28||e.tagName==='H1'&&v(e)&&(e.innerText||'').trim().length>15)
  ||[...document.querySelectorAll('img,canvas,iframe,video')].some(e=>v(e)&&e.getBoundingClientRect().width>300&&e.getBoundingClientRect().height>180)}"""
GONE = re.compile(r"may be broken|been removed|no longer available|isn't available|not available|can't be embedded|unavailable|not found|doesn.t exist|no longer exists|content isn", re.I)
# Which slice of a post to show: from the top, unless a long caption would push its picture out of sight.
SLICE = """h=>{const m=[...document.querySelectorAll('img,video')].map(e=>e.getBoundingClientRect()).filter(r=>r.width>220&&r.height>110).sort((a,b)=>a.top-b.top)[0];
 const all=Math.max(document.body.scrollHeight,document.documentElement.scrollHeight);if(!m)return [0,all,null];const t=m.top+scrollY,see=Math.min(h,t+m.height)-t;
 return [see>=Math.min(m.height,h)*.45?0:Math.max(0,Math.min(t-24,t+m.height-h+12)),all,[m.left,t,m.right,t+m.height]]}"""
# The first picture shaped like an article; a thin strip across the top is only a front-page pointer to it.
PICK = """()=>{const every=[...document.images].filter(i=>i.src),all=every.filter(i=>i.complete&&i.naturalWidth>300&&i.naturalHeight>100);
 document.querySelectorAll('[data-scan]').forEach(e=>e.removeAttribute('data-scan'));
 const best=all.find(i=>i.naturalHeight/i.naturalWidth>=.35)||all[0];if(!best)return null;
 const same=all.filter(i=>i.src===best.src).sort((a,b)=>b.getBoundingClientRect().width-a.getBoundingClientRect().width)[0];same.setAttribute('data-scan','1');
 return {src:best.src,seen:same.getBoundingClientRect().width>250,done:every.slice(0,every.indexOf(best)).every(i=>i.complete)&&(best.naturalHeight/best.naturalWidth>=.35||every.every(i=>i.complete))}}"""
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
    keep(out, path)
    return ''

async def settle(page, least, most):
    """Wait until what is in view has loaded and stopped moving: often under a second, never longer than 'most'."""
    t0, was, same = time.time(), None, 0
    while time.time() - t0 < most:
        try: ok, now = await page.evaluate(READY)
        except Exception: ok, now = False, None  # the page is reloading itself
        if now and now.startswith('0/') and now.split('/')[1] == '0': ok = False  # nothing there yet
        same = same + 1 if ok and now == was else 0
        was = now
        if same >= 3 and time.time() - t0 >= least: return
        await page.wait_for_timeout(150)

def refusal(r):
    if r and r.status in (429, 503):
        w = r.headers.get('retry-after', ''); return f'the site asked us to slow down ({r.status})', int(w) if w.isdigit() else 20
    if r and r.status in (401, 403, 451): return f'the site refused ({r.status})', 0
    if r and r.status >= 500: return f'the site had an error ({r.status})', 0
    if r and r.status >= 400: return f'the page is missing or broken ({r.status})', 0
    return '', 0

def keep(im, path):
    im.save(path + '.part', 'JPEG', quality=86); os.replace(path + '.part', path)  # never half a picture

async def post(page, url, path):
    """A public social post, from the network's own embed."""
    from PIL import Image, ImageStat
    r = await page.goto(embed(url), wait_until='domcontentloaded', timeout=30000)
    why, wait = refusal(r)
    if why: return why, wait
    if re.search(r'/(accounts/)?login|/authwall|/checkpoint', urlparse(page.url).path): return 'the site refused', 0
    t0 = time.time()
    while time.time() - t0 < 12:  # the frame arrives first, the post a moment later
        text = (await page.evaluate("()=>document.body?document.body.innerText:''")).strip()
        if len(text) > 25: break
        await page.wait_for_timeout(200)
    await settle(page, .5, 6)
    text = (await page.evaluate("()=>document.body.innerText")).strip()
    h, t0 = H * 560 / W, time.time()
    while True:
        top, tall, pic = await page.evaluate(SLICE, h)
        if not text or not pic and len(text) < 400 and GONE.search(text): return "the post is private, deleted or can't be embedded", 0
        raw = await page.screenshot(type='png', timeout=20000, animations='disabled', full_page=True, clip={'x': 0, 'y': top, 'width': 560, 'height': min(h, max(60, tall - top))})
        im, k = Image.open(io.BytesIO(raw)).convert('RGB'), W / 560
        if ImageStat.Stat(im.convert('L')).stddev[0] < 4: empty = True
        elif not pic: break  # words only, and they are there
        else:  # the space for the picture can be there before the picture is
            x0, y0, x1, y1 = (int(v * k) for v in (pic[0] + 12, max(pic[1] - top, 0) + 12, pic[2] - 12, min(pic[3] - top, h) - 12))
            empty = y1 - y0 > 40 and ImageStat.Stat(im.convert('L').crop((x0, y0, min(x1, im.width), min(y1, im.height)))).stddev[0] < 5
        if not empty: break
        if time.time() - t0 > 7: return "the post's picture didn't load", 0
        await page.wait_for_timeout(600)
    im = im.resize((W, round(im.height * W / im.width)), Image.LANCZOS)
    out = Image.new('RGB', (W, H), 'white'); out.paste(im, (0, 0)); keep(out, path)
    return '', 0

async def thumb(ctx, url, path):
    """A video's own thumbnail, from YouTube's embed service."""
    from PIL import Image
    r = await ctx.request.get('https://www.youtube.com/oembed?format=json&url=' + quote(url, safe=''), timeout=20000)
    why, wait = refusal(r)
    if wait: return why, wait
    if why: return "the video is private, deleted or can't be embedded", 0
    src = (await r.json()).get('thumbnail_url', '')
    if not (urlparse(src).hostname or '').endswith('.ytimg.com'): return 'the video has no thumbnail', 0
    im = None
    for s in dict.fromkeys((re.sub(r'/\w+\.jpg$', '/maxresdefault.jpg', src), src)):
        r = await ctx.request.get(s, timeout=20000)
        if r.ok: im = Image.open(io.BytesIO(await r.body())).convert('RGB'); break
    if not im: return 'the video has no thumbnail', 0
    if abs(im.width / im.height - 4 / 3) < .02:  # the small size has black bars built in
        b = round((im.height - im.width * 9 / 16) / 2); im = im.crop((0, b, im.width, im.height - b))
    k = min(W / im.width, H / im.height); im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    out = Image.new('RGB', (W, H), '#111'); out.paste(im, ((W - im.width) // 2, (H - im.height) // 2)); keep(out, path)
    return '', 0

async def shoot(ctx, url, path):
    """(why, wait): why is '' when the picture was saved; wait is how long the site asked for."""
    from PIL import Image, ImageStat
    if video(url):
        try: return await thumb(ctx, url, path)
        except Exception as e: return ('took too long' if 'Timeout' in type(e).__name__ else "couldn't be opened"), 0
    page = await ctx.new_page()
    try:
        if embed(url): return await post(page, url, path)
        r = await page.goto(url, wait_until='commit', timeout=30000)
        why, wait = refusal(r)
        if why: return why, wait
        # A page that never quite finishes can still be showing its story.
        try: await page.wait_for_load_state('domcontentloaded', timeout=20000)
        except Exception: pass
        await settle(page, .8, 4)
        if not allowed(page.url): return 'not a public web page', 0
        if on(url, SCANS): return await scan(page, path), 0
        if len(await page.title() or '') < 90 and WALL.search(await page.title() or ''): return 'the site refused', 0
        if urlparse(url).path.strip('/') and not urlparse(page.url).path.strip('/') and not urlparse(page.url).query and not urlparse(page.url).fragment: return 'the link now goes to the home page', 0
        try:
            b = page.get_by_role('button', name=REJECT).first
            if await b.is_visible(): await b.click(timeout=1500); await page.wait_for_timeout(300)
        except Exception: pass
        # Tall adverts can push the story out of the picture: bring the headline up.
        await page.evaluate("()=>{const h=[...document.querySelectorAll('h1')].find(e=>e.offsetHeight&&e.innerText.trim().length>15);const t=h?h.getBoundingClientRect().top:0;if(t>420)scrollBy({top:t-260,behavior:'instant'})}")
        await settle(page, .4, 2.5)
        over = await page.evaluate(COVER, True)
        if over:
            await page.wait_for_timeout(600); over = await page.evaluate(COVER, False)
        if over: return 'needs a login' if over == 'login' else 'a pop-up covered the page', 0
        if await page.evaluate("()=>/\\b(post|article|story|page|content) (has been|was|is) (deleted|removed|no longer available)/i.test((document.body.innerText||'').slice(0,1500))"): return 'the page is missing or broken (deleted)', 0
        if not await page.evaluate(STORY):
            await page.wait_for_timeout(4000)
            if not await page.evaluate(STORY): return "the story didn't load on the page", 0
        raw = await page.screenshot(type='jpeg', quality=90, timeout=20000, animations='disabled')
        im = Image.open(io.BytesIO(raw)).convert('RGB')
        if ImageStat.Stat(im.convert('L')).stddev[0] < 6: return 'the page came up blank', 0
        keep(im, path)
        return '', 0
    except Exception as e:
        return ('took too long' if 'Timeout' in type(e).__name__ else "couldn't be opened"), 0
    finally:
        try: await page.close()
        except Exception: pass

AGAIN = re.compile("took too long|couldn't be opened|slow down|had an error|came up blank|didn't load")
REFUSED = re.compile('refused|slow down')
async def run(urls, out, log, minutes):
    from playwright.async_api import async_playwright
    t0 = time.time(); end = t0 + minutes * 60
    host = lambda u: urlparse(u).hostname
    q, tries, last = list(urls), {}, [t0]
    busy, rest, slow, no, yes = {}, {}, set(), {}, set()  # per site: pages open, rest until, one at a time, refusals in a row, ever worked
    def save():
        with open(os.path.join(out, 'log.json.part'), 'w', encoding='utf-8') as f: json.dump(log, f, ensure_ascii=False, indent=1)
        os.replace(os.path.join(out, 'log.json.part'), os.path.join(out, 'log.json'))
    async with async_playwright() as p:
        px = os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy')
        kw = {'proxy': {'server': px}} if px else {}
        exe = shutil.which('google-chrome') or shutil.which('chromium') or shutil.which('chromium-browser')
        async def start():
            try: return await p.chromium.launch(**kw)
            except Exception:
                if not exe: raise SystemExit('No browser here to take screenshots with. Build without --shots.')
                return await p.chromium.launch(executable_path=exe, **kw)
        b, lock, open_now = [await start()], asyncio.Lock(), [0]
        async def drop(route): await route.abort()
        def pick():
            """The next link whose site is free: at most two pages of one site at a time, first tries first."""
            now, first = time.time(), {}
            for u in q: first.setdefault((tries.get(u, 0), host(u)), []).append(u)
            for (_, h), us in sorted(first.items(), key=lambda x: (x[0][0], -len(x[1]))):  # the longest queue takes longest, so it starts first
                u = us[0]
                if busy.get(h, 0) < (1 if h in slow else 2) and rest.get(h, 0) <= now: return u
        async def worker():
            while (q or open_now[0]) and time.time() < end:
                u = pick()
                if u is None: await asyncio.sleep(.2); continue
                q.remove(u); h = host(u)
                # A site that keeps refusing has made itself clear.
                if no.get(h, 0) >= (6 if h in yes else 3): log[u] = 'the site refused'; continue
                busy[h] = busy.get(h, 0) + 1; open_now[0] += 1; ctx, wait = None, 0
                try:
                    async with lock:
                        if not b[0].is_connected(): b[0] = await start()  # the browser died: carry on with a new one
                    small = {'viewport': {'width': 560, 'height': 900}, 'device_scale_factor': W / 560} if embed(u) else {'viewport': {'width': W, 'height': H}}
                    ctx = await b[0].new_context(accept_downloads=False, permissions=[], service_workers='block', **small)
                    if not embed(u): await ctx.route(JUNK, drop)  # a post's video holds its still picture
                    why, wait = await asyncio.wait_for(shoot(ctx, u, os.path.join(out, name_of(u))), 70)
                except asyncio.TimeoutError: why = 'took too long'
                except Exception: why = "couldn't be opened"
                finally:
                    busy[h] -= 1; open_now[0] -= 1
                    try: await asyncio.wait_for(ctx.close(), 10)
                    except Exception: pass
                if wait: slow.add(h); rest[h] = time.time() + min(wait, 90)
                tries[u] = tries.get(u, 0) + 1
                if not why: no[h] = 0; yes.add(h)
                elif REFUSED.search(why): no[h] = no.get(h, 0) + 1
                if why and AGAIN.search(why) and tries[u] < 2: q.append(u); continue  # one more go, after the rest
                log[u] = why; save()
                if time.time() - last[0] > 30: last[0] = time.time(); print(f'  {len(urls) - len(q)} of {len(urls)} opened, {time.time() - t0:.0f}s', flush=True)
        await asyncio.gather(*[worker() for _ in range(max(4, min(10, (os.cpu_count() or 2) * 4)))])
        save(); await b[0].close()
    return len(q)

def add(taken, rows, out, log):
    """File pictures taken elsewhere as if this script had taken them."""
    from PIL import Image, ImageStat
    links, n = {r['u'] for r in rows if r.get('u')}, 0
    for u, f in taken.items():
        if u not in links: print(f'  not a link in this report: {u}'); continue
        im = Image.open(f).convert('RGB')
        im = im.resize((W, round(im.height * W / im.width)), Image.LANCZOS).crop((0, 0, W, H))
        if ImageStat.Stat(im.convert('L')).stddev[0] < 6: print(f'  blank picture, left out: {u}'); continue
        keep(im, os.path.join(out, name_of(u))); log[u] = ''; n += 1
    print(f'Added {n} pictures')

def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('coverage'); a.add_argument('-o', '--out', default='shots'); a.add_argument('--minutes', type=float, default=8); a.add_argument('--retry', action='store_true'); a.add_argument('--add'); a.add_argument('--refused', action='store_true')
    a = a.parse_args()
    with open(a.coverage, encoding='utf-8') as f: rows = json.load(f)['rows']
    os.makedirs(a.out, exist_ok=True)
    lp, log = os.path.join(a.out, 'log.json'), {}
    if os.path.exists(lp):
        with open(lp, encoding='utf-8') as f: log = json.load(f)
    if a.refused:
        print('\n'.join(dict.fromkeys(r['u'] for r in rows if r.get('u') and re.search(r"refused|slow down|\(405\)|pop-up|needs a login|story didn't", log.get(r['u'], '')) and not embed(r['u']) and not skip(r['u'])))); return
    if a.add:
        with open(a.add, encoding='utf-8') as f: add(json.load(f), rows, a.out, log)
        with open(lp, 'w', encoding='utf-8') as f: json.dump(log, f, ensure_ascii=False, indent=1)
        return
    # An earlier version left social posts unopened.
    log = {u: w for u, w in log.items() if w != 'social posts need a login'}
    if a.retry: log = {u: w for u, w in log.items() if not w or 'refused' in w}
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
