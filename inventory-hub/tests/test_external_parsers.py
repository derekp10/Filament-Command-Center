import pytest
import sys
import os
import json

# Add the parent directory to sys.path so we can import the modules
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from external_parsers import SpoolmanParser, PrusamentParser, AmazonParser, search_external
from unittest.mock import patch, Mock

def test_spoolman_parser_mocked():
    # Mock the config loader and requests.get for Spoolman
    with patch('config_loader.get_api_urls', return_value=("http://mocked-spoolman:7942", "")), \
         patch('requests.get') as mock_get:
        
        # Create a mock response
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = [
            {"id": "ext1", "manufacturer": "Hatchbox", "material": "PLA", "color_name": "True Black"},
            {"id": "ext2", "vendor": {"name": "eSun"}, "material": "PETG", "name": "Solid Red"}
        ]
        mock_get.return_value = mock_response
        
        # Test blank search (returns all)
        res_all = SpoolmanParser.search("")
        assert len(res_all) == 2
        
        # Test querying
        res_pla = SpoolmanParser.search("Hatchbox PLA")
        assert len(res_pla) == 1
        assert res_pla[0]["manufacturer"] == "Hatchbox"
        
        res_red = SpoolmanParser.search("esun red")
        assert len(res_red) == 1
        assert res_red[0]["name"] == "Solid Red"

def test_prusament_parser_valid_url():
    url = "https://prusament.com/spool/17705/5b1a183b26/"
    
    # Mock requests.get to return a fake HTML snippet containing the JSON
    mock_html = """
    <html><body>
    <script>
    var spoolData = '{"ff_goods_id": 9999, "weight": 1050, "spool_weight": 250, "filament": {"name": "P PLA Black", "material": "PLA", "color_rgb": "#000000", "color_name": "Galaxy Black"}}';
    </script>
    </body></html>
    """
    
    with patch('requests.get') as mock_get:
        mock_response = Mock()
        mock_response.ok = True
        mock_response.text = mock_html
        mock_get.return_value = mock_response
        
        res = PrusamentParser.search(url)
    assert len(res) == 1
    spool = res[0]
    
    # Verify standard schema
    assert spool["id"] == "9999"
    assert spool["name"] == "P PLA Black"
    assert spool["material"] == "PLA"
    assert spool["vendor"]["name"] == "Prusament"
    assert spool["weight"] == 1050.0  # Exact scraped net weight
    assert spool["weight_is_default"] is False  # real scraped reading, not the 1000g guess
    assert spool["spool_weight"] == 250.0
    assert spool["color_hex"] == "000000"
    assert spool["color_name"] == "Galaxy Black"
    assert spool["external_link"] == url

def test_prusament_parser_invalid_query():
    # Sending a generic search term instead of a URL should return empty 
    # and not crash
    res = PrusamentParser.search("PLA Black")
    assert len(res) == 0

def test_router_function():
    # Ensure search_external correctly routes to the parser
    with patch.object(PrusamentParser, 'search', return_value=[{"id": "mocked"}]):
        res = search_external("prusament", "https://prusament.com/spool/123/")
        assert len(res) == 1
        assert res[0]["id"] == "mocked"
        
        with pytest.raises(ValueError):
            search_external("invalid_source", "test")

# The Amazon reader does nothing without a ScraperAPI key, which only this PC's own config.json holds (git-ignored):
# read from there, these tests failed in every other checkout. No request is sent, so any words will do.
A_KEY = {"SCRAPER_API_KEY": "test-key"}


def test_amazon_parser_matching():
    url = "https://www.amazon.com/dp/B07DN3557G"
    mock_html = """
    <html>
        <body>
            <div data-asin="B07DN3557G">
                <h2>OVERTURE PETG Filament 1.75mm, 3D Printer Consumables, 1kg Spool (2.2lbs), Dimensional Accuracy +/- 0.05 mm, Fit Most FDM Printer, Black</h2>
            </div>
        </body>
    </html>
    """
    
    with patch('config_loader.load_config', return_value=A_KEY), patch('requests.get') as mock_get:
        mock_response = Mock()
        mock_response.ok = True
        mock_response.text = mock_html
        mock_get.return_value = mock_response
        
        res = AmazonParser.search(url)
        
    assert len(res) == 1
    spool = res[0]
    
    # NLP Extractions
    assert spool["vendor"]["name"] == "OVERTURE"
    assert spool["material"] == "PETG"
    assert spool["weight"] == 1000.0
    # 24.K — the title contains "1kg Spool", so the KG regex extracted a REAL
    # 1kg weight → weight_is_default must be False (not the silent fallback).
    assert spool["weight_is_default"] is False
    assert spool["color_name"] == "Black"
    assert spool["density"] == 1.27 # PETG
    assert "PETG" in spool["name"]
    assert spool["external_link"] == url

def test_amazon_parser_weight_is_default_when_title_omits_weight():
    """24.K — when the Amazon title carries no extractable weight, the parser
    falls back to 1000g and MUST flag it so the L200 correction / wizard
    create-path never treat the guess as authoritative."""
    url = "https://www.amazon.com/dp/B07XYZNOWT"
    mock_html = """
    <html><body>
        <div data-asin="B07XYZNOWT">
            <h2>HATCHBOX PLA 3D Printer Filament, Dimensional Accuracy +/- 0.03 mm, Black</h2>
        </div>
    </body></html>
    """
    with patch('config_loader.load_config', return_value=A_KEY), patch('requests.get') as mock_get:
        mock_response = Mock()
        mock_response.ok = True
        mock_response.text = mock_html
        mock_get.return_value = mock_response
        res = AmazonParser.search(url)

    assert len(res) == 1
    spool = res[0]
    assert spool["weight"] == 1000.0          # silent fallback
    assert spool["weight_is_default"] is True  # ...but flagged as a guess

