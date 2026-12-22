import json
import datetime as dt, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import collect as c, own_pages
import headlines as h

class Matching(unittest.TestCase):
    def test_design_work_is_kept(self):
        for title, want in {"New Behchoko School Schematic Design": "Architecture", "Downtown Wayfinding Program": c.WAYS,
                            "Lobby interior design services": "Interiors", "Design-Build Services for Academic Space": "Architecture", "Riverfront Park Master Plan": c.MASTER,
                            "Brooklyn Bridge Park 334 Furman Exhibition RFP": c.EXHIBIT}.items():
            self.assertIn(want, c.disciplines(title), title)
    def test_lookalikes_are_dropped(self):
        for title in ("Selection of Solution Architect", "TBIPS - I.11. Technology Architects", "Enterprise Architecture Tool",
                      "Lunar Surface Logistics Architecture Study", "Citywide Landscaping Services", "General Plumbing Services", "Provision of Naval Architecture Services", "RFP - Storm Drain System Master Plan", "Design-Build Traffic Signal Upgrade", "Design-Build Chiller Replacement - Boise Airport", "Proliferated Warfighter Space Architecture"):
            self.assertEqual(c.disciplines(title), [], title)
    def test_cpv(self):
        self.assertEqual(c.disciplines("x", "", ["71420000"]), [c.URBAN])
        self.assertEqual(c.disciplines("x", "", ["45231400"]), [])

class OwnPages(unittest.TestCase):
    today = dt.date(2026, 12, 21)
    def read(self, body, url="https://x.gov/bids"):
        return [(t, d) for _, t, d, _ in own_pages.read(url, body, c.disciplines, self.today)]
    def test_link_table_and_plain_text(self):
        self.assertEqual(self.read('<a href="a.pdf">RFQ Library Architectural Services</a> Due: January 8, 2027'), [("RFQ Library Architectural Services", "2027-01-08")])
        self.assertEqual(self.read('<tr><td>City Hall Interior Design</td><td>Posted 12/21/2026</td><td>01/15/2027</td></tr>'), [("City Hall Interior Design", "2027-01-15")])
        self.assertEqual(self.read('<p>REQUEST FOR PROPOSALS FOR ARCHITECTURAL SERVICES</p><p>Proposals must be received by 1/12/27.</p>'), [("REQUEST FOR PROPOSALS FOR ARCHITECTURAL SERVICES", "2027-01-12")])
    def test_file_sizes_and_repeats(self):
        page = "".join(f"<li>RFP 27-93 2050 Community Comprehensive Plan Request{x}</li><li>Due: February 2, 2027</li>" for x in (" , 96KB pdf", " for Proposals Full Solicitation , 793KB pdf"))
        self.assertEqual(self.read(page), [("RFP 27-93 2050 Community Comprehensive Plan Request", "2027-02-02")])
    def test_end_date_belongs_to_its_own_notice(self):
        page = "<h4>27-095 - Design Services for White Street Elementary School</h4><p>End date: Wednesday January 13, 2027 at 2 p.m.</p><h4>27-094 - New Pizza Line</h4><p>End date: Wednesday February 10, 2027 at 2 p.m.</p>"
        self.assertEqual(self.read(page), [("27-095 - Design Services for White Street Elementary School", "2027-01-13")])
    def test_other_kinds_of_design(self):
        for t in ("Website Design Services for the Housing Authority", "Design Services for School HVAC Replacement", "Graphic Design Services for the Library"): self.assertEqual(c.disciplines(t), [], t)
        self.assertIn(c.MASTER, c.disciplines("Park Master Plan Design Services"))
        for t in ("Designer Services for Town Hall", "Fire Station Design Services", "Architectural Design Services for Elevator Lobby"): self.assertIn("Architecture", c.disciplines(t), t)
    def test_not_opportunities(self):
        self.assertEqual(self.read('<a href="b">Architectural Review Board</a> Meeting January 8, 2027'), [])
        self.assertEqual(self.read('<a href="a.pdf">RFQ Library Architect</a> Due: January 8, 2025'), [])
        self.assertEqual(self.read('<nav><a href="p">Master Plan</a></nav><p>Bids due 1/8/2027</p>'), [])

