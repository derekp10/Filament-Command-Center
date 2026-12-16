"""Routes for label printers and their print jobs (Group 70b.3).

The page's: the label printers (Settings lists them with their tokens, adds one,
renames one, makes its token again, takes it off the list), the print jobs (the list, a
job made from the print queue, cancel, print again, and a person saying a job FCC is
unsure of did print) and the labels' preview (Group 70b.2: each queued label drawn as
it prints). The helper's: take the next job for its printer, with its labels' pictures,
and say how it went. A helper sends its printer's token as `Authorization: Bearer <token>`;
a request with no token FCC knows gets nothing (401 / 403, in words the helper shows).
The work, and the rules, are label_jobs.py's.

Python 3.11 runtime (dev's image since Group 70b, and prod's stock python:3.11-slim).
"""
import time

from flask import request, jsonify, Response  # type: ignore

import base64

import label_jobs  # type: ignore
import label_raster  # type: ignore
import label_render  # type: ignore
import label_sources  # type: ignore
from app_core import app


def _body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _refused(e):
    return jsonify({"success": False, "error": e.code, "msg": e.words}), e.status


def _answer(**body):
    body.setdefault("success", True)
    body["server_now"] = time.time()
    return jsonify(body)


def _not_saved(saved):
    """The answer's warning when the printers file couldn't be written."""
    if saved:
        return None
    return ("FCC couldn't save its list of label printers, so this change is lost when FCC "
            "restarts. The server log (hub.log) says why.")


def _helper():
    """The printer whose token the request carries, or Refused (401 / 403)."""
    auth = request.headers.get('Authorization', '')
    token = auth[7:].strip() if auth[:7].lower() == 'bearer ' else ''
    if not token:
        raise label_jobs.Refused(
            'no_token', "This helper sent no token. Copy its label printer's token from FCC's "
            "Settings into the helper's settings.", 401)
    printer = label_jobs.printer_for_token(token)
    if printer is None:
        raise label_jobs.Refused(
            'bad_token', "FCC doesn't know this helper's token: it may be another FCC's, or its "
            "label printer's token was made again or the printer taken off the list. Copy the "
            "token again from FCC's Settings.", 403)
    return printer


# --- the page: label printers (Settings) ---------------------------------------

@app.route('/api/label_printers', methods=['GET'])
def api_label_printers():
    """The label printers, each with its token and when its helper last asked."""
    return _answer(printers=label_jobs.printers(with_tokens=True))


@app.route('/api/label_printers', methods=['POST'])
def api_label_printer_add():
    """Add a label printer: {name}. Answers it with its new token."""
    try:
        printer, saved = label_jobs.add_printer(_body().get('name'))
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(printer=printer, warning=_not_saved(saved))


@app.route('/api/label_printers/<pid>', methods=['PATCH'])
def api_label_printer_rename(pid):
    """Rename a label printer: {name}."""
    try:
        printer, saved = label_jobs.rename_printer(pid, _body().get('name'))
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(printer=printer, warning=_not_saved(saved))


@app.route('/api/label_printers/<pid>/new_token', methods=['POST'])
def api_label_printer_new_token(pid):
    """Make a label printer's token again: its helper's old copy is refused from now on."""
    try:
        printer, saved = label_jobs.new_token(pid)
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(printer=printer, warning=_not_saved(saved))


@app.route('/api/label_printers/<pid>', methods=['DELETE'])
def api_label_printer_remove(pid):
    """Take a label printer off the list (its waiting jobs are cancelled)."""
    try:
        out = label_jobs.remove_printer(pid)
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(cancelled=out["cancelled"], unsure=out["unsure"], warning=_not_saved(out["saved"]))


# --- the page: print jobs --------------------------------------------------------

@app.route('/api/label_jobs', methods=['GET'])
def api_label_jobs():
    """Every open print job and the newest finished ones, with the printers' names."""
    return _answer(jobs=label_jobs.jobs(), printers=label_jobs.printers())


def _made_words(made, not_queued, in_job):
    parts = []
    if made:
        n = sum(len(j["labels"]) for j in made)
        parts.append(f"{'1 label' if n == 1 else f'{n} labels'} sent to “{made[0]['printer_name']}”.")
    if not_queued:
        n = len(not_queued)
        parts.append(f"{'1 label wasn' if n == 1 else f'{n} labels weren'}'t in the print queue any more.")
    if in_job:
        n = len(in_job)
        parts.append(f"{'1 label is' if n == 1 else f'{n} labels are'} in a print job already.")
    if not made:
        parts.insert(0, "Nothing was sent to print:")
    return " ".join(parts)


