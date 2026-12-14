#!/usr/bin/env python3
"""Build countries.json + flags/ for the pop-higher-or-lower game.

List (207 entries):
  195 recognized: 193 UN member states + Vatican City + Palestine
  + Taiwan, Kosovo, Puerto Rico (agreed earlier)
  + Hong Kong, Macau, Greenland, Guam, U.S. Virgin Islands,
    Aruba, Bonaire, Curaçao, Somaliland

Populations: World Bank WDI SP.POP.TOTL, 2024 mid-year estimate, for
everything the World Bank publishes. Four supplements where it doesn't:
  Vatican City  882       (official resident count, 31 Dec 2024)
  Taiwan        23,400,220 (household registration, Dec 2024)
  Bonaire       25,133    (CBS, 1 Jan 2024)
  Somaliland    6,200,000 (Somaliland government estimate, Apr 2024)

Flags: flagcdn.com SVGs (https://flagcdn.com/<iso2>.svg), saved to
flags/<slug>.svg. Note flagcdn's "bq" is the Bonaire flag itself, and
"xk" is Kosovo. Somaliland (no ISO code) comes from Wikimedia Commons.

Output countries.json: {country_name: {"population": int,
                                        "flag_file_path": "flags/<slug>.svg"}}
sorted by country name.
"""

import json
import re
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
FLAGS_DIR = ROOT / "flags"
UA = {"User-Agent": "Mozilla/5.0 (pop-higher-or-lower build)"}

