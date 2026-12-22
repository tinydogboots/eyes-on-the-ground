"""Which US state, or which country and continent, a listing is in."""
import re

STATES = dict(zip("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR".split(),
    "Alabama,Alaska,Arizona,Arkansas,California,Colorado,Connecticut,Delaware,Florida,Georgia,Hawaii,Idaho,Illinois,Indiana,Iowa,Kansas,Kentucky,Louisiana,Maine,Maryland,Massachusetts,Michigan,Minnesota,Mississippi,Missouri,Montana,Nebraska,Nevada,New Hampshire,New Jersey,New Mexico,New York,North Carolina,North Dakota,Ohio,Oklahoma,Oregon,Pennsylvania,Rhode Island,South Carolina,South Dakota,Tennessee,Texas,Utah,Vermont,Virginia,Washington,West Virginia,Wisconsin,Wyoming,Washington DC,Puerto Rico".split(",")))
CONTINENTS = {
 "Africa": "Algeria,Angola,Benin,Botswana,Burkina Faso,Burundi,Cabo Verde,Cameroon,Central African Republic,Chad,Comoros,Congo,Democratic Republic of the Congo,Côte d'Ivoire,Djibouti,Egypt,Equatorial Guinea,Eritrea,Eswatini,Ethiopia,Gabon,Gambia,Ghana,Guinea,Guinea-Bissau,Kenya,Lesotho,Liberia,Libya,Madagascar,Malawi,Mali,Mauritania,Mauritius,Mayotte,Morocco,Mozambique,Namibia,Niger,Nigeria,Réunion,Rwanda,São Tomé and Príncipe,Senegal,Seychelles,Sierra Leone,Somalia,South Africa,South Sudan,Sudan,Tanzania,Togo,Tunisia,Uganda,Zambia,Zimbabwe",
 "Asia": "Afghanistan,Armenia,Azerbaijan,Bahrain,Bangladesh,Bhutan,Brunei,Cambodia,China,Georgia,Hong Kong,India,Indonesia,Iran,Iraq,Israel,Japan,Jordan,Kazakhstan,Kuwait,Kyrgyzstan,Laos,Lebanon,Malaysia,Maldives,Mongolia,Myanmar,Nepal,North Korea,Oman,Pakistan,Palestine,Philippines,Qatar,Saudi Arabia,Singapore,South Korea,Sri Lanka,Syria,Taiwan,Tajikistan,Thailand,Timor-Leste,Turkey,Turkmenistan,United Arab Emirates,Uzbekistan,Vietnam,Yemen",
 "Europe": "Albania,Andorra,Austria,Belarus,Belgium,Bosnia and Herzegovina,Bulgaria,Croatia,Cyprus,Czechia,Denmark,Estonia,Faroe Islands,Finland,France,Germany,Gibraltar,Greece,Hungary,Iceland,Ireland,Italy,Kosovo,Latvia,Liechtenstein,Lithuania,Luxembourg,Malta,Moldova,Monaco,Montenegro,Netherlands,North Macedonia,Norway,Poland,Portugal,Romania,Russia,San Marino,Serbia,Slovakia,Slovenia,Spain,Sweden,Switzerland,Ukraine,United Kingdom,Vatican City",
 "North America": "Antigua and Barbuda,Aruba,Bahamas,Barbados,Belize,Bermuda,Canada,Costa Rica,Cuba,Curaçao,Dominica,Dominican Republic,El Salvador,Greenland,Grenada,Guadeloupe,Guatemala,Haiti,Honduras,Jamaica,Martinique,Mexico,Nicaragua,Panama,Saint Kitts and Nevis,Saint Lucia,Saint Pierre and Miquelon,Saint Vincent and the Grenadines,Trinidad and Tobago",
 "South America": "Argentina,Bolivia,Brazil,Chile,Colombia,Ecuador,French Guiana,Guyana,Paraguay,Peru,Suriname,Uruguay,Venezuela",
 "Oceania": "Australia,Fiji,French Polynesia,Kiribati,Marshall Islands,Micronesia,Nauru,New Caledonia,New Zealand,Palau,Papua New Guinea,Samoa,Solomon Islands,Tonga,Tuvalu,Vanuatu"}