@app.route('/api/label_jobs', methods=['POST'])
def api_label_jobs_make():
    """Print queued labels: {printer, keys: ["spool:57", "location:SHELF-1"]}, the keys
    the page showed. Makes one job per label size; a key the queue no longer holds, or
    that an open job holds, is left out and named."""
    body = _body()
    look = body.get('look')
    if look is None:
        look = label_sources.look()
    try:
        made, not_queued, in_job = label_jobs.make_jobs(body.get('printer'), body.get('keys'), look)
    except label_jobs.Refused as e:
        return _refused(e)
    msg = _made_words(made, not_queued, in_job)
    if not made:
        return jsonify({"success": False, "error": "nothing_to_print", "msg": msg,
                        "not_queued": not_queued, "in_job": in_job}), 409
    return _answer(jobs=made, not_queued=not_queued, in_job=in_job, msg=msg)


@app.route('/api/label_jobs/<jid>/cancel', methods=['POST'])
def api_label_job_cancel(jid):
    """Cancel a waiting job, or one FCC is unsure of (it didn't print)."""
    try:
        job = label_jobs.cancel(jid)
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(job=job)


@app.route('/api/label_jobs/<jid>/again', methods=['POST'])
def api_label_job_again(jid):
    """Print a failed, cancelled or unsure job again."""
    try:
        job = label_jobs.again(jid)
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(job=job)


@app.route('/api/label_jobs/<jid>/printed', methods=['POST'])
def api_label_job_printed(jid):
    """A person says a job FCC is unsure of did print: its labels leave the print queue."""
    try:
        job, removed = label_jobs.mark_printed(jid)
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(job=job, removed=removed)


# --- the helper ------------------------------------------------------------------

@app.route('/api/label_jobs/next', methods=['POST'])
def api_label_jobs_next():
    """A helper asks for work: the oldest waiting job for its printer, now taken, or
    `job: null`. Its asking is also how FCC knows the helper is there. With
    {"commands": true} (Group 70b.5) the answer also carries the whole job as the
    printer's own raster commands (`raster`, base64: label_raster.job_bytes), for a
    go-between that writes them to the printer's USB device."""
    try:
        printer = _helper()
    except label_jobs.Refused as e:
        return _refused(e)
    commands = _body().get('commands') is True
    who = {"id": printer["id"], "name": printer["name"]}
    for _try in range(20):              # a job whose every record is gone is cancelled: the next
        job = label_jobs.take_next(printer)
        if job is None:
            return _answer(printer=who, job=None, labels=[])
        try:
            drawn, gone = label_sources.draw(job["labels"], job["look"])
            labels = [dict(label_sources.describe(lab, label_render.print_png(lab)),
                           key=label_sources.key_of(item))
                      for item, labs in drawn for lab in labs]
            raster = None
            if commands and drawn:
                raster = base64.b64encode(label_raster.job_bytes(
                    [lab for _item, labs in drawn for lab in labs])).decode("ascii")
        except Exception as e:
            if isinstance(e, label_raster.Unprintable):
                words = f"FCC couldn't turn its labels into the printer's own commands: {e}"
                label_jobs.give_back(printer, job["id"], job["attempt"], words)
                return jsonify({"success": False, "error": "unprintable", "msg": words,
                                "server_now": time.time()}), 500
            words = getattr(e, 'words', None) or "FCC couldn't draw its labels: the server log says why."
            label_jobs.give_back(printer, job["id"], job["attempt"], words)
            if isinstance(e, label_render.Unavailable):
                return jsonify({"success": False, "error": "labels_unavailable", "msg": words,
                                "server_now": time.time()}), 503
            if isinstance(e, label_sources.Unread):
                return jsonify({"success": False, "error": "unread", "msg": words,
                                "server_now": time.time()}), 502
            raise
        if gone:
            job = label_jobs.drop_gone(printer, job["id"], gone)
            if job is None or job["state"] != "taken":
                continue
        if commands:
            return _answer(printer=who, job=job, labels=labels, raster=raster)
        return _answer(printer=who, job=job, labels=labels)
    return _answer(printer=who, job=None, labels=[])


