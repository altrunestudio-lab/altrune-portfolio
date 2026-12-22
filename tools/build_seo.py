"""Build everything search engines and AI crawlers need from the portfolio.

Reads media-manifest.json and tools/seo_content.json, then:
  * patches index.html (safe to re-run, and works on a freshly exported file)
  * writes projects/, services/, sitemap.xml, robots.txt, llms.txt, tours/tours.json

projects/ and services/ are generated: edit tools/seo_content.json instead.
Requires Pillow (image dimensions only).
"""
from html import escape
from pathlib import Path
from urllib.parse import quote
import json
import re
import shutil

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
C = json.loads((ROOT / "tools/seo_content.json").read_text(encoding="utf-8"))
SITE = C["site"]
ORG = f"{SITE}/#studio"
OG = f"{SITE}/seo/og.jpg"
HIDDEN = {"", "undisclosed", "unknown location", "unknown studio", "0000"}


def url(path):
    return f"{SITE}/{quote(path)}"


def write(path, text):
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def known(value):
    return "" if value.lower() in HIDDEN else value


def ld(graph):
    body = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, indent=1)
    return '<script type="application/ld+json">' + body.replace("</", "<\\/") + "</script>"


# ---------------------------------------------------------------- portfolio
def load_projects():
    files = json.loads((ROOT / "media-manifest.json").read_text(encoding="utf-8"))["files"]
    images = []
    for path, record in files.items():
        if record.get("kind") != "image":
            continue
        match = re.match(r"\s*(\d+)_\s*(.*)$", Path(path).stem)
        order, base = (int(match[1]), match[2]) if match else (10**9, Path(path).stem)
        parts = [p.strip() for p in re.split(r"\s+-\s+", base) if p.strip()]
        hero = len(parts) > 1 and parts[-1].lower() == "hero"
        parts = parts[:-1] if hero else parts
        if len(parts) < 4 or parts[0].lower() == "untitled":
            continue
        source = record.get("preview") or path
        if not (ROOT / source).exists():
            continue
        images.append((order, path, source, hero, parts))
    projects = {}
    for order, path, source, hero, (name, client, place, *year) in sorted(images):
        project = projects.setdefault(name, {
            "name": name, "client": known(C["client_aliases"].get(client, client)),
            "place": known(place), "year": known(" - ".join(year)), "images": [], "tour": None,
            "slug": re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"),
        })
        with Image.open(ROOT / source) as image:
            width, height = image.size
        project["images"].append({"src": source, "w": width, "h": height, "hero": hero})
    for project in projects.values():
        total = len(project["images"])
        credit = "".join([f" for {project['client']}" if project["client"] else "",
                          f", {project['place']}" if project["place"] else ""])
        for number, image in enumerate(project["images"], 1):
            view = f" (view {number} of {total})" if total > 1 else ""
            image["alt"] = f"{project['name']}: 3D architectural render{credit}{view}"
        project["text"] = C["projects"].get(name := project["name"], f"3D architectural visualization of {name} by Altrune.")
    return projects


def load_tours(projects):
    tree = []
    for entry in sorted((ROOT / "tours").glob("*/index.htm*")):
        path = entry.relative_to(ROOT).as_posix()
        tree.append({"type": "blob", "path": path})
        for project in projects.values():
            if entry.parent.name.lower().startswith(project["name"].lower()):
                project["tour"] = path
        page = entry.read_text(encoding="utf-8")
        fixed = re.sub(r"<title>Untitled[^<]*</title>",
                       f"<title>{escape(entry.parent.name)} Virtual Tour | Altrune</title>", page)
        if fixed != page:
            entry.write_text(fixed, encoding="utf-8", newline="\n")
    # Same shape as the GitHub tree API, which index.html falls back to.
    write("tours/tours.json", json.dumps({"tree": tree}, indent=2) + "\n")


def has_page(project):
    return len(project["images"]) > 1 or bool(project["tour"])


def meta_line(project):
    return " · ".join(filter(None, [project["client"], project["place"], project["year"]]))


