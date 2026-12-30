"""FCC's whole dashboard in a browser with no network (Group 73): the page as the server draws it
(Flask's test client), its own scripts and style sheets from the checkout, and every request
answered here. The two libraries that come from a CDN are stood in for: Bootstrap (Modal,
Offcanvas and the rest a script asks for), SweetAlert2 and the QR codes.

    page = whole_page(isolated_page, {"/api/locations": [...]})

`answers`: {path prefix: the JSON it answers, or a callable of (method, path)}; the longest prefix
wins, and a path not in it answers {}. The posts a script sent are in `page.fcc_posts`, the errors
of the page's own scripts in `page.fcc_errors`.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from print_queue_page_harness import BOOTSTRAP_STAND_IN

HUB = Path(__file__).resolve().parents[1]
ORIGIN = "http://fcc.test"

BOOTSTRAP_CSS = BOOTSTRAP_STAND_IN + """
.d-none{display:none!important} .d-flex{display:flex} .offcanvas{display:none}
.offcanvas.show,.offcanvas.showing{display:block;position:fixed;top:0;right:0;width:40rem;height:100vh;z-index:1090}
.modal.show{position:fixed;inset:0;z-index:1055;overflow:auto}
"""

BOOTSTRAP_JS = r"""
(() => {
    const say = (el, what, kind) => el.dispatchEvent(new Event(`${what}.bs.${kind}`, { bubbles: true, cancelable: true }));
    const of = (el) => (typeof el === 'string' ? document.querySelector(el) : el);
    const kinds = {};
    const make = (kind) => {
        const made = new Map();
        kinds[kind] = class {
            constructor(el, opts) { this._element = of(el); this._config = opts || {}; if (this._element) made.set(this._element, this); }
            static getInstance(el) { return made.get(of(el)) || null; }
            static getOrCreateInstance(el, opts) { return made.get(of(el)) || new kinds[kind](el, opts); }
            show() {
                const el = this._element;
                if (!el || el.classList.contains('show')) return;
                if (!say(el, 'show', kind)) return;
                el.classList.add('show');
                if (kind === 'modal') el.style.display = 'block';
                say(el, 'shown', kind);
            }
            hide() {
                const el = this._element;
                if (!el || !el.classList.contains('show')) return;
                if (!say(el, 'hide', kind)) return;
                el.classList.remove('show');
                if (kind === 'modal') el.style.display = 'none';
                say(el, 'hidden', kind);
            }
            toggle() { if (this._element && this._element.classList.contains('show')) this.hide(); else this.show(); }
            handleUpdate() {} dispose() { made.delete(this._element); } update() {} enable() {} disable() {} setContent() {}
        };
        return kinds[kind];
    };
    window.bootstrap = { Modal: make('modal'), Offcanvas: make('offcanvas'), Tooltip: make('tooltip'), Popover: make('popover'),
        Toast: make('toast'), Collapse: make('collapse'), Dropdown: make('dropdown'), Tab: make('tab') };
    // In the capture phase, and before any of FCC's own, as Bootstrap's are.
    document.addEventListener('click', (e) => {
        const b = e.target && e.target.closest ? e.target.closest('[data-bs-dismiss]') : null;
        const el = b && b.closest('.' + b.dataset.bsDismiss);
        if (el) kinds[b.dataset.bsDismiss].getOrCreateInstance(el).hide();
    }, true);
})();
"""

SWAL_JS = r"""
window.Swal = {
    fire(o) {
        const opts = o || {};
        // As the real one: a popup fired over another takes its place, whose willClose never runs.
        if (this._popup) { this._popup.parentNode.remove(); this._popup = null; this._replaced({ isConfirmed: false, isDismissed: true }); }
        return new Promise((resolve) => {
            const box = document.createElement('div');
            box.className = 'swal2-container';
            box.style.cssText = 'position:fixed;inset:0;z-index:15000;background:rgba(0,0,0,.6)';
            const popup = document.createElement('div');
            popup.className = 'swal2-popup ' + ((opts.customClass && opts.customClass.popup) || '');
            popup.style.cssText = 'position:relative;margin:3rem auto;width:36rem;background:#222;color:#fff;padding:1rem';
            popup.tabIndex = -1;
            popup.innerHTML = `<h2 class="swal2-title">${opts.title || ''}</h2><div class="swal2-html-container">${opts.html || opts.text || ''}</div>`
                + `<button type="button" class="swal2-confirm">${opts.confirmButtonText || 'OK'}</button>`
                + (opts.showCancelButton ? `<button type="button" class="swal2-cancel">${opts.cancelButtonText || 'Cancel'}</button>` : '');
            box.appendChild(popup);
            // As the real one's default (stopKeydownPropagation): the page never hears the popup's keys.
            if (opts.stopKeydownPropagation !== false) popup.addEventListener('keydown', (e) => e.stopPropagation());
            (typeof opts.target === 'string' ? document.querySelector(opts.target) : opts.target || document.body).appendChild(box);
            const done = (answer) => {
                if (window.Swal._popup !== popup) return;
                if (opts.willClose) opts.willClose(popup);
                box.remove(); window.Swal._popup = null; resolve(answer);
            };
            Object.assign(window.Swal, { _popup: popup, _done: done, _opts: opts, _replaced: resolve });
            popup.querySelector('.swal2-confirm').onclick = async () => {
                const value = opts.preConfirm ? await opts.preConfirm() : true;
                if (value !== false) done({ isConfirmed: true, value });
            };
            const no = popup.querySelector('.swal2-cancel');
            if (no) no.onclick = () => done({ isConfirmed: false, isDismissed: true });
            if (opts.didOpen) opts.didOpen(popup);
        });
    },
    getPopup() { return this._popup || null; },
    getContainer() { return this._popup ? this._popup.parentNode : null; },
    getConfirmButton() { return this._popup && this._popup.querySelector('.swal2-confirm'); },
    getCancelButton() { return this._popup && this._popup.querySelector('.swal2-cancel'); },
    isVisible() { return !!this._popup; },
    clickConfirm() { this.getConfirmButton().click(); },
    clickCancel() { if (this.getCancelButton()) this.getCancelButton().click(); },
    close(answer) { if (this._done) this._done(answer || { isConfirmed: false, isDismissed: true }); },
    showValidationMessage() {}, resetValidationMessage() {}, update() {}, stopTimer() {}, resumeTimer() {},
};
"""

QR_JS = r"""
window.QRCode = function QRCode(el, o) { const n = typeof el === 'string' ? document.getElementById(el) : el;
    if (n) n.setAttribute('data-qr', typeof o === 'string' ? o : (o && o.text) || ''); };
