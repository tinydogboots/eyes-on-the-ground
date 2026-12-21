#!/usr/bin/env python3
"""Find the bids page and bid platform of every US city and county with a .gov website.

Usage: python3 find_cities.py, then python3 find_cities.py deep     Writes us_bid_pages.csv. Safe to stop and rerun: it resumes.
Run it every few months; collect.py reads the result each day.
"""
import concurrent.futures as cf, csv, html, io, re, ssl, sys, threading, time, zlib
import urllib.parse as up, urllib.request as ur, urllib.robotparser as rp
from pathlib import Path

OUT = Path(__file__).resolve().parent / "us_bid_pages.csv"
REGISTER = "https://raw.githubusercontent.com/cisagov/dotgov-data/main/current-full.csv"
UA = "Mozilla/5.0 (compatible; design-opportunity-index/0.1)"
COLS = ["domain", "place", "state", "type", "platform", "url"]
PLATFORMS = {k: re.compile(v, re.I) for k, v in {
    "opengov": r"https?://(?:procurement\.opengov\.com|secure\.procurenow\.com)/portal/[^\"'\s<>]+",
    "bonfire": r"https?://[\w-]+\.bonfirehub\.(?:com|ca)[^\"'\s<>]*",
    "planetbids": r"https?://(?:pbsystem|vendors|www)\.planetbids\.com/portal[^\"'\s<>]+",
    "ionwave": r"https?://[\w.-]+\.ionwave\.net[^\"'\s<>]*",
    "demandstar": r"https?://(?:www|network)\.demandstar\.com[^\"'\s<>]*",
    "bidnet": r"https?://(?:www\.)?bidnetdirect\.com[^\"'\s<>]*",
    "publicpurchase": r"https?://(?:www\.)?publicpurchase\.com[^\"'\s<>]*",
    "questcdn": r"https?://[\w.]*questcdn\.com[^\"'\s<>]*",
    "vendorregistry": r"https?://(?:vrapp\.)?vendorregistry\.com[^\"'\s<>]*",
    "biddingo": r"https?://[\w.]*biddingo\.com[^\"'\s<>]*", "bidexpress": r"https?://[\w.]*bidexpress\.com[^\"'\s<>]*",
    "beaconbid": r"https?://[\w.]*beaconbid\.com[^\"'\s<>]*", "civcast": r"https?://[\w.]*civcastusa\.com[^\"'\s<>]*",
}.items()}
WORDS = re.compile(r"\bbids?\b|\brfps?\b|\brfqs?\b|request for (proposal|qualification)|procurement|purchasing|solicitation|business opportunit", re.I)
BEST = re.compile(r"\bbids?\b|\brfps?\b|\brfqs?\b|request for|solicitation", re.I)
LINK = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
tls = ssl.create_default_context()

class Follow308(ur.HTTPRedirectHandler):      # Python before 3.11 stops at a 308 redirect
    def http_error_308(self, req, fp, code, msg, headers): return self.http_error_301(req, fp, 301, msg, headers)
ur.install_opener(ur.build_opener(Follow308, ur.HTTPSHandler(context=tls)))