class Feeds(unittest.TestCase):
    def test_rows(self):
        rows = [{"description": "Library Architectural\n Services", "type": "RFP", "number": "12", "issuancedate": "2026-12-01T00:00:00.000", "closingdate": "2027-02-24T00:00:00.000"},
                {"description": "Motor Oils", "type": "IFB", "number": "13", "closingdate": "2027-02-24T00:00:00.000"}]
        got = list(c.feed_rows(c.FEEDS[0], rows))
        self.assertEqual([(x["title"], x["deadline"], x["posted"], x["label"]) for x in got], [("Library Architectural Services", "2027-02-24", "2026-12-01", "RFP")])

class Branding(unittest.TestCase):
    def test_yes(self):
        for t, want in {"City Branding and Marketing Services": [c.BRANDING], "Downtown Rebranding": [c.BRANDING], "Logo Redesign for Transit Agency": [c.BRANDING],
                        "Brand Architecture and Positioning": [c.STRATEGY], "RFP: Brand Strategy and Visual Identity": [c.STRATEGY, c.BRANDING]}.items():
            self.assertEqual(c.disciplines(t), want, t)
        self.assertEqual(c.disciplines("Wayfinding Signage and City Branding"), [c.WAYS, c.SIGNS, c.BRANDING])
    def test_no(self):
        for t in ("Brand Name or Equal Laptops", "Cattle Branding Equipment", "Branding Irons", "Name Brand Tires", "Identity Management Software"): self.assertEqual(c.disciplines(t), [], t)

class Categories(unittest.TestCase):
    def test_public_art(self):
        for t in ("Public Art Commission for City Hall Plaza", "Call for Artists: Downtown Mural", "Brownsville Gateway U.S. Land Port of Entry Art in Architecture", "Kunst am Bau Grundschule Nord"):
            self.assertEqual(c.disciplines(t)[:1], [c.ART], t)
        for t in ("State of the Art Laboratory Equipment", "Martial Arts Instruction", "Artist Relations Software"): self.assertEqual(c.disciplines(t), [], t)
    def test_pairs_are_told_apart(self):
        for title, want in {"Campus Master Plan": [c.MASTER], "Comprehensive Plan Update": [c.URBAN], "Airfield Signage Improvements": [c.SIGNS], "Trail Wayfinding": [c.WAYS],
                            "Museum Exhibit Design": [c.EXHIBIT], "Environmental Graphics for Library": [c.GRAPHICS]}.items(): self.assertEqual(c.disciplines(title), want, title)
    def test_card_color(self):
        self.assertEqual(c.in_order("ADU Design and Permitting", [c.INSIDE, c.ARCH])[0], c.ARCH)
        self.assertEqual(c.in_order("Library Interior Design and Architecture", [c.ARCH, c.INSIDE])[0], c.INSIDE)
        self.assertEqual(c.disciplines("Landscape Architect Services"), [c.URBAN])
    def test_old_listings(self):
        self.assertEqual(c.resort(dict(title="Port of Entry Art in Architecture", summary="", fields=["Architecture"]))["fields"], [c.ART])
        x = dict(title="Town Plan", summary="", fields=["Landscape & urban"]); self.assertEqual(c.resort(x)["fields"], [c.URBAN])
        self.assertEqual(c.resort(dict(title="Odd", summary="", fields=["Other design"]))["fields"], [])

class Text(unittest.TestCase):
    def test_mend(self):
        self.assertEqual(c.text("Medical Center â€“ Supply"), "Medical Center – Supply"); self.assertEqual(c.text("Café São João"), "Café São João")