# --- 193 UN member states: (ISO 3166-1 alpha-2, display name) ---
UN193 = [
    ("AF", "Afghanistan"), ("AL", "Albania"), ("DZ", "Algeria"),
    ("AD", "Andorra"), ("AO", "Angola"), ("AG", "Antigua and Barbuda"),
    ("AR", "Argentina"), ("AM", "Armenia"), ("AU", "Australia"),
    ("AT", "Austria"), ("AZ", "Azerbaijan"), ("BS", "Bahamas"),
    ("BH", "Bahrain"), ("BD", "Bangladesh"), ("BB", "Barbados"),
    ("BY", "Belarus"), ("BE", "Belgium"), ("BZ", "Belize"),
    ("BJ", "Benin"), ("BT", "Bhutan"), ("BO", "Bolivia"),
    ("BA", "Bosnia and Herzegovina"), ("BW", "Botswana"), ("BR", "Brazil"),
    ("BN", "Brunei"), ("BG", "Bulgaria"), ("BF", "Burkina Faso"),
    ("BI", "Burundi"), ("CV", "Cabo Verde"), ("KH", "Cambodia"),
    ("CM", "Cameroon"), ("CA", "Canada"), ("CF", "Central African Republic"),
    ("TD", "Chad"), ("CL", "Chile"), ("CN", "China"),
    ("CO", "Colombia"), ("KM", "Comoros"), ("CG", "Congo"),
    ("CR", "Costa Rica"), ("HR", "Croatia"), ("CU", "Cuba"),
    ("CY", "Cyprus"), ("CZ", "Czechia"), ("CD", "DR Congo"),
    ("DK", "Denmark"), ("DJ", "Djibouti"), ("DM", "Dominica"),
    ("DO", "Dominican Republic"), ("EC", "Ecuador"), ("EG", "Egypt"),
    ("SV", "El Salvador"), ("GQ", "Equatorial Guinea"), ("ER", "Eritrea"),
    ("EE", "Estonia"), ("SZ", "Eswatini"), ("ET", "Ethiopia"),
    ("FJ", "Fiji"), ("FI", "Finland"), ("FR", "France"),
    ("GA", "Gabon"), ("GM", "Gambia"), ("GE", "Georgia"),
    ("DE", "Germany"), ("GH", "Ghana"), ("GR", "Greece"),
    ("GD", "Grenada"), ("GT", "Guatemala"), ("GN", "Guinea"),
    ("GW", "Guinea-Bissau"), ("GY", "Guyana"), ("HT", "Haiti"),
    ("HN", "Honduras"), ("HU", "Hungary"), ("IS", "Iceland"),
    ("IN", "India"), ("ID", "Indonesia"), ("IR", "Iran"),
    ("IQ", "Iraq"), ("IE", "Ireland"), ("IL", "Israel"),
    ("IT", "Italy"), ("CI", "Côte d'Ivoire"), ("JM", "Jamaica"),
    ("JP", "Japan"), ("JO", "Jordan"), ("KZ", "Kazakhstan"),
    ("KE", "Kenya"), ("KI", "Kiribati"), ("KW", "Kuwait"),
    ("KG", "Kyrgyzstan"), ("LA", "Laos"), ("LV", "Latvia"),
    ("LB", "Lebanon"), ("LS", "Lesotho"), ("LR", "Liberia"),
    ("LY", "Libya"), ("LI", "Liechtenstein"), ("LT", "Lithuania"),
    ("LU", "Luxembourg"), ("MG", "Madagascar"), ("MW", "Malawi"),
    ("MY", "Malaysia"), ("MV", "Maldives"), ("ML", "Mali"),
    ("MT", "Malta"), ("MH", "Marshall Islands"), ("MR", "Mauritania"),
    ("MU", "Mauritius"), ("MX", "Mexico"), ("FM", "Micronesia"),
    ("MD", "Moldova"), ("MC", "Monaco"), ("MN", "Mongolia"),
    ("ME", "Montenegro"), ("MA", "Morocco"), ("MZ", "Mozambique"),
    ("MM", "Myanmar"), ("NA", "Namibia"), ("NR", "Nauru"),
    ("NP", "Nepal"), ("NL", "Netherlands"), ("NZ", "New Zealand"),
    ("NI", "Nicaragua"), ("NE", "Niger"), ("NG", "Nigeria"),
    ("KP", "North Korea"), ("MK", "North Macedonia (Greece)"), ("NO", "Norway"),
    ("OM", "Oman"), ("PK", "Pakistan"), ("PW", "Palau"),
    ("PA", "Panama"), ("PG", "Papua New Guinea"), ("PY", "Paraguay"),
    ("PE", "Peru"), ("PH", "Philippines"), ("PL", "Poland"),
    ("PT", "Portugal"), ("QA", "Qatar"), ("RO", "Romania"),
    ("RU", "Russia"), ("RW", "Rwanda"), ("KN", "Saint Kitts and Nevis"),
    ("LC", "Saint Lucia"), ("VC", "Saint Vincent and the Grenadines"),
    ("WS", "Samoa"), ("SM", "San Marino"), ("ST", "São Tomé and Príncipe"),
    ("SA", "Saudi Arabia"), ("SN", "Senegal"), ("RS", "Serbia"),
    ("SC", "Seychelles"), ("SL", "Sierra Leone"), ("SG", "Singapore"),
    ("SK", "Slovakia"), ("SI", "Slovenia"), ("SB", "Solomon Islands"),
    ("SO", "Somalia"), ("ZA", "South Africa"), ("KR", "South Korea"),
    ("SS", "South Sudan"), ("ES", "Spain"), ("LK", "Sri Lanka"),
    ("SD", "Sudan"), ("SR", "Suriname"), ("SE", "Sweden"),
    ("CH", "Switzerland"), ("SY", "Syria"), ("TJ", "Tajikistan"),
    ("TZ", "Tanzania"), ("TH", "Thailand"), ("TL", "Timor-Leste"),
    ("TG", "Togo"), ("TO", "Tonga"), ("TT", "Trinidad and Tobago"),
    ("TN", "Tunisia"), ("TR", "Türkiye"), ("TM", "Turkmenistan"),
    ("TV", "Tuvalu"), ("UG", "Uganda"), ("UA", "Ukraine"),
    ("AE", "United Arab Emirates"), ("GB", "United Kingdom"),
    ("US", "United States"), ("UY", "Uruguay"), ("UZ", "Uzbekistan"),
    ("VU", "Vanuatu"), ("VE", "Venezuela"), ("VN", "Vietnam"),
    ("YE", "Yemen"), ("ZM", "Zambia"), ("ZW", "Zimbabwe"),
]

# UN observer states, already agreed as included
OBSERVERS = [("VA", "Vatican City"), ("PS", "Palestine")]

