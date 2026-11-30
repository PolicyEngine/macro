#!/usr/bin/env python3
"""Mount every site path under the public base path, ``/macro``.

Why this file exists
--------------------
PolicyEngine Macro is published at https://www.policyengine.org/macro. The
policyengine.org website proxies ``/macro`` and everything under it to this
Vercel project (an app zone: ``website/src/data/appZoneRoutes.ts`` in
PolicyEngine/policyengine-app-v2), and ``vercel.json`` serves this tree under
``/macro`` as well as at the project root. A page reached through
policyengine.org resolves a root path such as ``/models`` against
policyengine.org, where it is the website's own namespace and a 404, so every
link, image, stylesheet, object, font and fetch that names a path on this site
has to carry the prefix: ``/macro/models``, not ``/models``.

Authors and generators keep writing root paths. ``mount`` adds the prefix.
``site_nav.render`` applies it to every page it stamps, and each generator
that splices a block into a page applies it to that block, so every
``--check`` gate compares mounted output with mounted pages. The bare
invocation of this script checks every served file and fails on a root path,
in any of the shapes below, that lacks the prefix; ``--write`` fixes them in
place.

What it rewrites
----------------
Only the shapes the site uses. When the prefix went in (commit 1592fab4, 29
Nov 2026) they held 3,146 root paths: 2,822 in ``href`` and 288 in ``src``
attributes, 6 in ``<object data>``, 29 in CSS ``url()`` and one ``fetch``.

* an ``href``, ``src``, ``data``, ``action`` or ``poster`` attribute (in any
  case, as HTML reads it) whose
  quoted value starts with a single ``/``, and a CSS attribute selector on one
  of them, exact or prefix (``[href="/pe"]``, ``[href^="/connect"]``), so the
  selector still matches the mounted link;
* a CSS ``url(/...)`` (or ``URL(``), quoted or not;
* a ``fetch('/...')``.

A quoted root followed by ``+`` (``"/" + slug``) becomes ``"/macro/"``, so the
concatenation still yields a path under the prefix.

It applies the URL parser's whitespace rules (WHATWG URL Standard) before it
decides: a quoted value runs to its closing quote, loses every tab and
newline, and has C0 controls and spaces trimmed from both ends (not NUL,
which HTML and CSS read as U+FFFD), except that a literal a script extends
keeps its trailing ones, since the browser trims the joined string. An unquoted ``url()`` ends at whitespace or ``)``. So
``href="/\\t/cdn.example.org"`` (with a tab) is the protocol-relative
``//cdn.example.org`` and is left alone, and ``href="\\x0b/models"`` (with a
vertical tab) is ``/models`` and is mounted.

The check sees only these shapes. A root path written any other way (an
unquoted attribute, a ``srcset``, ``window.location = "/models"``, a
``data-href`` that a script turns into a link, a CSS ``@import "/a.css"``
without ``url()``, a string a script assembles without a leading quoted
``/``) passes it silently, so mount those by hand. Nor does it resolve dot
segments: ``/macro/../models`` counts as mounted, though a browser reads it as
``/models``, and ``"/macro" + slug`` stays as written. Write neither.

``//host`` (protocol-relative), ``/\\host`` (the parser reads a backslash in
an http URL as a slash, so this is protocol-relative too), ``https://...``,
fragments and page-relative paths are left alone, and so is a path that already starts with the base
path, which makes ``mount`` idempotent. The site root ``/`` becomes ``/macro``
(not ``/macro/``): ``trailingSlash`` is false here and on policyengine.org, so
the bare form is the one that does not redirect.

``BASE_PATH`` is what generators and ``mount`` read, not the only place the
prefix lives: the committed pages carry it literally, and so do the
``vercel.json`` twins. Setting it to
``""`` (to serve from a host root, such as a subdomain) makes ``mount`` a
no-op and nothing more; moving the site also means taking the prefix out of
every page and removing the twins, which this script does not do.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# The public path the policyengine.org website proxies to this project.
BASE_PATH = "/macro"

# The attribute names themselves, so ``data-src`` or ``aria-*`` never match,
# while ``xlink:href`` does. ``^=`` covers CSS prefix selectors such as
# ``[href^="/connect"]``, which must test the mounted value; ``$=`` and ``*=``
# match the end or the middle of a path and stay as written.
# A browser trims C0 controls and spaces from both ends of a URL, so a quoted
# value may start with some before its slash. NUL is not among them here: HTML
# and CSS read it as U+FFFD, which the URL parser keeps.
_SPACES = r"[\x01-\x20]*"
# HTML attribute names and CSS function names ignore case; JavaScript's do not.
_ATTRIBUTE = rf"(?<![\w-])(?i:href|src|data|action|poster)\s*\^?=\s*[\"']{_SPACES}"
_CSS_URL = rf"\b(?i:url)\(\s*(?:[\"']{_SPACES})?"
_FETCH = rf"\bfetch\(\s*[\"'`]{_SPACES}"
# Everything up to and including the single leading slash of a root path.
_ROOT_PATH = re.compile(rf"(?:{_ATTRIBUTE}|{_CSS_URL}|{_FETCH})/(?!/)")
_QUOTES = "\"'`"
# A quoted literal that a script extends, from its closing quote: ``"/" + slug``.
_CONCATENATED = re.compile(r"\s*\+")
# What the URL parser does to a value (WHATWG URL Standard): it removes every
# tab and newline, then trims C0 controls and spaces from both ends.
_DROPPED = str.maketrans("", "", "\t\n\r")
_TRIMMED = "".join(chr(code) for code in range(1, 0x21))
# An unquoted CSS url() ends at whitespace or its closing parenthesis.
_UNQUOTED_END = re.compile(r"[\s)]")


def _rest(lead: str, tail: str) -> tuple[str, bool]:
    """The path after the leading slash as the URL parser reads it, and
    whether a script extends the literal it sits in.

    A quoted value runs to its closing quote, so ``href="/macro archive"`` is
    the one path ``/macro%20archive``, outside the base path, while
    ``href="/macro "`` is ``/macro``. An unquoted ``url( /macro )`` ends at the
    space. In ``"/ " + slug`` the space sits inside the joined URL, so it
    stays.
    """
    quote = next((char for char in reversed(lead) if char in _QUOTES), None)
    if quote is None:
        end = _UNQUOTED_END.search(tail)
        return (tail[: end.start()] if end else tail), False
    end = tail.find(quote)
    value = (tail if end == -1 else tail[:end]).translate(_DROPPED)
    extended = end != -1 and bool(_CONCATENATED.match(tail, end + 1))
    return (value if extended else value.rstrip(_TRIMMED)), extended


def _already_mounted(rest: str) -> bool:
    name = BASE_PATH.lstrip("/")
    # A browser reads a backslash in an http URL as a slash.
    return rest == name or (rest.startswith(name) and rest[len(name)] in "/\\?#")


def _mount_match(match: re.Match[str]) -> str:
    lead = match.group(0)[:-1]  # everything before the leading slash
    tail = match.string[match.end():]
    rest, extended = _rest(lead, tail)
    if rest.startswith(("/", "\\")):
        return match.group(0)  # protocol-relative once tabs and newlines go
    if _already_mounted(rest):
        return match.group(0)
    if rest.startswith(("?", "#")) or (not rest and not extended):
        return lead + BASE_PATH
    return lead + BASE_PATH + "/"


def mount(text: str) -> str:
    """``text`` with every root path on this site moved under ``BASE_PATH``."""
    if not BASE_PATH:
        return text
    return _ROOT_PATH.sub(_mount_match, text)


def url(path: str) -> str:
    """One root path, mounted: ``url("/models")`` -> ``"/macro/models"``."""
    return mount(f'href="{path}"')[len('href="'):-1]


# The files a visitor's browser loads from this project. Third-party JavaScript
# under vendor/ is left as shipped; vendor/ CSS (MathJax, fonts) names our own
# font paths, so it is mounted. Tests, tooling and the integration package are
# not served as pages.
_SERVED_SUFFIXES = {".html", ".css", ".svg", ".js"}
_NOT_SERVED_ROOTS = {".github", "tests", "integration", "node_modules"}


def served_files(root: Path = ROOT) -> list[Path]:
    """Every file of a served type that git tracks or would track.

    Read from git, not the filesystem, so a git-ignored virtualenv or build
    directory never enters the check, while a page a generator has just
    created, and nobody has added yet, does.
    """
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root, check=True, capture_output=True, text=True,
    ).stdout.split("\0")
    files = []
    for name in sorted(set(listed)):
        if not name or not (root / name).is_file():
            continue
        path = Path(name)
        if path.suffix not in _SERVED_SUFFIXES or path.parts[0] in _NOT_SERVED_ROOTS:
            continue
        if path.parts[0] == "vendor" and path.suffix == ".js":
            continue
        files.append(root / path)
    return sorted(files)


def unmounted(text: str) -> list[tuple[int, str]]:
    """(line, snippet) for each root path in ``text`` that lacks the prefix."""
    found = []
    for match in _ROOT_PATH.finditer(text):
        if _mount_match(match) == match.group(0):
            continue
        line = text.count("\n", 0, match.start()) + 1
        end = text.find("\n", match.start())
        found.append((line, text[match.start():end if end != -1 else None][:80]))
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="mount the files in place")
    args = parser.parse_args()

    stale: list[tuple[Path, list[tuple[int, str]]]] = []
    for path in served_files():
        source = path.read_text()
        problems = unmounted(source)
        if not problems:
            continue
        stale.append((path, problems))
        if args.write:
            path.write_text(mount(source))

    if args.write:
        print(f"mounted {len(stale)} file(s) under {BASE_PATH or '/'}")
        return 0
    if stale:
        for path, problems in stale:
            for line, snippet in problems[:3]:
                print(f"FAIL {path.relative_to(ROOT)}:{line}: {snippet}", file=sys.stderr)
            if len(problems) > 3:
                print(f"     … and {len(problems) - 3} more in this file", file=sys.stderr)
        print(f"run python3 site_paths.py --write to mount them under {BASE_PATH}", file=sys.stderr)
        return 1
    print(f"OK — every served path is under {BASE_PATH or '/'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
