"""Add public links and previews to a rendered Sandpaper lesson."""

import json
import re
import shutil
import sys
from html import escape, unescape
from pathlib import Path
from urllib.parse import quote

ROOT = "https://pydissem.rgoswami.me/"
IMAGE = ROOT + "assets/preview.png"
DESCRIPTION = (
    "Turn a Python script into a package, test it, build the documentation "
    "and publish a release in eight practical lessons."
)
EPISODES = {
    "python_scripts": "Specify the dependencies of a Python script and run it from a clean environment.",
    "modules": "Split a script into modules and check where Python looks for an import.",
    "pyproject_uv": "Describe a package in pyproject.toml and install it with uv.",
    "compiled_extensions": "Call a Fortran routine from Python and build an installable extension with Meson.",
    "quality_assurance": "Write tests for the example package and use a linter to check the code.",
    "documentation": "Write docstrings for the example functions and build a Sphinx manual.",
    "ci_cd": "Run the test suite on a matrix of Python versions in a continuous integration workflow.",
    "release_engineering": "Prepare a distribution of the example package and check the release.",
}
START = "<!-- lesson preview -->"
END = "<!-- end lesson preview -->"
RESOURCE = re.compile(r'(<script type="application/ld\+json">)(.*?)(</script>)', re.S)


def render(path, relative):
    page = path.read_text(encoding="utf-8")
    page = re.sub(START + ".*?" + END, "", page, flags=re.S)
    title_match = re.search(r"<title>(.*?)</title>", page, re.S | re.I)
    if not title_match or "</head>" not in page:
        raise ValueError(f"Incomplete page at {relative}")
    title = " ".join(unescape(title_match[1]).split())
    # Retired example chapters can survive incremental publishes.
    retired = title.startswith("Lesson Title:") or path.name == "404.html"
    url = ROOT + quote(relative.removesuffix("index.html"))
    text = EPISODES.get(path.stem, DESCRIPTION)
    if retired:
        text = "Archived example. The current Python Dissemination lessons start with setup and the workshop schedule."
    if relative.startswith("instructor/"):
        text = "Instructor notes. " + text

    def update(match):
        record = json.loads(match[2])
        if record.get("@type") != "LearningResource":
            return match[0]
        record.update(description=text, url=url, image=IMAGE)
        data = json.dumps(record, ensure_ascii=False, indent=2).replace("<", r"\u003c")
        return f"{match[1]}\n{data}\n{match[3]}"

    page = RESOURCE.sub(update, page)
    head = f"""<meta name="color-scheme" content="light dark">
<link rel="canonical" href="{url}">
<link rel="service-doc" href="{ROOT}llms.txt" type="text/markdown">
<meta name="description" content="{escape(text)}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(text)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{IMAGE}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{IMAGE}">
<script defer src="{ROOT}assets/webmcp.js"></script>"""
    if retired:
        head = '<meta name="robots" content="noindex,follow">' + head
    path.write_text(page.replace("</head>", START + head + END + "</head>", 1), encoding="utf-8")
    return None if retired else url


def main(root):
    root = root.resolve()
    if not (root / "index.html").is_file() or not (root / "assets").is_dir():
        raise ValueError("Expected the rendered site directory")
    if any(path.is_symlink() for path in root.rglob("*")):
        raise ValueError("Unexpected symbolic link in site output")

    tooling_dir = Path(__file__).resolve().parent
    image = tooling_dir.parent / "episodes" / "fig" / "preview.png"
    shutil.copyfile(image, root / "assets" / "preview.png")
    webmcp = tooling_dir / "webmcp.js"
    if webmcp.is_file():
        shutil.copyfile(webmcp, root / "assets" / "webmcp.js")
    well_known = tooling_dir / "well-known"
    if well_known.is_dir():
        shutil.copytree(well_known, root / ".well-known", dirs_exist_ok=True)
    (root / ".nojekyll").touch()
    pages = sorted([*root.glob("*.html"), *root.glob("instructor/*.html")])
    urls = [render(path, path.relative_to(root).as_posix()) for path in pages]
    links = sorted(url for url in urls if url is not None)
    expected = {ROOT, *(ROOT + name + ".html" for name in EPISODES)}
    if not expected.issubset(links):
        raise ValueError(f"Missing lesson pages: {sorted(expected.difference(links))}")
    records = "".join(f"  <url><loc>{escape(url)}</loc></url>\n" for url in links)
    (root / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + records + "</urlset>\n", encoding="utf-8",
    )
    (root / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nContent-Signal: search=yes, ai-input=yes, ai-train=yes\n\nSitemap: {ROOT}sitemap.xml\n",
        encoding="utf-8",
    )
    (root / "llms.txt").write_text(
        f"# Python Dissemination\n\n> {DESCRIPTION}\n\n"
        + f"- [Setup and schedule]({ROOT})\n"
        + "".join(f"- [{text}]({ROOT}{name}.html)\n" for name, text in EPISODES.items()),
        encoding="utf-8",
    )
    print(f"{len(links)} lesson and instructor pages in the sitemap")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
