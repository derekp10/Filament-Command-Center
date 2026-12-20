# Group 70d — 🖨️ The Print Queue Window, Redesigned for Printing

> **Status: TODO, filed 2026-12-20** at Group 70c's picture walk, on Derek's word.
> **Place in the recommended order:** next after 70c (before 71).
> **Design first:** mockup pictures, then Derek's decisions one at a time, cold, with pictures. Built on its own branch, so Group 70c's window stays the working fallback.

## What Derek asked (2026-12-20)

- *"I feel like a lot of this flow is maybe cumbersome, and complicated to understand without some thought by the user. I feel like this could be a lot cleaner and easier to understand. I'm just at a loss for any good suggestions right now. I like what we have, but I think a lot of it only makes sense because where here developing it based on our goals first, and ease of use and read/understandibility second."*
- *"As for the label sets easier to use. I've looked at it though the pictures, and I'm already thinking at some point, I'm going to forget what a set is, and wonder what that even means. So we may want to work on that now, rather than later. you suggestion already sounds a bit better a set opening a plan, sounds a little better? I guess I'd need to see it, but probably tomorrow. I'm ok with a total re-design of the print queue window and how it works, it was simple for the time because it was a simple system, but now it's getting more complicated now that we can actually print from the printer, and we've got everything going to that small queue window, that was really ment for just dumping stuff into a CSV and p-touch, where quantities and what not could be changed as needed."*
- *"if 70c is what we got for now, we should probably merg that, and treat the re-design as its own branch? That way we can revert or drop if needed, and we maintain the working fallback if the re-design takes longer that expected, Or gets shelved for more time to cook, or ideas to come to mind."*

## The window today (after Groups 70, 70b and 70c)

`#queueModal` (`templates/components/modals_queue.html`; `inv_queue.js`, `inv_label_print.js`, `inv_label_sets.js`), a small window holding, top to bottom:

- This Browser's Label print buttons setting (its copy of ⚙️ Settings' select);
- the list: spools, filaments and places, each with − ×N + and ❌ (❌ asks first); a place folded, its blue summary line and ✏️ Change counts opening it in place, its labels nested with their own − ×N +, "What X sits in", and "also ×1 in X's entry";
- 🖨️ Print labels… (the print window: each label drawn as it prints, the printer, the look, the ticks), and the print jobs under it while the window is up (how far each has got, Cancel and its Stop question, the answers to a job FCC is unsure of);
- Overwrite CSV File and 📄 Send to P-Touch CSV (Batch);
- 🗑️ Clear Queue, and 🧵 Find Multi-Spool Filaments.

The 🏷️ Label Backlog is a window of its own; ⚙️ Settings holds the label printers, the look and 📍 Location Label Sets; the location window holds a place's two 🖨️; Edit Location a place's own choice.

## Directions to draw (Claude, 2026-12-20)

- **No "set" in any words a person reads.** A queued place reads as the place and what is inside it ("SHELF-1 and the 3 places inside it: 12 labels"); its counts open in a small window of its own (its labels as a tree, each − ×N +, a line saying ×0 leaves a label out, Done), from ✏️ Change counts, so the queue stays a plain list.
- **A window sized for printing,** with room for what waits, what is printing, and P-touch's CSV as a quieter export, instead of everything stacked in the small window.
- **One place to see, change and print:** perhaps the print window's drawn labels and the queue become one window.
- Ideas raised at the walk, for later or for these pictures: one 🖨️ in the location window that asks "Just SHELF-1's label, or SHELF-1 and the 12 labels inside it?", in place of two buttons with like names.

## Derek's answers

1. **The layout: B,** one bigger window doing the printing itself, the list beside a preview (2026-12-20, mockups A and B): *"Yeah, I like B. One thing is that we should probably put the printing status on top, so the user doesn't have to scroll on mobile. The buttons on mobile are a bit big in the lower section, we could try shortening the ptouch line to just export so each one doesn't go 2nd line on us. One thing with the how they will print, the location label gets clipped a bit, which reads as some of this won't print if the user things that's an exact example. I think we might want to investigate a preview window of the currently selected item, and possibly what's current printing from the printer maybe? Seeing the lable would definitely help a user decide if its the one they want to print."* So: what is printing at the top, with a small picture of the label printing now; 📄 Export for P-touch's CSV; a preview of the row picked, one whole label at a time, never cut off (a place's labels stepped ‹ 1 of 12 ›); on a phone, the row picked opens its label under it. Pictures: `.captures/g70d-mockups-2026-12-20/` (B2_desk, B2_phone; the first round A and B).