CONTINENT = {c: k for k, v in CONTINENTS.items() for c in v.split(",")}
ALIAS = {"Baden-Wurttemberg": "Germany", "Baden-Württemberg": "Germany", "Bavaria": "Germany", "Czech Republic": "Czechia", "Türkiye": "Turkey", "Turkiye": "Turkey", "Korea": "South Korea", "Republic of Korea": "South Korea", "Viet Nam": "Vietnam", "Russian Federation": "Russia", "Cote d'Ivoire": "Côte d'Ivoire",
    "Congo, Democratic Republic of": "Democratic Republic of the Congo", "Lao People's Democratic Republic": "Laos", "Kyrgyz Republic": "Kyrgyzstan", "Slovak Republic": "Slovakia", "Cape Verde": "Cabo Verde", "Sao Tome and Principe": "São Tomé and Príncipe",
    "Great Britain": "United Kingdom", "England": "United Kingdom", "Scotland": "United Kingdom", "Wales": "United Kingdom", "Northern Ireland": "United Kingdom", "USA": "United States", "West Bank and Gaza": "Palestine", "UAE": "United Arab Emirates"}
# Places where US agencies build abroad, as SAM.gov writes them ("Caracas, VE-M").
CODES = dict(p.split("=") for p in "AF=Afghanistan,AE=United Arab Emirates,AU=Australia,BE=Belgium,BH=Bahrain,BR=Brazil,CA=Canada,CO=Colombia,CU=Cuba,DE=Germany,DJ=Djibouti,EG=Egypt,ES=Spain,FR=France,GB=United Kingdom,GR=Greece,HN=Honduras,ID=Indonesia,IL=Israel,IN=India,IQ=Iraq,IT=Italy,JO=Jordan,JP=Japan,KE=Kenya,KR=South Korea,KW=Kuwait,MX=Mexico,NG=Nigeria,NL=Netherlands,NO=Norway,PE=Peru,PH=Philippines,PK=Pakistan,PL=Poland,PT=Portugal,QA=Qatar,RO=Romania,SA=Saudi Arabia,TH=Thailand,TR=Turkey,UA=Ukraine,VE=Venezuela,VN=Vietnam,ZA=South Africa".split(","))

def country(s):
    """A country written on its own or after a comma: "Lunel, France", "Egypt, Arab Republic of"."""
    for p in (s, s.split(",")[-1], s.split(",")[0]):
        p = ALIAS.get(p.strip(), p.strip())
        if p in CONTINENT: return p

def state(s):
    """"Dover, NH", "NH" or "Dover, New Hampshire"."""
    p = s.split(",")[-1].strip()
    if p in ("D.C.", "Washington, DC"): p = "DC"
    return STATES.get(p) or (p if p in STATES.values() else None)

FULL = "|".join(sorted(set(STATES.values()) - {"Washington"}, key=len, reverse=True))
MIXED = {"Georgia", "Jordan", "Chad", "Guinea", "Mexico", "Lebanon", "Cuba", "Peru", "Panama", "Mali", "Niger", "Jamaica", "Dominica"}      # also American towns or parts of other names
def named(s):
    """The one state, or the one country, that a title names."""
    found = {STATES[m] for m in re.findall(r", ([A-Z]{2})\b", s) if m in STATES} | set(re.findall(rf"\b({FULL})\b", s))
    if len(found) == 1: return found.pop(), None
    if found: return None, None
    abroad = {ALIAS.get(c, c) for c in [*CONTINENT, *ALIAS] if c not in MIXED and re.search(rf"(?<!New )\b{re.escape(c)}\b", s)} - {"United States"}
    return None, abroad.pop() if len(abroad) == 1 else None

STATE_SITES = {"nyc": "New York", "dasny": "New York", "la": "California", "sf": "California", "georgia": "Georgia", "delaware": "Delaware"}
def locate(x):
    """Sets state, country and continent. All stay empty when the notice does not say."""
    st = land = None
    code = re.search(r", ([A-Z]{2})-\w+$", x["place"])
    if x["region"] == "International": pass                    # competitions anyone can enter
    elif x["source"] == "ted" or x["region"] in ("Europe", "Rest of world"): land = country(x["place"])
    elif x["region"] in ("Canada", "United Kingdom"): land = x["region"]
    elif code and code[1] in CODES:
        land = CODES[code[1]]; x["place"] = x["place"][:code.start()] + ", " + land
    else:
        st = state(x["place"]) or STATE_SITES.get(x["source"]) or (state(x["org"]) if x["source"] in ("cities", "city_pages", "feeds") else None)
        if not st: st, land = named(x["title"])
        if not st and not land: st = state(x.get("where") or ""); land = None if st else country(x.get("where") or "")
        if not land and x["region"] == "United States": land = "United States"
        if st: land = "United States"
    x["state"], x["country"], x["continent"] = st, land, CONTINENT.get(land)
    return x
