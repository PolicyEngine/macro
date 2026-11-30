"""Every page carries the PolicyEngine shell that policyengine.org requires.

The class of regression this prevents
-------------------------------------
www.policyengine.org/macro serves these pages as an app zone. The website's
shell rule (``docs/engineering/skills/repository-guidance.md`` in
PolicyEngine/policyengine-app-v2) asks every page it serves for PolicyEngine's
header and its footer links. Its ``app-zone-shell-audit``
(``.github/scripts/audit-app-zone-shell.mjs``) checks the header half: it fails
a zone whose top 140 px lack the PolicyEngine wordmark or any of the labels
Research, Model, API and Donate. That audit runs only in the website
repository, on its PRs and a daily schedule, so a macro change that drops a
label would pass every check here and break the other repository's audit
after it deploys.

These tests check the markup on every page ``site_nav`` stamps: one bar,
directly above the Macro header, with the wordmark's alt text and the four
labels, none marked to hide on phones; and the footer's PolicyEngine links.
They do not render the page, so a CSS change that hides the bar or pushes it
below 140 px passes them. Only the website's audit, which measures the drawn
page, catches that.
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import site_nav  # noqa: E402

# The labels the website's audit requires (REQUIRED_NAV_LABELS there).
REQUIRED = ("Research", "Model", "API", "Donate")
BAR = re.compile(r'<nav class="pe-shell"(?:(?!</nav>).)*</nav>', re.DOTALL)
PAGES = site_nav.pages()


class _Bar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.alts: list[str] = []
        self.links: list[tuple[str, str]] = []  # (label, class)
        self._open: str | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "img":
            self.alts.append(attrs.get("alt") or "")
        if tag == "a" and "pe-shell-home" not in (attrs.get("class") or ""):
            self._open = attrs.get("class") or ""

    def handle_data(self, data):
        if self._open is not None and data.strip():
            self.links.append((data.strip(), self._open))

    def handle_endtag(self, tag):
        if tag == "a":
            self._open = None


def test_site_nav_stamps_every_page():
    assert len(PAGES) > 60


@pytest.mark.parametrize("path", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_page_opens_with_the_policyengine_bar(path):
    html = path.read_text()
    bars = BAR.findall(html)
    assert len(bars) == 1, f"expected one PolicyEngine bar, found {len(bars)}"
    bar = bars[0]
    after = html[html.index(bar) + len(bar):]
    assert after.lstrip().startswith('<header class="nav">'), "the bar must sit directly above the Macro header"
    before = html[: html.index(bar)]
    body = before[before.index("<body"):]
    assert "<header" not in body and "<main" not in body, "nothing but a skip link may come before the bar"

    parsed = _Bar()
    parsed.feed(bar)
    assert "PolicyEngine" in parsed.alts, "the bar's wordmark needs alt text PolicyEngine"
    labels = {label: cls for label, cls in parsed.links}
    for label in REQUIRED:
        assert label in labels, f"the bar lacks {label}"
        assert "pe-shell-wide" not in labels[label], f"{label} is hidden on phones, but the audit requires it"


# The links policyengine.org's own footer carries, in its order
# (website/src/components/Footer.tsx).
FOOTER = (
    ("About us", "team"),
    ("Donate", "donate"),
    ("Developer tools", "dev-tools"),
    ("Privacy policy", "privacy"),
    ("Terms and conditions", "terms"),
)
FOOTER_NAV = '<nav class="footer-links"'
FOOTER_ROW = '<div class="foot-site">'


def footer_row(country: str) -> str:
    """The row as every page must carry it, whitespace aside."""
    return (
        FOOTER_ROW
        + "".join(f'<a href="https://www.policyengine.org/{country}/{page}">{label}</a>' for label, page in FOOTER)
        + "</div>"
    )


def footer_problem(html: str) -> str | None:
    """Why ``html`` lacks policyengine.org's footer links, or None.

    The row's markup has to equal ``footer_row`` exactly, so a link that is
    missing, extra, reordered, restyled, commented out or spelled another way
    (``<A HREF>``, a nested element) fails without this test having to
    recognise it.
    """
    bar = re.search(r'class="pe-shell-home" href="https://www\.policyengine\.org/(us|uk|ca|ng)"', html)
    if not bar:
        return "the bar must link to a country page"
    lower = html.lower()
    if lower.count("footer-links") != 1 or lower.count("foot-site") != 1:
        return "the page needs one footer nav and one row of PolicyEngine's links"
    nav, row = html.find(FOOTER_NAV), html.find(FOOTER_ROW)
    if not 0 <= nav < row:
        return "the row must sit in the footer nav"
    if html.rfind("<!--", 0, row) > html.rfind("-->", 0, row):
        return "the row is inside a comment"
    if "</nav" in lower[nav:row]:
        return "the row must sit in the footer nav"
    rest = re.sub(r">\s+<", "><", html[row:])
    if not rest.startswith(footer_row(bar.group(1)) + "</nav>"):
        return "the row must be exactly policyengine.org's footer links, in its order, on the bar's country"
    return None


@pytest.mark.parametrize("path", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_page_footer_carries_policyengine_footer_links(path):
    assert footer_problem(path.read_text()) is None


TOOLS = '<a href="https://www.policyengine.org/us/dev-tools">Developer tools</a>'
ROW_END = '<a href="https://www.policyengine.org/us/terms">Terms and conditions</a>\n    </div>'


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (TOOLS, ""),
        (TOOLS, TOOLS.replace("/us/", "/uk/")),
        (TOOLS, TOOLS.replace("dev-tools", "macro/dev-tools")),
        (TOOLS, TOOLS.replace("<a ", '<a class="x" ')),
        (TOOLS, TOOLS.replace("<a href", "<A HREF").replace("</a>", "</A>")),
        (TOOLS, f"<!-- {TOOLS} -->"),
        (TOOLS, TOOLS + "<!--> <a href='https://example.org/'>Extra</a> -->"),
        (ROW_END, ROW_END.replace("\n    </div>", '<A href="https://example.org/">Extra</A>\n    </div>')),
        (ROW_END, ROW_END.replace("\n    </div>", "<a href='https://example.org/'>Extra</a>\n    </div>")),
        (ROW_END, ROW_END.replace("\n    </div>", '<b><a href="https://example.org/">Extra</a></b>\n    </div>')),
        (ROW_END, ROW_END + '<A href="https://example.org/">Extra</A>'),
        (FOOTER_ROW, "<!-- " + FOOTER_ROW),
        (FOOTER_ROW, "</NAV>" + FOOTER_ROW),
        (FOOTER_ROW, "<DIV CLASS='foot-site'></DIV>" + FOOTER_ROW),
    ],
)
def test_any_other_footer_row_fails(old, new):
    html = (ROOT / "glossary" / "index.html").read_text()
    assert html.count(old) == 1
    assert footer_problem(html) is None
    assert footer_problem(html.replace(old, new))


def test_render_keeps_content_above_the_bar():
    path = ROOT / "glossary" / "index.html"
    page = path.read_text()
    marked = page.replace('<nav class="pe-shell"', '<p class="notice">Notice</p>\n<nav class="pe-shell"', 1)
    rendered = site_nav.render(path, marked)
    assert '<p class="notice">Notice</p>' in rendered
    assert rendered.count('<nav class="pe-shell"') == 1


@pytest.mark.parametrize(
    "between", ['<nav class="banner">Notice</nav>', '<p class="notice">Notice</p>']
)
def test_render_refuses_content_between_the_bar_and_the_header(between):
    """Stamping such a page used to delete a <nav> placed there, or add a
    second bar; it now stops and names the page."""
    path = ROOT / "glossary" / "index.html"
    page = path.read_text()
    marked = page.replace('<header class="nav">', f'{between}\n<header class="nav">', 1)
    with pytest.raises(ValueError, match="directly above"):
        site_nav.render(path, marked)
