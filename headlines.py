#!/usr/bin/env python3
"""Answer "What do they want?" for each listing with a small language model running on this machine.

Usage: python3 headlines.py [minutes]      (needs llama-server on 127.0.0.1:8099)
Headlines are kept in site/headlines.json, so each listing is only written once unless its notice changes.
"""
import hashlib, json, re, sys, time, unicodedata, urllib.request
from pathlib import Path

import collect
from geography import STATES

HERE = Path(__file__).resolve().parent
KEPT, NOTICES = HERE / "site" / "headlines.json", HERE / "notices.json"
SERVER = "http://127.0.0.1:8099/v1/chat/completions"
VERSION = "3"            # change this to rewrite every headline
RULES = """A website asks: "What do they want?" You are given one notice from a client looking for an architect, designer, planner or artist. Answer the question in plain English, as a noun phrase, then say where.

Reply with exactly two lines:
Want: the answer, at most 10 words, no full stop
Where: the town and state or country of the project, or NONE

Rules for Want:
- It must finish the sentence "They want ...". Start with "A", "An", "Their" or a plain noun. Never start with a verb such as Design, Build, Plan or Renovate.
- Name the actual thing: a school, a town plan, a sign system, a brand identity. Translate other languages.
- Use "their" for things the client already has: "A renovation of their town hall", "A new roof for their middle school".
- Do not put the town, state, country or client name in Want. They go in Where.
- Work on an existing place is not a new place: "An upgrade of their hospital", never "A hospital".
- Only if the job is inspecting or managing construction on site, say "Someone to oversee ...". If it is maintenance, say "Maintenance of ...".
- If goods are being bought, name the goods: "Furniture for their school".
- If they want help over several years with no set project, say "An on-call architect" (or planner, designer).
- If they want an architect but name no project, say "An architect". If any building or project is named, name it: "An architect for their guard booths".
- Always answer in English, whatever language the notice is in.
- For a competition, name what entrants make: "A yoga pavilion".
- Name the result, not the paperwork: never "a submission", "a contract", "a labor agreement", "a white paper", "design-build", "engineering services". Say what will exist when the job is done.
- Say only what the notice says. Never guess. Leave out reference numbers, dates, money, funding and words like RFP, RFQ, solicitation, services.
- If the notice does not say what is wanted, write "Want: UNCLEAR".
Where: only the place of the project itself, never the home of an organizer or a past winner.

Examples:
Notice: RFQ 27-014 A/E SVCS - ELEM SCH ADDN | Client: Dover School District | Place: Dover, New Hampshire
Want: An addition to their elementary school
Where: Dover, New Hampshire
Notice: Maîtrise d'œuvre pour la réhabilitation de la salle des fêtes | Client: Commune de Lunel | Place: Lunel, France
Want: A renovation of their village hall
Where: Lunel, France
Notice: Opracowanie dokumentacji projektowej przebudowy budynku szkoły | Client: Gmina Lipno | Place: Lipno, Poland
Want: A remodel of their school
Where: Lipno, Poland
Notice: Neubau Feuerwache, Objektplanung Gebäude, Lph 1-9 | Client: Stadt Celle | Place: Celle, Germany
Want: A new fire station
Where: Celle, Germany
Notice: Dirección de obra de la reforma del mercado municipal | Client: Ayuntamiento de Jaca | Place: Jaca, Spain
Want: Someone to oversee the renovation of their market
Where: Jaca, Spain
Notice: Comprehensive Plan Update | Client: Town of Hull | Place: Massachusetts
Want: An update of their town plan
Where: Hull, Massachusetts
Notice: Refresh our coffee brand | Client: Private client | Place: not stated
Want: A fresh brand identity for their coffee company
Where: NONE
Notice: The Reading Room | Client: not stated | Place: not stated | Type: Competition
Details: Archline invites designers worldwide to propose a small library for a mountain village in Nepal.
Want: A small library for a mountain village
Where: Nepal
Notice: Town Hall Interior Architectural Review | Client: Elma, Washington | Place: not stated
Want: A review of the interior of their town hall
Where: Elma, Washington
Notice: Sunroom Addition in Ohio | Client: Private client | Place: United States
Want: A sunroom addition
Where: Ohio
Notice: RFQ Architectural Services | Client: City of Salem | Place: Salem, Oregon
Want: An architect
Where: Salem, Oregon"""

fold = lambda s: "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
def spell(s):
    """"Dover, NH" -> "Dover, New Hampshire"."""
    return re.sub(r"(?:(?<=, )|^)([A-Z]{2})$", lambda m: STATES.get(m[1], m[1]), s.strip())

