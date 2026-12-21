"""Read bid listings from cities that post on a page of their own design."""
import datetime as dt, html, re, urllib.parse as up

LINK = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
MON = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d\d|\d\d)\b|\b(jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?,? (20\d\d)\b", re.I)
CALL = re.compile(r"\brf[pqis]+\b|request for|qualification|proposal|solicitation|\bbids?\b|invitation|statement of interest", re.I)
DONE = re.compile(r"award(ed)?\b|tabulation|bid results?|closed|cancel|addend(um|a)\b|minutes|agenda|sign[- ]in|plan ?holder|q ?& ?a\b|questions|contract with|\bpermit|review board|\bdraft\b|commission\b|committee|guidelines|standards|ordinance|application", re.I)
VAGUE = re.compile(r"^(read more|learn more|view|details?|click here|more|download|here|pdf|open|bid (documents?|packet)|link)\b.{0,12}$", re.I)

def clean(s):
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.I | re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()

def tidy(title):
    title = re.sub(r"\s*[,(]?\s*\d+(\.\d+)? ?[KM]B\b.*|\s*[(\[]?\b(pdf|docx?)\b[)\]]?\s*$|\(opens in.*|\b(Posted|Due|Closes?):? .*\d{4}.*", "", title, flags=re.I)
    return title.strip(" -–|:,")

def dates(s):
    for m in DATE.finditer(s):
        try:
            y = int(m[3] or m[6]); y += 2000 if y < 100 else 0
            yield m.start(), dt.date(y, int(m[1]) if m[1] else MON[m[4][:3].lower()], int(m[2] or m[5]))
        except ValueError: pass

def due_date(s, today):
    """A coming date, best when it follows a word such as 'due'. None when only past or no dates appear."""
    found = [(i, d) for i, d in dates(s) if today <= d <= today + dt.timedelta(270)
             and not re.search(r"(post|issue|publish|updat|start|pre-?bid|pre-?propos|conference|meeting|question)[^.;\d]{0,25}$", s[max(0, i - 40):i], re.I)]
    near = [d for i, d in found if re.search(r"due|clos|deadline|open(ing|s)?|until|by|submi|before|receiv|extended|\bend(s|ing)?\b", s[max(0, i - 45):i], re.I)]
    found = [(i, d) for i, d in found if d > today]
    return near[0] if near else max((d for i, d in found if i < found[0][0] + 120), default=None)     # a lone "today" is usually just the page's clock

def read(url, page, fits, today):
    """Yield (link, title, deadline, context) for design work that is still open."""
    page = re.sub(r"<(script|style|nav|header|footer)\b.*?</\1>", " ", page, flags=re.I | re.S)
    links, seen = list(LINK.finditer(page)), set()
    for n, m in enumerate(links):
        title = clean(m[2])
        before = clean(page[max(links[n - 1].end() if n else 0, m.start() - 700):m.start()])
        if VAGUE.search(title) or len(title) < 8: title = before[-140:].split(". ")[-1].strip(" -–|:")
        after = clean(page[m.end():min(links[n + 1].start() if n + 1 < len(links) else len(page), m.end() + 1500)])[:500]
        if len(title) < 12 or len(title) > 260 or DONE.search(title) or not fits(title): continue
        context = f"{title} {after}"
        due = due_date(context, today) or due_date(before[-160:], today)
        if not due or not CALL.search(context + " " + before[-160:] + " " + url): continue
        title = tidy(title)
        key = re.sub(r"\W+", "", title.lower())
        if any(key in k or k in key or key[:36] == k[:36] for k in seen): continue
        seen.add(key)
        yield up.urljoin(url, html.unescape(m[1].strip()).replace(" ", "%20")), title, due.isoformat(), after

    # Some cities post the notice as plain text with no link of its own.
    lines = [clean(x) for x in re.split(r"</?(?:p|div|li|tr|td|th|h[1-6]|br|section|article|ul|table)\b[^>]*>", page, flags=re.I)]
    lines = [x for x in lines if x]
    for i, title in enumerate(map(tidy, lines)):
        if not 14 < len(title) <= 220 or DONE.search(title) or not fits(title) or re.search(r"\b(for|of|the|and|to)$", title, re.I): continue
        after = " ".join(lines[i + 1:i + 6])[:600]
        if not CALL.search(f"{title} {after} {url}"): continue
        due = due_date(title + " " + after, today)
        key = re.sub(r"\W+", "", title.lower())
        if due and not any(key in k or k in key or key[:36] == k[:36] for k in seen):
            seen.add(key)
            yield url, title, due.isoformat(), after
