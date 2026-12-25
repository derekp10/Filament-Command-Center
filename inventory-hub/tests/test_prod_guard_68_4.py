"""Group 68.4: one prod guard.

What prod is lives in inventory-hub/prod_guard.py: prod Spoolman (port 7912 on any host name),
prod FCC (port 8000 on any spelling of prod's host) and prod's share folders. Four consumers ask it,
each keeping its own names as wrappers: utilities/project_config.py (the by-hand scripts),
setup-and-rebuild/reset_dev.py, setup-and-rebuild/refresh_dev_from_prod.py and tests/conftest.py.
They used to hold four copies of the rule, which had drifted (conftest read an unreadable port as
not prod; nothing knew prod FCC; nothing in the harness checked INVENTORY_HUB_URL or the Spoolman
config.json names).

Offline: every address here is only parsed, never asked; every path is only read as text (a UNC
path is never resolved); no request is ever sent (urlopen and requests are tripwires where a module
could send one).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import subprocess
import sys
import types

import pytest

import conftest

HUB = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO = os.path.dirname(HUB)
PROD_GUARD = os.path.join(REPO, "inventory-hub", "prod_guard.py")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def guard():
    assert os.path.exists(PROD_GUARD), "inventory-hub has no prod_guard.py"
    return _load("prod_guard_under_test", PROD_GUARD)


@pytest.fixture
def consumers(monkeypatch, tmp_path):
    """The four consumers, each loaded by its path (reset_dev and the refresh read their env at
    import), with every way out a tripwire."""
    monkeypatch.delenv("DEV_SPOOLMAN_URL", raising=False)
    for name in ("FCC_REFRESH_PROD_SPOOLMAN_URL", "FCC_REFRESH_DEV_FCC_URL", "FCC_REFRESH_STAGE_DIR"):
        monkeypatch.delenv(name, raising=False)

    def tripwire(*args, **kwargs):
        raise AssertionError("a prod-guard test sent a real request")

    import requests
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", tripwire)
    for verb in ("get", "post", "patch", "put", "delete", "request"):
        monkeypatch.setattr(requests, verb, tripwire)
    pc = _load("project_config_68_4", os.path.join(REPO, "utilities", "project_config.py"))
    reset_dev = _load("reset_dev_68_4", os.path.join(REPO, "setup-and-rebuild", "reset_dev.py"))
    refresh = _load("refresh_68_4", os.path.join(REPO, "setup-and-rebuild", "refresh_dev_from_prod.py"))
    monkeypatch.setattr(refresh, "STAGE_DIR", str(tmp_path / "stage"))
    monkeypatch.setattr(refresh, "DEV_DATA_DIR", str(tmp_path / "data"))
    return types.SimpleNamespace(pc=pc, reset_dev=reset_dev, refresh=refresh)


# --- one table of spellings ------------------------------------------------------------------------

PROD_SPOOLMAN = [
    "http://192.168.1.29:7912",
    "http://192.168.1.29:07912",                 # the port, zero-padded
    "http://TRUENAS:7912",
    "http://truenas.local.:7912",                # a trailing dot
    "http://[::ffff:192.168.1.29]:7912",         # IPv4-mapped IPv6
    "http://truenas.lan:7912",                   # another name for the NAS: the port decides
    "http://192.168.1.29:7912/api/v1/spool/1",   # with a path
    " http://192.168.1.29:7912 ",                # spaces around it
    "HTTP://[::1]:7912",                         # any host on prod's port
    "192.168.1.29:7912",                         # no scheme
    "http://192.168.1.29:79x2",                  # a port that can't be read
    # A '%' escape in the host or port: Python's urllib.request decodes the host before it connects,
    # so it sends the first of these to 192.168.1.29:7912, where urlsplit read host
    # '192.168.1.29%3a7912' on port 80: not prod (the check of the end check's fixes, M1; the dev
    # refresh's http() uses urllib). The guard can't read such an address, so it is prod's.
    "http://192.168.1.29%3A7912",
    "http://192.168.1.29%3a07912/api/v1/spool/123",
    "http://truenas%3A7912",
    "http://%31%39%32.168.1.29%3A7912",
    "<http://192.168.1.29:7912>",                # urllib unwraps these two (M1's fuzz)
    "<URL:http://192.168.1.29:7912>",
    # A backslash ends the host for requests and for a browser alike: the request goes to
    # 192.168.1.29:7912, which urlsplit alone read as 127.0.0.1:7913 (Group 68's review, A2).
    "http://192.168.1.29:7912\\@127.0.0.1:7913",
    "http://192.168.1.29:7912\\@127.0.0.1:7913/..",   # urllib3 drops the '/..': a clean request to prod
    "http:\\\\192.168.1.29:7912",                     # backslashes after the scheme
    # A browser skips any run of '/' and '\' after http: or https: (WHATWG's URL parsing), so each of
    # these is 192.168.1.29:7912 to it. Read with every backslash made a slash first, the run of one,
    # three or a mix held no '//', and the guard read host 'http' or '', port 80: not prod (the check
    # of Group 68's review fixes, H3; requests refuses them all, InvalidURL).
    "http:\\192.168.1.29:7912",                       # one backslash
    "http:\\\\\\192.168.1.29:7912",                   # three
    "http:\\/\\192.168.1.29:7912",                    # a mix
    "http:/192.168.1.29:7912",                        # one slash
    "http:///192.168.1.29:7912",                      # three slashes
    "http:192.168.1.29:7912",                         # none
    "HTTPS:\\192.168.1.29:7912",
    "http:\\192.168.1.29:7912\\api",
    # Written without a scheme: read as http. A backslash at its end made a '//' that the guard took
    # for the scheme's, and it read host '', no port: not prod.
    "192.168.1.29:7912\\\\",
    "192.168.1.29:7912\\/x",
    "//192.168.1.29:7912",                            # with no scheme, as a page's link reads it
    "\\\\192.168.1.29:7912",
    "///192.168.1.29:7912",
    # A tab, CR or LF anywhere is dropped before anything else is read, as a browser and urlsplit
    # drop it. Read after the slash rewrite, it left a second '//' behind the scheme's, and the
    # guard read host '' or 'http': not prod (the end check of Group 68, A2; requests refuses each).
    "http:\t//192.168.1.29:7912",
    "http:\n//192.168.1.29:7912",
    "https:\r\n//192.168.1.29:7912",
    "ht\ttp://192.168.1.29:7912",
    "http:\t\\192.168.1.29:7912",
    "http://192.168.1.29:79\t12",
]
NOT_PROD_SPOOLMAN = [
    "http://192.168.1.29:7913",                  # dev Spoolman
    "http://192.168.1.29:07913",
    "http://localhost:7913",
    "http://192.168.1.29",                       # port 80
    "http://localhost:8000",
    "http:\t//192.168.1.29:7913",                # a tab after dev's scheme (A2)
]
PROD_FCC = [
    "http://192.168.1.29:8000",
    "http://192.168.1.29:08000",
    "http://TRUENAS:8000",
    "http://truenas.local.:8000",
    "http://TrueNAS.Local:8000/",
    "http://[::ffff:192.168.1.29]:8000",
    "http://[::ffff:c0a8:11d]:8000",             # the same address, written in hex
    "http://3232235805:8000",                    # the same address, as one number
    "http://0xC0A8011D:8000",
    "http://192.168.1.29:80x0",                  # a port that can't be read
    "http://192.168.1.29%3A8000",                # a '%' escape urllib decodes (M1)
    "http://192.168.1.29:8000\\@localhost:8000/..",   # a backslash ends the host (A2)
    "http:\\192.168.1.29:8000",                       # one backslash after the scheme (H3)
    "http:/TRUENAS:8000",
    "http:\t//192.168.1.29:8000",                     # a tab after the scheme (A2)
    "h\nttp://192.168.1.29:8000",
]
NOT_PROD_FCC = [
    "http://localhost:8000",                     # dev FCC
    "http://127.0.0.1:8000",
    "http://[::1]:8000",
    "http://192.168.1.29:7913",
    "http://192.168.1.30:8000",
]
# The share's spellings tests/test_reset_dev.py already pins for the refresh.
PROD_SHARE = [
    r"\\TRUENAS\App_Data\Spoolman\SPOOLMAN_DIR_DATA\spoolman.db",
    r"\\truenas\app_data\spoolman\spoolman_dir_data\spoolman.db",
    "//TRUENAS/App_Data/Spoolman/SPOOLMAN_DIR_DATA/spoolman.db",
    r"\\192.168.1.29\App_Data\InventoryHub\inventory-hub\data\locations.json",
    r"\\ANOTHER-NAME\App_Data\InventoryHub\x.json",
    r"\\?\UNC\TRUENAS\App_Data\Spoolman\SPOOLMAN_DIR_DATA\spoolman.db",
    "//?/UNC/TRUENAS/App_Data/Spoolman/SPOOLMAN_DIR_DATA/spoolman.db",
    r"\\.\UNC\TRUENAS\App_Data\InventoryHub\inventory-hub\data\locations.json",
    r"\??\UNC\TRUENAS\App_Data\Spoolman\SPOOLMAN_DIR_DATA\spoolman.db",
    r"\\?\GLOBALROOT\Device\Mup\TRUENAS\App_Data\Spoolman\SPOOLMAN_DIR_DATA\spoolman.db",
    r"\\TRUENAS\App_Data\Spoolman.\SPOOLMAN_DIR_DATA\spoolman.db",
    r"\\TRUENAS.\App_Data \Spoolman. \SPOOLMAN_DIR_DATA\spoolman.db",
    r"\\?\UNC\ANOTHER-NAME\App_Data\InventoryHub\x.json",
]
NOT_PROD_SHARE = [
    r"\\TRUENAS\App_Data\Spoolman_Dev\spoolman.db",          # only shares a prefix with prod's
    r"\\TRUENAS\App_Data\InventoryHub-old\x.json",
    r"C:\Users\someone\FCC\data\locations.json",
]


@pytest.mark.parametrize("url", PROD_SPOOLMAN)
def test_every_spelling_of_prod_spoolman_is_prod(guard, url):
    assert guard.names_prod_spoolman(url), url


@pytest.mark.parametrize("url", NOT_PROD_SPOOLMAN)
def test_dev_and_other_addresses_are_not_prod_spoolman(guard, url):
    assert guard.names_prod_spoolman(url) is None, url


def test_prod_spoolman_says_why(guard):
    assert guard.names_prod_spoolman("http://truenas.lan:07912") == "port 7912 is prod Spoolman's, on any host name"
    assert guard.names_prod_spoolman("http://192.168.1.29:79x2") == "its port can't be read"
    pct = "its host or port holds a %-escape, which Python's urllib decodes"
    assert guard.names_prod_spoolman("http://192.168.1.29%3A7912") == pct
    assert guard.names_prod_fcc("http://192.168.1.29%3A8000") == pct
    assert guard.unreadable_why("http://192.168.1.29:7913") is None
    # A '%' in the login part never reaches the host: urllib can't connect with a login there at all.
    assert guard.names_prod_spoolman("http://someone%40x:pw@192.168.1.29:7913") is None
    assert guard.names_this_pc("http://localhost%3A8000") is False
    # an address a caller adds (the refresh's FCC_REFRESH_PROD_SPOOLMAN_URL) is prod's, and so is its port
    assert guard.names_prod_spoolman("http://10.0.0.99:7999", also=("http://10.0.0.99:7999",))
    assert guard.names_prod_spoolman("http://elsewhere:7999", also=("http://10.0.0.99:7999",))
    assert guard.names_prod_spoolman("http://elsewhere:7999") is None


@pytest.mark.parametrize("url", PROD_FCC)
def test_every_spelling_of_prod_fcc_is_prod(guard, url):
    assert guard.names_prod_fcc(url), url


@pytest.mark.parametrize("url", NOT_PROD_FCC)
def test_dev_fcc_is_not_prod_fcc(guard, url):
    assert guard.names_prod_fcc(url) is None, url


@pytest.mark.parametrize("path", PROD_SHARE)
def test_every_spelling_of_prods_share_is_prod(guard, path):
    assert guard.is_prod_share_path(path), path


@pytest.mark.parametrize("path", NOT_PROD_SHARE)
def test_a_folder_that_only_shares_a_prefix_is_not_prods_share(guard, path):
    assert not guard.is_prod_share_path(path), path


def test_a_callers_own_folder_is_prods_share_in_any_spelling(guard):
    also = (r"\\NAS2\Data\FCC",)
    for path in (r"\\NAS2\Data\FCC\locations.json", "//nas2/data/fcc/sub/x.json", r"\\?\UNC\NAS2\Data\FCC.\x.json"):
        assert guard.is_prod_share_path(path, also=also), path
    assert not guard.is_prod_share_path(r"\\NAS2\Data\FCC-old\x.json", also=also)
    assert not guard.is_prod_share_path(r"\\NAS2\Data\FCC\locations.json")


def test_a_device_path_it_cant_read_counts_as_prod(guard):
    assert guard.is_prod_share_path(r"\\?\Volume{12345678-1234-1234-1234-123456789abc}\x.db")


def test_this_pc_is_loopback_only(guard):
    for url in ("http://localhost:8000", "http://LOCALHOST.:8000", "http://127.0.0.1:8123", "http://[::1]:8000",
                "http://127.0.0.2:8000", "http://[::ffff:127.0.0.1]:8000",
                "http:\\localhost:8000"):                    # a browser's localhost too (H3)
        assert guard.names_this_pc(url), url
    for url in ("http://192.168.1.29:8000", "http://truenas.lan:8000", "http://localhost.example:8000",
                "http://192.168.1.50:8000", "http://localhost:80x0",
                "http://192.168.1.29:8000\\@localhost:8000/..",     # a backslash ends the host (A2)
                "http:\\192.168.1.29:8000", "http:/192.168.1.29:8000"):   # prod's, to a browser (H3)
        assert not guard.names_this_pc(url), url


def test_prod_guard_imports_nothing_but_the_standard_library(guard):
    """It is loaded by path from scripts, dev tools and the test harness alike: nothing of FCC's
    (or a third-party package) may come in with it."""
    tree = ast.parse(open(PROD_GUARD, encoding="utf-8").read())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    assert names <= {"__future__", "ipaddress", "ntpath", "os", "re", "socket", "urllib"}, names


# --- the four consumers answer the same table -------------------------------------------------------

@pytest.mark.parametrize("url", PROD_SPOOLMAN + NOT_PROD_SPOOLMAN)
def test_each_consumer_answers_the_same_table(consumers, url):
    """Before 68.4 they disagreed: conftest read an unreadable port as not prod, and none of the
    copies read an address written without a scheme."""
    want = url in PROD_SPOOLMAN
    got = {
        "project_config.prod_spoolman_refusal": bool(consumers.pc.prod_spoolman_refusal(url)),
        "reset_dev.prod_refusal": bool(consumers.reset_dev.prod_refusal(url)),
        "refresh.dev_spoolman_refusal": bool(consumers.refresh.dev_spoolman_refusal(url)),
        "conftest.names_prod_spoolman": conftest.names_prod_spoolman(url),
    }
    assert set(got.values()) == {want}, (url, want, got)


@pytest.mark.parametrize("path", PROD_SHARE + NOT_PROD_SHARE)
def test_the_refresh_still_reads_the_share_as_it_did(consumers, path):
    """The path canon moved from the refresh to prod_guard unchanged, so this passes on the code
    before the move too: it pins that the refresh's reading didn't change."""
    assert consumers.refresh.is_prod_path(path) == (path in PROD_SHARE), path


def test_every_consumer_asks_the_one_prod_guard(consumers):
    import config_loader
    for name, mod in (("project_config", consumers.pc), ("reset_dev", consumers.reset_dev),
                      ("refresh", consumers.refresh), ("conftest", conftest),
                      ("config_loader", config_loader)):
        pg = getattr(mod, "prod_guard", None)
        assert pg is not None, "%s has no prod_guard" % name
        assert os.path.normcase(os.path.abspath(pg.__file__)) == os.path.normcase(PROD_GUARD), name


def test_the_refresh_refuses_a_dev_fcc_address_that_is_prods(consumers, capsys):
    refresh = consumers.refresh
    refresh.DEV_FCC_URL = "http://TRUENAS:8000"
    assert refresh.main(["checklist"]) == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "FCC_REFRESH_DEV_FCC_URL" in out and "prod FCC" in out, out
    with pytest.raises(refresh.Refused, match="prod FCC"):
        refresh.http("GET", "http://192.168.1.29:8000/api/locations")


@pytest.mark.parametrize("url", ["http://192.168.1.50:8000", "http://localhost.example:8000",
                                 "http://10.0.0.5:8080", "http://nas2.lan:8001"])
def test_the_refresh_refuses_a_dev_fcc_address_that_isnt_this_pc(consumers, monkeypatch, capsys, url):
    """Group 68's review (the critic): dev FCC runs in Docker on this PC, and the suite refuses an
    INVENTORY_HUB_URL whose host isn't this PC, but the refresh asked only whether the address was
    one of prod's spellings, so a host it doesn't list (another name or address of the NAS) passed,
    and its GETs went there. RED on 71d2e0f7."""
    refresh = consumers.refresh
    monkeypatch.setitem(refresh.PHASES, "checklist", lambda args: 0)
    refresh.DEV_FCC_URL = url
    assert refresh.main(["checklist"]) == 2
    out = capsys.readouterr().out
    assert ("REFUSED: FCC_REFRESH_DEV_FCC_URL (%s) can't be dev FCC: its host isn't this PC" % url) in out, out
    with pytest.raises(refresh.Refused, match="isn't this PC"):
        refresh.http("GET", url + "/api/locations")


@pytest.mark.parametrize("url", ["http://localhost:8000", "http://127.0.0.1:8000", "http://[::1]:8000"])
def test_the_refresh_takes_a_dev_fcc_address_on_this_pc(consumers, monkeypatch, capsys, url):
    """Passes on 71d2e0f7 by design: dev FCC's own address still works. (A dry-run checklist uses no
    stage folder, and the fixture's is in the temp folder, which main() refuses.)"""
    refresh = consumers.refresh
    monkeypatch.setitem(refresh.PHASES, "checklist", lambda args: 0)
    monkeypatch.setattr(refresh, "STAGE_DIR", None)
    refresh.DEV_FCC_URL = url
    assert refresh.main(["checklist"]) == 0, capsys.readouterr().out


