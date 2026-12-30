"""L18 Config System — declarative schema (Phase 1).

A single source of truth describing user-editable settings: key, label, type,
default, section, scope, and validation. The frontend renders the settings UI
from this schema and GET/PUT /api/config validate against the same definitions,
so adding the Nth setting later is a one-line `Field` edit — not UI + backend +
persistence triplicate work.

Phase 2 adds the connection settings (server_ip, spoolman_port) and a
masked SCRAPER_API_KEY secret. printer_map / dryer_slots remain NOT editable
(preserved untouched by save_config's passthrough merge). See
docs/agent_docs/tasks/L18-config-system-design.md for the phased plan.

`scope`:
  - "server"  -> persisted into the active config.json by save_config().
  - "client"  -> persisted in the browser's localStorage by the renderer; the
                 key is registered here only so it shows up in the same UI.
                 (e.g. fcc.weighEntry.defaultMode, read by weight_entry.js.)
"""
import math
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class Section:
    key: str
    label: str
    help: str = ""


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    type: str                       # 'bool' | 'int' | 'float' | 'string' | 'select'
    default: Any
    section: str
    scope: str = "server"           # 'server' | 'client'
    help: str = ""
    choices: Optional[List[str]] = None   # required for type='select'
    choice_labels: Optional[Dict[str, str]] = None   # a choice's words, where its stored value isn't plain (Group 73)
    min: Optional[float] = None
    max: Optional[float] = None
    optional: bool = False                 # type='ip': blank allowed (falls back elsewhere)


# Sentinel returned by GET /api/config for secret fields, and accepted by PUT to
# mean "leave the stored secret unchanged". The plaintext secret is NEVER sent to
# the browser; a real new value replaces it.
SECRET_SENTINEL = "__secret_set__"

# Lenient IPv4 / hostname charset check (rejects spaces and junk).
_IP_HOST_RE = re.compile(r"^[A-Za-z0-9._-]+$")

SECTIONS = [
    Section("connection", "🔌 Connection",
            "Where Spoolman runs. A change counts once you press Save settings: with a wrong "
            "one, FCC can't reach Spoolman until you put it right here."),
    Section("behavior", "⚙️ Behavior"),
    Section("client", "🖥️ This Browser", "Kept in this browser only: another computer or phone has its own."),
]