AMAZON_FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "amazon")


def _amazon_search(url, html):
    """AmazonParser.search over a page as ScraperAPI would answer it: a key read from no real
    config, and no request sent."""
    with patch('config_loader.load_config', return_value=A_KEY), patch('requests.get') as mock_get:
        mock_get.return_value = Mock(ok=True, text=html)
        return AmazonParser.search(url)


def test_amazon_parser_reads_a_real_search_page():
    """Group 68.1: a real Amazon search page (tests/fixtures/amazon/README.md) gives its product."""
    url = "https://www.amazon.com/dp/B0FCF11L7Q"
    with open(os.path.join(AMAZON_FIXTURES, "search_B0FCF11L7Q.html"), encoding="utf-8") as f:
        res = _amazon_search(url, f.read())
    assert len(res) == 1
    spool = res[0]
    assert spool["vendor"]["name"] == "SUNLU"
    assert spool["material"] == "PETG"
    assert spool["weight"] == 4000.0 and spool["weight_is_default"] is False
    assert spool["name"].startswith("SUNLU PETG Filament Refill")
    assert spool["external_link"] == url


def test_amazon_parser_stops_at_amazons_bot_check():
    """Amazon's page for a client it takes for a bot gives no product, never a made-up one."""
    with open(os.path.join(AMAZON_FIXTURES, "bot_check.html"), encoding="utf-8") as f:
        res = _amazon_search("https://www.amazon.com/dp/B0FCF11L7Q", f.read())
    assert res == []


def test_amazon_parser_reads_a_refills_total_weight_before_its_per_roll_weight():
    """The title test_ddg.py tried by hand (deleted in Group 68.1): a "4KG" bundle of "1KG/Roll"
    refills is 4000 g, its total, never 1000 g a roll."""
    url = "https://www.amazon.com/dp/B0FCF11L7Q"
    title = ("SUNLU PETG Filament Refill 1.75mm 4KG, High Speed 3D Printer Filament Matte PETG Refill, "
             "No-Spool Filament Bundles for Reusable Spools Compatible with Bambu Labs, "
             "Pink/Orange/Yellow/Green 1KG/Roll")
    html = '<html><body><div data-asin="B0FCF11L7Q"><h2>%s</h2></div></body></html>' % title
    res = _amazon_search(url, html)
    assert len(res) == 1
    assert res[0]["weight"] == 4000.0 and res[0]["weight_is_default"] is False


def test_amazon_parser_invalid_query():
    # Should ignore non-amazon URLs to prevent accidental scraping loops
    res = AmazonParser.search("PLA Black")
    assert len(res) == 0

def test_threedfp_parser_matching():
    url = "https://3dfilamentprofiles.com/brand/polymaker/polyterra-pla-cotton-white"
    mock_html = """
    <html>
        <head><title>PolyTerra PLA Cotton White</title></head>
        <body>
            <h1>PolyMaker PolyTerra PLA</h1>
            <div style="background-color: #F8F8F8;">Color Box</div>
            <p>Density: 1.21 g/cm3</p>
            <p>Spool Weight: 140 g</p>
        </body>
    </html>
    """
    
    from external_parsers import ThreeDFPParser
    
    with patch('requests.get') as mock_get:
        mock_response = Mock()
        mock_response.ok = True
        mock_response.text = mock_html
        mock_get.return_value = mock_response
        
        res = ThreeDFPParser.search(url)
        
    assert len(res) == 1
    spool = res[0]
    
    assert spool["vendor"]["name"] == "PolyMaker"
    assert spool["material"] == "PLA"
    assert spool["density"] == 1.21
    assert spool["spool_weight"] == 140.0
    assert spool["weight"] == 1000.0  # Default metric
    # 24.K — 3DFP never extracts a real net weight, so the 1000g is ALWAYS a
    # guess and must be flagged.
    assert spool["weight_is_default"] is True
    assert spool["color_hex"] == "F8F8F8"
    assert spool["external_link"] == url

def test_threedfp_parser_invalid_query():
    from external_parsers import ThreeDFPParser
    res = ThreeDFPParser.search("PLA Black")
    assert len(res) == 0

def test_prusament_parser_weight_is_default_when_absent():
    """24.K — a Prusament page that omits the net weight makes the parser
    fall back to 1000g; weight_is_default must be True (parity with the
    L200 guard already pinned in test_prusament_scan.py)."""
    url = "https://prusament.com/spool/17705/abc123/"
    mock_html = """
    <html><body>
    <script>
    var spoolData = '{"ff_goods_id": 17705, "spool_weight": 250, "filament": {"name": "P PLA Mouse", "material": "PLA", "color_rgb": "#CCCCCC", "color_name": "Pearl Mouse"}}';
    </script>
    </body></html>
    """
    with patch('requests.get') as mock_get:
        mock_response = Mock()
        mock_response.ok = True
        mock_response.text = mock_html
        mock_get.return_value = mock_response
        res = PrusamentParser.search(url)

    assert len(res) == 1
    spool = res[0]
    assert spool["weight"] == 1000.0
    assert spool["weight_is_default"] is True