# Agreed additions: Taiwan, Kosovo, Puerto Rico + territory picks
EXTRAS = [
    ("TW", "Taiwan"), ("XK", "Kosovo"), ("PR", "Puerto Rico"),
    ("HK", "Hong Kong"), ("MO", "Macau"), ("GL", "Greenland"),
    ("GU", "Guam"), ("VI", "U.S. Virgin Islands"),
    ("AW", "Aruba"), ("BQ", "Bonaire"), ("CW", "Curaçao"),
    ("", "Somaliland"),  # no ISO code; flag/population handled below
]

ENTRIES = UN193 + OBSERVERS + EXTRAS

# Populations the World Bank doesn't publish (sources in module docstring)
MANUAL_POPULATION = {
    "VA": 882,        # Vatican City residents, 31 Dec 2024
    "TW": 23_400_220,  # Taiwan household registration, Dec 2024
    "BQ": 25_133,     # Bonaire, CBS 1 Jan 2024
}

# Entries without an ISO code, keyed by display name
MANUAL_POPULATION_BY_NAME = {
    "Somaliland": 6_200_000,  # government estimate, Apr 2024
}
MANUAL_FLAG_URLS = {
    "Somaliland": "https://commons.wikimedia.org/wiki/Special:FilePath/Flag_of_Somaliland.svg",
}


def fetch_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def fetch_bytes(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s


def main():
    assert len(UN193) == 193, f"UN193 has {len(UN193)} entries, expected 193"
    assert len(ENTRIES) == 207, f"ENTRIES has {len(ENTRIES)}, expected 207"
    codes = [c for c, _ in ENTRIES]
    names = [n for _, n in ENTRIES]
    assert len(set(codes)) == len(codes), "duplicate codes"
    assert len(set(names)) == len(names), "duplicate names"

    FLAGS_DIR.mkdir(exist_ok=True)

    # World Bank: iso2 -> iso3, and iso3 -> 2024 population
    meta = fetch_json("https://api.worldbank.org/v2/country/all?format=json&per_page=400")[1]
    iso2_to_iso3 = {m["iso2Code"]: m["id"] for m in meta if m.get("iso2Code")}
    pop_rows = fetch_json(
        "https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL"
        "?date=2024&per_page=20000&format=json"
    )[1]
    pop_by_iso3 = {
        r["countryiso3code"]: r["value"]
        for r in pop_rows
        if r.get("value") is not None
    }

    # Continent assignments live in the existing countries.json and are
    # carried forward (add new entries there when adding countries).
    existing_continents = {}
    countries_path = ROOT / "countries.json"
    if countries_path.exists():
        existing = json.loads(countries_path.read_text(encoding="utf-8"))
        existing_continents = {
            n: v.get("continent")
            for n, v in existing.items()
            if isinstance(v, dict) and v.get("continent")
        }

    data = {}
    missing = []
    for code, name in ENTRIES:
        if name in MANUAL_POPULATION_BY_NAME:
            pop = MANUAL_POPULATION_BY_NAME[name]
        elif code in MANUAL_POPULATION:
            pop = MANUAL_POPULATION[code]
        else:
            iso3 = iso2_to_iso3.get(code)
            pop = pop_by_iso3.get(iso3) if iso3 else None
        if not pop:
            missing.append((code, name, iso2_to_iso3.get(code)))
            continue

        slug = slugify(name)
        flag_path = FLAGS_DIR / f"{slug}.svg"
        flag_url = MANUAL_FLAG_URLS.get(
            name,
            f"https://flagcdn.com/{code.lower()}.svg" if code else None,
        )
        svg = fetch_bytes(flag_url)
        if not svg.lstrip().startswith(b"<svg"):
            raise RuntimeError(f"flag for {name} ({code}) is not SVG: {svg[:80]!r}")
        flag_path.write_bytes(svg)

        data[name] = {
            "population": int(pop),
            "flag_file_path": f"flags/{slug}.svg",
            "continent": existing_continents.get(name),
        }

    if missing:
        raise SystemExit(f"Missing populations (not written): {missing}")

    missing_continent = [n for n, v in data.items() if not v.get("continent")]
    if missing_continent:
        raise SystemExit(
            "Missing continent assignments (add to countries.json first): "
            f"{missing_continent}"
        )

    out = {name: data[name] for name in sorted(data)}
    (ROOT / "countries.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(out)} entries to countries.json, flags in flags/")


if __name__ == "__main__":
    main()