CONFIG_SCHEMA = [
    # Connection — defaults MUST mirror config_loader.load_config()'s defaults.
    Field("server_ip", "Spoolman host / IP", "ip", "127.0.0.1",
          section="connection", scope="server",
          help="The name or IP address of the computer Spoolman runs on."),
    Field("spoolman_port", "Spoolman port", "port", 7912,
          section="connection", scope="server", min=1, max=65535),
    Field("SCRAPER_API_KEY", "Amazon lookup key (ScraperAPI)", "secret", "",
          section="connection", scope="server",
          help="FCC needs a ScraperAPI key to read a filament from an Amazon page. This page never "
               "shows the saved key: leave the box blank to keep it."),
    Field("sync_delay", "Sync delay (seconds)", "float", 0.5,
          section="behavior", scope="server", min=0, max=10,
          help="Not used any more: nothing in FCC waits for it."),
    Field("fcc_owns_completion_deduct", "Take finished prints off their spools", "bool", False,
          section="behavior", scope="server",
          help="When it is on, FCC takes each finished print's filament off the spools it "
               "used, from the print file's own totals. A new install starts with it "
               "off."),
    Field("path_filament_g", "Runout path filament (g)", "float", 0,
          section="behavior", scope="server", min=0, max=50,
          help="The filament between a printer's runout sensor and its nozzle, which you pull "
               "out and never print when you change a spool that ran out in the middle of a "
               "print. FCC takes this much more off the spool that ran out, so it ends at "
               "about 0 g; a spool you change for another reason isn't charged it. About 2 g "
               "with the sensor close to the nozzle, about 4 g with it farther away. One "
               "value for all your printers; 0 is off."),
    Field("shortfall_review_min_g", "Uncharged-grams review (g)", "float", 1.0,
          section="behavior", scope="server", min=0, max=100,
          help="When a print's grams can't all be charged automatically (a spool ran out "
               "mid-print, a head had no spool, a write failed), FCC opens a 🛑 review card "
               "for the rest if it is at least this many grams, so you can pick the spool "
               "that really took them (e.g. the joined spool after a SpoolJoin runout). "
               "Smaller leftovers are only logged."),
    # Group 49.2. Read by stock_report.low_stock_g().
    Field("low_stock_g", "Low-stock threshold (g)", "float", 250.0,
          section="behavior", scope="server", min=0, max=10000,
          help="A filament counts as low when its in-stock spools (not archived, not "
               "empty, not at ❓ Unknown) add up to less than this many grams: per filament, "
               "across all its spools. The ⚠️ Low stock list (the title bar's ⚠️ count opens it) uses it, "
               "and so does the one Activity Log warning when a print or a weigh-out takes "
               "a filament under it. 0 = nothing is ever low (a filament with no stock left "
               "still shows as out)."),
    # Group 70b, D2 (c): both looks in the first version, this setting choosing.
    # Read by label_sources.look().
    Field("label_look", "Label layout", "select", "Standard",
          section="behavior", scope="server",
          choices=["Standard", "P-touch style"],
          help="How FCC lays out spool and swatch labels when it prints them itself. Standard: "
               "the biggest code the tape takes, the spool's number big, and its brand, type "
               "and color told apart by size and weight. P-touch style: with boxes and "
               "captions, like the labels made in Brother's P-touch Editor. Location and slot "
               "labels have one layout. Labels already printed scan the same either way, and "
               "📄 Export CSV in 🛒 Queue still writes the files P-touch Editor prints from."),
    Field("fcc.weighEntry.defaultMode", "Default weigh-in mode", "select", "additive",
          section="client", scope="client",
          choices=["gross", "net", "additive", "set_used"],
          choice_labels={"gross": "Gross", "net": "Net", "additive": "Additive", "set_used": "Set Used"},
          help="Which way of entering a weight the ⚖️ on a spool's card opens in. The wizard's "
               "⚖️ Weigh from scale… opens in Gross until you change this. The Bulk Weigh-Out "
               "list doesn't follow it: it starts on Net."),
    # Group 46.3; the choices renamed by Group 50.1 (Derek, 2026-10-29: they
    # were "XL-3" / "3" / "Tool 3", his own head's id, which means nothing on
    # another install; no setup's own names in Settings). inv_printer_status.js
    # keys on these exact strings and moves a browser's old choice to its new
    # name on load. Like the two below, a pick applies at once, with no Save.
    Field("fcc.printerStatus.toolheadLabel", "Printer Status toolhead labels", "select", "By ID",
          section="client", scope="client",
          choices=["By ID", "By number", "By Tool + number"],
          help="How each toolhead is labeled in Printer Status, open or folded. By ID: its ID, "
               "as named in the Location Manager. By number: its number on its printer (1, 2, "
               "3…). By Tool + number: Tool and its number (Tool 1, Tool 2…), counting from 1 "
               "like a printer's own screen. It changes as soon as you pick it, with no Save "
               "needed."),
    # Group 50.1 (Derek, 2026-10-29): "I'd like the full name, but I also want
    # an option to switch it to just use printer ids". The ID is the Printer
    # row's LocationID (the heartbeat's printer_status gives it as `id`).
    Field("fcc.printerStatus.printerName", "Printers in the folded Printer Status", "select", "By name",
          section="client", scope="client",
          choices=["By name", "By ID"],
          help="How each printer is shown when Printer Status is folded: by its name, or by its "
               "ID from the Location Manager, which takes less room. Hover over a printer to see "
               "the other. It changes as soon as you pick it, with no Save needed."),
    # Group 50.1 (Derek, 2026-10-29): weights on by default ("it's kind of the
    # point for me at least, but I can see why someone might not want it");
    # beside each head by default (today's strip has its grams there), under
    # it as the other look ("I really like C too").
    Field("fcc.printerStatus.stripWeight", "Weights in the folded Printer Status", "select",
          "Beside each toolhead",
          section="client", scope="client",
          choices=["Beside each toolhead", "Under each toolhead", "Off"],
          help="Each loaded toolhead's grams left, in the color of its ring: cyan, amber under "
               "100 g, red when empty. Under each toolhead keeps the strip as wide as with no "
               "weights, a line taller. Off: the ring's color alone, and the grams are in each "
               "toolhead's tooltip. It changes as soon as you pick it, with no Save needed."),
    # Readability (Derek, 2026-10-21). text_size.js keys on these exact
    # strings, and so does the script in dashboard.html's <head> that applies
    # the size before the first paint.
    Field("fcc.textSize", "Text size", "select", "Standard",
          section="client", scope="client",
          choices=["Small", "Standard", "Large", "Extra Large"],
          help="How big FCC's text is in this browser. Standard keeps small text readable (never "
               "under 13.6 px); Small is the compact look FCC had before that; Large and Extra "
               "Large make everything bigger together. It changes as soon as you pick it, with "
               "no Save needed."),
    # Group 57.3 (Derek, 2026-10-28: look C as a setting, not hard-coded).
    # titlebar_prefs.js keys on these exact strings, and so does the script in
    # dashboard.html's <head> that applies them before the first paint.
    Field("fcc.titleBar.buttons", "Title bar buttons", "select", "Automatic",
          section="client", scope="client",
          choices=["Automatic", "Always words", "Always icons"],
          help="How Backlog, Queue and Low stock are labeled in the title bar. Automatic: with "
               "their words while the bar has room (🏷️ Backlog (53)), and the icon and number "
               "alone when it hasn't (🏷️ 53): in a narrow window, at a bigger Text size, or when "
               "a count gets a digit longer. Always words and Always icons keep one look. Low and "
               "Out keep their words in every look, as they tell the two numbers apart. It "
               "changes as soon as you pick it, with no Save needed."),
    Field("fcc.lowStock.count", "Low stock count", "select", "Low and Out",
          section="client", scope="client",
          choices=["Low and Out", "One number"],
          help="What the title bar's ⚠️ button shows. Low and Out: the two lists apart, as the "
               "Low stock window's tabs show them (Low 1, Out 11). One number: the two added up "
               "(Low stock (12), or ⚠️ 12 with no room for the words). Excluded filaments never "
               "count. It changes as soon as you pick it, with no Save needed."),
    # Derek, 2026-10-29, on the bar short of room: "I like both, if we could
    # option it". The default is option (c), as built in 57.3.
    Field("fcc.titleBar.full", "When the title bar is full", "select", "Shorten the title",
          section="client", scope="client",
          choices=["Shorten the title", "Take a second line"],
          help="What the title bar does when, with its other space savers taken (tighter "
               "spacing, the icons, ADD, the version badge's date alone), the whole title still "
               "doesn't fit. Shorten the title keeps one line: the title ends in … and its full "
               "name is its tooltip. Take a second line keeps the title whole and puts the buttons "
               "on a line of their own, which takes some room from the panels below on a small "
               "screen. It changes as soon as you pick it, with no Save needed."),
    # Group 70b.6 (Derek, 2026-12-16: "sometimes I've got a lot and I want to do a
    # queue, and sometimes I just want a quick one and just do a single and not have
    # to mess with the queue"). The queue stays the default: his first word was the
    # queue, a batch shares one blank start of tape. inv_queue.js's labelPrintPress and
    # inv_label_print.js key on these exact strings; a pick applies at once, with no
    # Save, as the ones above do.
    Field("fcc.labels.printButton", "Label print buttons", "select", "Add the label to the print queue",
          section="client", scope="client",
          choices=["Add the label to the print queue", "Print the label at once"],
          help="What a spool or filament card's 🖨️ does, and the spool and filament windows' "
               "➕ Queue Label; in the window a place's 🖨️ Print labels… opens, which of its two "
               "buttons is the main one. Add the label "
               "to the print queue: it waits in 🛒 Queue, to print several in one go (each print "
               "starts with a short blank piece of tape). Print the label at once: it prints "
               "straight away on this browser's label printer (the one it last printed on from "
               "the print queue, or FCC's only one), and the windows' button reads 🖨️ Print "
               "Label. It changes as soon as you pick it, with no Save needed."),
    Field("fcc.bulkMove.enabled", "Enable Bulk Moves", "bool", False,
          section="behavior", scope="server",
          # Bulk Moves (L298) is built and covered by the automated suite, but has not had a
          # hands-on pass yet, so it ships OFF. Turning it off while a move is on refuses the
          # API too, so a stale tab can't drive one. Server scope deliberately: it lives in
          # each install's own config.json (dev can run it on while prod stays off), and a
          # cleared localStorage can't flip it on.
          help="Shows the 🔀 Bulk Move buttons, which move everything in one place to another, "
               "and lets a bulk move's labels work. A new install starts with it off. Reload "
               "the page after you change it."),
]