window.QRCode.CorrectLevel = { L: 1, M: 0, Q: 3, H: 2 };
window.QRCode.prototype.clear = () => {}; window.QRCode.prototype.makeCode = () => {};
"""

_KINDS = {".js": "application/javascript", ".css": "text/css", ".png": "image/png", ".svg": "image/svg+xml",
          ".ico": "image/x-icon", ".json": "application/json"}


def _answer(answers, method, path):
    best = max((k for k in answers if path.startswith(k)), key=len, default=None)
    said = answers[best] if best is not None else {}
    return said(method, path) if callable(said) else said


def whole_page(page, answers=None, config=None):
    import app
    import config_loader
    with patch.object(config_loader, "load_config", return_value=dict(config or {})):
        html = app.app.test_client().get("/").get_data(as_text=True)
    said = dict(answers or {})
    page.fcc_posts, page.fcc_errors, page.fcc_answers = [], [], said
    page.on("pageerror", lambda e: page.fcc_errors.append(str(e)))

    def serve(route):
        url = route.request.url
        if not url.startswith(ORIGIN):
            body = (BOOTSTRAP_JS if "bootstrap.bundle" in url else SWAL_JS if "sweetalert2" in url
                    else QR_JS if "qrcode" in url else BOOTSTRAP_CSS if "bootstrap.min.css" in url else "")
            route.fulfill(status=200, body=body, content_type="text/css" if ".css" in url else "application/javascript")
            return
        path = url[len(ORIGIN):]
        if path in ("", "/"):
            route.fulfill(status=200, content_type="text/html", body=html)
        elif path.startswith("/static/"):
            f = HUB / path.split("?")[0].lstrip("/")
            if f.is_file():
                route.fulfill(status=200, body=f.read_bytes(), content_type=_KINDS.get(f.suffix, "application/octet-stream"))
            else:
                route.fulfill(status=404, body="")
        else:
            method = route.request.method
            if method != "GET":
                page.fcc_posts.append((method, path, route.request.post_data))
            route.fulfill(status=200, content_type="application/json", body=json.dumps(_answer(said, method, path)))

    page.route("**/*", serve)
    page.goto(ORIGIN + "/")
    page.wait_for_function("() => typeof window.fccHelpContextKey === 'function' && typeof window.registerHelp === 'function'")
    return page
