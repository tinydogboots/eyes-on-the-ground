#!/usr/bin/env python3
"""Collect open architecture and design opportunities into site/listings.js.

Usage: python3 collect.py [source ...]     (no arguments = every source; "hourly" = the quick ones)
Needs only Python 3.9+.
"""
import concurrent.futures as cf
import csv, datetime as dt, email.utils, html, io, json, re, sys, time
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import geography, own_pages

OUT = Path(__file__).resolve().parent / "site" / "listings.js"
NOW = dt.datetime.now(dt.timezone.utc)
TODAY = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=8)).date()      # US West Coast day, so a listing stays up through its last day
UA = "Mozilla/5.0 (compatible; design-opportunity-index/0.1)"


class Follow308(urllib.request.HTTPRedirectHandler):      # Python before 3.11 stops at a 308 redirect
    def http_error_308(self, req, fp, code, msg, headers): return self.http_error_301(req, fp, 301, msg, headers)
urllib.request.install_opener(urllib.request.build_opener(Follow308))

# ---------- helpers ----------
def fetch(url, params=None, body=None, tries=3, timeout=40):
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    headers = {"User-Agent": UA, "Accept": "*/*"}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=timeout) as r:
                return r.read().decode("utf-8-sig", "replace")
        except urllib.error.HTTPError as e:
            if n == tries - 1 or e.code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {e.code}") from None   # never echo URLs: they may hold a key
            wait = e.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 30) if wait.isdigit() else 3 * (n + 1))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if n == tries - 1:
                raise RuntimeError(f"connection failed ({type(e).__name__})") from None
            time.sleep(2 * (n + 1))

def fetch_json(*a, **k):
    return json.loads(fetch(*a, **k))

def mend(s):
    """Undo text that was encoded twice, such as "â€“" for a dash."""
    if "â€" not in s and "Ã" not in s: return s
    try: return s.encode("cp1252").decode("utf-8")
    except UnicodeError: return s.replace("â€“", "–").replace("â€”", "—").replace("â€™", "’").replace("â€œ", "“")

def text(s):
    s = re.sub(r"<[^>]+>", " ", html.unescape(mend(s or "")))
    return re.sub(r"\s+", " ", html.unescape(s)).strip()

def scrub(s):
    """Drop personal contact details; readers get them from the original notice."""
    s = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[see original]", s)
    return re.sub(r"(?<!\d)(\+?\d{1,3}[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)", "[see original]", s)

def short(s, n=300):
    s = scrub(text(s))
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"

def day(s):
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", s or "")
    return m.group(0) if m else None

MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DATE = re.compile(r"(\d{1,2}) ?(?:st|nd|rd|th)?(?: of)? ([A-Z][a-z]{2,8})\.?,? (20\d\d)|([A-Z][a-z]{2,8})\.? (\d{1,2}) ?(?:st|nd|rd|th)? ?,? (20\d\d)")
def as_date(m):
    d, mon, y = (m[1], m[2], m[3]) if m[1] else (m[5], m[4], m[6])
    try:
        return dt.date(int(y), MONTHS[mon[:3].lower()], int(d)).isoformat()
    except (KeyError, ValueError):
        return None

def prose_deadline(s):
    """Deadline written in a sentence. Prefers submission dates over registration dates."""
    for word in (r"submission|submit|entries|proposals", r"deadline|closes|closing|until"):
        for k in re.finditer(word, s, re.I):
            m = DATE.search(s, k.end(), k.end() + 70)
            if m and as_date(m):
                return as_date(m)
    return None

# ---------- is it design work? ----------
NOT_DESIGN = re.compile(r"(graphic|web|website|instructional|curriculum|learning|benefits?) design|(naval|space|warfighter|training infrastructure|digital|solutions?|software|enterprise|data|cloud|systems?|security|IT|network|technical|technology|information|business|logistics|platform|application) architect\w*|landfill|design[- ]build (of|for)?.{0,20}(sewer|pipeline)", re.I)
PLACE = r"(building|facilit(y|ies)|schools?|library|(city|town|village) hall|(fire|police) station|(community|senior|recreation|civic|visitor) cent(er|re)|museum|hospital|courthouse|housing|gymnasium|headquarters|academy)"
ARCH, INSIDE, URBAN, MASTER, SIGNS, WAYS, BRANDING, STRATEGY, ART, EXHIBIT, GRAPHICS = CATEGORIES = [
    "Architecture", "Interiors", "Urban Planning", "Master Planning", "Signage", "Wayfinding", "Branding", "Brand Strategy", "Public Art",
    "Exhibition", "Environmental Graphics"]