# Derived lookups
_BY_KEY = {f.key: f for f in CONFIG_SCHEMA}
SERVER_FIELDS = [f for f in CONFIG_SCHEMA if f.scope == "server"]
SERVER_KEYS = frozenset(f.key for f in SERVER_FIELDS)
SECRET_KEYS = frozenset(f.key for f in CONFIG_SCHEMA if f.type == "secret")


class ConfigValidationError(ValueError):
    """Raised when a submitted value fails schema validation."""


def get_field(key):
    return _BY_KEY.get(key)


def coerce_and_validate(key, value):
    """Coerce a raw submitted value to its field's type and validate
    choices/range. Returns the coerced value. Raises ConfigValidationError
    on unknown key or bad input."""
    f = _BY_KEY.get(key)
    if f is None:
        raise ConfigValidationError(f"Unknown config key: {key}")
    t = f.type
    try:
        if t == "bool":
            if isinstance(value, bool):
                coerced = value
            elif isinstance(value, str):
                coerced = value.strip().lower() in ("true", "1", "yes", "on")
            else:
                coerced = bool(value)
        elif t in ("int", "port"):
            # Reject booleans explicitly — int(True)==1 would otherwise let a
            # JSON bool through as port 1. int(3.9)->3 truncation still applies.
            if isinstance(value, bool):
                raise ConfigValidationError(f"{f.label}: expected a number, not a boolean")
            coerced = int(value)
        elif t == "float":
            coerced = float(value)
        elif t == "select":
            coerced = str(value)
            if f.choices is not None and coerced not in f.choices:
                raise ConfigValidationError(
                    f"{f.label}: '{coerced}' is not one of {f.choices}")
        elif t == "ip":
            coerced = str(value).strip()
            if not coerced:
                if f.optional:
                    coerced = ""  # blank allowed for optional ip/host fields
                else:
                    raise ConfigValidationError(f"{f.label}: required")
            elif not _IP_HOST_RE.match(coerced):
                raise ConfigValidationError(f"{f.label}: '{value}' is not a valid IP / hostname")
        else:  # string, secret
            coerced = str(value)
    except ConfigValidationError:
        raise
    except (TypeError, ValueError, OverflowError):
        # OverflowError: e.g. int(float('inf')) for a port from a crafted JSON
        # body — normalize to a clean validation error (400) instead of a 500.
        raise ConfigValidationError(f"{f.label}: '{value}' is not a valid {t}")

    if t in ("int", "float", "port"):
        # Reject NaN/inf BEFORE the range checks: NaN compares False against
        # BOTH bounds, so it would otherwise slip through and json.dump would
        # write the invalid bare token `NaN`/`Infinity` into config.json.
        if isinstance(coerced, float) and not math.isfinite(coerced):
            raise ConfigValidationError(f"{f.label}: '{value}' is not a finite number")
        if f.min is not None and coerced < f.min:
            raise ConfigValidationError(f"{f.label}: must be ≥ {f.min}")
        if f.max is not None and coerced > f.max:
            raise ConfigValidationError(f"{f.label}: must be ≤ {f.max}")
    return coerced