def notice(x, more=""):
    place = x["place"] or ("" if x["region"] in ("International", "Remote / not stated") else x["region"])
    org = re.sub(r"_\d+$", "", x["org"])
    if x["source"] in ("cities", "city_pages", "feeds") and not place.strip(): org = spell(org)
    more = re.sub(r"^Architectural, (construction, engineering and inspection|engineering and planning) services\. ", "", more or x["summary"] or "none")      # the EU's own label, on every notice
    return f"Notice: {x['title']} | Client: {spell(org) or 'not stated'} | Place: {spell(place) or 'not stated'} | Type: {x['label']}\nDetails: {more[:600]}"

def ask(words, hint=""):
    """The model's two answers: what they want, and where."""
    body = {"messages": [{"role": "system", "content": RULES}, {"role": "user", "content": words + hint}],
            "temperature": 0, "max_tokens": 60, "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(SERVER, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        out = json.load(r)["choices"][0]["message"]["content"]
    out = re.sub(r"<think>.*?</think>", "", out, flags=re.S)
    get = lambda k: (re.search(rf"^\W*{k}:\s*(.+)$", out, re.I | re.M) or ["", ""])[1].strip(" \"'“”.*")
    where = get("where")
    return get("want"), "" if where.upper() in ("NONE", "NOT STATED", "UNCLEAR", "N/A") else where

VERBS = r"(design|build|plan|renovate|update|write|create|develop|supply|provide|review|oversee|maintain|upgrade|repair|improve|install|construct|make|prepare|refine|remodel|convert|enter|hire|find)"
def problem(line, words, english=True):
    """Why an answer cannot be trusted, or None."""
    if not line or "UNCLEAR" in line.upper(): return "unclear"
    if len(line) > 90 or len(line.split()) > 14: return "too long"
    if re.match(VERBS + r" (a|an|the|their|and|new)\b", line, re.I): return "it starts with a verb, not a thing"
    if re.search(r"\bRF[PQI]\b|solicitation|not stated", line, re.I): return "jargon"
    if re.fullmatch(r"(an? |the |their )?(new )?(design|project|services?|work|plan|proposal|building project|design services)( for their \w+)?", line, re.I) and not re.search(r"plan for", line): return "it does not say what is wanted"
    if re.search(r"\b(application|grant|CDBG)\b", line): return "it describes the funding, not the work"
    if "oversee" in line.lower() and not re.search(r"inspect|overs|supervis|construction (manag|admin)|owner.s rep|project manage|überwach|suivi|direction de", words, re.I): return "nothing says construction needs overseeing"
    if re.search(r"\b(submission|contract|(labor )?agreement|white papers?|design[-/ ]build|add/alter|IDIQ|A ?& ?E|project delivery|consulting services|(engineering|construction) services)\b", line, re.I): return "it names the paperwork, not the thing"
    if re.search(r"maintenance service", words.split("|")[0], re.I) and not re.search(r"maint|repair|upkeep", line, re.I): return "the notice asks for maintenance"
    if re.search(r"construction (inspection|management|administration|oversight)", words.split("|")[0], re.I) and not re.search(r"overs|inspect|manage", line, re.I): return "the notice asks for someone to oversee construction"
    if re.match(r"(an?|the) (new )?([\w-]+ ){0,3}(medical center|hospital|campus|university|air force base)$", line, re.I) and not re.search(r"\bnew\b|replacement", words, re.I): return "the place already exists"
    if re.search(r"\b(de|du|des|la|le|les|der|die|das|und|für|del|di|della|per|y|et|het|voor|na|dla|og|och|ja)\b", line) or re.search(r"ma[iî]trise|projekt|travaux|[ąęłżźśćńěščřžůāēīūőűşğøæåßäöÀ-ß\u0370-\u04ff]", line): return "it is not in English"
    if re.search(r"master of works?|work management|project owner|\bglobal (design|mission|project)|\bmission\b", line, re.I): return "it is a word-for-word translation; name what will be built or changed"
    source = fold(words)
    for n in re.findall(r"\d+", line):
        if n not in source: return f"number {n} is not in the notice"
    if english:
        for w in re.findall(r"(?<!^)(?<![.:] )\b[A-Z][\w'’-]{2,}", line):
            if re.sub("['’]s$", "", fold(w)) not in source: return f"name {w} is not in the notice"
    return None

def trust_place(where, words):
    """Keep a place only when its first name is written in the notice."""
    first = fold(where.split(",")[0]).strip()
    return where if first and len(where) < 60 and first in fold(words) else None

GENERIC = re.compile(r"(an? )?(on-call )?(architects?|engineers?|planners?|designers?|architects?([- ]| and | or )engineers?)( firms?| teams?)?", re.I)
PLAIN = {collect.ARCH: "An architect", collect.INSIDE: "An interior designer", collect.URBAN: "A planner", collect.MASTER: "A planner", collect.SIGNS: "A sign system", collect.WAYS: "A wayfinding system",
    collect.BRANDING: "A brand identity", collect.STRATEGY: "A brand strategy", collect.ART: "An artwork", collect.EXHIBIT: "An exhibition", collect.GRAPHICS: "Environmental graphics"}
def plain(x):
    """What is certain when the notice gives no safe answer. An open competition keeps its own name."""
    if x["source"] in ("comps", "dezeen"): return None
    if re.search(r"design[-/ ]build", x["title"], re.I): return "A design-build team"
    return PLAIN.get(x["fields"][0], "An architect")

def write(x, more=""):
    """(what they want, where, why the model's own answer was not used)"""
    words = notice(x, more)
    english = x["source"] != "ted"
    line, where = ask(words); bad = problem(line, words, english)
    if bad:
        hint = "Say what you can be sure of from the title, client and details" if bad == "unclear" else f"A first try, “{line}”, was rejected: {bad}. Use only facts from the notice"
        line, where = ask(words, f"\n({hint}. Answer in English.)")
        bad = problem(line, words, english)
    elif GENERIC.fullmatch(line):      # is there really no project in the notice?
        again, there = ask(words, f"\n(“{line}” is vague. If the notice names a building, site or project, add it: “{line} for their ...”. If it names none, repeat “{line}”.)")
        if not problem(again, words, english): line, where = again, there or where
    return plain(x) if bad else line, trust_place(where, words), bad

THIN = ("cities", "boards", "georgia", "la", "delaware", "feeds")
def read_notice(x):
    """The notice page itself, for listings that arrive with little more than a title."""
    try: page = collect.fetch(x["url"], tries=1, timeout=15)
    except Exception: return ""
    if page.startswith("%PDF"): return ""
    page = re.sub(r"<(script|style|nav|header|footer|select|noscript)\b.*?</\1>", " ", page, flags=re.S | re.I)
    words = collect.text(page)
    if collect.text(x["title"])[:40].lower() not in words.lower(): return ""
    hits = lambda s: len(set(re.findall(r"project|scope|design|architect|building|propos|renovat|construct|square f|seeking|located|descri|addition|consultant", s, re.I))) - 3 * len(re.findall(r"sign up|website|password|subscri|purchaser|fiscal", s, re.I))
    best = max(range(0, max(1, len(words) - 300), 150), key=lambda n: hits(words[n:n + 600]))
    return collect.short(words[best:best + 600], 600) if hits(words[best:best + 600]) > 2 else ""

def mark(x, more): return VERSION + ":" + hashlib.sha1((x["title"] + (more or x["summary"])[:400]).encode()).hexdigest()[:10]

def main():
    stop = time.time() + 60 * float(sys.argv[1] if len(sys.argv) > 1 else 20)
    data = json.loads(collect.OUT.read_text().split("=", 1)[1].rstrip(";\n"))
    kept = json.loads(KEPT.read_text()) if KEPT.exists() else {}
    kept = {k: v for k, v in kept.items() if v[0].startswith(VERSION + ":") and (v[1] or k.startswith(("comps:", "dezeen:")))}
    more = json.loads(NOTICES.read_text()) if NOTICES.exists() else {}
    here = {x["id"] for x in data["items"]}
    front = lambda x: x["region"] in ("United States", "International") or x["region"] == "Remote / not stated" and any(f.startswith("Brand") for f in x["fields"])
    todo = [x for x in data["items"] if x["id"] not in kept or (x["id"] in more and kept[x["id"]][0] != mark(x, more[x["id"]]))]
    todo.sort(key=lambda x: (not front(x), x["deadline"] or "9"))
    def twin(x): return (x["deadline"], (x.get("headline") or x["id"]).lower(), (x["id"] if (x.get("where") or "United States") == "United States" else x["where"]).lower())
    done = 0
    def save():
        for x in data["items"]: _, x["headline"], x["where"] = kept.get(x["id"], (0, None, None))
        met = {}
        for x in data["items"]:      # one job posted on both a city and a state site
            x["twin"] = met.setdefault(twin(x), x["source"]) != x["source"]
        KEPT.write_text(json.dumps({k: v for k, v in kept.items() if k in here}, ensure_ascii=False))
        if done: data["written"] = int(time.time())      # tells open pages that there is something new
        collect.save(data)
    for x in todo:
        if time.time() > stop: break
        long = more.get(x["id"], "")
        if x["source"] in THIN and len(long or x["summary"]) < 190: long = read_notice(x) or long
        try: line, where, why = write(x, long)
        except OSError as e: print("model stopped answering:", type(e).__name__); break
        kept[x["id"]] = [mark(x, more.get(x["id"], "")), line, where]; done += 1
        if done % 10 == 0: save()
    save()
    print(f"{done} written, {len(todo) - done} still to do, {sum(bool(v[1]) for k, v in kept.items() if k in here)} of {len(here)} listings have one")

if __name__ == "__main__":
    main()