TITLE = {      # most specific first: the first one found in a title colors the card
    ART: r"\bpublic art(work|ist)?s?\b|\bmurals?\b|\bsculptures?\b|\bart in (architecture|public|transit)|\bart(work)? (commission|installation)s?\b|\bart[- ]in[- ]architecture|call (for|to) artists?\b|\bartists? (call|selection|services|commission|wanted|needed)|percent[- ]for[- ](the[- ])?arts?\b|Kunst[- ]am[- ]Bau|1 ?% (artistique|culturel)|commande artistique|konstnärlig gestaltning",
    WAYS: r"wayfinding|way-finding",
    SIGNS: r"signage|\bsign (design|program|system|standards|replacement|fabrication)|\b(gateway|entry|monument|park|street) signs?\b",
    GRAPHICS: r"environmental (graphic|branding)",
    EXHIBIT: r"exhibit(ion)?s? (design|fabrication|development)|exhibition (stand|RFP)|interpretive (design|plan|exhibit|panel|cent)|museum exhibit",
    STRATEGY: r"\bbrand[- ](strateg\w+|positioning|architecture|audit|research|management|campaign)\b|\bbrand(ing)?,? (and|&) (marketing )?strateg\w+|\bbranding strateg\w+",
    BRANDING: r"(?<!cattle )(?<!livestock )(?<!environmental )\bbranding\b(?! irons?)(?! strateg)|\bre-?brand(ing)?\b|\bbrand[- ](identity|development|design|guidelines|refresh|creation|agency|standards)\b|\b(city|town|county|community|destination|place|corporate|municipal|downtown|tourism) brand\b(?! name)|\b(visual|corporate|brand) identity\b|\blogo (design|development|redesign)",
    INSIDE: r"interior (design|architect|fit)|space planning|\bFF&E\b|workplace design",
    MASTER: r"master ?plan",
    URBAN: r"landscape (architect|design)|urban design|streetscape|public realm|(park|plaza|playground|waterfront).{0,30}design|comprehensive plan|urban planning|town planning",
    ARCH: r"(?<!brand )(?<!landscape )(?<!art in )(?<!art-in-)\barchitect(s|ural|ure)?\b|\bA ?[/&] ?E\b|building design|design[- ]build|feasibility stud(y|ies).{0,40}(building|facility|centre|center|museum|library|school)|(building|facility|museum|library|school|housing|hospital).{0,40}(design services|feasibility study|master ?plan)|(schematic|concept) design|\bdesigner services|\bdesign (and engineering )?(services|consultant|team)\b.{0,60}\b" + PLACE + r"\b|\b" + PLACE + r"\b.{0,60}\bdesign(er)? services",
}
BODY = {
    ARCH: r"architectural (and|&) engineering|architectural (design|services|consult)|architect[- ]led|registered architect|licensed architect|architecture firm",
    INSIDE: r"interior design(er)? (services|firm|consult)",
    URBAN: r"landscape architect|urban design (services|firm|consult)",
    WAYS: r"wayfinding",
    GRAPHICS: r"environmental graphic design",
    EXHIBIT: r"exhibition design",
    ART: r"\bpublic art(work)?\b.{0,60}\b(commission|artist|install)|\b(commission|seek\w*|invit\w+) .{0,40}\b(artists?|muralists?|sculptors?)\b",
    STRATEGY: r"\bbrand strategy\b|\bbranding strategy\b",
    BRANDING: r"\bbrand (identity|development)\b|\bbranding (services|firm|agency|consult\w*|campaign)|\brebranding\b",
}
TITLE = {k: re.compile(v, re.I) for k, v in TITLE.items()}
BODY = {k: re.compile(v, re.I) for k, v in BODY.items()}
CPV = [("71222", URBAN), ("714", URBAN), ("79932", INSIDE), ("71200", ARCH), ("7121", ARCH), ("7122", ARCH), ("7123", ARCH), ("7124", ARCH)]

BUILD = re.compile(r"design[- ]build(ing)?( \(DB\))?", re.I)
PLANT = re.compile(r"chiller|HVAC|DDC|boiler|fire alarm|capacitor|ferry|vessel|water (project|main)|sewer|pipeline|MRI|substation|runway|paving|bridge|elevator|storm ?(water|drain)|wastewater|drainage|traffic signal|state r(ou)?te|route \d|connector|highway|roadway|utility", re.I)

def disciplines(title, body="", cpvs=()):
    if PLANT.search(title): title = BUILD.sub(" ", re.sub(r"master ?plan\w*|(?<!architectural )design(er)? services", " ", title, flags=re.I))     # pipes, roads and plant are not building design
    title, body = NOT_DESIGN.sub(" ", title), NOT_DESIGN.sub(" ", body)
    if re.search(r"\bdigital (transformation|strategy|service)|\bportal\b", title, re.I): return []
    found = [d for d, r in TITLE.items() if r.search(title)] or [d for d, r in BODY.items() if r.search(body)]
    for c in cpvs:
        hit = next((d for p, d in CPV if str(c).startswith(p)), None)
        if hit and hit not in found:
            found.append(hit)
    return found

def in_order(title, fields):
    """The category that colors the card comes first: the most specific one named in the title."""
    first = [d for d, r in TITLE.items() if d in fields and r.search(title)]
    return first + [d for d in CATEGORIES if d in fields and d not in first]

def resort(x):
    """Sort a listing kept from before the categories changed."""
    if x["fields"] and set(x["fields"]) <= set(CATEGORIES) and (ART in x["fields"] or not TITLE[ART].search(x["title"])): return x
    was = {"Landscape & urban": URBAN, "Urban planning, masterplanning": URBAN, "Signage & exhibits": SIGNS, "Signage, wayfinding": SIGNS, "Public art": ART,
           "Branding & brand strategy": BRANDING, "Brand strategy": STRATEGY, "Exhibition, environmental graphics": EXHIBIT, **{k: k for k in CATEGORIES}}
    x["fields"] = in_order(x["title"], disciplines(x["title"], x["summary"]) or [was[f] for f in x["fields"] if f in was])
    return x

def kind_of(label):
    if re.search(r"competition|contest|award", label, re.I): return "competition"
    if re.search(r"information|\bRFI\b|interest\b(?!.*expression)|sources sought|early|planning|pre-?solicit|prior", label, re.I) \
            and not re.search(r"expressions? of interest", label, re.I): return "rfi"
    return "rfp"

DETAIL = {}      # longer notice text for the headline writer; not published
def item(source, id, title, url, org="", place="", region="", label="", kind=None, posted=None,
         deadline=None, summary="", budget="", fields=(), usd=None):
    DETAIL[f"{source}:{id}"] = short(summary, 1500)
    return dict(id=f"{source}:{id}", source=source, title=short(title, 180), url=url, org=text(org), place=text(place),
                region=region, label=label, kind=kind or kind_of(label), posted=posted, deadline=deadline,
                summary=short(summary), budget=budget, usd=usd, fields=in_order(title, fields))

MINIMUM = 3000      # US dollars; nothing that may pay less is shown
RATES = {"USD": 1, "GBP": 1.25, "EUR": 1.05, "CAD": .7}      # rough, only to compare with the minimum
def dollars(v):
    return float(v["amount"]) * RATES[v["currency"]] if v and v.get("amount") and v.get("currency") in RATES else None

def pays(x):
    """Public notices rarely state a budget, so those stay. Private jobs must state one that is high enough."""
    if x.get("usd") is None: return x["source"] != "freelancer"
    return x["usd"] >= MINIMUM

def money(v):
    return f"{v.get('currency', '')} {float(v['amount']):,.0f}".strip() if v and v.get("amount") else ""