def validate_payload(values):
    """Validate + coerce a {key: value} dict for SERVER-scope fields only.
    Returns (coerced_dict, errors_list). Client-scope keys are ignored
    (they're persisted in the browser, never written to config.json).
    Unknown keys are reported as errors."""
    coerced = {}
    errors = []
    if not isinstance(values, dict):
        values = {}
    for key, value in values.items():
        f = _BY_KEY.get(key)
        if f is None:
            errors.append(f"Unknown config key: {key}")
            continue
        if f.scope != "server":
            continue
        # A secret submitted as the sentinel means "leave unchanged" — skip it so
        # save_config's passthrough preserves the existing stored secret (the
        # plaintext is never sent to the browser, so this is how it round-trips).
        if f.type == "secret" and value == SECRET_SENTINEL:
            continue
        try:
            coerced[key] = coerce_and_validate(key, value)
        except ConfigValidationError as e:
            errors.append(str(e))
    return coerced, errors


def schema_for_ui():
    """Serialize the schema + sections for the frontend renderer."""
    return {
        "sections": [
            {"key": s.key, "label": s.label, "help": s.help} for s in SECTIONS
        ],
        "fields": [
            {
                "key": f.key, "label": f.label, "type": f.type, "default": f.default,
                "section": f.section, "scope": f.scope, "help": f.help,
                "choices": f.choices, "choice_labels": f.choice_labels, "min": f.min, "max": f.max,
                "optional": f.optional,
            }
            for f in CONFIG_SCHEMA
        ],
    }