# ------------------------------------------------------------- shared pieces
def studio():
    return {
        "@type": ["ProfessionalService", "Organization"], "@id": ORG, "name": C["name"], "url": f"{SITE}/",
        "logo": f"{SITE}/logo/logo.png", "image": OG, "description": C["about"], "email": C["email"],
        "address": {"@type": "PostalAddress", **C["address"]},
        "openingHoursSpecification": {
            "@type": "OpeningHoursSpecification", "opens": "10:00", "closes": "18:00",
            "dayOfWeek": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]},
        "sameAs": C["same_as"],
        "areaServed": "Worldwide",
        "knowsAbout": ["3D visualization", "Architectural visualization", "Architectural rendering",
                       "Interior rendering", "3D architectural walkthrough", "Architectural animation",
                       "360 virtual tour", "Product rendering"],
        "makesOffer": [{"@type": "Offer", "itemOffered": {
            "@type": "Service", "name": s["name"], "description": s["summary"],
            "url": f"{SITE}/services/{s['slug']}/"}} for s in C["services"]],
    }


def head_tags(title, description, page_url, image, graph):
    t, d = escape(title), escape(description)
    return "\n".join([
        f'<meta name="description" content="{d}">',
        f'<link rel="canonical" href="{page_url}">',
        '<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">',
        '<meta property="og:type" content="website">', '<meta property="og:site_name" content="Altrune">',
        f'<meta property="og:title" content="{t}">', f'<meta property="og:description" content="{d}">',
        f'<meta property="og:url" content="{page_url}">', f'<meta property="og:image" content="{image}">',
        '<meta name="twitter:card" content="summary_large_image">',
        '<link rel="icon" href="/favicon.ico" sizes="48x48">', '<link rel="icon" type="image/png" href="/seo/icon.png">',
        ld(graph)])