# ---------- sources ----------
def nyc():
    rows = fetch_json("https://data.cityofnewyork.us/resource/dg92-zbpx.json", {
        "$limit": 5000, "$where": f"section_name='Procurement' AND type_of_notice_description='Solicitation' AND due_date >= '{TODAY}'"})
    for r in rows:
        title, body = r.get("short_title", ""), text(r.get("additional_description_1"))
        f = disciplines(title, body)
        method = r.get("selection_method_description", "Solicitation")
        if f:
            yield item("nyc", r["request_id"], title, "https://a856-cityrecord.nyc.gov/RequestDetail/" + r["request_id"],
                       r.get("agency_name"), "New York, NY", "United States", method,
                       posted=day(r.get("start_date")), deadline=day(r.get("due_date")), summary=body, fields=f)

def la():
    for r in fetch_json("https://data.lacity.org/resource/hf3r-utnq.json", {"$limit": 5000}):
        f = disciplines(r.get("title", ""))
        if f and r.get("stagename", "Open") == "Open":
            label = r.get("type") if r.get("type") not in (None, "None") else "Solicitation"
            yield item("la", r["rampid"], r["title"], r["url"]["url"], r.get("department"), "Los Angeles, CA",
                       "United States", label, posted=day(r.get("bidpost")), deadline=day(r.get("closedate")), fields=f)

def sf():
    for r in fetch_json("https://data.sfgov.org/resource/eshn-8t3a.json", {"$limit": 5000}):
        f = disciplines(r.get("title", ""))
        if f:
            yield item("sf", r["event_id"], r["title"], r["sfcitypartner_link"]["url"], r.get("department"),
                       "San Francisco, CA", "United States", r.get("type", "Solicitation"),
                       posted=day(r.get("open_date")), deadline=day(r.get("due_date")), fields=f)

def apa():
    page = "".join(fetch("https://www.planning.org/consultants/rfp/search/", {"page": n}) for n in range(1, 5))
    for b in re.findall(r'<li class="content-preview-item">(.*?)</li>', page, re.S):
        m = re.search(r'href="(/consultants/rfp/(\d+)/)"[^>]*>(.*?)</a>', b, re.S)
        if not m: continue
        org = re.search(r'subheadline">(.*?)</div>', b, re.S)
        sums = [text(x) for x in re.findall(r'item-summary">(.*?)</div>', b, re.S)]
        due = next((DATE.search(x) for x in sums if x.startswith("Deadline")), None)
        rest = [x for x in sums if not x.startswith("Deadline")]
        title = text(m[3])
        f = disciplines(title, rest[-1] if rest else "")
        yield item("apa", m[2], title, "https://www.planning.org" + m[1], org[1] if org else "",
                   rest[0].replace(" ,", ",") if rest else "", "United States", "RFP / RFQ",
                   deadline=as_date(due) if due else None, summary=rest[-1] if len(rest) > 1 else "",
                   fields=f or [URBAN])

def either(line):
    """The federal file mixes two text encodings."""
    try: return line.decode("utf-8")
    except UnicodeDecodeError: return line.decode("cp1252", "replace")

SAM_FILE = "https://s3.amazonaws.com/falextracts/Contract%20Opportunities/datagov/ContractOpportunitiesFullCSV.csv"
def sam():
    """GSA's daily public file of every federal notice (about 225 MB, read as a stream, no key)."""
    csv.field_size_limit(10 ** 9)
    latest = {}
    with urllib.request.urlopen(urllib.request.Request(SAM_FILE, headers={"User-Agent": UA}), timeout=60) as resp:
        for r in csv.DictReader(map(either, resp)):
            due = day(r["ResponseDeadLine"])
            if r["Active"] != "Yes" or not due or due < str(TODAY) or r["Type"] in ("Award Notice", "Justification", "Sale of Surplus Property"):
                continue
            title = re.sub(r"^[A-Z0-9]{1,4}--\s*", "", r["Title"])
            f = disciplines(title) or {"541310": [ARCH], "541320": [URBAN], "541410": [INSIDE]}.get(r["NaicsCode"])
            key = r["Sol#"].strip() or r["NoticeId"]
            if f and (key not in latest or latest[key][0]["PostedDate"] < r["PostedDate"]):   # amendments repeat the notice
                latest[key] = (r, title, f, due)
    for r, title, f, due in latest.values():
        label = r["Type"]
        yield item("sam", r["NoticeId"], title, f"https://sam.gov/opp/{r['NoticeId']}/view", (r["Sub-Tier"] or r["Department/Ind.Agency"]).title(),
                   ", ".join(x for x in (r["PopCity"].title(), r["PopState"]) if x), "United States", label,
                   "rfi" if label in ("Sources Sought", "Special Notice", "Presolicitation") else "rfp",
                   day(r["PostedDate"]), due, r["Description"], fields=f)

def us_date(s):
    m = re.search(r"(\d{1,2})/(\d{1,2})/(20\d\d)", s or "")
    return f"{m[3]}-{int(m[1]):02}-{int(m[2]):02}" if m else None

def civic_rows(host, place, page):
    for b in re.split(r'<div class="listItemsRow bid', page)[1:]:
        m = re.search(r'href="[^"]*bidID=(\d+)"[^>]*>(.*?)</a>', b, re.S | re.I)
        status = text(b.split('class="bidStatus"')[-1].split(">", 1)[-1])
        if not m or "Open" not in status: continue
        title = text(m[2])
        blurb = re.search(r"</a></span><br>\s*<span>(.*?)\[<a", b, re.S)
        blurb = text(blurb[1]) if blurb else ""
        f, due = disciplines(title, blurb), us_date(status)
        if not f or not (due or re.search("until", status, re.I)): continue
        label = next((l for l, w in (("RFQ", r"\bRFQ|qualification"), ("RFP", r"\bRFP|proposal"), ("RFI", r"\bRFI\b|request for information"))
                      if re.search(w, title + " " + blurb, re.I)), "Bid")
        yield item("cities", f"{host}-{m[1]}", title, f"https://www.{host}/bids.aspx?bidID={m[1]}", place, "", "United States",
                   label, deadline=due, summary=blurb, fields=f)

