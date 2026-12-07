"""External Source Plugins for "Import from External" in the wizard.

Each parser implements `BaseParser.search(query)` and returns a list of dicts
in a standardized schema (see `BaseParser.search` docstring). The wizard
auto-detects URLs and routes to the appropriate parser; free-form keyword
search currently only flows through Spoolman.

Status as of 2026-05-13 (Group 11):

    spoolman      ✅ Works.  Free-form keyword search against Spoolman's own
                            `/api/v1/external/filament` aggregated DB. Listed
                            in the wizard dropdown as the default.
    prusament     ✅ Works.  URL-driven (https://prusament.com/spool/<id>/...).
                            Auto-detected by `wizardSearchExternal` and also
                            drives the per-spool scan flow in Step 3 of the
                            wizard (see `inv_wizard.js` per-spool scan).
    amazon        ⚠️ Conditional.  Requires SCRAPER_API_KEY in config.json/ENV
                            *and* beautifulsoup4 to be importable. BS4 is not
                            in the dev Docker image; without it the parser
                            short-circuits to empty. Listed in the dropdown
                            but will silently no-op if either dep is missing.
    3dfp          ⚠️ Untested.  Scraper exists for 3dfilamentprofiles.com URLs
                            but their DOM has not been re-validated since
                            this was first authored. Listed but disabled in
                            the dropdown until verified.
    open_filament 🔲 Stub.   Placeholder for open-filament-database support.
                            Returns []. Tracked in Feature-Buglist "Continue
                            to support External Import" section.

Currently supported external sources (data Derek can actually feed in):
  ✅ Spoolman aggregated DB (keyword search)
  ✅ Prusament per-spool URLs   (full per-spool data: weight, mfg date, etc.)
  ⚠️ Amazon product /dp/<ASIN>  (requires ScraperAPI + bs4 — title-only NLP)
  ⚠️ 3dfilamentprofiles.com URLs (scraper exists, untested)

Gaps tracked for future work:
  🔲 open-filament-database  — community DB, no parser yet
  🔲 Open Print Tags         — NFC tag init/read/write, no parser yet
  🔲 Onlyspoolz.com          — vendor pages, no parser yet
  🔲 Purchase emails         — order-confirmation scrape, no parser yet
  🔲 Vendor product pages    — generic scrape, no parser yet

Adding a new parser:
  1. Subclass BaseParser, implement get_source_id() and search(query).
  2. Register the class in the PARSERS dict at the bottom of this file.
  3. If URL-driven, add an auto-detect branch in `wizardSearchExternal`
     (`inv_wizard.js`) so a paste of the URL routes correctly without the
     user picking the source from the dropdown.
  4. Add an <option> in the wizard dropdown
     (`templates/components/modals_wizard.html` → `#wiz-external-source`).
  5. Add coverage in `tests/test_external_parsers.py`.
"""

import requests
import re
import json
import math
import density_table
import state
import config_loader
import urllib.parse
import traceback
from typing import Dict, Type, Any, List

class BaseParser:
    """Abstract base class for all External Source Plugins."""
    @staticmethod
    def get_source_id():
        raise NotImplementedError()

    @staticmethod
    def search(query: str) -> list[dict]:
        """
        Given a query string, returns a list of dictionaries with standardized schema:
        {
            "id": str,
            "name": str,
            "material": str,
            "vendor": {"name": str},
            "weight": float,
            "weight_is_default": bool,  # optional — True when `weight` is a 1000g
                                        # guess (page omitted net weight), so
                                        # consumers don't treat it as authoritative
            "spool_weight": float,
            "diameter": float,
            "density": float,
            "color_hex": str,
            "color_name": str,
            "external_link": str,
            "slicer_profile": str,          # optional (Group 48.4): the slicer profile
                                            # the source names; the wizard fills a
                                            # blank Slicer Profile with it
            "slicer_profile_source": str    # optional: where it came from, for the
                                            # wizard's note ("prusament.com")
        }
        """
        raise NotImplementedError()

