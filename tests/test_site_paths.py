"""The site is served under its base path, ``/macro``, and nothing escapes it.

The class of regression this prevents
-------------------------------------
www.policyengine.org/macro proxies to this project. A root path that misses
the prefix (``/models`` instead of ``/macro/models``) still works on the
project's own Vercel host, which serves the tree at its root too, so every
check that loads the Vercel host passes; on policyengine.org the same link
lands in the website's own namespace and 404s, as does an image, a stylesheet
or a redirect. ``site_paths.py`` mounts the paths and its bare invocation is
the CI gate on served files; this module pins down ``mount`` itself and the
``vercel.json`` rules that serve the mounted tree.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import site_paths  # noqa: E402

BASE = site_paths.BASE_PATH
CONFIG = json.loads((ROOT / "vercel.json").read_text())


# --------------------------------------------------------------- mount

@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('href="/models"', f'href="{BASE}/models"'),
        ('href="/"', f'href="{BASE}"'),
        ('href="/#models"', f'href="{BASE}#models"'),
        ('href="/?q=gdp"', f'href="{BASE}?q=gdp"'),
        ("href='/forecasts#open'", f"href='{BASE}/forecasts#open'"),
        ('src="/style.css?v=52"', f'src="{BASE}/style.css?v=52"'),
        ('<object data="/papers/x/main.pdf#view=FitH">', f'<object data="{BASE}/papers/x/main.pdf#view=FitH">'),
        ('url("/vendor/fonts/a.woff2")', f'url("{BASE}/vendor/fonts/a.woff2")'),
        ("url('/vendor/fonts/a.woff2')", f"url('{BASE}/vendor/fonts/a.woff2')"),
        ("url(/assets/a.svg)", f"url({BASE}/assets/a.svg)"),
        # Whitespace inside an unquoted url() ends the path.
        ("url( / )", f"url( {BASE} )"),
        ("url( /assets/a.svg )", f"url( {BASE}/assets/a.svg )"),
        ("fetch('/olg/figures/tpi_data.json')", f"fetch('{BASE}/olg/figures/tpi_data.json')"),
        # A CSS selector tests the mounted value, so it is mounted too.
        ('.chip[href="/pe"]', f'.chip[href="{BASE}/pe"]'),
        ('.chip[href^="/connect"]', f'.chip[href^="{BASE}/connect"]'),
        # A quoted root that a script extends keeps its slash.
        ('a.href = "/" + slug;', f'a.href = "{BASE}/" + slug;'),
        ("fetch('/'+path)", f"fetch('{BASE}/'+path)"),
        # HTML attribute names and CSS function names ignore case.
        ('<A HREF="/models">', f'<A HREF="{BASE}/models">'),
        ("url(/assets/a.svg)".upper(), f"URL({BASE}/ASSETS/A.SVG)"),
    ],
)
def test_mount_prefixes_root_paths(before, after):
    assert site_paths.mount(before) == after


@pytest.mark.parametrize(
    "unchanged",
    [
        'href="https://www.policyengine.org/us/research"',
        'href="//cdn.example.org/x.js"',
        # The URL parser drops a tab or newline and reads a backslash as a
        # slash, so these are protocol-relative too.
        'href="/\t/cdn.example.org/x.js"',
        'href="/\n/cdn.example.org/x.js"',
        'href="/\\cdn.example.org/x.js"',
        # HTML and CSS read NUL as U+FFFD, which the URL parser keeps, so this
        # is a page-relative path.
        'url("\x00/a.svg")',
        'href="#top"',
        'href="mailto:someone@example.org"',
        'href="figures/a.png"',
        'href="../code"',
        '<p>Paths such as /models are prose, not links.</p>',
        'data-src="/a-data-attribute"',
        'aria-describedby="/not-a-url"',
        # Suffix and substring selectors match mounted links as written.
        '.chip[href$="/code"]',
        '.chip[href*="/models"]',
        # Paths that already carry the base path, however they end.
        f'href="{BASE}/models"',
        f'href="{BASE}"',
        f"url( {BASE} )",
    ],
)
def test_mount_leaves_other_urls_alone(unchanged):
    assert site_paths.mount(unchanged) == unchanged


@pytest.mark.parametrize(
    ("before", "after"),
    [
        # A quoted value runs to its closing quote, so a path that only starts
        # with the base name and a space or a parenthesis is still outside it.
        ('href="/macro archive/preview"', f'href="{BASE}/macro archive/preview"'),
        ('url("/macro archive.png")', f'url("{BASE}/macro archive.png")'),
        ("fetch('/macro data.json')", f"fetch('{BASE}/macro data.json')"),
        ('href="/macro)x"', f'href="{BASE}/macro)x"'),
        ('href="/)"', f'href="{BASE}/)"'),
        # A browser trims the ends of a URL, so these are the site root and
        # /models.
        ('href="/ "', f'href="{BASE} "'),
        ('href=" /models"', f'href=" {BASE}/models"'),
        ('url( " /a.svg" )', f'url( " {BASE}/a.svg" )'),
        # It trims C0 controls, not only whitespace.
        ('<a href="\x0b/models">', f'<a href="\x0b{BASE}/models">'),
        # A browser trims the joined string, not the literal a script extends,
        # so a tab or space there sits inside the path.
        ('a.href = "/\t" + slug;', f'a.href = "{BASE}/\t" + slug;'),
        ('a.href = "/ " + slug;', f'a.href = "{BASE}/ " + slug;'),
    ],
)
def test_paths_are_read_as_a_browser_reads_them(before, after):
    assert site_paths.mount(before) == after
    assert site_paths.unmounted(before), "the gate must flag it"
    assert not site_paths.unmounted(after)


@pytest.mark.parametrize(
    "mounted",
    [
        # The URL parser drops tabs and newlines and trims trailing spaces, so
        # each of these already resolves under the base path.
        f'href="{BASE} "',
        f'href="{BASE}\n/models"',
        f'href="{BASE}\t"',
        # A browser reads a backslash as a slash.
        f'href="{BASE}\\models"',
        f"url( {BASE} )",
        f'url("{BASE}/a.svg ")',
    ],
)
def test_a_path_a_browser_resolves_under_the_base_path_is_left_alone(mounted):
    assert site_paths.mount(mounted) == mounted
    assert not site_paths.unmounted(mounted)


@pytest.mark.parametrize(
    "path", ["/", "/models", "/models#compare", "/macroeconomics", "/vendor/fonts/fonts.css"]
)
def test_mount_is_idempotent(path):
    once = site_paths.mount(f'href="{path}"')
    assert site_paths.mount(once) == once


@pytest.mark.parametrize(
    "text",
    ['a.href = "/" + slug;', 'a.href = "/\t" + slug;', '.chip[href^="/connect"]', "fetch('/' + p)", "url( / )", f"url( {BASE} )"],
)
def test_mount_is_idempotent_on_selectors_and_concatenation(text):
    once = site_paths.mount(text)
    assert site_paths.mount(once) == once


def test_a_page_nobody_has_added_yet_is_still_checked(tmp_path):
    """A generator can create a page before anyone runs ``git add``; the
    refresh driver runs the gates in that state, so the check must see it."""
    import subprocess

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text(".venv/\n")
    (tmp_path / "new").mkdir()
    (tmp_path / "new" / "index.html").write_text('<a href="/models">x</a>')
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "page.html").write_text('<a href="/models">x</a>')
    served = [p.relative_to(tmp_path).as_posix() for p in site_paths.served_files(tmp_path)]
    assert served == ["new/index.html"]


def test_a_top_level_path_that_merely_starts_with_the_base_name_is_still_mounted():
    name = BASE.lstrip("/")
    assert site_paths.url(f"/{name}economics") == f"{BASE}/{name}economics"


def test_every_served_file_is_mounted():
    """The same check as ``python3 site_paths.py``, run with the suite."""
    stale = {
        path.relative_to(ROOT).as_posix(): problems[:3]
        for path in site_paths.served_files()
        if (problems := site_paths.unmounted(path.read_text()))
    }
    assert not stale, (
        "root paths without the base path (run python3 site_paths.py --write):\n  "
        + "\n  ".join(f"{name}: {problems}" for name, problems in stale.items())
    )


# --------------------------------------------------------------- vercel.json

def test_the_base_path_serves_the_site_root():
    rewrites = {(rule["source"], rule["destination"]) for rule in CONFIG.get("rewrites", [])}
    assert (BASE, "/") in rewrites
    assert (f"{BASE}/:path*", "/:path*") in rewrites


def test_every_redirect_has_a_twin_under_the_base_path():
    """Vercel matches redirects on the requested path, before any rewrite.

    A request proxied from policyengine.org arrives as ``/macro/papers``, so the
    root rule ``/papers`` never sees it; without a twin it would fall through to
    the rewrite and 404. The twin's destination carries the prefix too: a
    relative ``Location: /models#evidence`` resolves on policyengine.org.
    """
    rules = {rule["source"]: rule for rule in CONFIG["redirects"]}
    missing = []
    for source, rule in rules.items():
        if source == BASE or source.startswith(BASE + "/"):
            continue
        twin = rules.get(BASE + source)
        expected = site_paths.url(rule["destination"])
        if twin is None or twin["destination"] != expected or twin["permanent"] != rule["permanent"]:
            missing.append(f'{{ "source": "{BASE}{source}", "destination": "{expected}" }}')
    assert not missing, "add these redirects to vercel.json:\n  " + "\n  ".join(missing)


def test_every_redirect_twin_under_the_base_path_still_has_its_original():
    """A twin left behind when its root rule goes would keep redirecting
    proxied requests that the Vercel host itself no longer redirects."""
    sources = {rule["source"] for rule in CONFIG["redirects"]}
    orphans = [
        source
        for source in sources
        if source.startswith(BASE + "/") and source[len(BASE):] not in sources
    ]
    assert not orphans, "remove these twins or restore their originals: " + ", ".join(sorted(orphans))


def test_every_path_scoped_header_rule_has_a_twin_under_the_base_path():
    """Header rules match the requested path too, so ``/data/(.*)``'s CORS and
    the cache rules need ``/macro/data/(.*)`` twins. Rules that already match any
    path (``/(.*)``, ``/(.*).css``) need none."""
    rules = CONFIG["headers"]
    by_source: dict[str, list[dict]] = {}
    for rule in rules:
        by_source.setdefault(rule["source"], []).append(rule)
    missing = []
    for rule in rules:
        source = rule["source"]
        if source.startswith("/(") or source == BASE or source.startswith(BASE + "/"):
            continue
        twins = by_source.get(BASE + source, [])
        if not any(
            twin["headers"] == rule["headers"]
            and twin.get("has") == rule.get("has")
            and twin.get("missing") == rule.get("missing")
            for twin in twins
        ):
            missing.append(source)
    assert not missing, (
        "add a twin with the same headers, source prefixed by "
        f"{BASE}, for: " + ", ".join(missing)
    )


def test_each_header_twin_sits_right_after_its_original():
    """Vercel applies every matching header rule in order, and a later rule
    overrides an earlier one's value for the same key. A twin placed right
    after its original keeps the same place among the pattern rules
    (``/(.*).css``, ``/(.*).js``), so a file gets the same headers at
    ``/vendor/x.css`` and ``/macro/vendor/x.css``."""
    rules = CONFIG["headers"]
    misplaced = []
    for index, rule in enumerate(rules):
        source = rule["source"]
        if source.startswith("/(") or source == BASE or source.startswith(BASE + "/"):
            continue
        following = rules[index + 1] if index + 1 < len(rules) else {}
        if following.get("source") != BASE + source or following.get("headers") != rule["headers"]:
            misplaced.append(source)
    assert not misplaced, f"put each {BASE} twin directly after its original: " + ", ".join(misplaced)


def test_every_header_twin_under_the_base_path_follows_its_original():
    """The converse: a ``/macro`` header rule whose original went, or that
    moved away from it, would give proxied files headers the root ones lack."""
    rules = CONFIG["headers"]
    stray = [
        rule["source"]
        for index, rule in enumerate(rules)
        if rule["source"].startswith(BASE + "/")
        and (index == 0 or rules[index - 1]["source"] != rule["source"][len(BASE):])
    ]
    assert not stray, f"each {BASE} header rule must follow its original: " + ", ".join(stray)


# --------------------------------------------------------------- policyengine.org

# Paths under /macro that www.policyengine.org answers itself, before its /macro
# rewrite proxies anything here. Its redirects and its icon rewrites run first,
# and those whose first segment is a parameter (``/:countryId/blog``) match
# ``/macro/blog`` as they match ``/us/blog``. Read from website/next.config.ts and
# website/vercel.json in PolicyEngine/policyengine-app-v2 at 349ef713 (29 Nov
# 2026). ``model`` is here because vercel.json also rewrites
# ``/:countryId/model``. A page at one of these paths works on the Vercel host
# and is unreachable through policyengine.org.
WEBSITE_FIRST_SEGMENTS = {
    "blog", "claude-plugin", "cliff-watch", "methodology", "model",
    "policybench", "state-legislative-tracker",
}
# ``/:countryId/:appSlug/<name>`` serves PolicyEngine's own icon.
WEBSITE_ICON_NAMES = {
    "apple-touch-icon.png", "favicon.ico", "favicon.svg", "icon.svg",
    "logo192.png", "logo512.png", "policyengine-favicon.svg", "policyengine-logo.png",
}


def claimed_by_website(path: str) -> bool:
    """Whether policyengine.org answers ``/macro/<path>`` without proxying it."""
    segments = [segment for segment in path.split("/") if segment]
    if not segments:
        return False
    return segments[0] in WEBSITE_FIRST_SEGMENTS or (
        len(segments) == 2 and segments[1] in WEBSITE_ICON_NAMES
    )


@pytest.mark.parametrize(
    ("path", "claimed"),
    [
        ("blog", True), ("blog/a-post", True), ("methodology", True),
        ("assets/favicon.svg", True), ("models/logo192.png", True),
        ("favicon.svg", False), ("assets/icons/favicon.svg", False),
        ("models", False), ("papers/boe-svar", False), ("", False),
    ],
)
def test_claimed_by_website(path, claimed):
    assert claimed_by_website(path) is claimed


def test_no_path_sits_where_policyengine_org_answers_first():
    import subprocess

    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.split("\0")
    paths = set()
    for name in filter(None, tracked):
        paths.add(name)
        if name.endswith(".html"):
            paths.add(name.removesuffix(".html").removesuffix("/index").removesuffix("index"))
    for rule in CONFIG["redirects"] + CONFIG.get("rewrites", []):
        source = rule["source"]
        if source != BASE and not source.startswith(BASE + "/"):
            paths.add(source)
    blocked = sorted(path for path in paths if claimed_by_website(path))
    assert not blocked, (
        "policyengine.org answers these paths under /macro itself, so readers there "
        "never reach them; move them (see WEBSITE_FIRST_SEGMENTS): " + ", ".join(blocked)
    )
