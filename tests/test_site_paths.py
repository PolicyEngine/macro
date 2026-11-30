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

import itertools
import json
import re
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
        # A plain comment does not extend a string.
        ('fetch("/" /* comment */)', f'fetch("{BASE}" /* comment */)'),
        ('<script>a.href = "/"</script>', f'<script>a.href = "{BASE}"</script>'),
        ('<a href="/"/>', f'<a href="{BASE}"/>'),
        ('[href="/"] b', f'[href="{BASE}"] b'),
        # Anything else might, so the root keeps its slash.
        ('a.href = "/" // page', f'a.href = "{BASE}/" // page'),
        ('a.href = "/" <!-- page' + "\n" + '+ slug;', f'a.href = "{BASE}/" <!-- page' + "\n" + '+ slug;'),
        ('a.href = "/"\ufeff+ slug;', f'a.href = "{BASE}/"\ufeff+ slug;'),
        # HTML attribute names and CSS function names ignore case.
        ('<A HREF="/models">', f'<A HREF="{BASE}/models">'),
        ("url(/assets/a.svg)".upper(), f"URL({BASE}/ASSETS/A.SVG)"),
    ],
)
def test_mount_prefixes_root_paths(before, after):
    assert site_paths.mount(before) == after
    assert site_paths.unmounted(before), "the gate must flag it"
    assert not site_paths.unmounted(after)


