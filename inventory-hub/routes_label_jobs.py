"""Routes for label printers and their print jobs (Group 70b.3).

The page's: the label printers (Settings lists them with their tokens, adds one,
renames one, makes its token again, takes it off the list) and the print jobs (the
list, a job made from the print queue, cancel, print again, and a person saying a job
FCC is unsure of did print). The helper's: take the next job for its printer, and say
how it went. A helper sends its printer's token as `Authorization: Bearer <token>`;
a request with no token FCC knows gets nothing (401 / 403, in words the helper shows).
The work, and the rules, are label_jobs.py's.

Python 3.9 runtime (the container image): keep syntax 3.9-safe.
"""
import time

from flask import request, jsonify  # type: ignore

import label_jobs  # type: ignore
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
    try:
        made, not_queued, in_job = label_jobs.make_jobs(body.get('printer'), body.get('keys'))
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
    `job: null`. Its asking is also how FCC knows the helper is there."""
    try:
        printer = _helper()
    except label_jobs.Refused as e:
        return _refused(e)
    job = label_jobs.take_next(printer)
    return _answer(printer={"id": printer["id"], "name": printer["name"]}, job=job)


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