HERE = Path(__file__).resolve().parent
def places(platform):
    """(site, place, bids page) for every US city and county found by find_cities.py."""
    f = HERE / "us_bid_pages.csv"
    if not f.exists(): raise LookupError("run find_cities.py first")
    for r in csv.DictReader(f.open()):
        if r["platform"] == platform:
            name = re.sub(r"^(City|Town|Village|Borough|County|Township) of ", "", r["place"], flags=re.I)
            name = re.sub(r",\s*[A-Z][\w. ]*$", "", name).strip()
            if r["type"] == "County" and "county" not in name.lower() and r["state"] not in ("LA", "AK"): name += " County"
            yield r["domain"], f"{name}, {r['state']}", r["url"]

def earlier(name, items):
    """Open listings from the last run whose site or board did not answer this time."""
    return [x for x in items if x["source"] == name and is_open(x) and (x["org"] in SILENT or urllib.parse.urlsplit(x["url"]).netloc in SILENT)]

SILENT = set()        # places that did not answer this time; their earlier listings are kept
def sweep(read_one, todo):
    """Read many city sites at once, one request each. A few silent sites are normal; mostly silent is an error."""
    def one(p):
        try: return list(read_one(*p))
        except Exception: return None
    with cf.ThreadPoolExecutor(64) as ex: got = list(ex.map(one, todo))
    missed = sum(g is None for g in got)
    SILENT.update(p[1] for p, g in zip(todo, got) if g is None)
    print(f"           read {len(todo) - missed} of {len(todo)} city and county sites")
    if missed > len(todo) / 2: raise RuntimeError("most city sites did not answer")
    for g in got: yield from g or []

def cities():
    todo = {d: (d, p, u) for d, p, u in places("civicplus")}
    for l in (HERE / "us_places.txt").read_text().splitlines():
        if "|" in l and not l.startswith("#"):
            d, p = l.split("|"); todo[d] = (d, p, f"https://www.{d}/Bids.aspx")
    yield from sweep(lambda d, p, u: civic_rows(d, p, fetch(u, tries=1, timeout=12)), list(todo.values()))

def city_pages():
    def one(d, p, u):
        for link, title, due, about in own_pages.read(u, fetch(u, tries=1, timeout=12), disciplines, TODAY):
            label = "RFQ" if re.search(r"\bRFQ|qualification", title, re.I) else "RFP" if re.search(r"\bRFP|proposal", title, re.I) else "Bid"
            yield item("city_pages", f"{d}-{re.sub(r'[^a-z0-9]+', '-', title.lower())[:70]}", title, link, p, "", "United States",
                       label, deadline=due, summary=about, fields=disciplines(title))
    big = [l.split("|") for l in (HERE / "us_big_cities.txt").read_text().splitlines() if "|" in l and not l.startswith("#")]
    yield from sweep(one, list(places("own page")) + [(re.sub(r"\W+", "-", p.lower()), p, u) for p, u in big])

BOARDS = {"www.commbuys.com": "Massachusetts", "oregonbuys.gov": "Oregon", "www.bidbuy.illinois.gov": "Illinois",
          "www.njstart.gov": "New Jersey", "nevadaepro.com": "Nevada", "arbuy.arkansas.gov": "Arkansas",
          "www.phlcontracts.phila.gov": "Philadelphia, PA", "epro.sbcounty.gov": "San Bernardino County, CA"}
