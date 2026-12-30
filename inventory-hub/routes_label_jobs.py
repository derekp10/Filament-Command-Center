"""Routes for label printers and their print jobs (Group 70b.3).

The page's: the label printers (Settings lists them with their tokens, adds one,
renames one, makes its token again, takes it off the list), the print jobs (the list, a
job made from the print queue, cancel, print again, and a person saying a job FCC is
unsure of did print) and the labels' preview (Group 70b.2: each queued label drawn as
it prints). The helper's: take the next job for its printer, with its labels' pictures,
say how far it has got while it prints it, and say how it went. A helper sends its
printer's token as `Authorization: Bearer <token>`;
a request with no token FCC knows gets nothing (401 / 403, in words the helper shows).
The work, and the rules, are label_jobs.py's.

Group 70e: the helper's set-up. /label-helper/<printer> is the text Settings' one line fetches
and runs on the PC the label printer is plugged into, /label-helper/<printer>/file the same as a
file to double-click, and /api/label_helper/files the helper's files it installs
(label_helper_files.py). As it installs, it claims the printer for that PC
(/api/label_printers/<pid>/claim, which gives it its token); taken off a PC, the helper says
goodbye. Each ask of a helper says the PC it runs on and which files it is, and each answer which
ones FCC hands out now.

Group 70b.7: a helper that sends the printer's own commands and says `helper` 2 or more
gets a job's pictures one at a time (`raster_open`, `raster_bodies`, `raster_close`; each
label with its `index`, `copy` and `part`), says after each which pictures are out and
which is printing, and hears what FCC still wants printed (`todo`), so each copy leaves the
print queue as it prints and a person can stop the job part-way. Any other helper gets
today's answer.

Python 3.11 runtime (dev's image since Group 70b, and prod's stock python:3.11-slim).
"""

from flask import Response, request, jsonify  # type: ignore

import base64

import label_helper_files  # type: ignore
import label_jobs  # type: ignore
import label_raster  # type: ignore
import label_render  # type: ignore
import label_sets  # type: ignore
import label_sources  # type: ignore
import print_queue_store  # type: ignore
import state  # type: ignore
from app_core import app


def _body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _refused(e):
    return jsonify({"success": False, "error": e.code, "msg": e.words}), e.status


def _answer(**body):
    body.setdefault("success", True)
    body["server_now"] = label_jobs._now()      # one clock with a job's done_at: the page compares them
    return jsonify(body)


def _not_saved(saved):
    """The answer's warning when the printers file couldn't be written."""
    if saved:
        return None
    return ("FCC couldn't save its list of label printers, so this change is lost when FCC "
            "restarts. The server log (hub.log) says why.")


def _helper(names_itself=False, look=False):
    """The printer whose token the request carries, or Refused (401 / 403). `names_itself`: one of
    the two asks that say which helper it is (`pc`, `files`). `look`: not the helper that runs."""
    auth = request.headers.get('Authorization', '')
    token = auth[7:].strip() if auth[:7].lower() == 'bearer ' else ''
    if not token:
        raise label_jobs.Refused(
            'no_token', "This helper sent no token. Copy its label printer's token from FCC's "
            "Settings into the helper's settings.", 401)
    printer = label_jobs.printer_for_token(token)
    if printer is None:
        raise label_jobs.Refused('bad_token', _why_refused(label_jobs.refused_token(token)), 403)
    if not look:
        label_jobs.heard(printer, _body() if names_itself else None)
    return printer


def _why_refused(gone):
    """Why FCC takes a helper's token no more, for its window (Group 70e): where its label printer
    is set up now, when FCC knows the token was that printer's once."""
    if gone is None:
        return ("FCC doesn't know this helper's token: its label printer was taken off FCC's list, or "
                "the helper is another FCC's. Set this PC up again from FCC's Settings, Label Printers.")
    the = label_jobs.the_printer(gone["name"])
    the = the[:1].upper() + the[1:]
    if gone["why"] == "moved":
        here = label_jobs._clean_pc(_body().get('pc'))
        if gone["pc"] and here and gone["pc"] != here:
            return f"{the} is set up on {gone['pc']} now, so this helper no longer prints for it."
        again = " on this PC" if gone["pc"] and gone["pc"] == here else ""
        return f"{the} was set up again{again}, so this older helper no longer prints for it."
    if gone["why"] == "new_token":
        return (f"{the} has a new token in FCC, so this helper's old one no longer works. Set this PC up "
                f"again from FCC's Settings, Label Printers.")
    return (f"{the}'s helper was removed, so FCC gives this one no labels. Set a PC up again from FCC's "
            f"Settings, Label Printers.")