class Page(unittest.TestCase):
    def test_every_source_has_a_group(self):
        page = (c.OUT.parent / "index.html").read_text(); kinds = page[page.index("const KINDS="):].split("\n")[0]
        for s in json.loads(c.OUT.read_text().split("=", 1)[1].rstrip(";\n"))["sources"]: self.assertRegex(kinds, r"\b%s\b" % s["id"])

class Places(unittest.TestCase):
    def test_locate(self):
        def at(source="sam", region="United States", place="", org="", title="", where=None):
            x = c.geography.locate(dict(source=source, region=region, place=place, org=org, title=title, where=where)); return x["state"], x["country"], x["continent"]
        us = "United States"
        self.assertEqual(at(place="Great Falls, MT"), ("Montana", us, None)); self.assertEqual(at(place="DC"), ("Washington DC", us, None))
        self.assertEqual(at("cities", org="Waynesboro, GA"), ("Georgia", us, None)); self.assertEqual(at("boards", place="Oregon"), ("Oregon", us, None))
        self.assertEqual(at(title="VA Medical Center - Canandaigua, NY Design-Build"), ("New York", us, None)); self.assertEqual(at(title="IDIQ for A-E Services"), (None, us, None))
        self.assertEqual(at(place="Caracas, VE-M"), (None, "Venezuela", "South America")); self.assertEqual(at(place="Thessaloniki", title="Consulate Rehabilitation, Thessaloniki, Greece"), (None, "Greece", "Europe"))
        self.assertEqual(at("ted", "Europe", "Lunel, France"), (None, "France", "Europe")); self.assertEqual(at("worldbank", "Rest of world", "Egypt, Arab Republic of"), (None, "Egypt", "Africa"))
        self.assertEqual(at("canada", "Canada", "Ottawa, Ontario"), (None, "Canada", "North America")); self.assertEqual(at("comps", "International", title="Library in Portugal"), (None, None, None))
        self.assertEqual(at(title="Waste Services for the New England District"), (None, us, None)); self.assertEqual(at(title="Design-Build Baden-Wurttemberg Rheinland"), (None, "Germany", "Europe"))
        self.assertEqual(at("freelancer", "Remote / not stated", title="Villa Design Kuwait"), (None, "Kuwait", "Asia")); self.assertEqual(at("freelancer", "Remote / not stated", title="Home Wiring"), (None, None, None))

class Timing(unittest.TestCase):
    def test_full_due(self):
        ago = lambda h: [dict(id="sam", checked=(c.NOW - c.dt.timedelta(hours=h)).isoformat(timespec="minutes")), dict(id="nyc", checked=c.NOW.isoformat()), dict(id="boards", checked=None)]
        self.assertFalse(c.full_due(ago(2))); self.assertTrue(c.full_due(ago(7))); self.assertTrue(c.full_due([]))

class Pay(unittest.TestCase):
    def test_minimum(self):
        for source, usd, want in (("freelancer", 30, False), ("freelancer", 2999, False), ("freelancer", 3000, True), ("freelancer", None, False),
                                  ("cities", None, True), ("uk_fts", 1250, False), ("uk_fts", 350000, True)):
            self.assertEqual(c.pays(dict(source=source, usd=usd)), want, (source, usd))
        self.assertFalse(c.pays(dict(source="freelancer")))      # kept from before the minimum
    def test_dollars(self):
        self.assertEqual(c.dollars({"amount": 1000, "currency": "GBP"}), 1250); self.assertIsNone(c.dollars({"amount": 5, "currency": "XYZ"})); self.assertIsNone(c.dollars(None))