def test_dev_spoolman_url_reads_the_environment_first(consumers, monkeypatch, tmp_path):
    pc = consumers.pc
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"server_ip": "10.1.2.3", "spoolman_port": 7913}), encoding="utf-8")
    assert pc.dev_spoolman_url(str(cfg)) == "http://10.1.2.3:7913"
    monkeypatch.setenv("DEV_SPOOLMAN_URL", "http://10.9.9.9:7913/")
    assert pc.dev_spoolman_url(str(cfg)) == "http://10.9.9.9:7913"
    monkeypatch.setenv("DEV_SPOOLMAN_URL", "  ")
    assert pc.dev_spoolman_url(str(cfg)) == "http://10.1.2.3:7913", "a blank variable is no address"
    monkeypatch.delenv("DEV_SPOOLMAN_URL")
    assert pc.dev_spoolman_url(str(tmp_path / "missing.json")) == pc.DEV_SPOOLMAN_DEFAULT


# --- the test harness's refusals -------------------------------------------------------------------

@pytest.mark.parametrize("url", PROD_FCC + ["http://truenas.lan:8000", "http://192.168.1.50:8000",
                                            "http://localhost.example:8000"])
def test_the_suite_refuses_an_fcc_that_is_prods_or_not_this_pc(url):
    assert conftest.inventory_hub_url_refusal(url), url