class SpoolmanParser(BaseParser):
    @staticmethod
    def get_source_id():
        return "spoolman"

    @staticmethod
    def search(query: str) -> list[dict]:
        sm_url, _ = config_loader.get_api_urls()
        try:
            r = requests.get(f"{sm_url}/api/v1/external/filament", timeout=5)
            if not r.ok:
                state.logger.warning(f"Spoolman External Search Failed: {r.status_code}")
                return []
                
            results = r.json()
            if not query:
                return results
                
            terms = query.lower().split()
            filtered = []
            for f in results:
                brand = (f.get('manufacturer') or f.get('vendor', {}).get('name') or '').lower()
                mat = (f.get('material') or '').lower()
                color = (f.get('color_name') or f.get('name') or '').lower()
                combined = f"{brand} {mat} {color}"
                
                # In Spoolman's case, we return the raw native object as the frontend 
                # already knows how to handle it deeply, but we ensure basic fields.
                if all(term in combined for term in terms):
                    filtered.append(f)
            return filtered
            
        except Exception as e:
            state.logger.error(f"SpoolmanParser Error: {e}")
            return []

# Group 66.10 (Derek, 2026-12-01: "We should convert text values (Min-Max) into
# valid min max values and use where we can"): a temperature as an outside source
# writes it, one figure or a range. A unit is °C, ° C, ºC, C or a bare °;
# Fahrenheit isn't read (no guessing at a conversion).
_TEMP_FIG = r"(\d+(?:\.\d+)?)"
_TEMP_UNIT = r"(?:\s*[°º]\s*C?|\s*C)?"
_TEMP_ONE_RE = re.compile(r"^\s*" + _TEMP_FIG + _TEMP_UNIT + r"\s*$", re.I)
_TEMP_RANGE_RE = re.compile(r"^\s*" + _TEMP_FIG + _TEMP_UNIT + r"\s*(?:-|–|—|~|to)\s*"
                            + _TEMP_FIG + _TEMP_UNIT + r"\s*$", re.I)
_TEMP_PLUS_MINUS_RE = re.compile(r"^\s*" + _TEMP_FIG + _TEMP_UNIT + r"\s*(?:±|\+/-|\+-)\s*"
                                 + _TEMP_FIG + _TEMP_UNIT + r"\s*$", re.I)


# No filament prints at 1000 °C: a figure that high is a misread, and Spoolman's
# whole-number field would refuse the whole write over it.
_TEMP_CEILING = 1000


def _whole_degrees(fig):
    """A figure as whole degrees, rounded half up; None for one that isn't above 0 once
    rounded (0.4 is no figure) or isn't under _TEMP_CEILING."""
    try:
        v = float(fig)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    r = int(math.floor(v + 0.5))
    return r if 0 < r < _TEMP_CEILING else None


