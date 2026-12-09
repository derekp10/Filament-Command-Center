import importlib.util
import json
import os
import sys

CONFIG_FILENAME = "config.json"

# --- Spoolman addresses for the by-hand scripts (2026-11-13; one guard since Group 68.4) ---
# The kept scripts default to dev (DEV_SPOOLMAN_URL, else the repo-root config.json's server_ip and
# spoolman_port: 7913 on this PC) and refuse prod Spoolman before any request: port 7912 on any host
# name (an alias, or the port spelled '07912'), one of prod's addresses, or a port that can't be read.
# What prod is lives in inventory-hub/prod_guard.py. config.prod.json is prod's config: never read
# here.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_CONFIG = os.path.join(REPO_ROOT, CONFIG_FILENAME)


def _load_prod_guard():
    """inventory-hub/prod_guard.py (Group 68.4: the one test of what is prod; FCC itself reads it
    too), loaded by its path, never by putting its folder on sys.path. One copy per process, kept in
    sys.modules."""
    path = os.path.join(REPO_ROOT, "inventory-hub", "prod_guard.py")
    mod = sys.modules.get("prod_guard")
    if mod is not None and os.path.normcase(os.path.abspath(getattr(mod, "__file__", None) or "")) \
            == os.path.normcase(path):
        return mod
    spec = importlib.util.spec_from_file_location("prod_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.modules["prod_guard"] = mod
    return mod


prod_guard = _load_prod_guard()


def snapshot_path(csv_path):
    """The snapshot export_to_csv.py writes beside its CSV, which update_from_csv.py reads to tell a
    person's edits from changes made in Spoolman since the export: the CSV's own name with
    .as-exported.json (Group 68's review, C1)."""
    return os.path.splitext(csv_path)[0] + ".as-exported.json"


# The sheet's last column, which ties it to its snapshot: every row of an export holds the export's
# token there, and its snapshot holds the same (Group 68's check of the review fixes, J2: a snapshot
# of another export, named with --exported, read the sheet's older values as edits), each row with
# its own spool number after a '#' ("fcc-1a2b3c4d5e6f#57"; the end check of Group 68, A3: a
# SpoolID typed over in a sheet trimmed to a few columns sent its row's edits to another spool).
EXPORT_COLUMN = "Export (keep as is)"


def safe_console():
    """A character the console can't show is printed as '?' instead of raising (Group 68's review,
    A4): with the output piped or redirected on Windows, Python writes cp1252, which has no emoji, so
    a script's last line ("✅ Saved ...") raised after its work was done and it ended with exit
    status 1. Each by-hand script calls this first in main()."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
PROD_SPOOLMAN_PORT = prod_guard.PROD_SPOOLMAN_PORT
PROD_NETLOCS = frozenset("%s:%d" % (h, PROD_SPOOLMAN_PORT) for h in prod_guard.PROD_HOSTS)
DEV_SPOOLMAN_DEFAULT = prod_guard.DEV_SPOOLMAN_DEFAULT


def dev_spoolman_url(config_path=None):
    """Dev Spoolman's address: DEV_SPOOLMAN_URL when it is set (the dev tools and the tests read it
    first too), else the repo-root config.json's server_ip and spoolman_port, else
    DEV_SPOOLMAN_DEFAULT when that file is missing, unreadable or doesn't name them. Whatever it
    answers still goes through refuse_prod_spoolman before a request."""
    env = (os.environ.get("DEV_SPOOLMAN_URL") or "").strip()
    if env:
        return env.rstrip("/")
    try:
        with open(config_path or REPO_CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return DEV_SPOOLMAN_DEFAULT
    if isinstance(cfg, dict) and cfg.get("server_ip") and cfg.get("spoolman_port"):
        return "http://%s:%s" % (cfg["server_ip"], cfg["spoolman_port"])
    return DEV_SPOOLMAN_DEFAULT


def prod_spoolman_refusal(url):
    """Why `url` must get no request because it names prod Spoolman, or None
    (prod_guard.names_prod_spoolman: read from its parsed parts, so another spelling of prod is
    still prod)."""
    return prod_guard.names_prod_spoolman(url)


def refuse_prod_spoolman(url):
    """Exit 2, before any request, when `url` names prod Spoolman."""
    why = prod_spoolman_refusal(url)
    if why:
        print("REFUSED: %s names prod Spoolman (%s). This script writes to Spoolman, and never to prod; "
              "nothing was sent." % (url, why))
        sys.exit(2)

def repo_config(config_path=None):
    """The repo-root config.json as a dict, or {} when it is missing, unreadable or not an object
    (Group 68.1: the kept scripts read their folders from it, and never exit for want of it)."""
    try:
        with open(config_path or REPO_CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return {}
    return cfg if isinstance(cfg, dict) else {}


def choose_spoolman(url=None, prod=False, writes=False):
    """The Spoolman a by-hand script talks to, decided and checked before any request (Group 68.1),
    printed, and answered as its address.

    - Dev's by default: DEV_SPOOLMAN_URL, else the repo-root config.json, else dev's address
      (dev_spoolman_url); `url` (a --spoolman argument) names another.
    - An address naming prod exits 2 with nothing sent, however it was given, so neither
      DEV_SPOOLMAN_URL nor config.json can aim a script at prod by accident.
    - prod=True (a --prod argument) asks for prod's Spoolman, and only a script that only reads may
      ask: one that writes (writes=True) exits 2."""
    if prod:
        if writes:
            print("REFUSED: this script writes to Spoolman, and never to prod; nothing was sent.")
            sys.exit(2)
        target = prod_guard.PROD_SPOOLMAN_URL
        print("Spoolman: %s (prod, read only)" % target)
        return target
    target = (url or dev_spoolman_url()).strip().rstrip("/")
    why = prod_spoolman_refusal(target)
    if why:
        if writes:
            print("REFUSED: %s names prod Spoolman (%s). This script writes to Spoolman, and never "
                  "to prod; nothing was sent." % (target, why))
        else:
            print("REFUSED: %s names prod Spoolman (%s). To read prod, say --prod; nothing was "
                  "sent." % (target, why))
        sys.exit(2)
    print("Spoolman: %s" % target)
    return target


def load_config():
    """Locates and loads the global config.json file."""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Walk up the directory tree looking for config.json
    while True:
        possible_path = os.path.join(current_dir, CONFIG_FILENAME)
        if os.path.exists(possible_path):
            try:
                with open(possible_path, 'r', encoding='utf-8') as f:
                    cfg = json.load(f)
                    
                    # --- DYNAMIC HELPERS ---
                    # Automatically build URLs so scripts don't have to guess
                    if 'server_ip' in cfg and 'spoolman_port' in cfg:
                        cfg['spoolman_url'] = f"http://{cfg['server_ip']}:{cfg['spoolman_port']}"
                    
                    return cfg
            except json.JSONDecodeError as e:
                print(f"[CRITICAL] Config file found at {possible_path} but is invalid JSON: {e}")
                sys.exit(1)
        
        parent_dir = os.path.dirname(current_dir)
        if parent_dir == current_dir: break
        current_dir = parent_dir
    
    print(f"[CRITICAL] Could not find {CONFIG_FILENAME} in project root.")
    sys.exit(1)

def get(key, default=None):
    cfg = load_config()
    return cfg.get(key, default)