@pytest.mark.parametrize("url", ["http://localhost:8000", "http://127.0.0.1:8000", "http://[::1]:8000",
                                 "http://localhost:9999", "http://127.0.0.1:18000/"])
def test_the_suite_drives_an_fcc_on_this_pc(url):
    assert conftest.inventory_hub_url_refusal(url) is None, url


def _fake_config(offline):
    return types.SimpleNamespace(getoption=lambda name, default=None: offline if name == "--offline" else default)


@pytest.fixture
def config_file(monkeypatch, tmp_path):
    """config_loader.get_config_path() answering a temp file; `write(obj)` fills it, `raw(text)`
    writes text as it is."""
    import config_loader
    path = tmp_path / "config.json"
    monkeypatch.setattr(config_loader, "get_config_path", lambda: (str(path), "PROD"))
    monkeypatch.delenv("INVENTORY_HUB_URL", raising=False)
    monkeypatch.delenv("FCC_OFFLINE", raising=False)
    monkeypatch.delenv("RESET_DEV_BEFORE_SWEEP", raising=False)
    monkeypatch.delenv("RESET_DEV_PRUNE", raising=False)
    return types.SimpleNamespace(
        path=path,
        write=lambda obj: path.write_text(json.dumps(obj), encoding="utf-8"),
        raw=lambda text: path.write_text(text, encoding="utf-8"),
    )