def faq_schema(faqs):
    return {"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]}


def img(image, eager=False):
    load = 'fetchpriority="high"' if eager else 'loading="lazy"'
    return (f'<img src="/{quote(image["src"])}" alt="{escape(image["alt"])}" '
            f'width="{image["w"]}" height="{image["h"]}" {load} decoding="async">')


def cards(projects):
    out = []
    for p in projects:
        inner = f'{img(p["images"][0])}<h3>{escape(p["name"])}</h3><p>{escape(meta_line(p))}</p>'
        out.append(f'<a class="card" href="/projects/{p["slug"]}/">{inner}</a>' if has_page(p)
                   else f'<div class="card">{inner}<p>{escape(p["text"])}</p></div>')
    return '<div class="cards">' + "".join(out) + "</div>"


def page(path, title, description, crumbs, graph, body, image=OG):
    page_url = f"{SITE}/{path}"
    trail = [("Home", "")] + crumbs
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": n, "item": f"{SITE}/{u}"} for i, (n, u) in enumerate(trail, 1)]}
    nav = " / ".join(f'<a href="/{u}">{escape(n)}</a>' for n, u in trail[:-1])
    write(path + "index.html", f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
{head_tags(title, description, page_url, image, [studio(), breadcrumb] + graph)}
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@300;400;500&display=swap">
<link rel="stylesheet" href="/seo/pages.css">
</head>
<body>
<header><a href="/"><img src="/logo/logo.png" alt="Altrune" width="4998" height="892"></a>
<nav><a href="/projects/">Projects</a><a href="/#services">Services</a><a href="/#contact">Contact</a></nav></header>
<main>
<p class="crumbs">{nav}</p>
{body}
<section class="contact"><h2>Have a project in mind?</h2><p><a href="mailto:{C['email']}">{C['email']}</a></p></section>
</main>
<footer><p>Altrune, {escape(C['address']['streetAddress'])}, {C['address']['addressLocality']}, {C['address']['addressRegion']} {C['address']['postalCode']}, India</p></footer>
</body>
</html>
""")


# ------------------------------------------------------------------ subpages
def build_pages(projects):
    for folder in ("projects", "services"):  # generated folders only
        shutil.rmtree(ROOT / folder, ignore_errors=True)
    paged = [p for p in projects.values() if has_page(p)]

    page("projects/", "Architectural Visualization Projects | Altrune",
         "Architectural visualization projects by Altrune: houses, hillside retreats, commercial buildings and interiors.",
         [("Projects", "projects/")],
         [{"@type": "ItemList", "itemListElement": [
             {"@type": "ListItem", "position": i, "name": p["name"], "url": f"{SITE}/projects/{p['slug']}/"}
             for i, p in enumerate(paged, 1)]}],
         "<h1>Architectural visualization projects</h1>" + cards(projects.values()))

    for p in paged:
        path = f"projects/{p['slug']}/"
        by = f" for {p['client']}" if p["client"] else ""
        facts = [("Client", p["client"]), ("Location", p["place"]), ("Year", p["year"]),
                 ("Work", "3D visualization by Altrune")]
        used = [s for s in C["services"] if p["name"] in s["projects"]]
        work = {"@type": "CreativeWork", "@id": f"{SITE}/{path}#work", "name": p["name"], "url": f"{SITE}/{path}",
                "description": p["text"], "creator": {"@id": ORG}, "genre": "Architectural visualization",
                "image": [{"@type": "ImageObject", "contentUrl": url(i["src"]), "caption": i["alt"],
                           "width": i["w"], "height": i["h"], "creator": {"@id": ORG},
                           "creditText": "Altrune"} for i in p["images"]]}
        if p["place"]:
            work["contentLocation"] = {"@type": "Place", "name": p["place"]}
        body = (f"<h1>{escape(p['name'])}</h1><p class=\"lead\">{escape(p['text'])}</p><dl>"
                + "".join(f"<div><dt>{k}</dt><dd>{escape(v)}</dd></div>" for k, v in facts if v) + "</dl>"
                + (f'<p><a class="button" href="/{quote(p["tour"])}">Open the 360 virtual tour</a></p>' if p["tour"] else "")
                + '<div class="shots">' + "".join(img(i, n == 0) for n, i in enumerate(p["images"])) + "</div>"
                + ("<p>Related: " + ", ".join(f'<a href="/services/{s["slug"]}/">{s["name"]}</a>' for s in used) + "</p>" if used else ""))
        first_sentence = p["text"].split(". ")[0].rstrip(".") + "."
        page(path, f"{p['name']}: 3D Architectural Visualization | Altrune",
             f"{p['name']} by Altrune{by}. {first_sentence}",
             [("Projects", "projects/"), (p["name"], path)], [work], body, url(p["images"][0]["src"]))

    for s in C["services"]:
        path = f"services/{s['slug']}/"
        shown = [projects[n] for n in s["projects"] if n in projects]
        film = ""
        graph = [{"@type": "Service", "name": s["name"], "serviceType": s["name"], "url": f"{SITE}/{path}",
                  "description": s["description"], "provider": {"@id": ORG}}, faq_schema(s["faqs"])]
        if s["slug"] == "architectural-walkthrough":
            film = (f'<h2>Featured film</h2><iframe src="https://www.youtube-nocookie.com/embed/{C["video"]["id"]}" '
                    f'title="{escape(C["video"]["name"])}" loading="lazy" allowfullscreen></iframe>')
            graph.append(video())
        heading = "Related projects" if film else "Selected projects"
        others = "".join(f'<li><a href="/services/{o["slug"]}/">{o["name"]}</a></li>' for o in C["services"] if o is not s)
        page(path, s["title"], s["description"], [(s["name"], path)], graph,
             f"<h1>{s['name']}</h1><p class=\"lead\">{escape(s['summary'])}</p>"
             + "".join(f"<p>{escape(x)}</p>" for x in s["body"]) + film
             + f"<h2>{heading}</h2>" + cards(shown) + "<h2>Questions</h2>"
             + "".join(f"<h3>{escape(q)}</h3><p>{escape(a)}</p>" for q, a in s["faqs"]) + f"<h2>Other services</h2><ul>{others}</ul>")
    return paged


def video():
    v = C["video"]
    return {"@type": "VideoObject", "name": v["name"], "description": v["description"], "uploadDate": v["uploadDate"],
            "duration": v["duration"], "thumbnailUrl": f"https://i.ytimg.com/vi/{v['id']}/hqdefault.jpg",
            "embedUrl": f"https://www.youtube.com/embed/{v['id']}", "creator": {"@id": ORG}}


# ---------------------------------------------------------------- index.html
def block(name, content):
    return f"<!-- seo:{name} -->\n{content}\n<!-- /seo:{name} -->\n"


def patch_index(projects, paged):
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    html = re.sub(r"<!-- seo:(\w+) -->\n.*?<!-- /seo:\1 -->\n", "", html, flags=re.S)

    def swap(label, pattern, replacement, done):
        """Replace once; warn if the exported markup has changed shape."""
        nonlocal html
        html, count = re.subn(pattern, lambda _: replacement, html, count=1, flags=re.S)
        if not count and done not in html:
            print(f"WARNING: could not apply '{label}' to index.html")

    def before(label, anchor, content):
        nonlocal html
        if anchor not in html:
            raise SystemExit(f"index.html has no {anchor!r}; cannot place {label}")
        html = html.replace(anchor, block(label, content) + anchor, 1)

    # Head
    heroes = [(p, i) for p in projects.values() for i in p["images"] if i["hero"]]
    graph = [studio(),
             {"@type": "WebSite", "@id": f"{SITE}/#website", "url": f"{SITE}/", "name": C["name"], "publisher": {"@id": ORG}},
             faq_schema(C["faqs"]),
             {"@type": "ItemList", "name": "Selected projects", "itemListElement": [
                 {"@type": "ListItem", "position": n, "name": p["name"], "url": f"{SITE}/projects/{p['slug']}/"}
                 for n, p in enumerate(paged, 1)]},
             video()]
    swap("title", r"<title>[^<]*</title>", f"<title>{escape(C['title'])}</title>", "<title>")
    head = head_tags(C["title"], C["description"], f"{SITE}/", OG, graph)
    if heroes:
        head += f'\n<link rel="preload" as="image" href="/{quote(heroes[0][1]["src"])}" fetchpriority="high">'
    head += ('\n<link rel="stylesheet" href="/seo/home.css">'
             "\n<noscript><style>.site-loader{display:none!important}[data-reveal]{opacity:1!important;transform:none!important}</style></noscript>")
    html = html.replace("</head>", block("head", head) + "</head>", 1)

    # Hero caption: the slide name rotates, so it is not the page's H1.
    if heroes:
        first = heroes[0][0]
        swap("hero name", r'<h1 class="hero-name.*?</h1>',
             f'<div class="hero-name editable" data-field="hero.name" data-role="hero-name" id="heroName">{escape(first["name"])}</div>',
             '<div class="hero-name')
        for element, value in (("hmArchitect", first["client"]), ("hmLocation", first["place"]), ("hmYear", first["year"])):
            html = re.sub(rf'(id="{element}">)[^<]*', lambda m: m[1] + escape(value), html, count=1)

    # Visible content
    before("h1", '<div class="about-inner', f'<h1 class="page-heading">{escape(C["h1"])}</h1>')
    static = "\n".join(f'<figure>{img(i)}<figcaption>{escape(p["name"])}, {escape(meta_line(p))}</figcaption></figure>'
                       for p in projects.values() for i in p["images"])
    html = re.sub(r'(<div class="cols masonry-layout" id="cols">)\s*(</div>)',
                  lambda m: m[1] + "\n" + block("gallery", static) + m[2], html, count=1)
    services = "".join(f'<a href="/services/{s["slug"]}/"><h3>{s["name"]}</h3><p>{escape(s["summary"])}</p></a>' for s in C["services"])
    links = "".join(f'<li><a href="/projects/{p["slug"]}/">{escape(p["name"])}</a><span>{escape(meta_line(p))}</span></li>' for p in paged)
    faqs = "".join(f"<details><summary>{escape(q)}</summary><p>{escape(a)}</p></details>" for q, a in C["faqs"])
    before("sections", '<section class="studio-info"',
           f'<section class="info-section" id="services"><h2>Services</h2><div class="info-services">{services}</div></section>\n'
           f'<section class="info-section"><h2>Projects</h2><ul class="info-projects">{links}</ul></section>\n'
           f'<section class="info-section" id="faq"><h2>Questions</h2>{faqs}</section>')
    swap("nav", r'<a href="#work">Work</a>\n<a href="#about">',
         '<a href="#work">Work</a>\n<a href="#services">Services</a>\n<a href="#about">', 'href="#services"')
    html = html.replace('<img alt="logo" ', '<img alt="Altrune" ')
    html = html.replace("Upload 3DVista tour folders to tours/. Each tour folder should contain its own index.html and assets.</div>",
                        "360 virtual tours by Altrune.</div>", 1)

    # Leftovers from saving the page through Cloudflare and from a local disk
    mail = f'mailto:{C["email"]}'
    html = re.sub(r'<a href="file:///[^"]*email-protection[^"]*"><span class="__cf_email__".*?</span></a>',
                  f'<a href="{mail}">{C["email"]}</a>', html, flags=re.S)
    html = re.sub(r'href="/cdn-cgi/l/email-protection" class="__cf_email__" data-cfemail="[^"]*"', f'href="{mail}"', html)
    html = html.replace('<script data-cfasync="false" src="/cdn-cgi/scripts/5c5dd728/cloudflare-static/email-decode.min.js"></script>', "")
    html = re.sub(r'(<img alt="" id="lb-img") src="file:///[^"]*"', r"\1", html)
    html = re.sub(r"</script>\s*<zbd-[a-z]+></zbd-[a-z]+><script>\(function\(\)\{function c\(\).*\Z", "</script>\n</body></html>\n", html, flags=re.S)

    # Gallery and tours: read files on this site first; GitHub's API allows
    # only 60 anonymous requests an hour per IP, which crawlers exhaust.
    tree_api = ("`${GITHUB_API}/repos/${encodeURIComponent(config.owner)}/${encodeURIComponent(config.repo)}"
                "/git/trees/${encodeURIComponent(branch)}?recursive=1`")
    swap("gallery source", r"const \[manifest, treeResponse\] = await Promise\.all\(.*?const payload = await treeResponse\.json\(\);",
         f"""const manifest = await loadGithubMediaManifest(config);
    let payload = {{ tree: Object.keys(manifest).map(path => ({{ type: 'blob', path }})) }};
    if (!payload.tree.length) {{
      const treeResponse = await fetch({tree_api}, {{ cache: 'no-store' }});
      if (!treeResponse.ok) throw new Error(`GitHub images folder could not be read (${{treeResponse.status}})`);
      payload = await treeResponse.json();
    }}""", "let payload = { tree: Object.keys(manifest)")
    swap("tour source", r"const response = await fetch\(`\$\{GITHUB_API\}/repos/[^`]*/git/trees/[^`]*`, \{\s*headers: [^\n]*\n\s*\}\);(?=\s*if \(!response\.ok\) throw new Error\(`GitHub tours)",
         f"""let response = await fetch(githubAssetUrl(`${{toursPath}}/tours.json`), {{ cache: 'no-store' }});
    if (!response.ok) response = await fetch({tree_api}, {{ cache: 'no-store' }});""", "/tours.json`")
    swap("image alt text", r"media\.alt = entry\.title;",
         "media.alt = entry.title.toLowerCase() === 'untitled' ? 'Architectural 3D render by Altrune'\n"
         "      : [`${entry.title}: 3D architectural render`, entry.client, entry.location]\n"
         "        .filter(part => part && !/^(undisclosed|unknown )/i.test(part)).join(', ');", "Architectural 3D render by Altrune'")
    write("index.html", html)


# --------------------------------------------------------------- crawl files
def build_crawl_files(projects, paged):
    def entry(path, images=()):
        tags = "".join(f"<image:image><image:loc>{url(i['src'])}</image:loc></image:image>" for i in images)
        return f"<url><loc>{SITE}/{quote(path)}</loc>{tags}</url>"
    rows = [entry("", [i for p in projects.values() for i in p["images"] if i["hero"]]), entry("projects/")]
    rows += [entry(f"projects/{p['slug']}/", p["images"]) for p in paged]
    rows += [entry(f"services/{s['slug']}/") for s in C["services"]]
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
          'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n' + "\n".join(rows) + "\n</urlset>\n")
    write("robots.txt", "# Search engines and AI crawlers are welcome.\nUser-agent: *\nAllow: /\n\n"
          f"Sitemap: {SITE}/sitemap.xml\n")
    lines = [f"# {C['name']}", "", f"> {C['description']}", "", C["about"], "", "## Services", ""]
    lines += [f"- [{s['name']}]({SITE}/services/{s['slug']}/): {s['summary']}" for s in C["services"]]
    lines += ["", "## Projects", ""]
    lines += [f"- [{p['name']}]({SITE}/projects/{p['slug']}/): {meta_line(p)}. {p['text']}" for p in paged]
    lines += ["", "## Questions", ""]
    for q, a in C["faqs"]:
        lines += [f"### {q}", "", a, ""]
    lines += ["## Contact", "", f"- Email: {C['email']}", f"- Website: {SITE}/"] + [f"- Profile: {u}" for u in C["same_as"]]
    write("llms.txt", "\n".join(lines) + "\n")


if __name__ == "__main__":
    portfolio = load_projects()
    load_tours(portfolio)
    with_pages = build_pages(portfolio)
    patch_index(portfolio, with_pages)
    build_crawl_files(portfolio, with_pages)
    print(f"Built {len(with_pages)} project pages and {len(C['services'])} service pages.")
