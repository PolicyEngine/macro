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
in any of the shapes below, that lacks the prefix; ``--write`` fixes, in place,
the ones it can read for certain.

What it rewrites
----------------
Only the shapes the site uses. When the prefix went in (commit 1592fab4, 29
Nov 2026) they held 3,146 root paths: 2,822 in ``href`` and 288 in ``src``
attributes, 6 in ``<object data>``, 29 in CSS ``url()`` and one ``fetch``.

* an ``href``, ``src``, ``data``, ``action`` or ``poster`` attribute, in any
  case, whose quoted value starts with a single ``/``, and a CSS attribute
  selector on one of them, exact or prefix (``[href="/pe"]``,
  ``[href^="/connect"]``), so the selector still matches the mounted link;
* a CSS ``url(/...)``, in any case, quoted or not;
* a ``fetch('/...')``.

A quoted root that a script may extend (``"/" + slug``) becomes ``"/macro/"``, so
the concatenation still yields a path under the prefix. Only what ``_ALONE``
lists may follow the closing quote of one that stands alone; after anything
else, the check assumes a script extends it.

A root path inside the value of another of these shapes (``url(/a)`` in
``href="/x?u=url(/a)"`` or ``href="https://h/x?u=url(/a)"``) is not rewritten, but
the check reads it like any other and fails if it lacks the prefix.