def test_a_config_naming_prod_spoolman_is_refused_outside_offline_only(config_file):
    config_file.write({"server_ip": "192.168.1.29", "spoolman_port": 7912})
    why = conftest.config_spoolman_refusal()
    assert why and "7912" in why and str(config_file.path) in why, why
    with pytest.raises(pytest.UsageError, match="host code under test"):
        conftest.pytest_configure(_fake_config(offline=False))
    conftest.pytest_configure(_fake_config(offline=True))     # --offline: its socket guard blocks 7912


def test_a_missing_config_is_refused_outside_offline_only(config_file):
    """No config.json: FCC's host code runs on its defaults, 127.0.0.1 and port 7912 (prod's)."""
    assert not config_file.path.exists()
    why = conftest.config_spoolman_refusal()
    assert why and "there is no" in why and "7912" in why, why
    with pytest.raises(pytest.UsageError):
        conftest.pytest_configure(_fake_config(offline=False))
    conftest.pytest_configure(_fake_config(offline=True))


def test_a_config_naming_dev_spoolman_passes(config_file):
    config_file.write({"server_ip": "192.168.1.29", "spoolman_port": 7913})
    assert conftest.config_spoolman_refusal() is None
    conftest.pytest_configure(_fake_config(offline=False))


def test_an_unreadable_config_is_read_as_fcc_would_read_it(config_file, tmp_path):
    """load_config() falls back to the rolling backup, then to its defaults (prod's port)."""
    config_file.raw("{ half written")
    assert conftest.config_spoolman_refusal(), "no backup: the defaults, port 7912"
    (tmp_path / "config.json.bak").write_text(json.dumps({"server_ip": "192.168.1.29", "spoolman_port": 7913}),
                                              encoding="utf-8")
    assert conftest.config_spoolman_refusal() is None, "the backup names dev"