def board(host, start=0, stop=None):
    """State boards that share one system. Massachusetts and Oregon also carry towns, schools and colleges."""
    web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    web.addheaders = [("User-Agent", UA)]
    url, first, total = f"https://{host}/bso/view/search/external/advancedSearchBid.xhtml", 0, 1
    page = web.open(url + "?openBids=true", timeout=40).read().decode("utf-8", "replace")
    grab = lambda n: re.findall(rf'name="{n}"[^>]*value="([^"]+)"', page)[-1]
    state, csrf, table = grab(r"javax\.faces\.ViewState"), grab("_csrf"), "bidSearchResultsForm:bidResultId"
    heads = [text(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", page, re.S)]
    heads = heads[heads.index("Bid Solicitation #"):]
    m = re.search(r"[\d,]+-[\d,]+ of ([\d,]+)", page)
    total = int(m[1].replace(",", "")) if m else 0
    if stop is None and total > 100:                 # share a long list between four visits
        cut = [n * (total // 100 + 1) * 25 for n in range(5)]
        with cf.ThreadPoolExecutor(4) as ex:
            for got in ex.map(lambda k: list(board(host, cut[k], min(cut[k + 1], total))), range(4)): yield from got
        return
    stop, first = stop or total, start
    def turn(first):
        data = {"javax.faces.partial.ajax": "true", "javax.faces.source": table, "javax.faces.partial.execute": table,
                "javax.faces.partial.render": table, table: table, table + "_pagination": "true", table + "_first": first,
                table + "_rows": 25, table + "_encodeFeature": "true", "bidSearchResultsForm": "bidSearchResultsForm",
                "_csrf": csrf, "openBids": "true", "javax.faces.ViewState": state}
        return web.open(urllib.request.Request(url, urllib.parse.urlencode(data).encode(), {"Faces-Request": "partial/ajax",
                        "X-Requested-With": "XMLHttpRequest"}), timeout=40).read().decode("utf-8", "replace")
    if first: page = turn(first)
    while first < stop:
        rows = re.findall(r'<tr data-ri="\d+".*?</tr>', page, re.S)
        if not rows: break
        for r in rows:
            v = dict(zip(heads, (text(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S))))
            f = disciplines(v["Description"])
            if f:
                n = v["Bid Solicitation #"]
                yield item("boards", f"{host}-{n}", v["Description"], f"https://{host}/bso/external/bidDetail.sda?" + urllib.parse.urlencode(
                           {"docId": n, "external": "true", "parentUrl": "close"}), v["Organization Name"], BOARDS[host], "United States",
                           "RFQ" if re.search("RFQ|qualif", v["Description"], re.I) else "Solicitation",
                           posted=us_date(v.get("Available Date")), deadline=us_date(v["Bid Opening Date"]), fields=f)
        first += 25
        if first < stop: page = turn(first)

def boards():
    def one(h):
        for again in (True, False):
            try: return list(board(h))
            except Exception as e:
                if again: time.sleep(5); continue
                print(f"           {BOARDS[h]} board failed: {type(e).__name__} {str(e)[:80]}; keeping its earlier listings"); SILENT.add(h)
    with cf.ThreadPoolExecutor(8) as ex: got = list(ex.map(one, BOARDS))
    if all(g is None for g in got): raise RuntimeError("no state board answered")
    for g in got: yield from g or []

# Data that governments publish for others to reuse, some from places whose own websites turn automated readers away.
FEEDS = [
    # website, dataset, place, which rows are open, title, type, deadline, posted, number, link for readers
    ("data.montgomerycountymd.gov", "eeq6-nnwe", "Montgomery County, MD", "status = 'Active' AND closingdate >= '{today}'",
     "description", "type", "closingdate", "issuancedate", "number", "https://www.montgomerycountymd.gov/office-procurement/solicitations-contracts"),
    ("citydata.mesaaz.gov", "dfcn-ivuc", "Mesa, AZ", "contract_status = 'Published' AND creation_date >= '{recent}'",
     "contract_description", "type", None, "creation_date", "contract_no", "https://citydata.mesaaz.gov/d/dfcn-ivuc"),
    ("data.brla.gov", "u9zk-8nix", "Baton Rouge, LA", "bid_date >= '{today}'",
     "description", None, "bid_date", None, "unique_id", "https://data.brla.gov/d/u9zk-8nix"),
]
def feed_rows(feed, rows):
    host, _, place, _, title, kind, due, posted, number, link = feed
    for r in rows:
        name = " ".join(r.get(title, "").split())
        f = disciplines(name)
        if f:
            yield item("feeds", f"{host}-{r.get(number) or re.sub('[^a-z0-9]+', '-', name.lower())[:60]}", name, link, place, "", "United States",
                       r.get(kind) or "Bid", posted=(r.get(posted) or "")[:10] or None, deadline=(r.get(due) or "")[:10] or None,
                       summary=f"Solicitation {r[number]}" if r.get(number) else "", fields=f)

def feeds():
    failed = 0
    for feed in FEEDS:
        where = feed[3].format(today=TODAY, recent=TODAY - dt.timedelta(60))
        try: rows = json.loads(fetch(f"https://{feed[0]}/resource/{feed[1]}.json", {"$where": where, "$limit": 1000}))
        except RuntimeError as e: print(f"           {feed[2]} feed failed: {e}; keeping its earlier listings"); SILENT.add(feed[2]); failed += 1; continue
        yield from feed_rows(feed, rows)
    if failed == len(FEEDS): raise RuntimeError("no feed answered")

def georgia():
    """Georgia requires its local governments to post here."""
    web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    web.addheaders = [("User-Agent", UA + " Chrome/143.0")]        # the site turns away unknown browser versions
    base, start = "https://ssl.doas.state.ga.us/gpr/", 0
    web.open(base, timeout=30).read()
    while start < 3000:
        data = {"draw": 1, "start": start, "length": 100, "order[0][column]": 5, "order[0][dir]": "asc", "responseType": "ALL", "eventStatus": "OPEN",
                "eventIdTitle": "", "govType": "ALL", "govEntity": "", "catType": "ALL", "eventProcessType": "ALL", "dateRangeType": "",
                "rangeStartDate": "", "rangeEndDate": "", "isReset": "false", "persisted": "", "refreshSearchData": "false"}
        d = json.loads(web.open(base + "eventSearch", urllib.parse.urlencode(data).encode(), timeout=40).read())
        rows = d.get("data") or []
        for r in rows:
            f = disciplines(r.get("title") or "")
            if f:
                yield item("georgia", r["esourceNumber"], r["title"], base + "eventDetails?" + urllib.parse.urlencode(
                           {"eSourceNumber": r["esourceNumberKey"], "sourceSystemType": r["sourceId"]}), r.get("agencyName"), "GA",
                           "United States", "RFQ" if "RFQ" in r["esourceNumber"] else "Solicitation", posted=day(r.get("postingDate")),
                           deadline=day(r.get("closingDate")), fields=f)
        start += len(rows)
        if not rows or start >= d.get("recordsFiltered", d.get("recordsTotal", 0)): break

def dasny():
    for n in range(3):
        page = fetch("https://www.dasny.org/opportunities/rfps-bids", {"page": n})
        for b in page.split('<div class="rfp-bid-title">')[1:]:
            m = re.search(r'href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
            v = {text(k).rstrip(":"): text(x) for k, x in re.findall(r"<tr><td>(.*?)</td><td[^>]*>(.*?)</td>", b, re.S)}
            title, kind = text(m[2]), v.get("Classification", "")
            f = disciplines(title, kind) or (["Architecture"] if re.search("design|architect", kind, re.I) else [])
            if f:
                yield item("dasny", m[1], title, "https://www.dasny.org" + m[1], "Dormitory Authority of the State of New York",
                           v.get("Location"), "United States", v.get("Type") or "Bid", posted=us_date(v.get("Issue Date")),
                           deadline=us_date(v.get("Due Date")), summary=kind, fields=f)

def delaware():
    for r in fetch_json("https://data.delaware.gov/resource/2hnj-zwix.json", {"$limit": 1000}):
        f = disciplines(r.get("contracttitle", ""))
        if f:
            yield item("delaware", r["contractnumber"], r["contracttitle"], r["bidurl"]["url"], "State of Delaware", "Delaware",
                       "United States", "Bid", posted=day(r.get("opendate")), deadline=day(r.get("deadlinedate")), fields=f)

def canada():
    for r in csv.DictReader(io.StringIO(fetch("https://canadabuys.canada.ca/opendata/pub/openTenderNotice-ouvertAvisAppelOffres.csv"))):
        g = lambda start: next((v for k, v in r.items() if k and k.startswith(start) and v), "")
        title, body = r["title-titre-eng"], text(g("tenderDescription-descriptionAppelOffres-eng"))
        f = disciplines(title, body)
        ref = g("referenceNumber")
        if f:
            yield item("canada", ref, title, g("noticeURL-URLavis-eng") or
                       "https://canadabuys.canada.ca/en/tender-opportunities?" + urllib.parse.urlencode({"words": g("solicitationNumber")}),
                       g("contractingEntityName-nomEntitContractante-eng"),
                       ", ".join(x for x in (g("contractingEntityAddressCity"), g("contractingEntityAddressProvince")) if x),
                       "Canada", g("noticeType-avisType-eng") or "Tender", posted=day(g("publicationDate")),
                       deadline=day(g("tenderClosingDate")), summary=body, fields=f)

def ocds(source, first, link):
    url, seen = first, 0
    while url and seen < 80:
        d = fetch_json(url); seen += 1
        for r in d.get("releases", []):
            t = r.get("tender") or {}
            cl = [t.get("classification")] + [i.get("classification") for i in t.get("items", [])] + \
                 [c for i in t.get("items", []) for c in i.get("additionalClassifications", [])]
            cpvs = [c["id"] for c in cl if c and c.get("id")]
            title, body = t.get("title", ""), text(t.get("description"))
            f = disciplines(title, "", cpvs)
            end = (t.get("tenderPeriod") or {}).get("endDate")
            if not f or t.get("status") in ("complete", "cancelled", "withdrawn", "unsuccessful"): continue
            buyer = (r.get("buyer") or {}).get("name") or next((p["name"] for p in r.get("parties", []) if "buyer" in p.get("roles", [])), "")
            area = [a.get("region") for i in t.get("items", []) for a in i.get("deliveryAddresses", []) if a.get("region")]
            early = "planning" in r.get("tag", [])
            place = area[0] if area and not re.match(r"UK[A-Z]?\d*$", area[0]) else "United Kingdom"
            yield item(source, r["ocid"], title, link(r), buyer, place, "United Kingdom",
                       "Early engagement" if early else "Tender", "rfi" if early else "rfp",
                       day(r.get("date")), day(end), body, money(t.get("value")), f, dollars(t.get("value")))
        url = (d.get("links") or {}).get("next")

def uk_cf():
    q = lambda a, b: "https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search?" + urllib.parse.urlencode(
        {"limit": 100, "stages": "tender,planning", "publishedFrom": f"{a}T00:00:00Z", "publishedTo": f"{b}T00:00:00Z"})
    weeks = [(TODAY - dt.timedelta(7 * n + 6), TODAY - dt.timedelta(7 * n - 1)) for n in range(6)]
    link = lambda r: "https://www.contractsfinder.service.gov.uk/Notice/" + r["id"][:36]
    with cf.ThreadPoolExecutor(3) as ex:
        for rows in ex.map(lambda w: list(ocds("uk_cf", q(*w), link)), weeks):
            yield from rows

def uk_fts():
    since = f"{TODAY - dt.timedelta(45)}T00:00:00"
    url = lambda stage: "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages?" + urllib.parse.urlencode(
        {"limit": 100, "stages": stage, "updatedFrom": since})
    link = lambda r: "https://www.find-tender.service.gov.uk/Notice/" + r["id"]
    with cf.ThreadPoolExecutor(2) as ex:
        for rows in ex.map(lambda stage: list(ocds("uk_fts", url(stage), link)), ("tender", "planning")):
            yield from rows

def pick(v):
    """TED text comes as {language: text or [text]}; prefer English."""
    if isinstance(v, dict): v = v.get("eng") or next(iter(v.values()), "")
    return (v[0] if v else "") if isinstance(v, list) else (v or "")

def ted():
    codes = "71200000 71210000 71220000 71221000 71222000 71223000 71230000 71400000 71410000 71420000 79930000 79932000"
    page = 1
    while page <= 12:
        d = fetch_json("https://api.ted.europa.eu/v3/notices/search", body={
            "query": f"(classification-cpv IN ({codes}) OR notice-title IN (branding rebranding \"brand strategy\" \"brand identity\" \"visual identity\" \"public art\" \"Kunst am Bau\" wayfinding)) AND publication-date>={TODAY - dt.timedelta(60):%Y%m%d} "
                     "AND notice-type IN (cn-standard cn-social cn-desg pin-only) SORT BY publication-date DESC",
            "fields": ["publication-number", "publication-date", "notice-title", "notice-type", "buyer-name", "buyer-country",
                       "buyer-city", "deadline-receipt-request", "main-classification-proc", "description-lot"],
            "limit": 250, "page": page})
        rows = d.get("notices", [])
        for r in rows:
            nt = r.get("notice-type"); nt = nt if isinstance(nt, str) else pick(nt) or (nt or {}).get("value", "")
            title = pick(r.get("notice-title"))
            parts = re.split(r" [–-] ", title, 2)
            country = parts[0] if len(parts) == 3 else ""
            due = sorted(filter(None, map(day, r.get("deadline-receipt-request") or [])))
            due = next((x for x in due if x >= str(TODAY)), due[-1] if due else None)
            fields = disciplines(title, "", (r.get("main-classification-proc") or [])[:1])
            if not fields: continue      # design is only a side item in a larger contract
            label, kind = {"cn-desg": ("Design contest", "competition"), "pin-only": ("Prior information notice", "rfi")}.get(nt, ("Tender", "rfp"))
            n = r["publication-number"]
            yield item("ted", n, parts[2] if len(parts) == 3 else title, f"https://ted.europa.eu/en/notice/-/detail/{n}",
                       pick(r.get("buyer-name")), ", ".join(x for x in (pick(r.get("buyer-city")), country) if x), "Europe",
                       label, kind, day(r.get("publication-date")), due,
                       (parts[1] + ". " if len(parts) == 3 else "") + text(pick(r.get("description-lot"))),
                       fields=fields)
        if len(rows) < 250: break
        page += 1

def worldbank():
    seen = set()
    for q in ("architectural design", "architect", "urban design", "landscape design", "building design supervision", "branding", "brand strategy"):
        d = fetch_json("https://search.worldbank.org/api/v2/procnotices", {
            "format": "json", "rows": 100, "qterm": q, "srt": "submission_deadline_date", "order": "desc"})
        for r in d.get("procnotices", []):
            title = r.get("bid_description") or ""
            f = disciplines(title)
            if r["id"] in seen or not f or re.search("award", r.get("notice_type", ""), re.I): continue
            seen.add(r["id"])
            yield item("worldbank", r["id"], title, "https://projects.worldbank.org/en/projects-operations/procurement-detail/" + r["id"],
                       r.get("contact_organization") or r.get("project_name"), r.get("project_ctry_name"), "Rest of world",
                       r.get("notice_type"), deadline=day(r.get("submission_deadline_date")), summary=r.get("project_name"), fields=f)

SKILLS = {"Building Architecture": ARCH, "Architecture": ARCH, "Home Design": ARCH, "Building Design": ARCH, "Interior Design": INSIDE,
          "Landscape Design": URBAN, "Urban Design": URBAN, "Urban Planning": URBAN, "Sign Design": SIGNS, "Signage Design": SIGNS,
          "Exhibition Design": EXHIBIT}      # art skills are left out: they are mostly private pictures
BRAND_SKILLS = {"Branding", "Rebranding", "Brand Management", "Brand Marketing", "Brand Strategy", "Corporate Identity", "Brand Identity"}
def freelancer():
    base = "https://www.freelancer.com/api/projects/0.1/"
    jobs, seen = fetch_json(base + "jobs/")["result"], set()
    ids, brand = ([j["id"] for j in jobs if j["name"] in names] for names in (SKILLS, BRAND_SKILLS))
    if not ids: raise RuntimeError("no matching skill categories")
    for ids, offset in [(ids, n) for n in range(0, 500, 100)] + [(brand, n) for n in range(0, 300, 100) if brand]:
        d = fetch_json(base + "projects/active/", {"jobs[]": ids, "limit": 100, "offset": offset, "full_description": "true",
                                                   "job_details": "true", "location_details": "true"})["result"]
        for p in d["projects"]:
            title, body = re.sub(r"\s*-- ?\d+$", "", p["title"]), p.get("description") or p.get("preview_description") or ""
            tags = [j["name"] for j in p.get("jobs") or []]
            f = list(dict.fromkeys(SKILLS[t] for t in tags if t in SKILLS))
            space = re.search(r"\b(house|home|villa|building|room|kitchen|bath|office|floor ?plan|apartment|flat|garden|landscape|"
                              r"interior|exterior|facade|architect\w*|renovation|restaurant|shop|store|caf[eé]|hotel|clinic|permit|"
                              r"ADU|garage|site plan|signage|wayfinding|mural|sculpture|booth|exhibition|duplex|bungalow|residen\w+)\b", title + " " + body, re.I)
            digital = re.search(r"\b(AI|app|software|platform|website|web|dashboard|SaaS|video|documentary|logo|PCB|API|automation|game)\b", title, re.I)
            branding = re.search(r"\bbrand(ing| strateg\w+| identity| guidelines| refresh| positioning| development)\b|\brebrand", title, re.I)
            if branding and re.search(r"social media|tik ?tok|twitter|instagram|ghost ?writ|promotion|influencer|personal brand|video", title, re.I): continue
            if branding: f = list(dict.fromkeys((f if space else []) + ([d for d in disciplines(title) if d in (BRANDING, STRATEGY)] or [BRANDING])))      # logo-only jobs are left out: there are hundreds
            if not (branding or space and f and not digital) or p.get("nonpublic") or p.get("deleted") or p["id"] in seen: continue
            seen.add(p["id"])
            t0 = dt.datetime.fromtimestamp(p["time_submitted"], dt.timezone.utc)
            b, c = p.get("budget") or {}, p["currency"]["code"]
            lo, hi = b.get("minimum"), b.get("maximum")
            budget = f"{c} {lo:,.0f}" + (f"–{hi:,.0f}" if hi else "+") if lo else ""
            rate = p["currency"].get("exchange_rate") or 0
            usd = round(lo * rate) if lo and p.get("type") != "hourly" else None      # the least it may pay; hourly jobs give no total
            if budget and p.get("type") == "hourly": budget += " / hr"
            country = ((p.get("location") or {}).get("country") or {}).get("name") or ""
            region = {"United States": "United States", "Canada": "Canada", "United Kingdom": "United Kingdom"}.get(country, "Rest of world" if country else "Remote / not stated")
            yield item("freelancer", p["id"], title, "https://www.freelancer.com/projects/" + p["seo_url"], "Private client",
                       country, region, "Private project", "private", t0.date().isoformat(),
                       (t0 + dt.timedelta(p.get("bidperiod") or 7)).date().isoformat(), body, budget, f, usd)

def feed(source, url, skip):
    for i in ET.fromstring(fetch(url)).iter("item"):
        cats = [c.text or "" for c in i.findall("category")]
        title, link = text(i.findtext("title")), i.findtext("link")
        if skip.search(title + " " + " ".join(cats)): continue
        body = text(i.findtext("description"))
        full = body + " " + text(i.findtext("{http://purl.org/rss/1.0/modules/content/}encoded"))
        posted = email.utils.parsedate_to_datetime(i.findtext("pubDate")).date().isoformat()
        f = disciplines(title + " " + body)
        if not f and re.search(r"interior|lounge", body, re.I): f = [INSIDE]
        if not f and re.search(r"museum|pavilion|building|house|housing|architects?\b|extension|cabin|tower|school", title + " " + body, re.I): f = [ARCH]
        if not f: continue      # fits none of the site's categories
        yield item(source, link, title, link, "", "", "International", "Competition", "competition", posted,
                   prose_deadline(full), re.sub(r"The post .* appeared first on.*", "", body), fields=f)

def comps():  yield from feed("comps", "https://competitions.archi/feed/", re.compile(r"^results|\bresults$", re.I))
def dezeen(): yield from feed("dezeen", "https://www.dezeen.com/competitions/feed/", re.compile(r"giveaway|^win |thesis", re.I))

SOURCES = {
    "nyc": ("NYC City Record", "https://a856-cityrecord.nyc.gov", nyc), "la": ("Los Angeles RAMP", "https://www.rampla.org", la),
    "sf": ("San Francisco City Partner", "https://sfcitypartner.sfgov.org", sf),
    "apa": ("American Planning Association", "https://www.planning.org/consultants/rfp/search/", apa),
    "sam": ("SAM.gov (US federal)", "https://sam.gov", sam),
    "cities": ("US cities and counties (CivicPlus)", "https://www.civicplus.com", cities),
    "city_pages": ("US cities and counties (own pages)", "https://www.usa.gov/local-governments", city_pages),
    "feeds": ("City and county open-data feeds", "https://data.montgomerycountymd.gov", feeds),
    "boards": ("State boards (MA, OR, IL, NJ, NV, AR), Philadelphia", "https://www.commbuys.com", boards),
    "georgia": ("Georgia Procurement Registry", "https://ssl.doas.state.ga.us/gpr/", georgia),
    "dasny": ("DASNY (New York State)", "https://www.dasny.org/opportunities/rfps-bids", dasny),
    "delaware": ("State of Delaware", "https://mmp.delaware.gov/Bids/", delaware), "canada": ("CanadaBuys", "https://canadabuys.canada.ca", canada),
    "uk_cf": ("UK Contracts Finder", "https://www.contractsfinder.service.gov.uk", uk_cf),
    "uk_fts": ("UK Find a Tender", "https://www.find-tender.service.gov.uk", uk_fts),
    "ted": ("TED (European Union)", "https://ted.europa.eu", ted),
    "worldbank": ("World Bank", "https://projects.worldbank.org/en/projects-operations/procurement", worldbank),
    "freelancer": ("Freelancer", "https://www.freelancer.com", freelancer),
    "comps": ("Competitions.archi", "https://competitions.archi", comps),
    "dezeen": ("Dezeen Competitions", "https://www.dezeen.com/competitions/", dezeen),
}

def is_open(x):
    if x["deadline"]: return x["deadline"] >= str(TODAY)
    return not x["posted"] or x["posted"] >= str(TODAY - dt.timedelta(60))

def run(name):
    t = time.time()
    try:
        rows = list({x["id"]: x for x in SOURCES[name][2]() if x["title"] and is_open(x) and pays(x)}.values())
        return name, rows, "ok", "", time.time() - t
    except LookupError as e:
        return (name, [], "off", str(e), 0) if type(e) is LookupError else (name, None, "failed", repr(e), time.time() - t)
    except Exception as e:
        return name, None, "failed", str(e)[:200], time.time() - t

def save(out):
    for x in out["items"]: geography.locate(x)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text("window.LISTINGS=" + json.dumps(out, ensure_ascii=False).replace("</", "<\\/") + ";\n")
    tmp.replace(OUT)

SLOW = ("sam", "cities", "city_pages", "boards")      # large, and they change slowly
def full_due(sources):
    """True when the large sources were last read more than five and a half hours ago. GitHub skips many hourly runs, so the clock alone cannot decide."""
    read = [s["checked"] for s in sources if s["id"] in SLOW and s.get("checked")]
    return not read or NOW - dt.datetime.fromisoformat(max(read)) > dt.timedelta(hours=5.5)

def main():
    want = sys.argv[1:] or list(SOURCES)
    old = {"items": [], "sources": []}
    if OUT.exists(): old = json.loads(OUT.read_text().split("=", 1)[1].rstrip(";\n"))
    if want == ["hourly"]: want = [s for s in SOURCES if s not in SLOW or full_due(old["sources"])]
    if set(want) - set(SOURCES): sys.exit("Unknown source. Choose from: " + ", ".join(SOURCES))
    old["items"] = [x for x in map(resort, old["items"]) if x["fields"] and pays(x)]
    before = {s["id"]: s for s in old["sources"]}
    items, status = [], {}
    with cf.ThreadPoolExecutor(8) as ex:
        for name, rows, state, note, secs in ex.map(run, want):
            checked = NOW.isoformat(timespec="minutes")
            if rows is None:      # keep the last good copy when a source is down
                rows = [x for x in old["items"] if x["source"] == name and is_open(x)]
                checked = before.get(name, {}).get("checked")
            elif name in ("cities", "city_pages", "boards", "feeds"):
                rows += earlier(name, old["items"])
            items += rows
            status[name] = dict(state=state, note=note, checked=checked)
            print(f"{name:11}{state:8}{len(rows):5} listings {secs:5.0f}s  {note}")
    items += [x for x in old["items"] if x["source"] not in want and is_open(x)]
    known = {x["id"]: x.get("seen") for x in old["items"]}
    had = {x["source"] for x in old["items"]}
    for x in items:               # when a listing first turned up here; blank for a source's first load
        x["seen"] = known[x["id"]] if x["id"] in known else NOW.isoformat(timespec="minutes") if x["source"] in had else None
    seen, unique = set(), []
    squash = lambda t: re.sub(r"\W+|request for|proposals?|qualifications?|\brf[pq]\b", "", t.lower())
    for x in items:              # the same notice is often on a city site and a state board
        k = (squash(x["title"]), x["deadline"], x["region"])
        if len(k[0]) < 24: k += (x["org"].lower(),)
        if k not in seen: seen.add(k); unique.append(x)
    out = {"updated": NOW.isoformat(timespec="seconds"), "items": unique, "sources": [
        dict(id=k, name=v[0], url=v[1], count=sum(x["source"] == k for x in unique),
             **status.get(k, {f: before.get(k, {}).get(f) for f in ("state", "note", "checked")})) for k, v in SOURCES.items()]}
    save(out)
    ids = {x["id"] for x in unique}
    notices = OUT.parent.parent / "notices.json"
    kept = json.loads(notices.read_text()) if notices.exists() else {}
    notices.write_text(json.dumps({k: v for k, v in {**kept, **DETAIL}.items() if k in ids and v}, ensure_ascii=False))
    print(f"{len(unique)} open listings written")
    if all(s["state"] == "failed" for s in status.values()): sys.exit(1)

if __name__ == "__main__":
    main()