def _temp_span(raw):
    """One temperature as a source gives it -> (low, high, ranged), or None.

    A number, or a text holding one figure ("215", "215 °C") or a range
    ("205-225", "205 – 225 °C", "205 to 225", "215 ± 10"): whole degrees
    Celsius, rounded half up, a range's ends in order. Anything else is no
    figure: words, Fahrenheit, under 0.5 or 1000 and up, true / false, a
    list or a dict."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        v = _whole_degrees(raw)
        return (v, v, False) if v is not None else None
    if not isinstance(raw, str):
        return None
    m = _TEMP_ONE_RE.match(raw)
    if m:
        v = _whole_degrees(m.group(1))
        return (v, v, False) if v is not None else None
    m = _TEMP_RANGE_RE.match(raw)
    if m:
        a, b = _whole_degrees(m.group(1)), _whole_degrees(m.group(2))
        if a is None or b is None:
            return None
        return (min(a, b), max(a, b), True)
    m = _TEMP_PLUS_MINUS_RE.match(raw)
    if m:
        mid, half = float(m.group(1)), float(m.group(2))
        lo, hi = _whole_degrees(mid - half), _whole_degrees(mid + half)
        if lo is None or hi is None:
            return None
        return (lo, hi, True)
    return None


def temp_pair(lo_raw, hi_raw):
    """A source's (min, max) temperatures as whole numbers, each None when it gives none.

    Each may be a number or a text (`_temp_span`). A range given for the min gives
    the min its low end, and the max its high end when there is no figure for the
    max; a range given for the max gives the max its high end, and the min its low
    end when there is no figure for the min. So "215-230" as the only nozzle
    temperature is a min of 215 and a max of 230."""
    lo, hi = _temp_span(lo_raw), _temp_span(hi_raw)
    tmin = lo[0] if lo else (hi[0] if hi and hi[2] else None)
    tmax = hi[1] if hi else (lo[1] if lo and lo[2] else None)
    return tmin, tmax


def prusament_profile(fil):
    """Group 48.4 (Derek, 2026-10-19: "source that from the site"): the
    PrusaSlicer filament profile for a Prusament spool, read off its spool
    page's `filament` object. PrusaSlicer names Prusa's profiles after the
    product line ("Prusament PLA", "Prusament PLA Blend", "Prusament PETG
    Carbon Fiber"), and the page's product name is that line followed by the
    colour and the size ("Prusament PLA Blend Oh My Gold 1kg", "Prusament PETG
    Prusa Orange 1kg - v1"). So the profile is the name up to the colour; when
    the colour isn't in it, "Prusament " + the page's material ("PLA Blend").
    A new variant gets its own new name, which is what Derek asked for. ''
    when the page names neither."""
    fil = fil if isinstance(fil, dict) else {}
    name = " ".join(str(fil.get("name") or "").split())
    color = " ".join(str(fil.get("color_name") or "").split())
    material = " ".join(str(fil.get("material") or "").split())
    if name.lower().startswith("prusament ") and color:
        cut = name.lower().find(" " + color.lower(), len("prusament"))
        line = name[:cut].strip() if cut > 0 else ""
        if len(line) > len("prusament"):
            return line
    return f"Prusament {material}" if material else ""


class PrusamentParser(BaseParser):
    @staticmethod
    def get_source_id():
        return "prusament"

    @staticmethod
    def search(query: str) -> list[dict]:
        """
        For Prusament, 'query' is expected to be the full URL (e.g. https://prusament.com/spool/...)
        If passed a standard keyword, it will likely return empty since Prusament doesn't have a public search API yet.
        """
        
        # Check if query is actually a Prusament URL
        if "prusament.com/spool/" not in query:
            return []
            
        headers = {"User-Agent": "Mozilla/5.0"}
        try:
            r = requests.get(query, headers=headers, timeout=5)
            if not r.ok:
                state.logger.warning(f"Prusament URL fetch failed: {r.status_code}")
                return []
                
            html = r.text
            match = re.search(r"var spoolData\s*=\s*'(.*?)';", html)
            if not match:
                state.logger.warning("Prusament JSON blob not found in HTML.")
                return []
                
            data = json.loads(match.group(1))
            fil = data.get("filament", {})

            # The Prusament spool page also links to the canonical Prusa3D
            # store URL via a "Buy now" button. First prusa3d.com/product/
            # link on the page is the right one — the others are footer
            # links to T&Cs / privacy. Skim it so we can populate both
            # filament-level and spool-level purchase_url fields with the
            # storefront link instead of the per-box page URL.
            store_match = re.search(
                r"https?://(?:www\.)?prusa3d\.com/product/[A-Za-z0-9_\-]+/?",
                html,
            )
            store_url = store_match.group(0) if store_match else None
            
            # Extract attributes
            color_hex = fil.get("color_rgb", "#FFFFFF").replace("#", "")
            
            # Prusament spools list the 'weight' property as the net weight of the
            # filament itself. Track whether we fell back to the 1000g default so
            # downstream consumers (the L200 spool-weight correction) don't treat a
            # synthesized 1kg as a real manufacturer reading and propose a bogus
            # total correction on a non-1kg spool.
            raw_weight = data.get("weight")
            net_weight = raw_weight if raw_weight is not None else 1000
            spool_g = data.get("spool_weight", 0)
            
            # Group 66.10: each temperature as a whole number or none, a "Min-Max"
            # text split into the min and the max (temp_pair). Spoolman's
            # temperatures are whole numbers: a text there had the dashboard
            # scan's whole filament write refused, and a number box drew it blank.
            he_min, he_max = temp_pair(fil.get("he_min"), fil.get("he_max"))
            hb_min, hb_max = temp_pair(fil.get("hb_min"), fil.get("hb_max"))

            # Prusament's page gives no diameter or density. Group 66.10 (Derek, call 3 (b)):
            # the density comes from FCC's one table (density_table.py, Prusament's own
            # figures, by line where a line differs: PETG Tungsten 75% is 4.0), found from
            # the material and the product name; it was PETG 1.27, ABS 1.04, else 1.24 by the
            # exact material. A page with no material leaves it blank (it was "Unknown",
            # which the wizard put in the Material box and Save sent as the material).
            diameter = 1.75
            material = " ".join(str(fil.get("material") or "").split())
            density = density_table.density_for(material, name=fil.get("name") or "", prusament=True)["density"]

            # Map into the expected generic schema
            standard_obj = {
                "id": str(data.get("ff_goods_id", "prusament")),
                "name": fil.get("name", "Prusament Filament"),
                "material": material,
                "vendor": {"name": "Prusament"},
                "weight": float(net_weight),
                "weight_is_default": raw_weight is None,
                "spool_weight": float(spool_g),
                "diameter": float(diameter),
                "density": float(density),
                "density_source": "fcc_table",
                "color_hex": color_hex,
                "color_name": fil.get("color_name", ""),
                "external_link": query,
                "purchase_link": store_url,
                # Group 48.4: the PrusaSlicer profile the page's product line
                # names. Any parser may return `slicer_profile` (+ where it came
                # from): the wizard fills a blank Slicer Profile with it.
                "slicer_profile": prusament_profile(fil),
                "slicer_profile_source": "prusament.com",
                "settings_extruder_temp": he_min,
                "settings_bed_temp": hb_min,
                "extra": {
                    "prusament_manufacturing_date": data.get("manufacture_date", ""),
                    # Spoolman registers prusament_length_m as a TEXT extra, so
                    # emit a string — a raw int 400s the metadata backfill on the
                    # matched-scan path ("Value is not a string"). The wizard path
                    # already wraps it; this aligns the parser with the field type.
                    "prusament_length_m": str(data.get("length", 0)),
                    **({"nozzle_temp_max": str(he_max)} if he_max is not None else {}),
                    **({"bed_temp_max": str(hb_max)} if hb_max is not None else {}),
                }
            }
            return [standard_obj]
            
        except Exception as e:
            state.logger.error(f"PrusamentParser Error: {e}")
            return []

class AmazonParser(BaseParser):
    @staticmethod
    def get_source_id():
        return "amazon"

    @staticmethod
    def search(query: str) -> list[dict]:
        """
        Accepts an Amazon URL (e.g. https://www.amazon.com/dp/B07DN3557G).
        Extracts the ASIN and scrapes the Amazon Search results using ScraperAPI to bypass strict AWS WAF limits.
        Attempts regex and NLP extraction of Brand, Material, Color, and Weight from the product title.
        """
        if "amazon.com" not in query and "/dp/" not in query:
            return []

        try:
            # Extract ASIN from the URL
            asin_match = re.search(r'(?:/dp/|/gp/product/)([A-Z0-9]{10})', query)
            if not asin_match:
                state.logger.error("Amazon URL does not contain a recognizable 10-character ASIN.")
                return []
            asin = asin_match.group(1)
            
            # WAF Bypass: Amazon heavily protects direct /dp/ routes.
            # However, their search endpoint (/s?k=ASIN) often has lower security thresholds.
            # We append '3D Printer Filament' to the search to prevent sponsored cross-category ads from hijacking the top result.
            search_url = f"https://www.amazon.com/s?k=3D+printer+filament+{asin}"

            cfg = config_loader.load_config()
            scraper_api_key = cfg.get("SCRAPER_API_KEY", "")
            if not scraper_api_key:
                import os
                scraper_api_key = os.environ.get("SCRAPER_API_KEY", "")
                
            if not scraper_api_key:
                state.logger.error("Amazon Parser requires a ScraperAPI key in config.json or ENV to bypass WAF.")
                return []
                
            payload = {
                'api_key': scraper_api_key,
                'url': search_url,
                'render': 'false', 
                'country_code': 'us'
            }
            
            r = requests.get('https://api.scraperapi.com/', params=payload, timeout=30)
            
            if not r.ok:
                state.logger.warning(f"Amazon ScraperAPI fetch failed: {r.status_code}")
                return []
                
            html = r.text
            
            if "To discuss automated access to Amazon data please contact" in html or "api-services-support@amazon.com" in html or "challenge-container" in html:
                state.logger.error("Amazon Scraping Blocked: Bot detection CAPTCHA served despite ScraperAPI.")
                return []
                
            try:
                from bs4 import BeautifulSoup
            except ImportError:
                state.logger.error("BeautifulSoup4 is required for Amazon parsing. Please install with: pip install beautifulsoup4")
                return []

            soup = BeautifulSoup(html, 'html.parser')
            
            title = ""
            # Strict ASIN match in the search DOM
            asin_div = soup.find('div', {'data-asin': asin})
            if asin_div:
                title_el = asin_div.find('h2')
                if title_el:
                    title = title_el.get_text(strip=True)
            
            # Fallback 1: Try finding the first long H2 tag (most likely the single product result)
            if not title:
                headers = soup.find_all('h2')
                for h in headers:
                    text = h.get_text(strip=True)
                    if len(text) > 40: # Amazon titles are typically long
                        title = text
                        break

            # Fallback 2: Regex extraction for <span a-text-normal> (used in some mobile layouts)
            if not title:
                title_match = re.search(r'<span class="a-size-medium a-color-base a-text-normal"[^>]*>(.*?)</span>', html, re.IGNORECASE)
                if title_match:
                    title = re.sub(r'<[^>]*>', '', title_match.group(1)).strip()

            if not title:
                state.logger.warning("Amazon title could not be extracted from the DOM structure.")
                return []
                
            title_upper = title.upper()
            
            # --- NLP Extraction Logic ---
            # 1. Material
            material = "Unknown"
            if "PLA+" in title_upper or "PLA PLUS" in title_upper: material = "PLA+"
            elif "PLA" in title_upper: material = "PLA"
            elif "PETG" in title_upper: material = "PETG"
            elif "ABS" in title_upper: material = "ABS"
            elif "TPU" in title_upper: material = "TPU"
            elif "ASA" in title_upper: material = "ASA"

            # 2. Brand (Usually the first word in the title)
            brand = "Generic"
            words = title.split()
            if words:
                brand = words[0]
                
            # Known Brand Corrections
            if "HATCHBOX" in title_upper: brand = "HATCHBOX"
            elif "OVERTURE" in title_upper: brand = "OVERTURE"
            elif "SUNLU" in title_upper: brand = "SUNLU"
            elif "ESUN" in title_upper: brand = "eSUN"
            elif "ELEGOO" in title_upper: brand = "ELEGOO"
            
            # 3. Weight Regex Parsing
            weight = 1000.0 # Default fallback
            # 24.K — track whether a real weight was extracted from the title.
            # Stays True (a guess) unless an explicit "X KG" is found, so the
            # 1000g fallback is never treated as an authoritative manufacturer
            # reading by the L200 correction / wizard create-path (parity with
            # PrusamentParser's weight_is_default).
            weight_is_default = True

            # Try to look for total weight first e.g. "4KG" or "1.5 KG"
            total_match = re.search(r'(\d+(?:\.\d+)?)\s*KG', title_upper)
            if total_match:
                try:
                    val = float(total_match.group(1))
                    if 0.1 <= val <= 20.0: # Sanity check
                        weight = val * 1000.0
                        weight_is_default = False
                except ValueError:
                    pass

            # If we still think it's 1000g, check if we found multipack keywords.
            # (Multipack scales the *assumed* 1kg/roll, so the per-roll weight is
            # still a guess — weight_is_default stays True.)
            if weight == 1000.0:
                multipack = 1
                mp_match = re.search(r'(\d+)\s*(?:pk|pack|rolls|spools|kg/roll)', title_upper)
                if mp_match:
                    try: 
                        multipack = int(mp_match.group(1))
                        weight = 1000.0 * multipack
                    except ValueError: 
                        pass
            
            # 4. Color Names (Fuzzy Matching on common vocabulary)
            color_name = "Unknown Color"
            colors = ["Black", "White", "Red", "Blue", "Green", "Yellow", "Orange", "Purple", "Pink", "Silver", "Gold", "Grey", "Gray", "Clear", "Transparent", "Brown", "Cyan", "Magenta"]
            for c in colors:
                if c.upper() in title_upper:
                    color_name = c
                    break

            # 5. Fallback Density (Amazon rarely lists this natively in the title)
            density = 1.24
            if material == "PETG": density = 1.27
            elif material == "ABS": density = 1.04

            # Generate Standard Spoolman payload
            standard_obj = {
                "id": f"amazon_{brand.lower()}_{material.lower()}",
                "name": title[:60] + "...", # Spoolman names shouldn't be too long
                "material": material,
                "vendor": {"name": brand},
                "weight": float(weight),
                "weight_is_default": weight_is_default,
                "spool_weight": 200.0, # Guess standard spool weight
                "diameter": 1.75,
                "density": float(density),
                "color_hex": "", # Leave blank so user picks it
                "color_name": color_name,
                "external_link": query,
                "extra": {
                    "amazon_title": title
                }
            }
            return [standard_obj]
            
        except Exception as e:
            state.logger.error(f"AmazonParser Error: {e}")
            return []

class ThreeDFPParser(BaseParser):
    @staticmethod
    def get_source_id():
        return "3dfp"

    @staticmethod
    def search(query: str) -> list[dict]:
        """
        Accepts a 3DFilamentProfiles URL (e.g. https://3dfilamentprofiles.com/brand/xyz).
        Scrapes their standard tabular display logic.
        """
        if "3dfilamentprofiles.com" not in query:
            return []

        headers = {
            "User-Agent": "Mozilla/5.0",
            "Accept": "text/html,application/xhtml+xml,application/xml"
        }
        
        try:
            r = requests.get(query, headers=headers, timeout=5)
            if not r.ok:
                state.logger.warning(f"3DFP URL fetch failed: {r.status_code}")
                return []
                
            html = r.text
            
            # Usually 3DFP puts the product name right in the main H1 or title
            title_match = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.IGNORECASE)
            name = title_match.group(1).strip() if title_match else "Unknown Filament"
            
            # Basic fallback NLP (similar to Amazon) if their DOM structure changes
            name_upper = name.upper()
            
            material = "Unknown"
            if "PLA+" in name_upper or "PLA PLUS" in name_upper: material = "PLA+"
            elif "PLA" in name_upper: material = "PLA"
            elif "PETG" in name_upper: material = "PETG"
            elif "ABS" in name_upper: material = "ABS"
            elif "TPU" in name_upper: material = "TPU"
            
            # Let's see if we can find hex code embedded (they often use style="background-color: #...")
            hex_match = re.search(r"background-color:\s*#([0-9a-fA-F]{6})", html)
            color_hex = hex_match.group(1) if hex_match else ""
            
            # Let's extract Density if listed "Density: 1.24 g/cm3"
            density_match = re.search(r"Density[\s\S]*?(\d+\.\d+)", html, re.IGNORECASE)
            density = float(density_match.group(1)) if density_match else 1.24
            
            # Spool Weight is often explicitly listed
            spool_wt_match = re.search(r"Spool Weight[\s\S]*?(\d+)\s*g", html, re.IGNORECASE)
            spool_weight = float(spool_wt_match.group(1)) if spool_wt_match else 200.0

            standard_obj = {
                "id": f"3dfp_{name.replace(' ', '_').lower()}",
                "name": name[:60],
                "material": material,
                "vendor": {"name": name.split()[0] if name else "Generic"},
                "weight": 1000.0, # Defaulting, can be refined
                # 24.K — 3DFP never extracts a real net weight, so the 1000g is
                # always a guess; flag it so the L200 correction / wizard
                # create-path never treats it as authoritative.
                "weight_is_default": True,
                "spool_weight": spool_weight,
                "diameter": 1.75,
                "density": density,
                "color_hex": color_hex,
                "color_name": "Unknown",
                "external_link": query
            }
            return [standard_obj]
            
        except Exception as e:
            state.logger.error(f"3DFPParser Error: {e}")
            return []

class OpenFilamentParser(BaseParser):
    @staticmethod
    def get_source_id():
        return "open_filament"

    @staticmethod
    def search(query: str) -> list[dict]:
        # Stub for future implementation
        return []

# Factory Router
PARSERS = {
    SpoolmanParser.get_source_id(): SpoolmanParser,
    PrusamentParser.get_source_id(): PrusamentParser,
    AmazonParser.get_source_id(): AmazonParser,
    ThreeDFPParser.get_source_id(): ThreeDFPParser,
    OpenFilamentParser.get_source_id(): OpenFilamentParser
}

def search_external(source: str, query: str) -> list[dict]:
    parser_class = PARSERS.get(source)
    if not parser_class:
        raise ValueError(f"Unknown external source: {source}")
    return parser_class.search(query)