def get(url, timeout=9, cap=1_500_000):
    with ur.urlopen(ur.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"}), timeout=timeout) as r:
        if "html" not in r.headers.get("Content-Type", "html") and "text" not in r.headers.get("Content-Type", ""): return r.geturl(), ""
        return r.geturl(), r.read(cap).decode("utf-8", "replace")

def allowed(root):
    p = rp.RobotFileParser()
    try: p.parse(get(root + "/robots.txt", 6, 200_000)[1].splitlines())
    except Exception: p.parse([])
    return lambda u: p.can_fetch(UA, u)

def spot(page):
    for name, pat in PLATFORMS.items():
        m = pat.search(page)
        if m: return name, html.unescape(m[0])

def candidates(base, page):
    host, found = up.urlsplit(base).netloc.replace("www.", ""), {}
    for href, label in LINK.findall(page):
        label = re.sub(r"<[^>]+>|\s+", " ", html.unescape(label)).strip()
        if not WORDS.search(label + " " + re.sub(r"[-_/]", " ", href)) or re.search(r"forbid|\.(pdf|docx?)$", href, re.I): continue
        try: u = up.urljoin(base, html.unescape(href.strip()))
        except ValueError: continue
        if up.urlsplit(u).netloc.replace("www.", "") != host: continue
        score = 3 * bool(BEST.search(label)) + bool(BEST.search(re.sub(r"[-_/]", " ", href))) - 2 * bool(re.search(r"result|award|archive|past|closed|policy|news|calendar", label + href, re.I))
        found[u] = max(score, found.get(u, -9))
    return sorted(found, key=lambda u: -found[u])

def scan(row):
    d = row["Domain name"].strip().lower()
    out = dict(domain=d, place=row["Organization name"], state=row["State"], type=row["Domain type"], platform="unreachable", url="")
    base = page = None
    for start in (f"https://www.{d}", f"https://{d}"):
        try: base, page = get(start); break
        except Exception as e:
            if getattr(e, "code", 0) in (401, 403, 429): out["platform"] = "blocked"; return out
    if not page: return out
    root = "{0.scheme}://{0.netloc}".format(up.urlsplit(base))
    ok = allowed(root)
    if not ok(base): out["platform"] = "disallowed"; return out
    try:
        if re.search(r"civicplus|civicengage|/RSSFeed\.aspx|AlertCenter\.aspx", page, re.I) and ok(root + "/Bids.aspx"):
            u, bids = get(root + "/Bids.aspx")
            if re.search(r"bidItems|bidTitle|bid postings", bids, re.I):
                hit = spot(bids)                      # some cities only point to an outside system from here
                out.update(platform="civicplus", url=root + "/Bids.aspx")
                if hit and "bidID=" not in bids: out.update(platform=hit[0], url=hit[1])
                return out
    except Exception: pass
    hit, best = spot(page), None
    todo, seen = candidates(base, page)[:2], set()
    while todo and not hit and len(seen) < 3:
        u = todo.pop(0)
        if u in seen or not ok(u): continue
        seen.add(u)
        try: u2, sub = get(u)
        except Exception: continue
        best = best or u2
        hit = spot(sub)
        deeper = [x for x in candidates(u2, sub) if x not in seen][:1]
        if deeper and len(seen) == 1: todo = deeper + todo; best = u2
        elif BEST.search(re.sub(r"[-_/]", " ", u2)): best = u2
    if hit: out.update(platform=hit[0], url=hit[1])
    elif best: out.update(platform="own page", url=best)
    else: out["platform"] = "no bids page found"
    return out

WIKIDATA = """PREFIX wdt: <http://www.wikidata.org/prop/direct/> PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?fips ?name ?web WHERE { ?p wdt:P774 ?fips; wdt:P856 ?web; rdfs:label ?name. FILTER(LANG(?name)="en") }"""
STATES = dict(zip("01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56".split(),
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()))

def register():
    """Every .gov city and county, plus places on other addresses listed in Wikidata."""
    rows = [r for r in csv.DictReader(io.StringIO(get(REGISTER, 40, 20_000_000)[1].lstrip("\ufeff"))) if r["Domain type"] in ("City", "County")]
    plain = lambda n: re.sub(r"^(city|town|village|borough|township) of |,.*| (city|town|village|borough|township)$|[^a-z ]", "", n.lower()).strip()
    have = {(plain(r["Organization name"]), r["State"]) for r in rows} | {(plain(r["City"]), r["State"]) for r in rows if r["Domain type"] == "City"}
    seen = {r["Domain name"].lower() for r in rows}
    q = ur.Request("https://qlever.dev/api/wikidata?" + up.urlencode({"query": WIKIDATA}), headers={"User-Agent": UA, "Accept": "text/csv"})
    with ur.urlopen(q, timeout=90, context=tls) as resp: extra = list(csv.DictReader(io.StringIO(resp.read().decode())))
    for e in extra:
        state, host = STATES.get(e["fips"][:2]), up.urlsplit(e["web"]).netloc.lower().split(":")[0]
        host = host[4:] if host.startswith("www.") else host
        if not state or not host or host in seen or (plain(e["name"]), state) in have or re.search(r"facebook|wikipedia|google|census", host): continue
        seen.add(host)
        rows.append({"Domain name": host, "Organization name": e["name"], "State": state, "Domain type": "City"})
    for line in (OUT.parent / "us_sites.txt").read_text().splitlines():       # added by hand
        if "|" not in line or line.startswith("#"): continue
        host, where = line.split("|")
        if host not in seen: seen.add(host); rows.append({"Domain name": host, "Organization name": where[:-4], "State": where[-2:], "Domain type": "City"})
    return rows

def hash_of(s): return zlib.crc32(s.encode())

def main():
    part, parts = (int(x) for x in (sys.argv[1].split("/") if len(sys.argv) > 1 else (1, 1)))   # e.g. 1/3 to share the work
    rows = register()
    print(len(rows), "places", flush=True)
    done = {r["domain"] for r in csv.DictReader(OUT.open())} if OUT.exists() else set()
    rows = [r for r in rows if hash_of(r["Domain name"]) % parts == part - 1 and r["Domain name"].strip().lower() not in done]
    rows.sort(key=lambda r: hash_of(r["Domain name"]))
    t, lock, n = time.time(), threading.Lock(), 0
    with OUT.open("a", newline="", buffering=1) as f, cf.ThreadPoolExecutor(64) as ex:
        w = csv.DictWriter(f, COLS)
        if not done: w.writeheader()
        for fut in cf.as_completed([ex.submit(scan, r) for r in rows]):
            try: w.writerow(fut.result())
            except Exception: continue
            n += 1
            if n % 500 == 0: f.flush(); print(f"{n}/{len(rows)} {time.time() - t:.0f}s", flush=True)
    print("done", n, f"{time.time() - t:.0f}s")

PAGE = re.compile(r"/(bids?|rfps?|rfqs?|bids?-?(and|&|-)?-?rfps?|rfps?-?(and|-)?-?bids?|(current|open)-(bids|solicitations|rfps)|solicitations|(bid|procurement|business|contract)(ting)?-opportunit(y|ies)|requests?-for-(proposals?|bids?|qualifications?)[a-z-]*|bids?-(postings?|notices?|proposals?|and-proposals|openings?)|purchasing|procurement)/?(\.\w+)?$", re.I)
TRY = ["/bids", "/rfps", "/purchasing", "/bids-rfps", "/bid-opportunities"]

def deeper(r):
    """Second look for sites whose menus hide the bids page: read the sitemap, then try the usual addresses."""
    for start in (f"https://www.{r['domain']}", f"https://{r['domain']}"):
        try: base, _ = get(start, 8, 2000); break
        except Exception: base = None
    if not base: return r
    root = "{0.scheme}://{0.netloc}".format(up.urlsplit(base))
    ok, found = allowed(root), []
    try:
        maps = [get(root + "/sitemap.xml", 9)[1]]
        if "<sitemapindex" in maps[0]:
            kids = re.findall(r"<loc>\s*([^<\s]+)", maps[0])
            maps = [get(k, 9)[1] for k in sorted(kids, key=lambda k: "page" not in k)[:2]]
        found = [html.unescape(u) for m in maps for u in re.findall(r"<loc>\s*([^<\s]+)", m) if PAGE.search(html.unescape(u))]
        found.sort(key=lambda u: (not BEST.search(re.sub(r"[-_/]", " ", u)), len(u)))
    except Exception: pass
    for u in found[:2] or [root + p for p in TRY]:
        if not ok(u): continue
        try: u2, page = get(u)
        except Exception: continue
        if not found and not (WORDS.search(re.sub(r"[-_/]", " ", up.urlsplit(u2).path)) and len(BEST.findall(page)) > 3): continue
        hit = spot(page)
        civic = re.search(r"bidItems|bidTitle", page)
        r.update(platform=hit[0] if hit else "civicplus" if civic else "own page", url=hit[1] if hit else u2)
        break
    return r

def deep_batch(rows):
    with cf.ThreadPoolExecutor(64) as ex: return list(ex.map(deeper, rows))

def deep():
    rows = list(csv.DictReader(OUT.open()))
    todo = [r for r in rows if r["platform"] == "no bids page found"]
    t, better = time.time(), {}
    with cf.ProcessPoolExecutor(3) as ex:
        for got in ex.map(deep_batch, [todo[i:i + 400] for i in range(0, len(todo), 400)]):
            better.update({r["domain"]: r for r in got}); print(len(better), f"{time.time() - t:.0f}s", flush=True)
    tmp = OUT.with_suffix(".tmp")
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(better.get(r["domain"], r) for r in rows)
    tmp.replace(OUT)
    print("found", sum(r["platform"] != "no bids page found" for r in better.values()), "more")

if __name__ == "__main__": deep() if sys.argv[1:] == ["deep"] else main()
