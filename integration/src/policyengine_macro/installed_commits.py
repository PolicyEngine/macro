"""Which commit of a model package is installed, read from files on disk.

No model is imported and no process is started, so the hosted web process can
answer without holding up its event loop. The pins and the SOURCE_REVISION
variables are never read here: they say what should be installed, and this says
what is. Anything that cannot be read is reported as "unknown".
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from importlib import metadata
from pathlib import Path
from urllib.parse import unquote, urlsplit

UNKNOWN = "unknown"
PACKAGES = {
    "obr-macro": "obr-macro-model",
    "boe-svar": "boe_var",
    "frb-us": "frbus",
    "us-hank": "us-hank-model",
}
NOTE = (
    "The commit that was checked out or downloaded when the package was "
    "installed. It does not detect files edited afterwards."
)
# pip records no commit for an archive, only the URL it was given.
ARCHIVE_NOTE = " Here it is the commit named in the archive URL that pip was given."
_COMMIT = re.compile(r"[0-9a-f]{40}")
_ARCHIVE = re.compile(r"/archive/([0-9a-f]{40})\.(?:tar\.gz|zip)$")


def _read(package: str) -> tuple[str, str]:
    """(commit, how it was found)."""
    direct_url = json.loads(metadata.distribution(package).read_text("direct_url.json"))
    if "vcs_info" in direct_url:
        found, how = direct_url["vcs_info"]["commit_id"], "commit_id in direct_url.json"
    elif "archive_info" in direct_url:
        match = _ARCHIVE.search(urlsplit(direct_url["url"]).path)
        found, how = match[1] if match else "", "archive URL in direct_url.json"
    else:
        # An editable install from a checkout, as on the hosted image. HEAD
        # holds the commit itself only while the checkout is detached.
        folder = Path(unquote(urlsplit(direct_url["url"]).path))
        found, how = (folder / ".git" / "HEAD").read_text().strip(), "HEAD of the git checkout"
    if not _COMMIT.fullmatch(found):
        raise ValueError("no full commit id")
    return found, how


@lru_cache(maxsize=None)
def _cached(package: str) -> tuple[str, str]:
    try:
        return _read(package)
    except Exception:  # noqa: BLE001 - any unreadable record is "unknown"
        return UNKNOWN, "not found"


def installed_commit(model_id: str) -> dict | None:
    """The record for one model, or None for a model not installed by commit."""
    package = PACKAGES.get(model_id)
    if package is None:
        return None
    commit, how = _cached(package)
    return {"package": package, "commit": commit, "found_by": how,
            "note": NOTE + (ARCHIVE_NOTE if how.startswith("archive") else "")}