@app.route('/api/label_jobs/hello', methods=['POST'])
def api_label_jobs_hello():
    """A helper says it is there without taking a job: {printer_says: why its printer
    isn't ready, or ''}. Settings shows it beside the printer. Answers how many jobs wait."""
    try:
        printer = _helper()
    except label_jobs.Refused as e:
        return _refused(e)
    says = _body().get('printer_says')
    waiting = label_jobs.hello(printer, says if isinstance(says, str) else "")
    return _answer(printer={"id": printer["id"], "name": printer["name"]}, waiting=waiting)


@app.route('/api/label_jobs/<jid>/report', methods=['POST'])
def api_label_job_report(jid):
    """A helper says how a job went: {attempt, printed: true} or {attempt, printed:
    false, words}."""
    try:
        printer = _helper()
        body = _body()
        printed = body.get('printed')
        if not isinstance(printed, bool):
            raise label_jobs.Refused('bad_report', "A report says printed: true or false.")
        job, removed = label_jobs.report(printer, jid, body.get('attempt'), printed, body.get('words'))
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(job=job, removed=removed)


# --- the labels' preview (Group 70b.2) ----------------------------------------

def _preview_request():
    """(items, look, scale) from the query: `key` (repeated: "spool:57", "filament:12",
    "location:SHELF-1"), `look` (r or copy; the Label look setting when left out) and
    `scale` (1 to 4). Raises Refused for a request FCC can't draw."""
    keys = request.args.getlist('key')
    if not keys:
        raise label_jobs.Refused('no_labels', "Name a label to draw: key=spool:57.")
    if len(keys) > label_sources.MAX_PREVIEW:
        raise label_jobs.Refused('too_many_labels',
                                 f"FCC draws {label_sources.MAX_PREVIEW} labels at most in one preview.")
    items = []
    for k in keys:
        item = label_sources.parse_key(k)
        if item is None:
            raise label_jobs.Refused('bad_key', f"{k!r} isn't a label FCC prints: spool:57, filament:12 "
                                                f"or location:SHELF-1.")
        items.append(item)
    look = request.args.get('look') or label_sources.look()
    if look not in label_jobs.LOOKS:
        raise label_jobs.Refused('bad_look', "FCC has no such label look: r or copy.")
    try:
        scale = int(request.args.get('scale') or 2)
    except ValueError:
        scale = 0
    if not 1 <= scale <= 4:
        raise label_jobs.Refused('bad_scale', "A preview's scale is 1 to 4.")
    return items, look, scale


def _draw_refused(e):
    if isinstance(e, label_render.Unavailable):
        return jsonify({"success": False, "error": "labels_unavailable", "msg": e.words}), 503
    return jsonify({"success": False, "error": "unread", "msg": e.words}), 502


@app.route('/api/labels/preview', methods=['GET'])
def api_labels_preview():
    """The queued labels these keys name, drawn as they print: each one's picture on its
    tape (a PNG, rows doubled so its dots are square, `scale` times bigger), its length and
    its words about itself (`cramped`, `missing`); a location gives its slot labels too.
    A record no longer there is listed in `gone`."""
    try:
        items, look, scale = _preview_request()
        drawn, gone = label_sources.draw(items, look)
    except label_jobs.Refused as e:
        return _refused(e)
    except (label_render.Unavailable, label_sources.Unread) as e:
        return _draw_refused(e)
    labels = [dict(label_sources.describe(lab, label_render.preview_png(lab, scale)),
                   key=label_sources.key_of(item))
              for item, labs in drawn for lab in labs]
    return _answer(look=look, labels=labels, gone=[{"key": k, "why": w} for k, w in gone])


@app.route('/api/labels/preview.png', methods=['GET'])
def api_labels_preview_png():
    """One label's picture as a PNG: the first key's label `n` (0 for its own; a location's
    slot labels follow it)."""
    try:
        items, look, scale = _preview_request()
        try:
            n = int(request.args.get('n') or 0)
        except ValueError:
            n = -1
        drawn, gone = label_sources.draw(items[:1], look)
    except label_jobs.Refused as e:
        return _refused(e)
    except (label_render.Unavailable, label_sources.Unread) as e:
        return _draw_refused(e)
    if gone:
        return jsonify({"success": False, "error": "gone",
                        "msg": f"{gone[0][0]} is no longer in Spoolman, so FCC can't draw its label."}), 404
    labs = drawn[0][1]
    if not 0 <= n < len(labs):
        return jsonify({"success": False, "error": "no_label",
                        "msg": f"That key has {len(labs)} label{'s' if len(labs) != 1 else ''}: n is 0 "
                               f"to {len(labs) - 1}."}), 404
    return Response(label_render.preview_png(labs[n], scale), mimetype='image/png')