@pytest.mark.parametrize(
    "unchanged",
    [
        'href="https://www.policyengine.org/us/research"',
        'href="//cdn.example.org/x.js"',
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
    assert not site_paths.unmounted(unchanged)


@pytest.mark.parametrize(
    "spelled",
    [
        # Spaces, tabs, newlines and control characters, which the URL parser
        # drops, trims or encodes depending on where they stand.
        'href="/macro archive/preview"',
        'url("/macro archive.png")',
        "fetch('/macro data.json')",
        'href="/ "',
        'href=" /models"',
        'url( " /a.svg" )',
        f'href="{BASE} "',
        f'href="{BASE}\n/models"',
        f'href="{BASE}\t"',
        f'url("{BASE}/a.svg ")',
        '<a href="\x0b/models">',
        'url("\x00/a.svg")',
        "url(/a b)",
        'a.href = "/\t" + slug;',
        'a.href = "/ " + slug;',
        # The tab goes, or the backslash becomes a slash: protocol-relative.
        'href="/\t/cdn.example.org/x.js"',
        'href="/\n/cdn.example.org/x.js"',
        'href="/\\cdn.example.org/x.js"',
        f'href="{BASE}\\models"',
        # CSS and JavaScript escapes, which each language decodes first.
        r'a{background:url("/\61.svg")}',
        r"a{background:url(/\61.svg)}",
        r'url("/macro\61 rchive.svg")',
        r'fetch("/\x64ata/MANIFEST.json")',
        r'fetch("/macro\x61rchive")',
        r'fetch("\/data/MANIFEST.json")',
        r'a.href = "/\x64ata/" + slug;',
        # Outside ASCII whitespace ends nothing in CSS.
        "url(/macro\u00a0archive.png)",
        "url(/macro\u3000archive.png)",
        "url(/macro\x0barchive.png)",
        "url(\u00a0/a.svg)",
        'url(\u00a0"/a.svg")',
        'href="/caf\u00e9"',
        # Character references, percent-encoding and dot segments.
        'href="/macro&#47;models"',
        'href="/models&#x2f;..&#x2f;.."',
        'href="/%2e%2e/models"',
        'href="/macro%2f..%2fmodels"',
        'href="/macro/../models"',
        'href="/./models"',
        'href="/macro/.."',
        'href="/macro)x"',
        # What a script appends decides whether these stay under the base path.
        f'a.href = "{BASE}" + slug;',
        f"fetch(`{BASE}${{slug}}`)",
        f'a.href = "{BASE}".concat(slug);',
        f'a.href = "{BASE}" /* page */ + slug;',
        f'a.href = "{BASE}" // page\n  + slug;',
        f'a.href = "{BASE}" /* a */ // b\n  + slug;',
        # Only a listed character may follow a literal that stands alone.
        f'a.href = "{BASE}"["concat"](slug);',
        f'a.href = "{BASE}"?.concat(slug);',
        f'a.href = "{BASE}" <!-- page\n  + slug;',
        f'a.href = "{BASE}"\n--> page\n  + slug;',
        f'fetch("{BASE}"\ufeff+ "s")',
        f'fetch("{BASE}"\u00a0+ "s")',
        f'fetch("{BASE}"\x0b+ "s")',
        f'a.href = "{BASE}"// page\u2028+ slug;',
        f'a.href = "{BASE}"// it\'s\n + slug;',
        f"""<a onclick='x.href="{BASE}"&#43;slug'>""",
        f"""<a onclick='x.href="{BASE}"/*&#42;/+slug/**/;'>""",
        f"""<a onclick='x.href="{BASE}"//&#10;+slug'>""",
        f"""eval('x.href="{BASE}"//\\n+slug')""",
        f"""eval('x.href="{BASE}"/*\\x2a/+slug/**/')""",
        f"""<a href='javascript:x.href="{BASE}"//a\nb%0A+slug'>""",
        f"""<g onclick='x.href="{BASE}"//a\nb&#10;+slug'/>""",
        f'eval(`fetch("{BASE}"/*a*/${{p}})`)',
        # mount() edits nothing inside a value it refuses.
        "<a href='/url(/a)'>",
        # A backslash or ${ may hide where a value really ends, even in a query.
        r"""fetch("/a b\"?u=url(/c)")""",
        r"""fetch("/x?a=\"&u=url(/c)")""",
        r"""url("/x\"url(/a)")""",
        r"url(/a b\)u=url(/c))",
        "fetch(`/a b${f(`a`)}&u=url(/a)`)",
        "fetch(`/x?${`url(/a)`}`)",
        f"fetch(`{BASE}/x?q=${{await fetch('/y')}}`)",
        f'href="{BASE}/x?a=\\"',
        f'href="{BASE}/$x"',
        f'href="{BASE}/{{x}}"',
        # It edits nothing after one, nor after a value that nothing closes.
        r"""fetch("/x\d") + '<a href="/models">'""",
        """<a href='/x> <a href="/models">""",
        f"""'<a href="{BASE}' + slug + '">'""",
        # A path that does not run to its own closing quote or parenthesis. The
        # browser may read the rest of it too: href="/macro/a'/../../models".
        f"""href="{BASE}/a'/../../models\"""",
        f"""href='{BASE}/a"/../../models'""",
        f'href="{BASE}/a`/../../models"',
        f'href="{BASE}/${{x}}/../../models"',
        f"url({BASE}/${{x}}/../../a.svg)",
        f"""url("{BASE}/a'/../../a.svg")""",
        f"""fetch("{BASE}/a' + x/../../models")""",
        """'<a href="/' + slug + '">'""",
        f"""'<a href="{BASE}/' + slug + '">'""",
        "`<a href=\"/${slug}\">`",
        "fetch(`/data/${id}.json`)",
        f"""'background:url({BASE}/' + name + ")'""",
        '"background:url(/" + name + ")"',
        f'href="{BASE}/models',
        f"url({BASE}/a.svg",
        f'"background:url({BASE}" + name + ")"',
    ],
)
def test_a_path_spelled_any_other_way_fails_the_check_and_is_not_rewritten(spelled):
    assert site_paths.unmounted(spelled), "the gate must flag it"
    assert site_paths.mount(spelled) == spelled


@pytest.mark.parametrize(
    "text",
    [
        f"""'<a href="{BASE}/x?a=' + fetch('/y') + '">'""",
        f'href="{BASE}/x?u=url(/a)"',
        f'href="{BASE}/x#url(/a)"',
        f"url({BASE}/x?src='/a')",
    ],
)
def test_the_check_reads_a_path_inside_another_paths_value(text):
    assert site_paths.unmounted(text), "the gate must flag the inner path"
    assert site_paths.mount(text) == text
    bare = text.replace(BASE + "/x", "/x")
    assert site_paths.mount(bare) == text, "mount() edits the outer path alone"


@pytest.mark.parametrize(
    "text",
    [
        '<a href="https://h/url(/a)">',
        'href="x?u=url(/a)"',
        'href="//h/x?u=url(/a)"',
        'href="#url(/a)"',
        "url(data:image/svg+xml,href='/a')",
        f'href="{BASE}/x?u=url(/a)&v=url(/b)"',
        "href='x?u=url(/a)&v=url(/b)'",
        f"""x = 'href="{BASE}/x?'; a.src='{BASE}/a?b"&u=url(/c)'""",
    ],
)
def test_mount_edits_nothing_inside_any_value_it_reads(text):
    assert site_paths.unmounted(text), "the gate must flag the inner path"
    assert site_paths.mount(text) == text


@pytest.mark.parametrize(
    "before",
    [
        "", '<a href="/models">', "fetch('/a' + b);", "url(/a) url( '/b' )", '<a href="x"><img src="#y">',
        # Another kind of value whose end cannot be told, or that nothing closes.
        "fetch(`${u}/x`);", r'fetch("x\"y");', "url(data:x",
    ],
)
def test_mount_moves_every_path_outside_another_value(before):
    text = before + '<a href="/models"><img src="/a.png">'
    assert site_paths.mount(text).endswith(f'<a href="{BASE}/models"><img src="{BASE}/a.png">')


def stands_alone(tail: str) -> bool:
    """Whether the check lets a bare base path be followed by ``tail``."""
    text = f'href="{BASE}"{tail}'
    alone = site_paths.unmounted(text) == []
    # The two halves of the rule agree: "/" keeps its slash exactly when it may
    # be extended, and nothing else about the text changes.
    assert site_paths.mount(f'href="/"{tail}') == (text if alone else f'href="{BASE}/"{tail}')
    return alone


LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
# Every character up to U+02FF, every Unicode space, and U+FEFF, which JavaScript skips.
CHARACTERS = [c for c in map(chr, range(sys.maxunicode + 1)) if c < "\u0300" or c.isspace() or c == "\ufeff"]


def test_only_listed_characters_may_follow_a_base_path_that_stands_alone():
    space, ends = " \t\n\r\f", ">,;:)]}\"'`_" + LETTERS
    assert stands_alone("")
    for char in CHARACTERS:
        assert stands_alone(char + ";") is (char in space + ends), repr(char)
        assert stands_alone(" " + char + "+ s") is (char in ends), repr(char)
        assert stands_alone(f"/{char}+ s") is (char == ">"), repr(char)
        assert stands_alone(f"<{char}script>") is (char == "/"), repr(char)


def test_only_a_comment_of_plain_words_counts_as_space():
    plain = " .,:;_-0123456789" + LETTERS
    for char in CHARACTERS:
        assert stands_alone(f"/*{char}*/;") is (char in plain), repr(char)
        assert not stands_alone(f"// page{char};"), repr(char)
    for tail in ("/* a */ /* b */;", " /**/ ;", "/* a */"):
        assert stands_alone(tail), repr(tail)
    for tail in ("/* a", "/* a */+ s", "/* a */${s}", "//", "// a", "// a\n;", "/* a */ // b\n;"):
        assert not stands_alone(tail), repr(tail)


def test_url_mounts_a_plain_path_and_refuses_any_other():
    assert site_paths.url("/models") == f"{BASE}/models"
    assert site_paths.url("/style.css?v=52") == f"{BASE}/style.css?v=52"
    assert site_paths.url("https://www.policyengine.org/us") == "https://www.policyengine.org/us"
    refused = (
        "/a b", "/../models", "/caf\u00e9", "/%2e%2e/models", "/x?u=url(/a)",
        # A quote would end the value the check reads before the path's own end.
        f'{BASE}"/../models', '/x"/../y', '/x?"/../y', '/x" href="/y',
        # It returns another kind of URL as it is, so one that holds a root path fails.
        "https://h/x?u=url(/a)", "x?u=url(/a)", "//h/x?u=url(/a)", "#url(/a)",
    )
    for path in refused:
        with pytest.raises(ValueError, match="plainly"):
            site_paths.url(path)


SHAPES = (
    'href="{}"', "src='{}'", 'a.href = "{}";', "fetch('{}')", "fetch(`{}`)",
    'url("{}")', "url({})", "url( {} )", '[href^="{}"]',
)
PIECES = (
    "/", "macro", "a", ".", "..", "\\", "\\61 ", "\\x2f", " ", "\t", "\n", "\x00",
    "\x0b", "\u00a0", "%2e", "%2F", "&#47;", "?", "#", ":", "'", '"', "`", "${x}",
)


def test_whatever_passes_the_check_is_spelled_plainly_under_the_base_path():
    """Every path of up to three pieces after the slash, in every shape.

    The rule here is written out again rather than taken from ``site_paths``:
    a path that passes is ``/macro`` or sits below it, in plain characters up to
    its own closing quote or parenthesis, with no dot segment, and it passes as
    written.
    """
    passed = 0
    for shape in SHAPES:
        close = shape[shape.index("{}") + 2:].strip()[0]
        for count in range(4):
            for pieces in itertools.product(PIECES, repeat=count):
                value = "/" + "".join(pieces)
                text = shape.format(value)
                if value.startswith("//") or site_paths.unmounted(text):
                    continue
                assert site_paths.mount(text) == text
                value = value.split(close)[0]
                path = re.split("[?#]", value.rstrip(" \t\n") if close == ")" else value)[0]
                assert re.fullmatch(r"/macro(/[A-Za-z0-9._~-]*)*", path), repr(text)
                assert not {".", ".."} & set(path.split("/")), repr(text)
                passed += 1
    assert passed > 400, "the check must still pass ordinary paths"


@pytest.mark.parametrize(
    "path", ["/", "/models", "/models#compare", "/macroeconomics", "/vendor/fonts/fonts.css"]
)
def test_mount_is_idempotent(path):
    once = site_paths.mount(f'href="{path}"')
    assert site_paths.mount(once) == once


@pytest.mark.parametrize(
    "text",
    ['a.href = "/" + slug;', '.chip[href^="/connect"]', "fetch('/' + p)", "url( / )", f"url( {BASE} )"],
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
# rewrite proxies anything here: the redirects and icon rewrites whose first
# segment is a parameter, so that ``/:countryId/blog`` matches ``/macro/blog``
# as it matches ``/us/blog``. Each is written as the website writes it, less
# that first segment, from website/next.config.ts, website/vercel.json and
# website/src/data/policyEngineIconRewrites.ts in PolicyEngine/policyengine-app-v2
# at 349ef713 (29 Nov 2026). ``model`` is here because vercel.json rewrites
# ``/:countryId/model``, and nobody has tested whether Vercel applies that
# before Next's rewrites. A page at one of these paths works on the Vercel host
# and is unreachable through policyengine.org.
WEBSITE_RULES = (
    "blog", "blog/:slug", "claude-plugin", "methodology", "policybench",
    "cliff-watch", "cliff-watch/:path*",
    "state-legislative-tracker", "state-legislative-tracker/:path*",
    "model", "model/:path*",
    ":appSlug/apple-touch-icon.png", ":appSlug/favicon.ico", ":appSlug/favicon.svg",
    ":appSlug/icon.svg", ":appSlug/logo192.png", ":appSlug/logo512.png",
    ":appSlug/policyengine-favicon.svg", ":appSlug/policyengine-logo.png",
)


def _rule_pattern(rule: str) -> re.Pattern[str]:
    pattern = re.escape(rule).replace(r"/:path\*", "(?:/.*)?")
    return re.compile(re.sub(r":[A-Za-z]+", "[^/]+", pattern))


WEBSITE_PATTERNS = [_rule_pattern(rule) for rule in WEBSITE_RULES]


def claimed_by_website(path: str) -> bool:
    """Whether policyengine.org answers ``/macro/<path>`` without proxying it."""
    return any(pattern.fullmatch(path.strip("/")) for pattern in WEBSITE_PATTERNS)


def below_base(source: str) -> str:
    """The path a file or a vercel.json rule has under ``/macro``."""
    path = source.strip("/")
    name = BASE.strip("/")
    return path.removeprefix(name).lstrip("/") if path == name or path.startswith(name + "/") else path


@pytest.mark.parametrize(
    ("path", "claimed"),
    [
        ("blog", True), ("blog/a-post", True), ("blog/a/post", False),
        ("methodology", True), ("methodology/appendix", False), ("claude-plugin/x", False),
        ("cliff-watch", True), ("cliff-watch/a/b", True), ("cliff-watcher", False),
        ("state-legislative-tracker/x", True), ("model", True), ("model/x/y", True),
        ("assets/favicon.svg", True), ("models/logo192.png", True), ("/assets/icon.svg", True),
        ("favicon.svg", False), ("assets/icons/favicon.svg", False), ("assets/faviconXsvg", False),
        ("models", False), ("papers/boe-svar", False), ("", False),
    ],
)
def test_claimed_by_website(path, claimed):
    assert claimed_by_website(path) is claimed


def paths_served(names: list[str], config: dict) -> set[str]:
    """Every path under ``/macro`` that a file or a vercel.json rule answers.

    A rule's source counts as written, so one that holds a pattern of its own
    needs a person to compare it with ``WEBSITE_RULES``. The rewrite that serves
    the whole tree is left out: it names every path.
    """
    paths = set()
    for name in filter(None, names):
        # A file in a directory named like the base path answers twice: at its
        # own name on the host (/macro/x), and below the prefix (/macro/macro/x).
        paths |= {name, below_base(name)}
        if name.endswith(".html"):
            page = name.removesuffix(".html")
            page = "" if page == "index" else page.removesuffix("/index")
            paths |= {page, below_base(page)}
    for rule in config["redirects"] + config.get("rewrites", []):
        if rule["source"] != f"{BASE}/:path*":
            paths.add(below_base(rule["source"]))
    return paths


@pytest.mark.parametrize(
    "source", ["/blog", f"{BASE}/blog", f"{BASE}/assets/favicon.svg", "/assets/favicon.svg"]
)
@pytest.mark.parametrize("kind", ["redirects", "rewrites"])
def test_a_rule_at_a_claimed_path_is_found_with_or_without_the_base_path(kind, source):
    config = {"redirects": [], "rewrites": []} | {kind: [{"source": source}]}
    assert any(claimed_by_website(path) for path in paths_served([], config))


@pytest.mark.parametrize(
    "name", ["macro/favicon.svg", "macro/favicon.svg.html", "macro/blog/index.html", "macro/blog.html", "macro/assets/icon.svg", "blog/index.html"]
)
def test_a_file_at_a_claimed_path_is_found_in_a_directory_named_like_the_base_path(name):
    name = name.replace("macro", BASE.strip("/"))
    assert any(map(claimed_by_website, paths_served([name], {"redirects": []})))


def test_no_path_sits_where_policyengine_org_answers_first():
    import subprocess

    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.split("\0")
    blocked = sorted(path for path in paths_served(tracked, CONFIG) if claimed_by_website(path))
    assert not blocked, (
        "policyengine.org answers these paths under /macro itself, so readers there "
        "never reach them; move them (see WEBSITE_RULES): " + ", ".join(blocked)
    )