def test_reading_the_config_writes_nothing(config_file, tmp_path):
    """It reads the file with json.load, never load_config(), which writes .config_mtime."""
    config_file.write({"server_ip": "192.168.1.29", "spoolman_port": 7913})
    import config_loader
    before = set(os.listdir(tmp_path)), set(os.listdir(config_loader.BASE_DIR))
    conftest.config_spoolman_refusal()
    assert (set(os.listdir(tmp_path)), set(os.listdir(config_loader.BASE_DIR))) == before


def test_a_prod_fcc_address_stops_the_run_before_collection(tmp_path):
    """A real pytest, --co --offline (so nothing runs either way), with INVENTORY_HUB_URL naming
    prod FCC: the refusal comes in pytest_configure, before any test module is collected (two
    tests read the variable themselves)."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("FCC_", "RESET_DEV", "PYTEST_", "RUN_INTEGRATION", "INVENTORY_HUB_URL",
                                "DEV_SPOOLMAN_URL"))}
    env["INVENTORY_HUB_URL"] = "http://TRUENAS:8000"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--co", "-q", "-p", "no:cacheprovider", "--offline",
         os.path.join("tests", "test_offline_mode.py")],
        cwd=HUB, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    out = proc.stdout + proc.stderr
    assert proc.returncode == pytest.ExitCode.USAGE_ERROR, f"exit status {proc.returncode}:\n{out[-3000:]}"
    assert "INVENTORY_HUB_URL" in out and "prod FCC" in out and "http://TRUENAS:8000" in out, out[-3000:]
    assert "test_offline_mode.py::" not in out, "it collected: the refusal came too late"


# --- dev's FCC refuses prod's Spoolman ----------------------------------------------------------------
# Dev's FCC (FCC_DEV set) reads the repo-root config.json. A copy of prod's config over it, or prod's
# port typed into Settings, would point it at prod's Spoolman. With FCC_DEV set it doesn't start,
# refuses every Spoolman address while its config names prod, and won't save prod's address. Prod's
# FCC never sets FCC_DEV, so it keeps using its own Spoolman.

@pytest.fixture
def fcc(config_file, monkeypatch, tmp_path):
    """config_loader on a temp config (config_file's), its .config_mtime in the temp folder, the
    refusal's once-a-minute memory cleared, the Activity Log captured and every request a tripwire."""
    import config_loader
    import requests
    import state
    monkeypatch.setattr(config_loader, "BASE_DIR", str(tmp_path))
    # raising=False: the two tests that pin prod's FCC as it was pass on the code before 68.4 too.
    monkeypatch.setattr(config_loader, "_DEV_REFUSAL_SAID", {}, raising=False)
    monkeypatch.delenv("FCC_DEV", raising=False)
    lines = []
    monkeypatch.setattr(state, "add_log_entry",
                        lambda msg, category="INFO", color_hex=None, meta=None: lines.append((category, msg)))

    def tripwire(*args, **kwargs):
        raise AssertionError("a dev-refusal test sent a real request")

    for verb in ("get", "post", "put", "patch", "delete", "request"):
        monkeypatch.setattr(requests, verb, tripwire)
    return types.SimpleNamespace(cl=config_loader, file=config_file, lines=lines)


@pytest.mark.parametrize("value, on", [("1", True), ("true", True), (" YES ", True), ("on", True),
                                       ("", False), ("0", False), ("false", False), ("no", False)])
def test_dev_mode_reads_fcc_dev_as_app_does(fcc, monkeypatch, value, on):
    monkeypatch.setenv("FCC_DEV", value)
    assert fcc.cl.dev_mode() is on


@pytest.mark.parametrize("host, port", [("192.168.1.29", 7912), ("TRUENAS", 7912),
                                        ("truenas.lan", "07912"), ("192.168.1.29", "79x2")])
def test_dev_fcc_wont_start_against_prods_spoolman(fcc, monkeypatch, capsys, host, port):
    monkeypatch.setenv("FCC_DEV", "1")
    fcc.file.write({"server_ip": host, "spoolman_port": port})
    with pytest.raises(SystemExit) as stopped:
        fcc.cl.refuse_dev_start()
    assert stopped.value.code == 2
    err = capsys.readouterr().err
    assert "FCC didn't start" in err and "server_ip and spoolman_port" in err, err


def test_a_missing_config_means_prods_port_so_dev_fcc_wont_start(fcc, monkeypatch):
    """No config.json: FCC's defaults are 127.0.0.1:7912, prod Spoolman's port."""
    monkeypatch.setenv("FCC_DEV", "1")
    assert not fcc.file.path.exists()
    with pytest.raises(SystemExit) as stopped:
        fcc.cl.refuse_dev_start()
    assert stopped.value.code == 2


def test_dev_fcc_starts_against_dev_spoolman(fcc, monkeypatch):
    monkeypatch.setenv("FCC_DEV", "1")
    fcc.file.write({"server_ip": "192.168.1.29", "spoolman_port": 7913})
    assert fcc.cl.refuse_dev_start() is None
    assert fcc.cl.get_api_urls()[0] == "http://192.168.1.29:7913"


def test_prods_fcc_still_uses_its_own_spoolman(fcc):
    """Without FCC_DEV (prod's FCC) nothing changes: it starts and uses port 7912."""
    fcc.file.write({"server_ip": "192.168.1.29", "spoolman_port": 7912})
    assert fcc.cl.refuse_dev_start() is None
    assert fcc.cl.get_api_urls()[0] == "http://192.168.1.29:7912"
    assert fcc.lines == []


def test_dev_fcc_sends_prods_spoolman_nothing_when_its_config_changes(fcc, monkeypatch):
    """A config changed while dev's FCC runs (a copy of prod's, or prod's port typed into Settings):
    every address is refused, and the Activity Log says why at most once a minute, escaped."""
    monkeypatch.setenv("FCC_DEV", "1")
    fcc.file.write({"server_ip": "192.168.1.29", "spoolman_port": 7913})
    assert fcc.cl.get_api_urls()[0] == "http://192.168.1.29:7913"

    clock = [1000.0]
    monkeypatch.setattr(fcc.cl.time, "monotonic", lambda: clock[0])
    fcc.file.write({"server_ip": "<b>nas", "spoolman_port": 7912})
    with pytest.raises(fcc.cl.DevRefusesProdSpoolman) as refused:
        fcc.cl.get_api_urls()
    assert "sends Spoolman nothing" in str(refused.value)
    assert len(fcc.lines) == 1
    category, msg = fcc.lines[0]
    assert category == "ERROR"
    assert "&lt;b&gt;nas" in msg and "<b>" not in msg, msg

    clock[0] += 30
    with pytest.raises(fcc.cl.DevRefusesProdSpoolman):
        fcc.cl.get_api_urls()
    assert len(fcc.lines) == 1, "said again within the minute"
    clock[0] += 31
    with pytest.raises(fcc.cl.DevRefusesProdSpoolman):
        fcc.cl.get_api_urls()
    assert len(fcc.lines) == 2, "not said again after the minute"

    fcc.file.write({"server_ip": "192.168.1.29", "spoolman_port": 7913})
    assert fcc.cl.get_api_urls()[0] == "http://192.168.1.29:7913"


def test_dev_fcc_wont_save_prods_spoolman_address(fcc, monkeypatch):
    monkeypatch.setenv("FCC_DEV", "1")
    fcc.file.write({"server_ip": "192.168.1.29", "spoolman_port": 7913, "comment": "dev"})
    before = fcc.file.path.read_text(encoding="utf-8")

    result = fcc.cl.save_config({"spoolman_port": 7912})
    assert result["ok"] is False and "won't save prod's Spoolman address" in result["error"], result
    assert fcc.file.path.read_text(encoding="utf-8") == before, "a refused save wrote the file"

    result = fcc.cl.save_config({"server_ip": "truenas", "spoolman_port": 7914})
    assert result["ok"] is True, result
    assert json.loads(fcc.file.path.read_text(encoding="utf-8"))["spoolman_port"] == 7914


def test_prods_fcc_saves_its_own_spoolman_address(fcc):
    fcc.file.write({"server_ip": "192.168.1.29", "spoolman_port": 7913})
    result = fcc.cl.save_config({"spoolman_port": 7912})
    assert result["ok"] is True, result


def test_app_asks_before_anything_else_at_start():
    """app.py's __main__ runs the start refusal first (before the field set-up, the cancel monitor
    and the field re-check write to Spoolman), and reads FCC_DEV through config_loader.dev_mode."""
    tree = ast.parse(open(os.path.join(HUB, "app.py"), encoding="utf-8").read())
    mains = [n for n in tree.body if isinstance(n, ast.If) and isinstance(n.test, ast.Compare)
             and isinstance(n.test.left, ast.Name) and n.test.left.id == "__name__"]
    assert len(mains) == 1
    first = mains[0].body[0]
    assert isinstance(first, ast.Expr) and isinstance(first.value, ast.Call)
    assert ast.unparse(first.value) == "config_loader.refuse_dev_start()", ast.unparse(first)
    dev = [n for n in ast.walk(mains[0]) if isinstance(n, ast.Assign)
           and any(isinstance(t, ast.Name) and t.id == "_dev" for t in n.targets)]
    assert len(dev) == 1 and ast.unparse(dev[0].value) == "config_loader.dev_mode()"
