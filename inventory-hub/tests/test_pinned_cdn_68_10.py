"""Group 68.10 (Derek, 2026-12-08, Call 3 (a)): every library FCC's pages load from a CDN is pinned
to one exact version.

SweetAlert2 was loaded as `sweetalert2@11`, "the newest 11.x": a new release could change how
Force Location's box or the other Swal prompts handle Escape or Tab one morning, with no change in
FCC, and the tests that passed the day before had run against the older copy. Pinned, an update is
a deliberate step with its own test run (the load-order canary's CDN_GLOBALS is read again from the
new bundle then). Bootstrap, Bootstrap Icons and qrcodejs were pinned already.

Offline: reads the templates, sends nothing.
"""
import os
import re

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TEMPLATES = os.path.join(HUB, "templates")

# A script or stylesheet tag that loads from another site.
_OUTSIDE = re.compile(r"""<(script|link)\b[^>]*?\b(src|href)\s*=\s*["'](https?://[^"']+)["']""",
                      re.IGNORECASE)
# An exact version in the URL: npm's name@1.2.3 (jsDelivr) or a /1.2.3/ folder (cdnjs).
_EXACT = re.compile(r"(@\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.]+)?(?:/|$))|(/\d+\.\d+\.\d+/)")


def _outside_urls():
    found = []
    for folder, _dirs, files in os.walk(TEMPLATES):
        for name in files:
            if not name.endswith(".html"):
                continue
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            for m in _OUTSIDE.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                found.append((os.path.relpath(path, HUB).replace("\\", "/"), line, m.group(3)))
    return found


def test_the_templates_load_outside_libraries():
    """The check below reads something: today the dashboard loads five outside files."""
    urls = [url for _path, _line, url in _outside_urls()]
    assert len(urls) >= 5, urls
    assert any("sweetalert2" in url for url in urls), urls


def test_every_outside_library_is_pinned_to_an_exact_version():
    loose = [f"{path}:{line}: {url}" for path, line, url in _outside_urls() if not _EXACT.search(url)]
    assert not loose, (
        "These pages load a library from a CDN without an exact version, so a new release reaches "
        "FCC unasked: pin each one to the version (and file) it serves now, and read its globals "
        "again in tests/test_load_order_canary_js.py's CDN_GLOBALS:\n  " + "\n  ".join(loose))


def test_sweetalert2_is_the_file_its_old_url_served():
    """The pin names the file `sweetalert2@11` served (jsDelivr's entry for the package), so the
    page loads exactly the bytes it loaded before the pin."""
    swal = [url for _path, _line, url in _outside_urls() if "sweetalert2" in url]
    assert len(swal) == 1, swal
    assert re.fullmatch(r"https://cdn\.jsdelivr\.net/npm/sweetalert2@\d+\.\d+\.\d+/dist/sweetalert2\.all\.min\.js",
                        swal[0]), swal[0]