def _for_helper(printer, **body):
    """An answer to a helper: which printer it is, and which of its files FCC hands out now (Group
    70e: its icon then offers the newer one)."""
    return _answer(printer={"id": printer["id"], "name": printer["name"]},
                   helper_files=label_helper_files.version(), **body)


def _status_said(body):
    """What a go-between that sends the printer's own commands read of its printer (Group
    70b.5): `printer_status`, the printer's 32-byte status as hex, put in words here, by
    label_raster.read_status, so a helper on a PC, a Pi or the NAS words nothing itself.
    None when it sent none, else (ok, words)."""
    raw = body.get('printer_status')
    if raw is None:
        return None
    try:
        got = label_raster.read_status(bytes.fromhex(raw) if isinstance(raw, str) else b'')
    except ValueError:
        return False, ("The printer's status couldn't be read: it didn't answer as a Brother "
                       "label printer does.")
    return got["ok"], got["words"]


def _sentence(words):
    """A helper's words as a sentence, to follow the printer's own."""
    w = words.strip() if isinstance(words, str) else ''
    if not w:
        return ''
    w = w[0].upper() + w[1:]
    return w if w[-1] in '.!?' else w + '.'


# --- the page: label printers (Settings) ---------------------------------------

@app.route('/api/label_printers', methods=['GET'])
def api_label_printers():
    """The label printers, each with its token, when its helper last asked, the PC it runs on and
    the address of its set-up (`set_up`, a path of this FCC); which of the helper's files this FCC
    hands out (`helper_files`, '' when it can't read them); and the address the set-up is told
    (`address`, null when FCC can't tell it): behind a proxy that hides it, another than the
    page's own."""
    try:
        got = label_jobs.printers(with_tokens=True)
    except label_jobs.Refused as e:
        return _refused(e)
    for p in got:
        p["set_up"] = "/label-helper/" + label_helper_files.address(p, got)
    return _answer(printers=got, helper_files=label_helper_files.version(), address=_own_address())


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


# --- the helper's set-up (Group 70e.2) ---------------------------------------------

def _script(words):
    """A text for PowerShell, or for a person to read (app_core keeps every answer out of caches: it
    holds this FCC's address)."""
    return Response(words, mimetype='text/plain')


def _own_address():
    """FCC's address as this request asked it, or None when it isn't plainly one."""
    # Behind a proxy that speaks https to the person, FCC itself is asked over http; two proxies each
    # add theirs ("https, http"), the person's first. The Host as it was sent: Werkzeug's own
    # reading of it is '' for a name with an underscore (my_nas).
    said = request.headers.get('X-Forwarded-Proto', '').split(',')[0].strip().lower()
    return label_helper_files.fcc_address('https' if said == 'https' else request.scheme,
                                          request.headers.get('Host', '').strip())


def _set_up_for(which):
    """(printer, FCC's address as it was asked, the address of this printer's text), or
    Refused / label_helper_files.Missing in words."""
    found = label_jobs.printers()
    printer = label_helper_files.find(which, found)
    if printer is None:
        raise label_jobs.Refused('no_printer', "FCC has no such label printer any more: open its Settings, Label "
                                               "Printers, and copy the line shown there.", 404)
    fcc = _own_address()
    if fcc is None:
        raise label_jobs.Refused('bad_address', "FCC couldn't tell its own address from this request, so it can't "
                                                "hand out the set-up.", 400)
    label_helper_files.files()          # raises Missing here, in words, rather than half-way through the set-up
    return printer, fcc, f"/label-helper/{label_helper_files.address(printer, found)}"


@app.route('/label-helper/<which>', methods=['GET'])
def label_helper_set_up(which):
    """The text Settings' line runs on the PC a label printer is plugged into ("irm <this> | iex"),
    and what a person reads first. It holds no token and changes nothing in FCC by itself. A
    printer that isn't there answers a text that says so: PowerShell shows an HTTP error as a wall of
    red."""
    try:
        printer, fcc, path = _set_up_for(which)
        return _script(label_helper_files.set_up_script(printer, fcc, path))
    except (label_jobs.Refused, label_helper_files.Missing) as e:
        return _script(label_helper_files.say_script(e.words))