What it refuses to read
-----------------------
Every root path on the site is spelled in ASCII letters, digits and ``-._/`` up
to its ``?`` or ``#``, if any. HTML, CSS, JavaScript and the URL parser all read
such a path the same way. Other spellings they decode in turn, each by its own rules: escapes (``/\\61.svg``),
character references, percent-encoding, tabs and spaces, a backslash read as a
slash, dot segments. Rather than imitate them, the check fails on a path whose
part before ``?`` or ``#`` holds anything but ASCII letters, digits and ``-._~/``, or
a ``.`` or ``..`` segment, and on a ``"/macro"`` that a script may extend, which may
leave the base path. The path runs to its own closing quote, or to the ``)`` of an unquoted
``url(``, so a string or a template that a script breaks off inside it fails
too: ``'<a href="/' + slug + '">'``, ``fetch(`/data/${id}.json`)``. Write
``a.href = "/" + slug`` and ``fetch("/data/" + id + ".json")``. So does one whose
value holds a backslash or ``${`` anywhere, even after its ``?``: either may hide
the quote that really closes it, so ``mount`` edits nothing after it in that
text, as after a value nothing closes. ``mount`` and
``--write`` leave such a path as it is, for a person to spell plainly.

What it cannot see
------------------
Only a value whose first character is ``/``, after whitespace, control
characters or backslashes if any, counts as a root path. One written another
way passes silently, so mount it by hand: an unquoted attribute, a ``srcset``,
``window.location = "/models"``, a ``data-href`` that a script turns into a
link, a CSS ``@import "/a.css"`` without ``url()``, an attribute inside a
script string whose quotes are escaped, a slash that is itself escaped or
encoded (``&#47;models``), a string a script assembles without a leading
quoted ``/``. Nor can it see what a script appends (``"/macro/" + "../models"``), or
what else a path sits in: one inside any other string
(``data-href="/x?u=url(/a)"``), or after an escaped quote or a template in a value
that is not a root path, is rewritten as if it stood alone.

``//host`` (protocol-relative), ``https://...``, fragments and page-relative
paths are left alone, and so is a path that already starts with the base
path, which makes ``mount`` idempotent. The site root ``/`` becomes ``/macro``
(not ``/macro/``): ``trailingSlash`` is false here and on policyengine.org, so
the bare form is the one that does not redirect.

``BASE_PATH`` is what generators and ``mount`` read, not the only place the
prefix lives: the committed pages carry it literally, and so do the
``vercel.json`` twins. Setting it to
``""`` (to serve from a host root, such as a subdomain) makes ``mount`` a
no-op and the check pass, and nothing more; moving the site also means taking
the prefix out of every page and removing the twins, which this script does
not do.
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
# match the end or the middle of a path and stay as written. HTML attribute
# names and CSS function names ignore case; JavaScript's do not.
_ATTRIBUTE = r"(?<![\w-])(?i:href|src|data|action|poster)\s*\^?=\s*[\"']"
_CSS_URL = r"\b(?i:url)\((?:\s*[\"'])?"
_FETCH = r"\bfetch\(\s*[\"'`]"
# Up to and including the single leading slash of a root path. The gap is what
# stands between the opening quote or parenthesis and that slash.
_ROOT_PATH = re.compile(
    rf"(?P<lead>{_ATTRIBUTE}|{_CSS_URL}|{_FETCH})(?P<gap>[\s\x00-\x1f\\]*)/(?!/)"
)
_QUOTES = "\"'`"
_CSS_SPACE = " \t\n\r\f"
# What opens any value of these shapes, whether or not a root path follows.
_LEAD = re.compile(rf"{_ATTRIBUTE}|{_CSS_URL}|{_FETCH}")
# What follows a string literal that stands alone, from just after its closing
# quote: ASCII space and /* */ comments of plain words, then the end of the text,
# of the expression, the tag or the script, another quote, or a name (the next
# attribute or statement). Anything else may extend the literal: ``+``, ``.``, ``[``,
# ``${``, ``<!--``, U+FEFF, or a // comment, whose newline a javascript: URL drops.
_ALONE = re.compile(
    r"(?:[ \t\n\r\f]|/\*[A-Za-z0-9 .,:;_-]*\*/)*"
    r"(?:\Z|[>,;:)\]}\"'`A-Za-z_]|/>|</)"
)
_PLAIN = re.compile(r"[A-Za-z0-9._~/-]*")
_PLAIN_LEAD = re.compile(r"[ -~\t\n\r\f]*")
_DOT_SEGMENT = re.compile(r"(?:^|/)\.{1,2}(?:/|$)")


def _value(text: str, lead: str, start: int) -> str | None:
    """The value ``lead`` opens, from ``start`` to its closing quote or parenthesis.

    None where its end cannot be told: nothing closes it, or a backslash or a
    ``${`` in it may hide the quote that does.
    """
    end = text.find(lead[-1] if lead[-1] in _QUOTES else ")", start)
    value = text[start:end]
    return None if end == -1 or "\\" in value or "${" in value else value


def _mounted(match: re.Match[str]) -> str | None:
    """What ``match`` becomes, or None where the path is not spelled plainly."""
    text, lead, gap, start = match.string, match["lead"], match["gap"], match.end()
    quoted = lead[-1] in _QUOTES
    value = _value(text, lead, start)
    if value is None:
        return None
    end = start + len(value)
    if not quoted:
        value, gap = value.rstrip(_CSS_SPACE), gap.strip(_CSS_SPACE)
    path = re.split(r"[?#]", value, maxsplit=1)[0]
    if gap or not _PLAIN_LEAD.fullmatch(lead) or not _PLAIN.fullmatch(path) or _DOT_SEGMENT.search(path):
        return None
    extended = quoted and _ALONE.match(text, end + 1) is None
    name = BASE_PATH.lstrip("/")
    if value == name and extended:
        return None  # "/macro" + slug
    if path == name or path.startswith(name + "/"):
        return match.group(0)
    prefix = lead + match["gap"] + BASE_PATH
    return prefix if not path and (value or not extended) else prefix + "/"


def mount(text: str) -> str:
    """``text`` with every root path on this site moved under ``BASE_PATH``.

    It edits nothing inside the value of another of these shapes, nor anything
    after a root path whose end cannot be told. ``unmounted`` reads them all.
    """
    if not BASE_PATH:
        return text
    out, done, upto = [], 0, 0
    for lead in _LEAD.finditer(text):
        match = _ROOT_PATH.match(text, lead.start())
        mounted = _mounted(match) if match else None
        if mounted is not None and lead.start() >= upto:
            out += [text[done:match.start()], mounted]
            done = match.end()
        value = _value(text, lead[0], lead.end())
        if value is not None:
            upto = max(upto, lead.end() + len(value))
        elif match:
            break
    return "".join(out) + text[done:]


def url(path: str) -> str:
    """One root path, mounted: ``url("/models")`` -> ``"/macro/models"``."""
    mounted = mount(f'href="{path}"')
    if '"' in path or unmounted(mounted):
        raise ValueError(f"{path!r} is not spelled plainly, so it cannot be mounted")
    return mounted[len('href="'):-1]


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
    """(line, snippet) for each root path in ``text`` that lacks the prefix, or
    that is not spelled plainly enough to tell."""
    if not BASE_PATH:
        return []
    found = []
    for match in _ROOT_PATH.finditer(text):
        if _mounted(match) == match.group(0):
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
    written = 0
    for path in served_files():
        source = path.read_text()
        if args.write and mount(source) != source:
            source = mount(source)
            path.write_text(source)
            written += 1
        problems = unmounted(source)
        if problems:
            stale.append((path, problems))

    if args.write:
        print(f"mounted {written} file(s) under {BASE_PATH or '/'}")
    if stale:
        for path, problems in stale:
            for line, snippet in problems[:3]:
                print(f"FAIL {path.relative_to(ROOT)}:{line}: {snippet}", file=sys.stderr)
            if len(problems) > 3:
                print(f"     … and {len(problems) - 3} more in this file", file=sys.stderr)
        if not args.write:
            print(f"run python3 site_paths.py --write to mount them under {BASE_PATH}", file=sys.stderr)
        print(
            "--write leaves a path alone if it holds anything but ASCII letters, digits and -._~/"
            " before its ? or #, or a dot segment, a backslash or ${, if a script may extend it, if it"
            " sits inside another value, or if it follows one whose end cannot be told: spell the first"
            " one listed plainly, then run it again",
            file=sys.stderr,
        )
        return 1
    if not args.write:
        print(f"OK — every served path is under {BASE_PATH or '/'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
