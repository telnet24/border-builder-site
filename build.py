#!/usr/bin/env python3
"""Static SEO site generator for Border Builder.

Reads the app's plant catalogue (plants.json) and emits:
  - plants/<slug>.html   one profile page per plant (the long tail)
  - collections/<slug>.html   faceted "plants for X" pages (the search-intent pages)
  - plants/index.html, collections/index.html   browse hubs
  - index.html   homepage
  - sitemap.xml, robots.txt

Hand-authored pages (privacy.html, support.html, style.css, content.css) are never touched.
Generated pages reuse style.css for the palette and add content.css.

Re-run any time the catalogue changes:  python3 build.py
"""

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

# --- config: edit these three for your deploy ---------------------------------
BASE_URL = "https://borderbuilderapp.com"  # production origin, no trailing slash
APP_STORE_URL = "https://apps.apple.com/app/id6774342720"  # blank hides the button
PLAY_STORE_URL = ""  # set when Android ships: https://play.google.com/store/apps/details?id=com.borderbuilder.borderbuilder
# ------------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOGUE = os.path.join(
    HERE, "..", "border-builder-ios", "BorderBuilder", "BorderBuilder", "Resources", "plants.json"
)
SITE_NAME = "Border Builder"

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
MONTH_LABEL = dict(zip(MONTHS, "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()))


def slugify(text):
    text = text.lower().replace("'", "").replace("’", "")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def e(text):
    return html.escape(str(text), quote=True)


def truthy(v):
    return v is True or (isinstance(v, str) and v.strip().upper() in {"Y", "TRUE", "YES"})


def falsy(v):
    return v is False or (isinstance(v, str) and v.strip().upper().startswith("N"))


# --- load + normalise ---------------------------------------------------------

with open(CATALOGUE) as fh:
    RAW = json.load(fh)


def norm(p):
    return {
        "name": p["name"],
        "common": p.get("commonName") or p["name"],
        "slug": slugify(p["name"]),
        "type": p.get("plantType", "plant"),
        "height": p.get("matureHeightCm"),
        "spread": p.get("spreadCm"),
        "evergreen": bool(p.get("evergreen")),
        "aspect": set(p.get("aspectTolerance") or []),
        "soil": set(p.get("soilTolerance") or []),
        "styles": set(p.get("styles") or []),
        "roles": set(p.get("roleCapabilities") or []),
        "colours": set(p.get("flowerColours") or []),
        "regions": set(p.get("regions") or []),
        "months": [m for m in (p.get("flowerMonths") or []) if m in MONTHS],
        "hardiness": p.get("hardiness") or {},
        "petSafe": "yes" if truthy(p.get("petSafe")) else ("no" if falsy(p.get("petSafe")) else "unknown"),
        "pollinator": truthy(p.get("pollinatorFriendly")),
        "citations": p.get("bloomCitations") or {},
    }


PLANTS = [norm(p) for p in RAW]
BY_SLUG = {p["slug"]: p for p in PLANTS}

# Per-collection guidance prose (authored, ~110 words each), keyed by slug.
GUIDANCE = {}
FAQS = {}
_guide_path = os.path.join(HERE, "category-intros.json")
if os.path.exists(_guide_path):
    with open(_guide_path) as _gf:
        # normalise keys: the authored file uses style-shade_cottage; slugs use hyphens
        GUIDANCE = {k.replace("_", "-"): v for k, v in json.load(_gf).items()}
# Intersection pages carry an object {guide, faq} per slug.
_inter_path = os.path.join(HERE, "intersection-content.json")
if os.path.exists(_inter_path):
    with open(_inter_path) as _if:
        for _slug, _obj in json.load(_if).items():
            GUIDANCE[_slug] = _obj["guide"]
            FAQS[_slug] = _obj.get("faq", [])

FAQS["pet-safe"] = [
    (
        "Is a plant that is not on this list toxic?",
        'Not necessarily. Plants show as pet-safe only when a source confirms it; anything unconfirmed is left off this list and its plant page says "Not confirmed".',
    ),
    (
        'What does "pet-safe" cover?',
        "Dogs and cats. It does not cover horses, rabbits or livestock.",
    ),
    (
        "Can Border Builder plan a border using only these plants?",
        "Yes. Choose the pet-safe option in the wizard and every plant in the plan comes from this list.",
    ),
]

TYPE_LABEL = {
    "perennial": "Perennials", "shrub": "Shrubs", "bulb": "Bulbs",
    "grass": "Ornamental grasses", "annual": "Annuals", "climber": "Climbers",
}
COLOUR_LABEL = {
    "WHITE": "white", "PINK": "pink", "PURPLE": "purple", "YELLOW": "yellow",
    "BLUE": "blue", "RED": "red", "GREEN": "green", "ORANGE": "orange",
}
STYLE_LABEL = {
    "COTTAGE": "Cottage garden", "WILDLIFE": "Wildlife garden", "NATIVE": "Native",
    "WOODLAND": "Woodland", "MODERN": "Modern", "FOUNDATION": "Foundation planting",
    "SHADE_COTTAGE": "Shade cottage", "XERISCAPE": "Xeriscape (low-water)",
    "MEADOW": "Meadow", "COASTAL": "Coastal", "FORMAL": "Formal",
    "MEDITERRANEAN": "Mediterranean",
}
ROLE_LABEL = {
    "MID_BORDER": "mid-border", "EDGING": "edging", "FOCAL": "focal point",
    "STRUCTURE": "structure", "GROUNDCOVER": "groundcover", "BULB_LAYER": "bulb layer",
}

# --- chrome -------------------------------------------------------------------

def store_buttons(up=""):
    btns = []
    if APP_STORE_URL:
        btns.append(
            f'<a class="badge" href="{e(APP_STORE_URL)}" '
            f'aria-label="Download Border Builder on the App Store">'
            f'<img src="{up}appstore-badge.svg" alt="Download on the App Store" '
            f'width="143" height="48"></a>'
        )
    if PLAY_STORE_URL:
        btns.append(
            f'<a class="badge" href="{e(PLAY_STORE_URL)}" '
            f'aria-label="Get Border Builder on Google Play">'
            f'<img src="{up}googleplay-badge.svg" alt="Get it on Google Play" '
            f'width="161" height="48"></a>'
        )
    if not btns:
        btns.append('<a class="store" href="/">Get Border Builder</a>')
    return '<div class="stores">' + "".join(btns) + "</div>"


def cta(line, up=""):
    return f'<section class="cta"><p>{e(line)}</p>{store_buttons(up)}</section>'


def page(title, description, canonical, body, jsonld=None, depth=1, main_class="content", robots=None, show_plans=False):
    up = "../" * depth
    ld = f'<script type="application/ld+json">{json.dumps(jsonld)}</script>' if jsonld else ""
    robots_meta = f'\n<meta name="robots" content="{robots}">' if robots else ""
    plans_nav = f'<a href="{up}plans/index.html">Plans</a>' if show_plans else ""
    plans_foot = plans_nav
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{e(canonical)}">{robots_meta}
<link rel="icon" href="{up}favicon-32.png" sizes="32x32" type="image/png">
<link rel="icon" href="{up}favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{up}apple-touch-icon.png">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:image" content="https://borderbuilderapp.com/og-image.png">
<meta property="og:type" content="website">
<meta property="og:url" content="{e(canonical)}">
<link rel="stylesheet" href="{up}style.css">
<link rel="stylesheet" href="{up}content.css">
{ld}
</head>
<body>
<header class="site-header"><div class="wrap"><nav class="nav" aria-label="Main navigation">
  <a class="brand" href="/"><img src="{up}apple-touch-icon.png" alt="" width="36" height="36">Border Builder</a>
  <div class="nav-links"><a href="{up}plants/index.html">Plants</a><a href="{up}guides/index.html">Guides</a>{plans_nav}<a href="{up}collections/index.html">Collections</a><a href="https://apps.apple.com/app/id6774342720">App Store</a></div>
</nav></div></header>
<main class="{main_class}">
{body}
</main>
<footer class="site-footer"><div class="wrap footer-inner">
  <span>&copy; 2026 Border Builder</span>
  <div class="footer-links"><a href="{up}plants/index.html">All plants</a><a href="{up}guides/index.html">Guides</a>{plans_foot}<a href="{up}collections/index.html">Collections</a><a href="{up}privacy.html">Privacy</a><a href="{up}support.html">Support</a></div>
</div><div class="wrap"><p class="legal">Apple, the Apple logo, iPhone and iPad are trademarks of Apple Inc., registered in the U.S. and other countries. App Store is a service mark of Apple Inc.</p></div></footer>
</body>
</html>
"""


def breadcrumbs(trail):
    items = []
    for i, (name, href) in enumerate(trail):
        node = {"@type": "ListItem", "position": i + 1, "name": name}
        if href:
            node["item"] = BASE_URL + href
        items.append(node)
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}


def crumb_html(trail):
    parts = " &rsaquo; ".join(
        f'<a href="{e(href)}">{e(name)}</a>' if href else e(name) for name, href in trail
    )
    return f'<nav class="crumbs" aria-label="Breadcrumb">{parts}</nav>'


# --- plant profile ------------------------------------------------------------

def aspect_words(aspect):
    if "NORTH" in aspect and len(aspect) <= 2:
        return "shade and partial shade"
    if "SOUTH" in aspect or "WEST" in aspect:
        return "full sun" + (" to partial shade" if "EAST" in aspect or "NORTH" in aspect else "")
    return "partial shade"


def hardiness_line(h):
    bits = []
    if h.get("usdaMin") and h.get("usdaMax"):
        bits.append(f"USDA {h['usdaMin']}-{h['usdaMax']}")
    elif h.get("usdaMin"):
        bits.append(f"USDA {h['usdaMin']}+")
    if h.get("rhs"):
        bits.append(f"RHS {h['rhs'].upper()}")
    return ", ".join(bits) or "Not specified"


def bloom_strip(months):
    cells = []
    active = set(months)
    for m in MONTHS:
        on = "on" if m in active else ""
        cells.append(f'<span class="m {on}" title="{MONTH_LABEL[m]}">{MONTH_LABEL[m][0]}</span>')
    return f'<div class="bloom" aria-label="Flowering months">{"".join(cells)}</div>'


def fact_rows(p):
    rows = [
        ("Type", e(p["type"].capitalize())),
        ("Mature height", f'{p["height"]} cm' if p["height"] else "-"),
        ("Spread", f'{p["spread"]} cm' if p["spread"] else "-"),
        ("Aspect", e(aspect_words(p["aspect"]))),
        ("Foliage", "Evergreen" if p["evergreen"] else "Deciduous"),
        ("Hardiness", e(hardiness_line(p["hardiness"]))),
        ("Pollinator-friendly", {"yes": "Yes", "no": "No", "unknown": "-"}.get("yes" if p["pollinator"] else "no")),
        ("Pet-safe", {"yes": "Yes", "no": "No", "unknown": "Not confirmed"}[p["petSafe"]]),
    ]
    trs = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
    return f"<table class=facts><tbody>{trs}</tbody></table>"


def related(p, n=8):
    pool = [q for q in PLANTS if q["slug"] != p["slug"] and (q["type"] == p["type"]) and (p["styles"] & q["styles"])]
    pool = sorted(pool, key=lambda q: -len(p["styles"] & q["styles"]))[:n]
    if len(pool) < n:
        extra = [q for q in PLANTS if q["type"] == p["type"] and q not in pool and q["slug"] != p["slug"]]
        pool += extra[: n - len(pool)]
    return pool


def citation_block(cit):
    seen, lines = set(), []
    for v in cit.values():
        for part in str(v).split(";"):
            part = part.strip()
            if part and part not in seen:
                seen.add(part)
                lines.append(part)
    if not lines:
        return ""
    def linkify(part):
        m = re.search(r"\(([a-z0-9.-]+\.[a-z]{2,})", part)
        return (f'<a href="https://{m.group(1)}" rel="nofollow noopener">{e(part)}</a>'
                if m else e(part))
    items = "".join(f"<li>{linkify(x)}</li>" for x in lines[:6])
    return f'<section class="sources"><h2>Sources</h2><p>Bloom timing and hardiness drawn from:</p><ul>{items}</ul></section>'


SOIL_WORD = {"LOAM": "loam", "CLAY": "clay", "SANDY": "sandy soil", "CHALK": "chalk",
             "ACID": "acid soil", "WET": "moist ground"}


def soil_phrase(soil):
    order = ["CLAY", "LOAM", "SANDY", "CHALK", "ACID", "WET"]
    words = [SOIL_WORD[s] for s in order if s in soil]
    if not words:
        return "most soils"
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + " or " + words[-1]


def placement_sentence(p):
    h = p["height"] or 0
    roles = p["roles"]
    if "STRUCTURE" in roles or "FOCAL" in roles or h >= 120:
        where = "toward the back of a border, or on its own as a focal point with room around it"
    elif "EDGING" in roles or "GROUNDCOVER" in roles or h < 40:
        where = "along the front edge, where a low, spreading habit reads best"
    else:
        where = "through the middle of a border, between taller structure behind and edging in front"
    return f"At around {p['height']} cm, it sits best {where}."


def spacing_sentence(p):
    s = p["spread"]
    if not s:
        return ""
    txt = f"Give it about {s} cm of room to spread"
    if s <= 50:
        per_m = round(100.0 / s)
        if per_m >= 2:
            txt += f", roughly {per_m} to the metre when planted in a drift"
    return txt + "."


def hardiness_sentence(p):
    h = p["hardiness"]
    bits = []
    if h.get("usdaMin") and h.get("usdaMax"):
        bits.append(f"hardy across USDA zones {h['usdaMin']} to {h['usdaMax']}")
    if h.get("rhs"):
        bits.append(f"rated {h['rhs'].upper()} by the RHS")
    if not bits:
        return ""
    return "It is " + " and ".join(bits) + ", so check it suits your area before planting."


_COMP = {}


def companions(p, n=6):
    if p["slug"] not in _COMP:
        scored = []
        for q in PLANTS:
            if q["slug"] == p["slug"]:
                continue
            if not (p["aspect"] & q["aspect"]) or not (p["soil"] & q["soil"]):
                continue
            shared = len(p["styles"] & q["styles"])
            if shared == 0:
                continue
            if p["regions"] and q["regions"] and not (p["regions"] & q["regions"]):
                continue
            role_complement = 1 if (q["roles"] - p["roles"]) else 0
            season_extend = 1 if (set(q["months"]) - set(p["months"])) else 0
            scored.append((shared * 2 + role_complement + season_extend, q))
        scored.sort(key=lambda x: (-x[0], x[1]["common"].lower()))
        _COMP[p["slug"]] = [q for _, q in scored]
    return _COMP[p["slug"]][:n]


def companion_reason(p, q):
    hp, hq = p["height"] or 0, q["height"] or 0
    if hq >= hp + 40 and ("STRUCTURE" in q["roles"] or "FOCAL" in q["roles"]):
        return "for height behind it"
    if hq + 40 <= hp or (q["roles"] & {"EDGING", "GROUNDCOVER"}):
        return "to edge in front"
    if set(q["months"]) - set(p["months"]):
        return "to flower when it does not"
    return "as a partner at the same level"


def care_notes(p):
    notes = []
    if p["evergreen"]:
        notes.append("Evergreen, so it keeps the border furnished through winter.")
    if "WET" in p["soil"] and not (p["soil"] & {"SANDY", "CHALK"}):
        notes.append("It copes with ground that stays wet, which most border plants will not.")
    if "ACID" in p["soil"] and "CHALK" not in p["soil"]:
        notes.append("It tolerates acid soil but dislikes shallow chalk.")
    if p["aspect"] and "NORTH" in p["aspect"]:
        notes.append("It tolerates a shaded, north-facing spot.")
    if p["petSafe"] == "no":
        notes.append("Not recorded as pet-safe; site it away from pets that graze if that matters to you.")
    if p["pollinator"]:
        notes.append("Its flowers are valued by bees and other pollinators.")
    return notes


def indexable_plant(p):
    return bool(p["height"] and p["roles"] and (p["months"] or p["evergreen"])
                and len(companions(p)) >= 3)


FOUND_IN = [
    (("aspect", "SOUTH"), "full-sun", "full sun"),
    (("aspect", "NORTH"), "shade", "shade"),
    (("soil", "CLAY"), "soil-clay", "clay soil"),
    (("soil", "SANDY"), "soil-sandy", "sandy soil"),
    (("soil", "CHALK"), "soil-chalk", "chalk soil"),
    (("soil", "ACID"), "soil-acid", "acid soil"),
    (("soil", "WET"), "soil-wet", "wet soil"),
    (("evergreen", True), "evergreen", "evergreen plants"),
    (("pollinator", True), "pollinator-friendly", "pollinator-friendly plants"),
    (("petSafe", "yes"), "pet-safe", "pet-safe plants"),
]


def found_in_links(p):
    out = []
    for (field, val), slug, label in FOUND_IN:
        cur = p[field]
        hit = (val in cur) if isinstance(cur, set) else (cur == val or cur is val)
        if hit:
            out.append(f'<a href="../collections/{slug}.html">{e(label)}</a>')
    return out


def plant_page(p):
    canon = f"{BASE_URL}/plants/{p['slug']}.html"
    months_txt = ", ".join(MONTH_LABEL[m] for m in p["months"]) or "varies by climate"
    aspect_txt = aspect_words(p["aspect"])
    soil_txt = soil_phrase(p["soil"])
    article = "an" if (p["type"][:1].lower() in "aeiou") else "a"
    role_txt = ", ".join(ROLE_LABEL.get(r, r.lower()) for r in sorted(p["roles"])) or "border planting"

    title = f"{p['common']} ({p['name']}): size, soil and where to plant it | {SITE_NAME}"
    desc = (f"{p['common']} ({p['name']}), {article} {p['type']} for {aspect_txt} and {soil_txt}. "
            f"About {p['height']}cm, flowers {months_txt}; placement, companions and sources.")[:200]

    plant_para = " ".join(x for x in [placement_sentence(p), spacing_sentence(p),
                                       hardiness_sentence(p)] if x)
    comp_html = "".join(
        f'<li><a href="{q["slug"]}.html"><b>{e(q["common"])}</b>'
        f'<span>{e(companion_reason(p, q))}</span></a></li>'
        for q in [c for c in companions(p, 30) if indexable_plant(c)][:6]
    )
    notes = care_notes(p)
    notes_html = ("<h2>Worth knowing</h2><ul class=\"notes\">"
                  + "".join(f"<li>{e(x)}</li>" for x in notes) + "</ul>") if notes else ""
    style_links = " ".join(
        f'<a class="chip" href="../collections/{slugify("style-" + s)}.html">{e(STYLE_LABEL.get(s, s.title()))}</a>'
        for s in sorted(p["styles"]) if s in STYLE_LABEL
    )
    found = found_in_links(p)
    found_html = (f'<p class="found">It appears in our lists of {", ".join(found[:6])}.</p>'
                  if found else "")
    art = (f'<img class="plant-art" src="../img/plants/{p["slug"]}.webp" '
           f'alt="Illustration of {e(p["common"])}" width="150" height="150">'
           if os.path.exists(os.path.join(HERE, "img", "plants", f'{p["slug"]}.webp')) else "")

    trail = [("Home", "/index.html"), ("Plants", "/plants/index.html"), (p["common"], None)]
    body = f"""
{crumb_html([("Home","/"),("Plants","/plants/"),(p["common"],None)])}
<header class="hero plant-hero">
<div class="plant-head"><h1>{e(p["common"])}</h1>
<p class="latin">{e(p["name"])}</p></div>
{art}
</header>
<p class="lead">{e(p["common"])} is {article} {e(p["type"])} for {e(role_txt)}, suited to
{e(aspect_txt)} and {e(soil_txt)}, flowering {e(months_txt)}.</p>
{fact_rows(p)}
<h2>Where to use it in a border</h2>
<p>{e(plant_para)}</p>
{found_html}
{cta(f"Border Builder places {p['common']} by height, spread, soil and bloom months in a full border plan for your own conditions, on iPhone and iPad.", up="../")}
<h2>Flowering through the year</h2>
{bloom_strip(p["months"])}
{notes_html}
<h2>Good companions</h2>
<p>Plants that share its conditions and style, chosen to complement its place in the border:</p>
<ul class="grid">{comp_html}</ul>
<h2>Garden styles</h2>
<p class="chips">{style_links or "Versatile across planting styles."}</p>
{citation_block(p["citations"])}
"""
    bc = breadcrumbs(trail)
    bc.pop("@context", None)
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "Article",
         "headline": f"{p['common']} ({p['name']}): planting guide",
         "about": p["common"], "datePublished": "2026-06-22", "dateModified": "2026-06-22",
         "author": {"@type": "Organization", "name": SITE_NAME},
         "publisher": {"@type": "Organization", "name": SITE_NAME,
                       "logo": {"@type": "ImageObject", "url": BASE_URL + "/favicon.svg"}}},
        bc,
    ]}
    robots = None if indexable_plant(p) else "noindex,follow"
    return page(title, desc, canon, body, jsonld=ld, depth=1, main_class="content", robots=robots)


# --- collection pages ---------------------------------------------------------

def aspect_classes(p):
    c = []
    if p["aspect"] & {"SOUTH", "WEST"}:
        c.append("sun")
    if "EAST" in p["aspect"]:
        c.append("part")
    if "NORTH" in p["aspect"]:
        c.append("shade")
    return " ".join(c)


def card(p):
    sun = plant_tags(p)[0]
    meta = f"{sun} · {p['height']} cm" if p["height"] else sun
    return (f'<li data-aspects="{aspect_classes(p)}"><a href="../plants/{p["slug"]}.html">'
            f'<b>{e(p["common"])}</b><span>{e(p["name"])}</span>'
            f'<span class="cardmeta">{e(meta)}</span></a></li>')


FILTER_JS = """<script>
(function(){var bar=document.querySelector('.filterbar'),grid=document.getElementById('plantgrid');if(!bar||!grid)return;bar.hidden=false;bar.addEventListener('click',function(ev){var b=ev.target.closest('button');if(!b)return;Array.prototype.forEach.call(bar.querySelectorAll('button'),function(x){x.removeAttribute('aria-pressed')});b.setAttribute('aria-pressed','true');var f=b.getAttribute('data-filter');Array.prototype.forEach.call(grid.querySelectorAll('li'),function(li){var a=' '+(li.getAttribute('data-aspects')||'')+' ';li.style.display=(f==='all'||a.indexOf(' '+f+' ')>-1)?'':'none';});});})();
</script>"""


def collection_page(slug, h1, title, intro, members, related_links):
    canon = f"{BASE_URL}/collections/{slug}.html"
    desc = (intro + f" {len(members)} plants, with size, aspect and bloom time for each.")[:200]
    cards = "".join(card(p) for p in members)
    rel = "".join(f'<a class="chip" href="{e(href)}">{e(name)}</a>' for name, href in related_links)
    rel_block = f'<h2>Related collections</h2><p class="chips">{rel}</p>' if rel else ""
    guide = GUIDANCE.get(slug, "")
    guide_html = "".join(f"<p>{e(par.strip())}</p>" for par in guide.split("\n\n") if par.strip())
    faq = FAQS.get(slug, [])
    faq_html = ""
    guides_note = '<p class="found">Planning a whole border? Read the <a href="../guides/index.html">guides</a>.</p>'
    if faq:
        qa = "".join(f"<dt>{e(q)}</dt><dd>{e(a)}</dd>" for q, a in faq)
        faq_html = f'<section class="faq"><h2>Common questions</h2><dl class="faq">{qa}</dl></section>\n{guides_note}'
        body_end = ""
    else:
        body_end = f"\n{guides_note}"
    filterbar = ('<div class="filterbar" role="group" aria-label="Filter by sun" hidden>'
                 '<button data-filter="all" aria-pressed="true">All</button>'
                 '<button data-filter="sun">Full sun</button>'
                 '<button data-filter="part">Part shade</button>'
                 '<button data-filter="shade">Shade</button></div>')
    trail = [("Home", "/index.html"), ("Collections", "/collections/index.html"), (h1, None)]
    body = f"""
{crumb_html([("Home","/"),("Collections","/collections/"),(h1,None)])}
<header class="hero"><h1>{e(h1)}</h1></header>
<p class="lead">{e(intro)}</p>
{guide_html}
{cta(f"Border Builder is a garden border planner for iPhone and iPad. Pick from the {len(members)} plants below and it works them into a full plan: how many of each, where they go, and how the bed reads through the seasons.", up="../")}
<h2>{len(members)} plants for this</h2>
{filterbar}
<ul class="grid" id="plantgrid">{cards}</ul>
{faq_html}
{rel_block}{body_end}
{FILTER_JS}
"""
    bc = breadcrumbs(trail)
    bc.pop("@context", None)
    graph = [
        {"@type": "CollectionPage", "name": h1, "url": canon, "description": intro,
         "mainEntity": {"@type": "ItemList", "numberOfItems": len(members),
                        "itemListElement": [
                            {"@type": "ListItem", "position": i + 1, "name": p["common"],
                             "url": f"{BASE_URL}/plants/{p['slug']}.html"}
                            for i, p in enumerate(members[:50])]}},
        bc,
    ]
    if faq:
        graph.append({"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q,
             "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]})
    ld = {"@context": "https://schema.org", "@graph": graph}
    return page(title, desc, canon, body, jsonld=ld, depth=1, main_class="content")


# --- plans --------------------------------------------------------------------

def crop_plan_map(slug, source, destination=None):
    render = ["/opt/homebrew/bin/pdftoppm", "-r", "200", "-f", "1", "-l", "1"]
    pdf = os.path.join(source, "plan.pdf") if os.path.isdir(source) else source
    with tempfile.TemporaryDirectory() as tmp:
        prefix = os.path.join(tmp, "page")
        subprocess.run(render + ["-png", pdf, prefix], check=True)
        # PPM is pdftoppm's default output format; it has no -ppm option.
        subprocess.run(render + [pdf, prefix], check=True)
        ppm = next(name for name in os.listdir(tmp) if name.endswith(".ppm"))
        with open(os.path.join(tmp, ppm), "rb") as fh:
            header = []
            while len(header) < 4:
                line = fh.readline()
                if not line:
                    raise ValueError(f"plan {slug}: incomplete PPM header")
                header.extend(line.split(b"#", 1)[0].split())
            if len(header) != 4 or header[0] != b"P6" or header[3] != b"255":
                raise ValueError(f"plan {slug}: expected an 8-bit P6 raster")
            width, height = map(int, header[1:3])
            pixels = fh.read()
        if len(pixels) != width * height * 3:
            raise ValueError(f"plan {slug}: incomplete PPM raster")
        dark = bytes(299 * r + 587 * g + 114 * b < 120000
                     for r, g, b in zip(pixels[0::3], pixels[1::3], pixels[2::3]))
        horizontal = []
        for y in range(height):
            row = dark[y * width:(y + 1) * width]
            left, right = row.find(b"\x01"), row.rfind(b"\x01") + 1
            if right - left >= width * 0.4 and row[left:right].count(1) >= (right - left) * 0.9:
                horizontal.append((y, left, right))
        rectangles = []
        for i, (top, start, end) in enumerate(horizontal):
            for bottom, lower_start, lower_end in horizontal[i + 1:]:
                bottom += 1
                if bottom - top < 3:
                    continue
                left, right = max(start, lower_start), min(end, lower_end)
                if right - left < width * 0.4:
                    continue
                sides = [x for x in range(left, right)
                         if dark[top * width + x:bottom * width + x:width].count(1)
                         >= (bottom - top) * 0.9]
                if len(sides) < 2:
                    continue
                left, right = sides[0], sides[-1] + 1
                if right - left < width * 0.4:
                    continue
                if all(dark[edge * width + left:edge * width + right].count(1)
                       >= (right - left) * 0.9 for edge in (top, bottom - 1)):
                    rectangles.append((left, top, right, bottom))
        if not rectangles:
            raise ValueError(f"plan {slug}: no dark bed rectangle found")
        left, top, right, bottom = max(rectangles, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        light = bytes(180000 <= 299 * r + 587 * g + 114 * b < 225000
                      for r, g, b in zip(pixels[0::3], pixels[1::3], pixels[2::3]))
        card_top = next((y for y in range(top - 1, -1, -1)
                         if light[y * width + left:y * width + right].count(1)
                         >= (right - left) * 0.9), None)
        card_bottom = next((y for y in range(bottom, height)
                            if light[y * width + left:y * width + right].count(1)
                            >= (right - left) * 0.9), None)
        card_left = next((x for x in range(left - 1, -1, -1)
                          if light[top * width + x:bottom * width + x:width].count(1)
                          >= (bottom - top) * 0.9), None)
        card_right = next((x for x in range(right, width)
                           if light[top * width + x:bottom * width + x:width].count(1)
                           >= (bottom - top) * 0.9), None)
        if None in (card_left, card_top, card_right, card_bottom):
            raise ValueError(f"plan {slug}: no enclosing light-grey card found")
        ink = bytes(299 * r + 587 * g + 114 * b < 180000
                    for r, g, b in zip(pixels[0::3], pixels[1::3], pixels[2::3]))
        content = []
        for y in range(card_top + 2, card_bottom - 1):
            row = ink[y * width + card_left + 2:y * width + card_right - 1]
            if 1 in row:
                content.append((card_left + 2 + row.find(b"\x01"), y,
                                card_left + 3 + row.rfind(b"\x01"), y + 1))
        x = max(card_left + 2, min(box[0] for box in content) - 24)
        y = max(card_top + 2, min(box[1] for box in content) - 24)
        w = min(card_right - 2, max(box[2] for box in content) + 24) - x
        h = min(card_bottom - 2, max(box[3] for box in content) + 24) - y
        sample = ((card_top + 2) * width + (left + right) // 2) * 3
        background = pixels[sample:sample + 3]
        while w > 0 and any(all(a > b for a, b in zip(pixels[(edge * width + x) * 3:
                                                 (edge * width + x) * 3 + 3], background))
                  for edge in (y, y + h - 1)):
            x += 1
            w -= 1
        while w > 0 and any(all(a > b for a, b in zip(pixels[(edge * width + x + w - 1) * 3:
                                                 (edge * width + x + w - 1) * 3 + 3], background))
                  for edge in (y, y + h - 1)):
            w -= 1
        if x > min(box[0] for box in content) or x + w < max(box[2] for box in content):
            raise ValueError(f"plan {slug}: card-free crop would clip map content")
        print(f"plan {slug}: bed box ({left}, {top}, {right}, {bottom}); "
              f"crop x={x} y={y} width={w} height={h} (right/bottom exclusive)")
        if destination is None:
            destination = os.path.join(HERE, "plans", f"{slug}-map")
        os.makedirs(os.path.dirname(destination) or ".", exist_ok=True)
        subprocess.run(render + ["-png", "-singlefile", "-x", str(x), "-y", str(y),
                                 "-W", str(w), "-H", str(h), pdf, destination], check=True)
    with open(destination + ".png", "rb") as fh:
        dimensions = fh.read(24)[16:24]
    return int.from_bytes(dimensions[:4], "big"), int.from_bytes(dimensions[4:], "big")


def plan_page(slug, data, meta, image_size):
    requirements = data["requirements"]
    band = "ukTemperate" if data["region"]["country"] == "uk" else "naTemperate"
    groups = [(section["role"], group)
              for section in data["plan"]["sections"] for group in section["groups"]]
    months = [m for m in MONTHS if any(m in group["plant"]["bloomByBand"].get(band, [])
                                     for _, group in groups)]
    bloom_texts = []
    for active in [months] + [group["plant"]["bloomByBand"].get(band, []) for _, group in groups]:
        runs = []
        for index, month in enumerate(MONTHS):
            if month in active:
                if runs and runs[-1][-1] == index - 1:
                    runs[-1].append(index)
                else:
                    runs.append([index])
        bloom_texts.append(", ".join(MONTH_LABEL[MONTHS[run[0]]] +
                                     (f" to {MONTH_LABEL[MONTHS[run[-1]]]}" if len(run) > 1 else "")
                                     for run in runs))
    size = " by ".join(f'{requirements["size"][key] / 100:.1f}'.removesuffix(".0") + " m"
                       for key in ("lengthCm", "depthCm"))
    aspect = {"NORTH": "North-facing", "SOUTH": "South-facing",
              "EAST": "East-facing", "WEST": "West-facing"}[requirements["aspect"]]
    soil = {"LOAM": "Loam soil", "CLAY": "Clay soil", "SANDY": "Sandy soil",
            "CHALK": "Chalk soil", "ACID": "Acid soil", "WET": "Wet soil"}[requirements["soilType"]]
    style = requirements["style"].replace("_", " ").title() + " style"
    flowers = bloom_texts[0] or "-"
    facts = f"{size} · {aspect} · {soil} · {style} · Flowers {flowers}"
    roles = {"STRUCTURE": "Structure", "FOCAL": "Focal", "MID_BORDER": "Mid-border",
             "EDGING": "Edging", "GROUNDCOVER": "Groundcover", "BULB_LAYER": "Bulbs"}
    rows = []
    for number, (role, group) in enumerate(groups, 1):
        plant = group["plant"]
        plant_slug = slugify(plant["name"])
        name = e(plant["commonName"])
        if plant_slug in BY_SLUG:
            name = f'<a href="../plants/{plant_slug}.html">{name}</a>'
        safety = '<span>Not pet-safe</span>' if plant.get("petSafe") is False else ""
        bloom_text = bloom_texts[number] or ("Evergreen foliage" if plant.get("evergreen") else "Foliage")
        rows.append(f'<tr><th scope="row">{number}</th><td><b>{name}</b>'
                    f'<i>{e(plant["name"])}</i>{safety}</td><td>{roles[role]}</td>'
                    f'<td>{e(group["quantity"])}</td>'
                    f'<td>{e(plant["matureHeightCm"])} &times; {e(plant["spreadCm"])} cm</td>'
                    f'<td>{bloom_text}</td></tr>')
    intro = "".join(f"<p>{e(paragraph)}</p>" for paragraph in meta["intro"])
    notes = data["plan"]["notes"]
    notes_html = ('<h2>Planner notes</h2><ul class="notes">'
                  + "".join(f"<li>{e(note)}</li>" for note in notes) + "</ul>") if notes else ""
    faq = meta["faq"]
    qa = "".join(f"<dt>{e(q)}</dt><dd>{e(a)}</dd>" for q, a in faq)
    faq_html = f'<section class="faq"><h2>Common questions</h2><dl class="faq">{qa}</dl></section>' if faq else ""
    width, height = image_size
    body = f"""
{crumb_html([("Home", "/"), ("Plans", "/plans/"), (meta["h1"], None)])}
<header class="hero"><h1>{e(meta["h1"])}</h1><p class="planfacts">{e(facts)}</p></header>
{intro}
<figure class="planmap"><a href="{slug}-map.png" target="_blank" rel="noopener"><img src="{slug}-map.png" alt="Planting plan for a {e(facts)}" width="{width}" height="{height}"></a>
<figcaption>A {e(size)} bed. Numbers match the list below.<span class="map-hint"> Tap the plan to open it full size.</span></figcaption></figure>
<h2>What to plant</h2>
<div class="planplants"><table>
<thead><tr><th scope="col">#</th><th scope="col">Plant</th><th scope="col">Position</th><th scope="col">Qty</th><th scope="col">Size</th><th scope="col">Flowers</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
<h2>Flowering through the year</h2>
{bloom_strip(months)}
{notes_html}
{cta("This plan was generated by Border Builder, the garden border planner for iPhone and iPad. Open the app to save it, swap plants, re-plan around a month, or take the shopping list to the nursery.", up="../")}
{faq_html}
"""
    canonical = f"{BASE_URL}/plans/{slug}.html"
    bc = breadcrumbs([("Home", "/index.html"), ("Plans", "/plans/index.html"), (meta["h1"], None)])
    bc.pop("@context", None)
    graph = [{"@type": "Article", "headline": meta["h1"], "description": meta["description"],
              "image": f"{BASE_URL}/plans/{slug}-map.png"}, bc]
    if faq:
        graph.append({"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q,
             "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]})
    return page(meta["title"], meta["description"], canonical, body,
                jsonld={"@context": "https://schema.org", "@graph": graph}), facts


# --- guides -------------------------------------------------------------------

GUIDE_ORDER = [
    "how-to-plan-a-garden-border",
    "how-many-plants-for-a-border",
    "north-facing-border-plants",
    "border-plants-for-clay-soil",
    "year-round-flowering-border",
]
GUIDES_SRC = os.path.join(HERE, "guides-src")


def parse_guide_fragment(slug, raw_content):
    lines = raw_content.splitlines()
    title = ""
    description = ""
    h1 = ""
    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if not line:
            idx += 1
            continue
        m_title = re.match(r"^<!--\s*title:\s*(.*?)\s*-->$", line)
        m_desc = re.match(r"^<!--\s*description:\s*(.*?)\s*-->$", line)
        m_h1 = re.match(r"^<!--\s*h1:\s*(.*?)\s*-->$", line)
        if m_title:
            title = m_title.group(1).strip()
            idx += 1
        elif m_desc:
            description = m_desc.group(1).strip()
            idx += 1
        elif m_h1:
            h1 = m_h1.group(1).strip()
            idx += 1
        elif line.startswith("<!--") and line.endswith("-->"):
            idx += 1
        else:
            break

    rest_lines = lines[idx:]
    processed_lines = []
    preview_html = (
        '<figure class="guide-preview">'
        '<img src="../img/app-planted.webp" width="600" height="1304" loading="lazy" '
        'alt="Border Builder showing a planted 5m by 2m south-facing cottage border">'
        '<figcaption>A 5 m by 2 m south-facing cottage border planned in Border Builder.</figcaption>'
        '</figure>'
    )
    cta_html = cta(
        "Border Builder does this for your own bed: enter its size, aspect and soil and it draws up the plan.",
        up="../",
    )

    for line in rest_lines:
        trimmed = line.strip()
        if trimmed == "{{preview}}":
            processed_lines.append(preview_html)
        elif trimmed == "{{cta}}":
            processed_lines.append(cta_html)
        elif re.match(r"^\{\{plants:(.*?)\}\}$", trimmed):
            m = re.match(r"^\{\{plants:(.*?)\}\}$", trimmed)
            raw_slugs = [s.strip() for s in m.group(1).split(",") if s.strip()]
            cards = []
            for pslug in raw_slugs:
                if pslug in BY_SLUG:
                    cards.append(card(BY_SLUG[pslug]))
                else:
                    sys.stderr.write(f"warning: guide {slug} unknown plant slug: {pslug}\n")
            processed_lines.append(f'<ul class="grid">{"".join(cards)}</ul>')
        else:
            processed_lines.append(line)

    body_text = "\n".join(processed_lines)
    body_text = re.sub(
        r"\{\{collection:([^|]+)\|(.*?)\}\}",
        r'<a href="../collections/\1.html">\2</a>',
        body_text,
    )
    return title, description, h1, body_text


def guide_page(slug, title, description, h1, body_content):
    canonical = f"{BASE_URL}/guides/{slug}.html"
    trail = [("Home", "/index.html"), ("Guides", "/guides/index.html"), (h1, None)]
    bc = breadcrumbs(trail)
    bc.pop("@context", None)
    article_node = {
        "@type": "Article",
        "headline": h1,
        "description": description,
        "author": {"@type": "Organization", "name": "Border Builder"},
        "publisher": {
            "@type": "Organization",
            "name": "Border Builder",
            "logo": {"@type": "ImageObject", "url": BASE_URL + "/favicon.svg"},
        },
        "mainEntityOfPage": canonical,
    }
    ld = {"@context": "https://schema.org", "@graph": [article_node, bc]}
    body = f"""
{crumb_html([("Home", "/"), ("Guides", "/guides/"), (h1, None)])}
<header class="hero"><h1>{e(h1)}</h1></header>
{body_content}
"""
    return page(title, description, canonical, body, jsonld=ld, depth=1, main_class="content")


def load_guides():
    os.makedirs(GUIDES_SRC, exist_ok=True)
    slugs = []
    if os.path.isdir(GUIDES_SRC):
        slugs = [f[:-5] for f in os.listdir(GUIDES_SRC) if f.endswith(".html")]

    ordered = [s for s in GUIDE_ORDER if s in slugs]
    remaining = sorted(s for s in slugs if s not in set(GUIDE_ORDER))
    all_slugs = ordered + remaining

    guides = []
    for slug in all_slugs:
        fpath = os.path.join(GUIDES_SRC, f"{slug}.html")
        with open(fpath, "r", encoding="utf-8") as fh:
            raw = fh.read()
        title, desc, h1, body = parse_guide_fragment(slug, raw)
        guides.append((slug, {
            "title": title,
            "description": desc,
            "h1": h1,
            "body": body,
        }))
    return guides


def by_height(p, lo, hi):
    h = p["height"]
    return h is not None and lo <= h < hi


COLLECTIONS = []  # (slug, h1, title, intro, predicate)


def add(slug, h1, intro, pred, title=None):
    t = title if title is not None else f"{h1} | {SITE_NAME}"
    COLLECTIONS.append((slug, h1, t, intro, pred))


# plant type
for t, label in TYPE_LABEL.items():
    add(f"type-{t}", f"{label} for borders",
        f"{label} that work in a planted border, with mature size, aspect and bloom time for each.",
        lambda p, t=t: p["type"] == t)
# aspect
add("full-sun", "Plants for full sun",
    "Sun-loving plants for a south or west-facing border.",
    lambda p: bool(p["aspect"] & {"SOUTH", "WEST"}))
add("shade", "Plants for shade",
    "Plants that tolerate a north-facing or shaded border.",
    lambda p: "NORTH" in p["aspect"])
add("partial-shade", "Plants for partial shade",
    "Plants for an east-facing border or dappled light.",
    lambda p: "EAST" in p["aspect"])
# soil
for soil, label in [("CLAY", "clay soil"), ("SANDY", "sandy soil"), ("CHALK", "chalk soil"),
                    ("ACID", "acid soil"), ("WET", "wet soil")]:
    add(f"soil-{soil.lower()}", f"Plants for {label}",
        f"Plants that cope with {label}, with size and aspect for each.",
        lambda p, soil=soil: soil in p["soil"])
# attributes
add("evergreen", "Evergreen plants",
    "Plants that hold their leaves through winter for year-round border structure.",
    lambda p: p["evergreen"])
add("pollinator-friendly", "Pollinator-friendly plants",
    "Plants that feed bees, butterflies and other pollinators.",
    lambda p: p["pollinator"])
add("pet-safe", "Pet-safe garden plants for dogs and cats",
    "Border plants not listed as toxic to dogs or cats. Safety here means the plant is not recorded as harmful in the veterinary toxic-plant lists Border Builder was checked against; a plant marked pet-safe can still upset a stomach if eaten in quantity, so keep an eye on chewers. Each plant page shows the same pet-safe line, and plants known to be toxic say so under Worth knowing.",
    lambda p: p["petSafe"] == "yes",
    title="Pet-safe garden plants: border plants safe for dogs and cats | Border Builder")
# colour
for col, label in COLOUR_LABEL.items():
    add(f"colour-{label}", f"{label.capitalize()}-flowering plants",
        f"Plants with {label} flowers for a colour-themed border.",
        lambda p, col=col: col in p["colours"])
# style
for s, label in STYLE_LABEL.items():
    add(slugify("style-" + s), f"{label} plants",
        f"Plants suited to a {label.lower()} planting scheme.",
        lambda p, s=s: s in p["styles"])
# height bands
add("low-edging", "Low and edging plants (under 40cm)",
    "Compact plants for the front of a border or edging a path.",
    lambda p: by_height(p, 0, 40))
add("mid-border", "Mid-border plants (40-100cm)",
    "Medium-height plants for the middle of a border.",
    lambda p: by_height(p, 40, 100))
add("tall-back", "Tall back-of-border plants (over 100cm)",
    "Tall plants for height and a backdrop at the back of a border.",
    lambda p: by_height(p, 100, 10000))
# high-value combos (curated, not a cartesian explosion)
add("shrubs-for-shade", "Shrubs for shade",
    "Shrubs that grow in a north-facing or shaded border.",
    lambda p: p["type"] == "shrub" and "NORTH" in p["aspect"])
add("perennials-for-full-sun", "Perennials for full sun",
    "Sun-loving perennials for a hot, bright border.",
    lambda p: p["type"] == "perennial" and bool(p["aspect"] & {"SOUTH", "WEST"}))
add("pollinator-plants-for-shade", "Pollinator plants for shade",
    "Shade-tolerant plants that still feed pollinators.",
    lambda p: p["pollinator"] and "NORTH" in p["aspect"])
add("evergreen-shrubs", "Evergreen shrubs",
    "Evergreen shrubs for permanent border structure.",
    lambda p: p["type"] == "shrub" and p["evergreen"])
add("plants-for-clay-shade", "Plants for clay soil in shade",
    "Tough plants for the hardest spot: heavy clay in shade.",
    lambda p: "CLAY" in p["soil"] and "NORTH" in p["aspect"])

# intersection pages: high-intent long-tail (authored guidance + FAQ in
# intersection-content.json). Each leads with the harder combined problem.
add("plants-for-dry-shade", "Plants for dry shade",
    "Plants for the hardest spot of all: shade with dry, free-draining soil.",
    lambda p: "NORTH" in p["aspect"] and bool(p["soil"] & {"SANDY", "CHALK"}) and "WET" not in p["soil"])
add("plants-for-clay-soil-in-sun", "Plants for clay soil in full sun",
    "Plants for heavy clay that bakes in full sun.",
    lambda p: "CLAY" in p["soil"] and bool(p["aspect"] & {"SOUTH", "WEST"}))
add("plants-for-dry-sunny-borders", "Plants for dry, sunny borders",
    "Drought-tolerant plants for free-draining soil in full sun.",
    lambda p: "SANDY" in p["soil"] and bool(p["aspect"] & {"SOUTH", "WEST"}))
add("plants-for-chalk-soil-in-sun", "Plants for chalk soil in sun",
    "Lime-tolerant plants for thin, alkaline chalk in full sun.",
    lambda p: "CHALK" in p["soil"] and bool(p["aspect"] & {"SOUTH", "WEST"}))
add("plants-for-wet-shade", "Plants for wet soil in shade",
    "Plants for ground that stays damp and sits in shade.",
    lambda p: "WET" in p["soil"] and "NORTH" in p["aspect"])
add("evergreen-plants-for-shade", "Evergreen plants for shade",
    "Evergreens that keep a shaded border furnished all year.",
    lambda p: p["evergreen"] and "NORTH" in p["aspect"])
add("shrubs-for-full-sun", "Shrubs for full sun",
    "Shrubs for a hot, bright, south or west-facing border.",
    lambda p: p["type"] == "shrub" and bool(p["aspect"] & {"SOUTH", "WEST"}))
add("perennials-for-shade", "Perennials for shade",
    "Border perennials that flower happily out of direct sun.",
    lambda p: p["type"] == "perennial" and "NORTH" in p["aspect"])
add("grasses-for-full-sun", "Ornamental grasses for full sun",
    "Ornamental grasses for an open, sunny position.",
    lambda p: p["type"] == "grass" and bool(p["aspect"] & {"SOUTH", "WEST"}))
add("pollinator-plants-for-sun", "Pollinator plants for full sun",
    "Sun-loving plants that feed bees and butterflies.",
    lambda p: p["pollinator"] and bool(p["aspect"] & {"SOUTH", "WEST"}))
add("evergreen-shrubs-for-shade", "Evergreen shrubs for shade",
    "Evergreen shrubs that hold structure in a shaded border.",
    lambda p: p["type"] == "shrub" and p["evergreen"] and "NORTH" in p["aspect"])
add("evergreen-groundcover", "Evergreen groundcover plants",
    "Low, spreading evergreens that cover ground and suppress weeds.",
    lambda p: p["evergreen"] and "GROUNDCOVER" in p["roles"])

# index of slug -> (h1, href) for related-collection cross-linking
COLL_INDEX = {slug: (h1, f"{slug}.html") for slug, h1, *_ in COLLECTIONS}


def related_for(slug, h1):
    # link a few thematically-adjacent collections
    picks = []
    for s2, h2, *_ in COLLECTIONS:
        if s2 == slug:
            continue
        a, b = slug.split("-")[0], s2.split("-")[0]
        if a == b or h1.split()[0] == h2.split()[0]:
            picks.append((h2, f"{s2}.html"))
    return picks[:6]


# --- emit ---------------------------------------------------------------------

FEATURED = [
    ("full-sun", "For full sun", "South or west-facing beds"),
    ("shade", "For shade", "North-facing and shaded spots"),
    ("soil-clay", "For clay soil", "Copes with heavy clay"),
    ("pollinator-friendly", "Pollinator-friendly", "Feeds bees and butterflies"),
    ("evergreen", "Evergreen", "Year-round structure"),
    ("style-cottage", "Cottage garden", "Relaxed, informal planting"),
    ("style-wildlife", "Wildlife garden", "Supports garden wildlife"),
    ("type-shrub", "Shrubs", "The backbone of a border"),
]


CONDITION_PLANTS = [
    "lavandula-hidcote", "echinacea-purpurea", "acer-palmatum-osakazuki",
    "hosta-halcyon", "stipa-tenuissima", "rudbeckia-fulgida-goldsturm",
    "geranium-rozanne", "digitalis-purpurea", "helleborus-x-hybridus",
]


def plant_tags(p):
    tags = []
    if p["aspect"] & {"SOUTH", "WEST"}:
        tags.append("Full sun")
    elif "NORTH" in p["aspect"]:
        tags.append("Shade")
    else:
        tags.append("Part shade")
    for s, lab in [("CLAY", "Clay"), ("SANDY", "Sandy"), ("CHALK", "Chalk"),
                   ("ACID", "Acid"), ("WET", "Moist")]:
        if s in p["soil"]:
            tags.append(lab)
            break
    if p["evergreen"]:
        tags.append("Evergreen")
    elif p["months"]:
        tags.append(f'{MONTH_LABEL[p["months"][0]]}-{MONTH_LABEL[p["months"][-1]]}')
    return tags[:3]


def homepage_page(show_plans=False):
    canon = f"{BASE_URL}/"

    plant_items = []
    for s in CONDITION_PLANTS:
        if s in BY_SLUG and os.path.exists(os.path.join(HERE, "img", "plants", f"{s}.webp")):
            common = e(BY_SLUG[s]["common"])
            plant_items.append(
                f'<li><a href="plants/{s}.html">'
                f'<img src="img/plants/{s}.webp" loading="lazy" width="300" height="300" alt="{common} illustration">'
                f'<span>{common}</span></a></li>'
            )
    plant_grid_html = "".join(plant_items)

    body = f"""
<section class="home-hero">
<div class="wrap hero-grid">
<div>
<h1>Plan any garden border to scale.</h1>
<p class="hero-lead">Enter your bed&#x27;s size, sun, soil and hardiness. Border Builder lays out plants in drifts with a scaled map, full-grown heights, month-by-month blooms, a nursery shopping list and a printable planting pack.</p>
<div class="hero-actions">
<a class="badge" href="https://apps.apple.com/app/id6774342720" aria-label="Download Border Builder on the App Store"><img src="appstore-badge.svg" alt="Download on the App Store" width="143" height="48"></a>
</div>
<p class="app-note">Free to try &middot; &pound;4.99 / $4.99 USD / $6.99 CAD one-time Pro &middot; No subscription &middot; Works offline</p>
</div>
<figure class="hero-screen">
<div class="phone-shell">
<video id="hero-preview" autoplay muted loop playsinline preload="metadata" poster="img/app-hero-poster.webp" width="540" height="1174" aria-label="Border Builder app preview showing Plan, Move plants, Heights, Planted, Shopping list, Care calendar and Printable planting pack">
<source src="img/preview-v5-screen.mp4" type="video/mp4">
<img fetchpriority="high" width="600" height="1304" src="img/app-hero-poster.webp" alt="Border Builder showing a 5m by 2m south-facing cottage border drawn to scale">
</video>
</div>
<div class="video-controls" aria-label="Preview video controls">
<button class="video-btn" type="button" id="toggle-play" aria-pressed="false">Pause preview</button><span aria-hidden="true">&middot;</span><button class="video-btn" type="button" id="toggle-sound" aria-pressed="false">Unmute audio</button>
</div>
<figcaption>5m &times; 2m south-facing cottage border, recorded on iPhone.</figcaption>
</figure>
</div>
</section>

<section class="views">
<div class="wrap">
<h2>Three views of every plan</h2>
<p class="views-intro">Switch between the scaled planting map, side-on plant heights and an illustrated preview of the established bed.</p>
<div class="views-grid">
<figure class="view-card">
<img src="img/view-plan.webp" width="720" height="905" loading="lazy" alt="Top-down planting map drawn to scale with numbered colour drifts">
<figcaption><strong>Plan</strong><span>Each plant drawn to mature spread in numbered drifts</span></figcaption>
</figure>
<figure class="view-card">
<img src="img/view-heights.webp" width="720" height="905" loading="lazy" alt="Mature size elevation chart showing plants drawn side by side with height axis and spread labels">
<figcaption><strong>Heights</strong><span>Full-grown silhouettes plotted against a metre or foot scale</span></figcaption>
</figure>
<figure class="view-card">
<img src="img/view-planted.webp" width="720" height="905" loading="lazy" alt="Painted preview of the planted garden bed with numbered botanical illustrations">
<figcaption><strong>Planted</strong><span>Illustrated preview of how layers fill the bed</span></figcaption>
</figure>
</div>
</div>
</section>

<section class="showcase">
<div class="wrap">
<article class="feature-row">
<div class="feature-copy">
<h2>Edit the layout before you buy</h2>
<p>Tap any numbered drift for height, spread, soil and care details in the free app. You can also add plants already growing in your soil before the layout runs for a border against a fence or wall or an island bed in the lawn.</p>
<p>With Pro, drag plants into new spots on the map, swap choices for site-matched backups, adjust counts, keep both plans when you restyle or re-plan for colour in a chosen month.</p>
</div>
<figure class="feature-media screenshot">
<div class="phone-shell phone-md">
<img loading="lazy" width="600" height="1304" src="img/app-move.webp" alt="Move plants screen showing Rose 'Gertrude Jekyll' lifted with a selection ring and floating name pill">
</div>
</figure>
</article>

<article class="feature-row reverse">
<div class="feature-copy">
<h2>Printable planting pack</h2>
<p>Export a 4- or 5&#8209;sheet planting pack (depending on bed size) as a PDF or print via AirPrint in Archival vellum or Ink-saver white. Stake out the bed with a 1 m or 5 ft grid instead of reading a phone outdoors.</p>
<ul class="feature-list">
<li>Planting plan &amp; heights: scaled map, height profile and species key</li>
<li>Gridded stakeout sheets: 1 or 2 sheets marked for laying out on soil</li>
<li>Nursery order &amp; swaps: counts, pot sizes, bark mulch bags and backups</li>
<li>Seasonal colour &amp; care: month-by-month blooms and year-round tasks</li>
</ul>
</div>
<div class="feature-media print-spread" aria-label="Printable sheets 1 and 4 in Archival vellum">
<img class="print-sheet print-sheet-back" loading="lazy" width="760" height="1077" src="img/print-sheet4.webp" alt="Sheet 4 Nursery order and planting schedule with pot sizes, bark mulch bag count and vetted swaps">
<img class="print-sheet print-sheet-front" loading="lazy" width="760" height="1077" src="img/print-sheet1.webp" alt="Sheet 1 Planting plan and heights showing scaled planting plan, mature heights and species key">
</div>
</article>

<article class="feature-row">
<div class="feature-copy">
<h2>Shopping list and seasonal care</h2>
<p>Group counts by potted plants and autumn bulbs with rough pot sizes and pet-safe warnings, then tick items off at the nursery or share the shopping list as a PDF.</p>
<p>Follow seasonal tasks through winter, spring, summer and autumn. With Pro, turn on Seasonal reminders on your device or export weekend jobs to your calendar as an .ics file.</p>
</div>
<div class="feature-media phone-pair">
<div class="phone-pair-item">
<div class="phone-shell phone-sm">
<img loading="lazy" width="600" height="1304" src="img/app-shopping.webp" alt="Shopping list showing checkboxes, pot sizes and pet-safe warnings">
</div>
<span>Nursery checklist</span>
</div>
<div class="phone-pair-item">
<div class="phone-shell phone-sm">
<img loading="lazy" width="600" height="1304" src="img/app-care.webp" alt="Care calendar with Seasonal reminders toggle, Calendar export and seasonal tasks">
</div>
<span>Seasonal care</span>
</div>
</div>
</article>

<article class="feature-row reverse">
<div class="feature-copy">
<h2>{len(PLANTS):,} plants matched to your climate</h2>
<p>Border Builder checks sun, soil, height, spread and flowering months before placing a plant, drawing hardiness and bloom data from the RHS and Missouri Botanical Garden. Supports UK metric (RHS hardiness), US imperial (state and USDA zone) and Canada.</p>
<div class="feature-links">
<a href="plants/index.html">Browse all {len(PLANTS):,} plants</a>
<a href="guides/index.html">Planning guides</a>
<a href="collections/index.html">Plant collections</a>
</div>
</div>
<ul class="plant-grid feature-media">
{plant_grid_html}
</ul>
</article>
</div>
</section>

<section class="pro">
<div class="wrap pro-grid">
<div class="pro-copy">
<h2>Free to try. One-off unlock for Pro.</h2>
<p>Generate a complete border, check heights and inspect Sheet 1 of your planting pack before paying. No account, no advertising, no tracking and no subscription.</p>
</div>
<div class="ledger">
<dl>
<dt>Free <span>Included</span></dt>
<dd>Design a full border to scale</dd>
<dd>Plan, Heights, Planted and bloom timeline</dd>
<dd>Save one border on device</dd>
<dd>Preview Sheet 1 of your planting pack</dd>
<dd>Share a high-resolution image card</dd>
</dl>
<dl class="ledger-pro">
<dt>Pro <span>&pound;4.99 / $4.99 USD / $6.99 CAD</span></dt>
<dd>Save unlimited borders and duplicate</dd>
<dd>Move, add, remove and swap plants</dd>
<dd>Keep both plans when you restyle</dd>
<dd>Full planting pack (PDF and AirPrint)</dd>
<dd>Seasonal reminders and Calendar export</dd>
</dl>
</div>
</div>
</section>

<section class="closing">
<div class="wrap">
<img class="closing-icon" src="icon-192.png" alt="" width="72" height="72">
<h2>Try it on a bed you already have</h2>
<p>Start with a corner you want to replant or measure an empty edge this weekend.</p>
<a class="badge" href="https://apps.apple.com/app/id6774342720" aria-label="Download Border Builder on the App Store"><img src="appstore-badge.svg" alt="Download on the App Store" width="143" height="48"></a>
<p class="closing-note">iPhone &amp; iPad &middot; iOS 17 or later &middot; &pound;4.99 / $4.99 USD / $6.99 CAD one-time Pro unlock</p>
</div>
</section>
<script>
(function() {{
  var v = document.getElementById("hero-preview");
  var playBtn = document.getElementById("toggle-play");
  var soundBtn = document.getElementById("toggle-sound");
  if (!v || !playBtn || !soundBtn) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {{
    v.pause();
    v.removeAttribute("autoplay");
    playBtn.textContent = "Play preview";
    playBtn.setAttribute("aria-pressed", "true");
  }}
  playBtn.addEventListener("click", function() {{
    if (v.paused) {{
      v.play();
      playBtn.textContent = "Pause preview";
      playBtn.setAttribute("aria-pressed", "false");
    }} else {{
      v.pause();
      playBtn.textContent = "Play preview";
      playBtn.setAttribute("aria-pressed", "true");
    }}
  }});
  soundBtn.addEventListener("click", function() {{
    v.muted = !v.muted;
    soundBtn.textContent = v.muted ? "Unmute audio" : "Mute audio";
    soundBtn.setAttribute("aria-pressed", String(!v.muted));
  }});
}})();
</script>
"""
    graph = [
        {"@type": "WebSite", "name": SITE_NAME, "url": BASE_URL + "/"},
        {"@type": "Organization", "name": SITE_NAME, "url": BASE_URL + "/",
         "logo": BASE_URL + "/icon-192.png",
         "sameAs": [APP_STORE_URL] if APP_STORE_URL else []},
        {"@type": "MobileApplication", "name": "Border Builder: Garden Border Planner",
         "operatingSystem": "iOS", "applicationCategory": "LifestyleApplication",
         "url": BASE_URL + "/", "downloadUrl": APP_STORE_URL,
         "offers": {"@type": "Offer", "price": "0", "priceCurrency": "GBP"}},
    ]
    ld = {"@context": "https://schema.org", "@graph": graph}
    return page("Border Builder | Garden border planner app for iPhone and iPad",
                "Plan any garden border to scale on iPhone and iPad. Scaled planting map, full-grown heights, year-round blooms, nursery checklist and a printable planting pack for the UK, US and Canada.",
                canon, body, jsonld=ld, depth=0, main_class="home", show_plans=show_plans)


def cleanurls(content):
    # Extensionless URLs: GitHub Pages serves /plants/foo from /plants/foo.html, so
    # strip ".html" (and index -> directory) from links, canonicals, JSON-LD and the
    # sitemap. Home and bare hub crumb links are emitted absolute at the source.
    content = re.sub(r'(https://borderbuilderapp\.com/[^\s"<)]*?)\.html', r'\1', content)
    content = re.sub(r'(https://borderbuilderapp\.com/[^\s"<)]*?/)index(?=["<\s)])', r'\1', content)
    content = re.sub(r'(href=")([^":?#]*?)\.html(")', r'\1\2\3', content)
    content = re.sub(r'(href="[^":?#]*?/)index(")', r'\1\2', content)
    return content


def write(relpath, content):
    full = os.path.join(HERE, relpath)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    if relpath.endswith(".html") or relpath == "sitemap.xml":
        content = cleanurls(content)
    with open(full, "w") as fh:
        fh.write(content)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--crop":
        if len(sys.argv) != 4:
            print("Usage: python3 build.py --crop <plan.pdf> <out.png>", file=sys.stderr)
            sys.exit(1)
        pdf, output = sys.argv[2:]
        slug = os.path.splitext(os.path.basename(pdf))[0]
        try:
            crop_plan_map(slug, pdf, os.path.splitext(output)[0])
        except ValueError as exc:
            print(exc, file=sys.stderr)
            sys.exit(1)
        return

    for d in ("plants", "collections", "guides", "plans"):
        p = os.path.join(HERE, d)
        if os.path.isdir(p):
            shutil.rmtree(p)

    guides = load_guides()

    urls = ["/", "/collections/index.html", "/guides/index.html"]
    for slug, _ in guides:
        urls.append(f"/guides/{slug}.html")

    indexed = 0

    for p in PLANTS:
        write(f"plants/{p['slug']}.html", plant_page(p))
        if indexable_plant(p):
            urls.append(f"/plants/{p['slug']}.html")
            indexed += 1

    coll_members = {}
    for slug, h1, title, intro, pred in COLLECTIONS:
        members = sorted([p for p in PLANTS if pred(p) and indexable_plant(p)],
                         key=lambda p: p["common"].lower())
        if not members:
            continue
        assert slug in GUIDANCE, f"collection has no authored guidance: {slug}"
        coll_members[slug] = (h1, members)
        related_links = related_for(slug, h1)
        write(f"collections/{slug}.html",
              collection_page(slug, h1, title, intro, members, related_links))
        urls.append(f"/collections/{slug}.html")

    for slug, g in guides:
        write(f"guides/{slug}.html",
              guide_page(slug, g["title"], g["description"], g["h1"], g["body"]))

    plan_cards = []
    plans_src = os.path.join(HERE, "plans-src")
    for slug in sorted(os.listdir(plans_src)) if os.path.isdir(plans_src) else []:
        if slug.startswith("_"):
            continue
        source = os.path.join(plans_src, slug)
        if not os.path.isdir(source):
            continue
        try:
            with open(os.path.join(source, "verdict.txt"), encoding="utf-8") as fh:
                gates = [field for field in fh.read().split() if field.startswith("gate=")]
            if gates != ["gate=PASS"]:
                raise ValueError("verdict.txt gate is not PASS")
            with open(os.path.join(source, "receipt.json"), encoding="utf-8") as fh:
                receipt = json.load(fh)
            artifacts = {}
            for name in ("plan.json", "map.png"):
                with open(os.path.join(source, name), "rb") as fh:
                    artifacts[name] = fh.read()
                if hashlib.sha256(artifacts[name]).hexdigest() != receipt["artifact_hashes"][name]:
                    raise ValueError(f"{name} SHA-256 mismatch")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"Warning: skipping {slug}: invalid review evidence: {exc}")
            continue
        if not os.path.isfile(os.path.join(source, "meta.json")):
            print(f"Warning: skipping {slug}: missing meta.json")
            continue
        data = json.loads(artifacts["plan.json"])
        with open(os.path.join(source, "meta.json"), encoding="utf-8") as fh:
            meta = json.load(fh)
        dimensions = artifacts["map.png"][16:24]
        image_size = int.from_bytes(dimensions[:4], "big"), int.from_bytes(dimensions[4:], "big")
        content, facts = plan_page(slug, data, meta, image_size)
        write(f"plans/{slug}.html", content)
        with open(os.path.join(HERE, "plans", f"{slug}-map.png"), "wb") as fh:
            fh.write(artifacts["map.png"])
        if not meta["draft"]:
            urls.append(f"/plans/{slug}.html")
            plan_cards.append(f'<li><a href="{slug}.html"><b>{e(meta["title"])}</b>'
                              f'<span class="cardmeta">{e(facts)}</span></a></li>')
    if plan_cards:
        urls.append("/plans/index.html")
        write("plans/index.html", page(
            f"Plans | {SITE_NAME}", "Garden border plans.", f"{BASE_URL}/plans/index.html",
            f'{crumb_html([("Home", "/"), ("Plans", None)])}'
            f'<header class="hero"><h1>Plans</h1></header>'
            f'<ul class="grid wide">{"".join(plan_cards)}</ul>',
            show_plans=True))

    # browse hubs
    az = "".join(card(p) for p in sorted(PLANTS, key=lambda p: p["common"].lower()))
    write("plants/index.html", page(
        f"All plants ({len(PLANTS):,}) | {SITE_NAME}",
        f"Browse all {len(PLANTS):,} plants in Border Builder with size, aspect and bloom time.",
        f"{BASE_URL}/plants/index.html",
        f'{crumb_html([("Home","/"),("Plants",None)])}'
        f'<header class="hero"><h1>All plants</h1></header>'
        f'<p class="lead">Every plant Border Builder can place in a border: {len(PLANTS):,} in all.</p>'
        f'<ul class="grid">{az}</ul>', depth=1, main_class="content", robots="noindex,follow", show_plans=bool(plan_cards)))

    coll_cards = "".join(
        f'<li><a href="{slug}.html"><b>{e(h1)}</b><span>{len(members)} plants</span></a></li>'
        for slug, (h1, members) in sorted(coll_members.items(), key=lambda kv: kv[1][0])
    )
    write("collections/index.html", page(
        f"Plant collections | {SITE_NAME}",
        "Curated plant lists by sun, soil, colour, style and more, then plan a border with Border Builder.",
        f"{BASE_URL}/collections/index.html",
        f'{crumb_html([("Home","/"),("Collections",None)])}'
        f'<header class="hero"><h1>Plant collections</h1></header>'
        f'<p class="lead">Plants grouped by sun, soil, colour, style and size.</p>'
        f'<ul class="grid wide">{coll_cards}</ul>', depth=1, main_class="content", show_plans=bool(plan_cards)))

    guide_cards = "".join(
        f'<li><a href="{slug}.html"><b>{e(g["h1"])}</b><span>{e(g["description"])}</span></a></li>'
        for slug, g in guides
    )
    write("guides/index.html", page(
        "Garden border planning guides | Border Builder",
        "Garden border planning guides: border design principles, plant quantities, aspect, soil and year-round colour.",
        f"{BASE_URL}/guides/index.html",
        f'{crumb_html([("Home", "/"), ("Guides", None)])}'
        f'<header class="hero"><h1>Guides</h1></header>'
        f'<p class="lead">Practical guides to planning, planting and spacing a garden border.</p>'
        f'<ul class="grid wide">{guide_cards}</ul>', depth=1, main_class="content", show_plans=bool(plan_cards)))

    # homepage
    write("index.html", homepage_page(show_plans=bool(plan_cards)))

    # sitemap + robots
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        sm.append(f"<url><loc>{e(BASE_URL + u)}</loc><lastmod>2026-12-10</lastmod></url>")
    sm.append("</urlset>")
    write("sitemap.xml", "\n".join(sm))
    write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n")

    print(f"plants: {len(PLANTS)} ({indexed} indexed)  collections: {len(coll_members)}  guides: {len(guides)}  sitemap urls: {len(urls)}")


if __name__ == "__main__":
    main()