class Answers(unittest.TestCase):
    words = "Notice: RFQ 27-014 ELEM SCH ADDN | Client: Dover | Place: Dover, New Hampshire"
    def test_good(self):
        for l in ("An addition to their elementary school", "An architect", "Design guidelines for their downtown", "Plan review for their school"): self.assertIsNone(h.problem(l, self.words), l)
    def test_bad(self):
        for l in ("UNCLEAR", "", "Design a school addition", "Renovate their town hall", "A project", "A school in Boston", "A school with 40 classrooms", "An RFQ for a school"): self.assertIsNotNone(h.problem(l, self.words), l)
    def test_true_to_the_notice(self):
        self.assertIsNotNone(h.problem("A medical center", "Notice: Design-Build compliance, medical center Nashville"))
        self.assertIsNotNone(h.problem("Wayfinding for their clinic", "Notice: WAYFINDING Maintenance Service | Client: clinic"))
        self.assertIsNotNone(h.problem("A riverfront trail", "Notice: Construction Inspection Services for Trail | Client: x"))
    def test_oversee(self):
        self.assertIsNotNone(h.problem("Someone to oversee their civic center", "Notice: Civic Center Interior Architectural Review | Client: x"))
        self.assertIsNone(h.problem("Someone to oversee their new trail", "Notice: Construction Inspection Services for Trail | Client: x"))
        self.assertIsNotNone(h.problem("A Design/Build submission for their campus", "Notice: Design/Build campus | Client: x"))
    def test_place(self):
        self.assertEqual(h.trust_place("Dover, New Hampshire", self.words), "Dover, New Hampshire")
        self.assertIsNone(h.trust_place("Boston, Massachusetts", self.words)); self.assertIsNone(h.trust_place("", self.words))
    def test_state(self): self.assertEqual(h.spell("Dover, NH"), "Dover, New Hampshire")

class Outages(unittest.TestCase):
    def test_silent_board_keeps_its_listings(self):
        row = lambda host, due: {"source": "boards", "org": "Town", "url": f"https://{host}/bso/x?docId=1", "deadline": due}
        old = [row("www.commbuys.com", "2099-01-01"), row("www.commbuys.com", "2020-01-01"), row("oregonbuys.gov", "2099-01-01")]
        c.SILENT.add("www.commbuys.com")
        try: self.assertEqual(c.earlier("boards", old), old[:1])
        finally: c.SILENT.clear()

class Parsing(unittest.TestCase):
    def test_city_bid_page(self):
        row = lambda id, title, status, due: (f'<div class="listItemsRow bid"><span><a href="bids.aspx?bidID={id}">{title}</a></span><br> <span>RFQ for design. [<a href="x">Read on</a>]</span>'
            f'<div class="bidStatus"><div><span>Status:</span><span>Closes:</span></div><div><span>{status}</span><span>{due}</span></div></div></div>')
        page = row(1, "Library Architectural Services", "Open", "1/22/2027 2:00 PM") + row(2, "Museum Architect", "Closed", "1/2/2020") + row(3, "Road Salt", "Open", "1/9/2027")
        got = list(c.civic_rows("x.gov", "X, VT", page))
        self.assertEqual([(g["id"], g["deadline"], g["label"]) for g in got], [("cities:x.gov-1", "2027-01-22", "RFQ")])
    def test_deadlines_in_prose(self):
        self.assertEqual(c.prose_deadline("Registration closes 3 March 2027. Submission Deadline: May 14 th , 2027 Winners June 14, 2027"), "2027-05-14")
        self.assertEqual(c.prose_deadline("The submission deadline is 28 February 2027, and winners"), "2027-02-28")
        self.assertIsNone(c.prose_deadline("Results announced in 2027"))
    def test_contacts_are_removed(self):
        self.assertNotRegex(c.short("Mail jo@city.gov or call (212) 555-0100"), "jo@|0100")
    def test_kinds(self):
        self.assertEqual([c.kind_of(x) for x in ("RFI - Request for Information", "RFP - Request For Proposal", "Request for Expression of Interest", "Design contest")],
                         ["rfi", "rfp", "rfp", "competition"])
    def test_open(self):
        self.assertFalse(c.is_open({"deadline": "2020-01-01", "posted": None}))
        self.assertTrue(c.is_open({"deadline": str(c.TODAY), "posted": None}))
unittest.main()
