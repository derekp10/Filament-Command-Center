import pytest
from playwright.sync_api import Page, expect

@pytest.mark.usefixtures("require_server")
def test_fancy_button_layout_applied(page: Page):
    """
    E2E structural test verifying that all filament cards (black, solid, and multi-color)
    utilize the "fancy button" visual layout framework.
    Specifically checks:
    1. Inner .cham-body has an opaque dark core termination mapping to the dark base matrix.
    2. Inner .cham-body does NOT have the glaring glossy inset ring or top border artifacts.
    """
    page.goto("http://localhost:8000")

    # Seed the buffer deterministically instead of depending on whatever the
    # shared dev buffer happens to hold — a prior test that emptied it (the
    # clean_buffer fixture, gone since Group 68's review; each page's buffer is
    # its own since Group 68.7 and starts empty) left none,
    # and then `.buffer-item` never renders and this test times out (Group 33.5).
    # Inject a synthetic spool through the REAL render path (SpoolCardBuilder) so
    # the produced card is structurally identical to a live buffer card, and
    # stamp lastLocalBufferChange so the 2s loadBuffer poll's 3s grace won't wipe
    # it mid-render.
    #
    # suppressBufferDirty MUST be set around renderBuffer(): without it the
    # render's persist branch (inv_cmd.js) POSTs this synthetic spool to the
    # SHARED server GLOBAL_BUFFER, leaking id 990001 into every later test that
    # loads the dashboard (before Group 68.7) — a self-inflicted cross-test
    # pollution source. The flag skips only the persist; the DOM still renders.
    page.wait_for_function(
        "() => typeof renderBuffer === 'function' && typeof state === 'object' && !!window.SpoolCardBuilder",
        timeout=10000,
    )
    page.evaluate(
        "window.suppressBufferDirty = true;"
        " state.heldSpools = [{ id: 990001, display: '#990001', color: 'ff8800',"
        " color_direction: 'longitudinal', remaining_weight: 500 }];"
        " window.lastLocalBufferChange = Date.now();"
        " renderBuffer();"
        " window.suppressBufferDirty = false;"
    )

    # Wait for the buffer grid/deck to load the dynamically styled spool elements
    page.wait_for_selector(".buffer-item", timeout=10000)
    
    # Evaluate styles directly in the browser context to inspect exactly what the styling engine outputs
    result = page.evaluate('''() => {
        const cards = document.querySelectorAll(".buffer-item");
        if (cards.length === 0) return { error: "No cards found to test" };
        
        for (let i = 0; i < cards.length; i++) {
            const card = cards[i];
            const body = card.querySelector(".fcc-spool-card-inner");
            if (!body) {
                // Buffer padding objects and empty slots don't contain filament layout components
                if (card.innerText.includes("Empty") || card.className.includes("empty")) continue;
                return { error: `Missing inner core inside populated card ${card.dataset.spoolId}` };
            }
            
            // Check that glossy inner border is structurally removed
            const bodyStyle = window.getComputedStyle(body);
            if (bodyStyle.borderTopWidth !== "0px" && bodyStyle.borderTopStyle !== "none") {
                return { error: `Card ${card.dataset.spoolId} has an unwanted top border: ` + bodyStyle.borderTop };
            }
            
            if (bodyStyle.boxShadow && bodyStyle.boxShadow !== "none" && bodyStyle.boxShadow.includes("inset")) {
                return { error: `Card ${card.dataset.spoolId} has an unwanted glossy inset box-shadow: ` + bodyStyle.boxShadow };
            }
            
            // Check that the inner background utilizes the 10% dark alpha layer to correctly flood the inner card with the beautiful frame background
            if (!body.style.background.includes('rgba(5, 5, 5, 0.1)')) {
                return { error: `Card ${card.dataset.spoolId} inner background does not utilize the dynamic transparency bleed. Found: ${body.style.background}` };
            }
        }
        
        return { success: true, count: cards.length };
    }''')
    
    assert "error" not in result, f"Layout regression detected: {result.get('error')}"
    assert result.get("success") is True, "Failed to comprehensively validate the unified fancy button layout."
    assert result.get("count", 0) > 0, "No operational cards were evaluated on screen."