@app.route('/label-helper/<which>/file', methods=['GET'])
def label_helper_set_up_file(which):
    """The same as a file to double-click, for a person who would rather not paste a line into
    PowerShell."""
    try:
        _printer, fcc, path = _set_up_for(which)
    except label_jobs.Refused as e:
        return _refused(e)
    except label_helper_files.Missing as e:
        return jsonify({"success": False, "error": "no_files", "msg": e.words}), 503
    return Response(label_helper_files.set_up_cmd(fcc + path), mimetype='application/octet-stream',
                    headers={"Content-Disposition": f'attachment; filename="{label_helper_files.CMD_NAME}"'})


@app.route('/api/label_helper/files', methods=['GET'])
def api_label_helper_files():
    """The helper's files, for its set-up and its updates: {version, files: [{name, body}]}, each
    body base64. Never its settings file."""
    try:
        return _answer(**label_helper_files.as_json())
    except label_helper_files.Missing as e:
        return jsonify({"success": False, "error": "no_files", "msg": e.words}), 503


@app.route('/api/label_helper/files/<name>', methods=['GET'])
def api_label_helper_file(name):
    """One of the helper's files as text, to read before running the set-up."""
    try:
        text = label_helper_files.as_text(name)
    except label_helper_files.Missing as e:
        return _script(e.words), 503
    if text is None:
        return _script("The label helper has no such file."), 404
    return _script(text)


@app.route('/api/label_printers/<pid>/claim', methods=['POST'])
def api_label_printer_claim(pid):
    """The set-up takes a label printer for the PC it runs on: {pc, sure}. Answers the printer
    with a new token for its helper. 409 `printing` while it prints, and 409 `elsewhere` when
    it is set up on another PC, until the person on this one said so (`sure`)."""
    body = _body()
    try:
        printer, saved = label_jobs.claim(pid, body.get('pc'), body.get('sure') is True)
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(printer={k: printer[k] for k in ("id", "name", "token")}, warning=_not_saved(saved),
                   helper_files=label_helper_files.version())


# --- the page: print jobs --------------------------------------------------------

@app.route('/api/label_jobs', methods=['GET'])
def api_label_jobs():
    """Every open print job and the newest finished ones, with the printers' names."""
    try:
        return _answer(jobs=label_jobs.jobs(), printers=label_jobs.printers())
    except label_jobs.Refused as e:
        return _refused(e)