2. **What is printing, and what a Stop stops** (B3, then B4): *"because stop only works on next print, might make sense to have a preview of the one that stop would actually stop. (A current and next?)"*; then *"the drivers don't allow us to cancel one that's pending on the printer. So we see the two that print after the cancel, but we don't see what is getting canceled. Unless mechanically, things are dropping off the list as they print so it's more apparent on what is next to be sent?"* and *"The spacing for the window is a bit oof. I liked the size of the previous image (B2_desk), was thinking that current and next could just be on the right and left side of the text in that smaller version. ... I guess basically more b2 style for both phone and and desk, but more of the info from b3 when it comes to the print stop section."* So (B4): one compact line at the top, Now's picture on the left of its words and Next's on the right (a phone puts the two pictures above the words), the words naming the first label a Stop keeps from printing ("a stop lets these two finish, and CR-WLN-R2-SC2 and the 11 after it don't print"); each row of the list says where it stands (✓ printed, dimmed, its buttons hidden; 🖨️ printing: 4 of 12; ⏳ waiting).
3. **The preview's caption:** the ID, size and count on one line, each kept whole, the name balanced under them (*"The tidery preview caption is good."*).
4. **What a Stop stops, and a printed label printed again** (B5): *"Theres a sizable gap on the check mark on phone though. And If a re-print is needed no visible way to reprint on either phone or desk for something that printed already. ... I'm afraid that replacing the quantity with a check prevents a reprint if needed on something already printed. I do like the check though, and the idea of removeing buttons to clear up space once done is good. And all the status information is excelent. I'd like it for stop to actually show the label it will stop. Maybe we don't need to view current and next? It's nifty, but if space is valuable, it be nice to tell exactly what the stop actually stops."*; then, of B5's two ways, *"II is probably the better option on space (especially on phone)"*. So (B5 (ii)): the top line shows one picture, the label a Stop starts at ("A stop starts here", in a dashed red frame beside Stop…), and its words name the labels that finish anyway ("A stop lets CR-WLN-R1-SC4 and CR-WLN-R2-SC1 finish (the printer has them); CR-WLN-R2-SC2 and the 11 after it don't print."); no picture of the label printing now or the next one. A printed row keeps its ✓ printed, its lines starting under its swatch (no gap on a phone), and swaps its − ×N + and ❌ for one ↻ Print again, which puts that label back in the queue at ×1 (for the next Print: a running job takes nothing more). Pictures: B5ii_desk, B5ii_phone (B5i the other way).

## Decisions to ask (cold, one at a time, with pictures)

1. ~~The window's layout~~ (answered: B, above).
2. The words for a place and its labels.
3. ~~Where print jobs show~~ (answered by 2 and 4: one line at the top of the window. Claude's call, shown at the picture walk: a job FCC is unsure of, one Windows holds and one on another printer show on that line too, each with the buttons it has today).
4. ~~P-touch's CSV's place~~ (answered by 1: 📄 Export, in the window's foot).
5. The location window's 🖨️: two buttons, or one that asks.

Also shown at its picture walk, from 70c's calls not walked: the print window's one tick per place, ⚙️ Settings' kinds words, and Edit Location's 📍 In a label set.

## Files to touch (expected)

`templates/components/modals_queue.html`, `static/js/modules/inv_queue.js`, `static/js/modules/inv_label_print.js`, `static/js/modules/inv_label_sets.js`, `static/js/modules/help_texts.js`, perhaps `templates/components/modals_loc_mgr.html` and `inv_loc_mgr.js`, CLAUDE.md, and their tests (`tests/test_location_label_sets_page_70c.py`, `tests/test_label_*_70b*.py`, `tests/test_own_the_queue_70.py`, the help and contrast tests).