def _made_words(made, not_queued, in_job):
    parts = []
    if made:
        # Copies counted, as the Activity Log, the Print button and the tape count them (the
        # review of Group 70b: #57 ×3 said "1 label sent").
        n = sum(print_queue_store.copies_of(i) for j in made for i in j["labels"])
        parts.append(f"{'1 label' if n == 1 else f'{n} labels'} sent to {label_jobs.the_printer(made[0]['printer_name'])}.")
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
    the page showed. Makes one job of them all, every label size together (Derek's D5,
    2026-12-18; label_jobs.make_jobs); a key the queue no longer holds, or that an open
    job holds, is left out and named."""
    body = _body()
    look = body.get('look')
    if look is None:
        look = label_sources.look()
    try:
        made, not_queued, in_job, sets_out = label_jobs.make_jobs(body.get('printer'), body.get('keys'), look,
                                                                  shown=body.get('shown'))
    except label_jobs.Refused as e:
        return _refused(e)
    msg = _made_words(made, not_queued, in_job)
    # The queued sets it left out, said (the review of the 70 series: a set at ×0, or whose
    # place left the locations file, was dropped without a word).
    skipped = label_jobs.set_skip_words(sets_out["empty"], sets_out["gone"])
    if skipped:
        msg = f"{msg} {skipped}".strip()
    if not made:
        return jsonify({"success": False, "error": "nothing_to_print", "msg": msg,
                        "not_queued": not_queued, "in_job": in_job, "sets_left_out": sets_out}), 409
    return _answer(jobs=made, not_queued=not_queued, in_job=in_job, sets_left_out=sets_out, msg=msg)


@app.route('/api/label_jobs/<jid>/cancel', methods=['POST'])
def api_label_job_cancel(jid):
    """Cancel a waiting job, one FCC is unsure of (it didn't print), or one its helper
    says Windows is holding (its helper cancels it there at its next word). Group 70b.7: a
    job printing through Windows too, and a job printing one copy at a time, which stops
    once its printer has printed the labels it has (a place's copy under way with its slots'
    labels): {take_off: true} takes the labels it doesn't print off the print queue, else
    they stay."""
    try:
        job = label_jobs.cancel(jid, take_off=_body().get('take_off') is True)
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
    """A person says a job FCC is unsure of did print: its labels leave the print queue
    (Group 70b.7: for a job printed one copy at a time, the labels FCC couldn't confirm,
    which its words name; the job's `words` say which left, for the page's toast)."""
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
    {"commands": true} (Group 70b.5) the answer also carries the job as the printer's own
    raster commands, one piece per picture in `labels`' order (`raster_pages`, each
    base64: label_raster.job_pages), for a go-between that writes them to the printer's
    USB device one at a time, waiting for the printer to say each printed. Such a
    go-between sends what its printer just said (`printer_status`, its 32 bytes as hex):
    a printer that can't print FCC's labels now takes no job, and FCC keeps the printer's
    words for Settings, as a hello does (`printer_ok`, `printer_says`). With {"helper": 2}
    as well (Group 70b.7) it gets the pictures one at a time instead (_take_job)."""
    try:
        printer = _helper(names_itself=True)
        return _take_job(printer, _body())
    except label_jobs.Refused as e:
        return _refused(e)


def _take_job(printer, body):
    """api_label_jobs_next's work, once its helper is known (a refusal of label_jobs,
    such as a file FCC can't open for now, is answered in words by its caller). Group
    70b.7: a helper that sends the printer's own commands and says `helper` 2 or more gets
    each picture on its own (`raster_open`, then `raster_bodies` in `labels`' order, each a
    page with no print command, so it ends each as FCC's answers say, and `raster_close`,
    the blank page that ends a job stopped part-way), and each label says which picture it
    is (`index`), of which copy (`copy`, from 1) and which part of that copy (`part`: a
    place's own label is part 0, its slots' labels after it). Any other helper gets today's
    answer."""
    commands = body.get('commands') is True
    helper = body.get('helper')
    helper = helper if isinstance(helper, int) and not isinstance(helper, bool) and helper >= 0 else 0
    said = _status_said(body)
    if said is not None and not said[0]:
        label_jobs.hello(printer, said[1])
        return _for_helper(printer, job=None, labels=[], printer_ok=False, printer_says=said[1])
    for _try in range(20):              # a job whose every record is gone is cancelled: the next
        job = label_jobs.take_next(printer, {"commands": commands, "helper": helper})
        if job is None:
            return _for_helper(printer, job=None, labels=[])
        try:
            drawn, gone = label_sources.draw(job["labels"], job["look"])
            # A label queued for several copies prints that many times, each copy all its
            # pictures (a place's label and its slots' labels), one after another
            # (Group 70b.6).
            pictures = [(item, lab, copy, part) for item, labs in drawn
                        for copy in range(1, print_queue_store.copies_of(item) + 1)
                        for part, lab in enumerate(labs)]
            labels = [dict(label_sources.describe(lab, label_render.print_png(lab)),
                           key=label_sources.key_of(item))
                      for item, lab, _copy, _part in pictures]
        except Exception as e:
            words = getattr(e, 'words', None) or "FCC couldn't draw its labels: the server log (hub.log) says why."
            label_jobs.give_back(printer, job["id"], job["attempt"], words)
            if isinstance(e, label_render.Unavailable):
                return jsonify({"success": False, "error": "labels_unavailable", "msg": words,
                                "server_now": label_jobs._now()}), 503
            if isinstance(e, label_sources.Unread):
                return jsonify({"success": False, "error": "unread", "msg": words,
                                "server_now": label_jobs._now()}), 502
            # Anything else: in hub.log, as the words promise, and an answer in words (the
            # review of Group 70b: it was Flask's HTML 500, which the helper read as FCC not
            # answering, and hub.log had nothing).
            state.logger.exception(f"Labels: couldn't draw job {job['id']}'s labels")
            return jsonify({"success": False, "error": "draw_failed", "msg": words,
                            "server_now": label_jobs._now()}), 500
        if gone:
            job = label_jobs.drop_gone(printer, job["id"], gone)
            if job is None or job["state"] != "taken":
                continue
        # The try's plan, in the order its pictures print (Group 70b.7): FCC clears each copy
        # as it prints, and leaves out copies the queue no longer wants.
        plan = [[label_sources.key_of(item), print_queue_store.copies_of(item), len(labs)]
                for item, labs in drawn if labs]
        job = label_jobs.set_plan(printer, job["id"], job["attempt"], plan)
        if job is None:
            continue
        names = label_jobs.names_of(job)        # for the helper's own window
        if not commands:
            return _for_helper(printer, job=job, labels=labels, names=names)
        labs = [lab for _item, lab, _copy, _part in pictures]
        try:
            if job.get("follows") and labs:
                for i, (_item, _lab, copy, part) in enumerate(pictures):
                    labels[i].update(index=i, copy=copy, part=part)
                return _for_helper(printer, job=job, labels=labels, names=names,
                                   raster_open=_b64(label_raster.opening()),
                                   raster_bodies=[_b64(b) for b in label_raster.page_bodies(labs)],
                                   raster_close=_b64(label_raster.closing_page()))
            raster_pages = [_b64(piece) for piece in label_raster.job_pages(labs)] if labs else None
        except label_raster.Unprintable as e:
            words = f"FCC couldn't turn its labels into the printer's own commands: {e}"
            label_jobs.give_back(printer, job["id"], job["attempt"], words)
            return jsonify({"success": False, "error": "unprintable", "msg": words,
                            "server_now": label_jobs._now()}), 500
        return _for_helper(printer, job=job, labels=labels, names=names, raster_pages=raster_pages)
    return _for_helper(printer, job=None, labels=[])


def _b64(data):
    return base64.b64encode(data).decode("ascii")


@app.route('/api/label_jobs/hello', methods=['POST'])
def api_label_jobs_hello():
    """A helper says it is there without taking a job: {printer_says: why its printer
    isn't ready, or ''}. Settings shows it beside the printer. Answers how many jobs wait.
    A go-between that sends the printer's own commands may send `printer_status` (its 32
    bytes as hex) instead: FCC words it, and answers `printer_ok` and `printer_says`.
    `look: true` asks the same without being the helper that runs (the set-up, asking whose
    helper it found; a check by hand): FCC keeps nothing of it (the review of Group 70e:
    Settings said "Its helper is running" for a minute after each)."""
    body = _body()
    look = body.get('look') is True
    try:
        printer = _helper(names_itself=True, look=look)
    except label_jobs.Refused as e:
        return _refused(e)
    says = body.get('printer_says')
    says = says if isinstance(says, str) else ""
    said = _status_said(body)
    if said is not None and not said[0]:
        says = said[1]
    try:
        waiting = label_jobs.hello(printer, says, look=look)
    except label_jobs.Refused as e:
        return _refused(e)
    extra = {} if said is None else {"printer_ok": said[0] and not says.strip(), "printer_says": says.strip()}
    return _for_helper(printer, waiting=waiting, **extra)


@app.route('/api/label_jobs/goodbye', methods=['POST'])
def api_label_jobs_goodbye():
    """A helper is being taken off its PC (Group 70e.2): {pc}. FCC forgets that PC, so Settings
    shows how to set one up again, and takes its token no more."""
    try:
        saved = label_jobs.goodbye(_helper(), _body().get('pc'))
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(warning=_not_saved(saved))


@app.route('/api/label_jobs/<jid>/progress', methods=['POST'])
def api_label_job_progress(jid):
    """A helper says how far a job it is printing has got: {attempt, printed, of, held},
    the labels printed so far of the pictures it prints, and why Windows is holding it
    ('' when it isn't). It keeps the job from turning unsure while it prints a long one,
    and the page's job list shows it (label_jobs.progress). `cancel: true` in the answer
    says a person cancelled it (while Windows held it or printed it, or, Group 70b.7, while
    its helper printed it one copy at a time): the helper cancels it in Windows' print queue,
    or stops once its printer has printed the labels it has, and reports how it ended. A
    stopped job whose place's copy is under way hears it only once `todo` (the rest of that
    copy) is sent: a stop never cuts a place's copy part-way (the check of the review of
    Group 70b.7). A refusal (409: a person answered for the job,
    or it is an earlier try) tells the helper to send no more of it. Group 70b.7: the
    helper of a job it prints one copy at a time also sends `pages` (the pictures out so
    far) and `printing` (the one printing), and the answer's `todo` is what FCC still wants
    printed, in order: once a person cancelled it, only the rest of a copy under way."""
    try:
        printer = _helper()
        body = _body()
        job, todo = label_jobs.progress(printer, jid, body.get('attempt'), body.get('printed'), body.get('of'),
                                        body.get('held'), pages=body.get('pages'),
                                        printing=body.get('printing', label_jobs.UNSAID), want_todo=True)
    except label_jobs.Refused as e:
        return _refused(e)
    extra = {} if todo is None else {"todo": todo}
    stopping = bool(job.get('cancel_asked')) and not (todo and job.get('follows'))
    return _answer(job=job, cancel=stopping, **extra)


@app.route('/api/label_jobs/<jid>/report', methods=['POST'])
def api_label_job_report(jid):
    """A helper says how a job went: {attempt, printed: true}, {attempt, printed: false,
    words}, or (Group 70b.5) {attempt, printed: null, words} when it can't tell, as when the
    printer took the job and never said it printed: FCC is then unsure of it at once, and
    asks the person. With `printer_status` (the printer's 32 bytes as hex) the printer's own
    words come first. Group 70b.7: the helper of a job it printed one copy at a time also
    sends `pages`, `printing`, `stopped` (cancel, fcc or error: why it stopped short of what
    FCC still wanted), `close` (how the blank page it ends a stopped job with went) and
    `sent` (the pictures it sent the printer whole: the review of 70b.7). A job file the
    disk refuses is a 503 (store_busy): the helper keeps its report and sends it again."""
    try:
        printer = _helper()
        body = _body()
        printed = body.get('printed', 'missing')
        if not (printed is True or printed is False or printed is None):
            raise label_jobs.Refused('bad_report', "A report says printed: true, false, or null when "
                                                   "its helper can't tell.")
        words = body.get('words')
        said = _status_said(body)
        if said is not None and not said[0] and printed is not True:
            words = ' '.join(w for w in (said[1], _sentence(words)) if w)
        job, removed = label_jobs.report(printer, jid, body.get('attempt'), printed, words,
                                         pages=body.get('pages'),
                                         printing=body.get('printing', label_jobs.UNSAID),
                                         stopped=body.get('stopped'), close=body.get('close'),
                                         sent=body.get('sent', label_jobs.UNSAID))
    except label_jobs.Refused as e:
        return _refused(e)
    return _answer(job=job, removed=removed)


# --- the labels' preview (Group 70b.2) ----------------------------------------

def _preview_request():
    """(items, look, scale) from the query: `key` (repeated: "spool:57", "filament:12",
    "location:SHELF-1"), `look` (r or copy; the Label layout setting when left out) and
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
        raise label_jobs.Refused('bad_look', "FCC has no such label layout: r or copy.")
    try:
        scale = int(request.args.get('scale') or 2)
    except ValueError:
        scale = 0
    if not 1 <= scale <= 4:
        raise label_jobs.Refused('bad_scale', "A preview's scale is 1 to 4.")
    return items, look, scale


def _expand_sets(items):
    """The preview's items with each location the print queue holds as a set (Group 70c) as
    the labels it prints: part items with their counts, each naming its `entry`. Any other
    item stays as it is (a location from an older page prints its own label and its slots'
    labels). Answers (items, sets: {entry key: label_sets.view}). Raises label_sets.Unread."""
    out, sets, tree_setting, elsewhere = [], {}, None, None
    for item in items:
        key = label_sources.key_of(item)
        entry = print_queue_store.location(key) if item["type"] == "location" else None
        if not entry or not label_sets.mode_of(entry):
            out.append(item)
            continue
        if tree_setting is None:
            tree_setting = label_sets.read()
            views = label_sets.views(print_queue_store.snapshot()[0])
            if "unread" in views:
                raise label_sets.Unread(views["unread"])
        tree, sett = tree_setting
        sets[key] = views.get(str(entry.get("id"))) or label_sets.view(entry, tree, sett, {})
        for part in label_sets.part_items(entry, tree, sett):
            out.append(dict(part, entry=key))
    return out, sets


@app.route('/api/label_sets/kinds', methods=['GET'])
def api_label_set_kinds():
    """⚙️ Settings' 📍 Location Label Sets (Group 70c): the kinds of location as a small
    tree (each kind under the kind most of its locations sit in), each with how many there
    are, what they sit in, a few of their IDs and whether a set prints them; the slots on a
    line of their own. 503 in words while the locations file can't be read."""
    try:
        tree, sett = label_sets.read()
    except label_sets.Unread as e:
        return jsonify({"success": False, "error": "locations_unread", "msg": e.words}), 503
    return _answer(kinds=label_sets.kinds_tree(tree, sett))


@app.route('/api/label_sets/preview', methods=['GET'])
def api_label_set_preview():
    """A location's labels before it is queued (Group 70c; its window's plan since 70d.2):
    every label it can print, each at its default, how many print and in words, and its own
    and its kind's defaults. Read only. 404 for a location the file doesn't hold, 503 in
    words while the file can't be read."""
    lid = str(request.args.get('id') or '').strip()
    if not lid:
        return jsonify({"success": False, "error": "no_id", "msg": "Name a location."}), 400
    try:
        got = label_sets.preview(lid)
    except label_sets.Unread as e:
        return jsonify({"success": False, "error": "locations_unread", "msg": e.words}), 503
    if got is None:
        return jsonify({"success": False, "error": "not_found",
                        "msg": f"{lid} isn't in the locations file."}), 404
    return _answer(**got)


@app.route('/api/label_sets/kinds', methods=['POST'])
def api_label_set_kind_set():
    """{kind, choice: 'print' | 'leave'} (or {slots: true, choice}): a kind's label default,
    whether its labels print by default (×1) or are left out (×0) when a location is queued.
    A location's own default in Edit Location still wins. Answers the kinds as they are now."""
    body = _body()
    slots = body.get('slots') is True
    try:
        ok, err, _sett = label_sets.set_kind(body.get('kind'), body.get('choice'), slots=slots)
    except ValueError:
        return jsonify({"success": False, "error": "bad_kind",
                        "msg": "Name a kind of location, and Print by default or Leave out by default."}), 400
    what = label_sets.kind_words(body.get('kind'), slots=slots)
    if not ok:
        state.add_log_entry(f"⚠️ Couldn't save the label default for {state.esc(what)}: {state.esc(err or '')}",
                            "WARNING", "ffaa00")
        return jsonify({"success": False, "error": "not_saved",
                        "msg": f"Couldn't save the default for {what}: FCC couldn't write its settings file. "
                               f"Try again in a moment; if it fails again, the Activity Log says why."}), 500
    how = "now print by default (×1)" if body.get('choice') == 'print' else "are now left out by default (×0)"
    state.add_log_entry(f"🏷️ Location label defaults: {state.esc(what)} {how}.")
    try:
        tree, sett = label_sets.read()
    except label_sets.Unread as e:
        return _answer(kinds=None, msg=e.words)
    return _answer(kinds=label_sets.kinds_tree(tree, sett))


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
        items, sets = _expand_sets(items)
        drawn, gone = label_sources.draw(items, look)
    except label_jobs.Refused as e:
        return _refused(e)
    except (label_render.Unavailable, label_sources.Unread, label_sets.Unread) as e:
        return _draw_refused(e)
    # A label of a location's set says which entry it is (`entry`), which of its labels
    # (`member`) and how many copies print (`copies`), so the print window draws a set under
    # one tick (Group 70c).
    labels = []
    for item, labs in drawn:
        extra = {}
        if item.get("type") == "part":
            got = label_sets.split_part(str(item.get("id")))
            extra = {"entry": item.get("entry"), "member": got[1] if got else "",
                     "copies": print_queue_store.copies_of(item)}
        for lab in labs:
            labels.append(dict(label_sources.describe(lab, label_render.preview_png(lab, scale)),
                               key=label_sources.key_of(item), **extra))
    return _answer(look=look, labels=labels, gone=[{"key": k, "why": w} for k, w in gone], sets=sets)
