import os
import csv
import io
import threading
import logging
from datetime import datetime
from email.utils import parseaddr
from uuid import uuid4
from flask import Flask, request, render_template, jsonify
from dotenv import load_dotenv

load_dotenv(override=True)

from enrichment import run_pipeline
from mailer import send_results

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

app = Flask(__name__)
logger = logging.getLogger(__name__)
jobs = {}
jobs_lock = threading.Lock()


def _now_iso():
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"


def _is_valid_email(value):
    _, addr = parseaddr(value)
    if "@" not in addr:
        return False
    local, domain = addr.rsplit("@", 1)
    return bool(local) and "." in domain


def _create_job(total, recipient):
    job_id = uuid4().hex
    job = {
        "job_id": job_id,
        "status": "running",
        "total": total,
        "completed": 0,
        "recipient": recipient,
        "started_at": _now_iso(),
        "finished_at": None,
        "error": None,
    }
    with jobs_lock:
        jobs[job_id] = job
    return job_id


def _increment_job(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job or job["status"] != "running":
            return
        job["completed"] = min(job["completed"] + 1, job["total"])


def _complete_job(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        job["status"] = "completed"
        job["completed"] = job["total"]
        job["finished_at"] = _now_iso()


def _fail_job(job_id, error):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        job["status"] = "failed"
        job["error"] = error
        job["finished_at"] = _now_iso()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload():
    uploaded = request.files.get("csv_file")
    email = request.form.get("email", "").strip()

    if not uploaded or not email:
        return render_template("index.html", error="Need both a CSV and an email.")
    if not _is_valid_email(email):
        return render_template("index.html", error="Please enter a valid email address.")

    raw_bytes = uploaded.read()
    if not raw_bytes:
        return render_template("index.html", error="CSV looks empty.")

    try:
        raw = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return render_template("index.html", error="CSV must be UTF-8 encoded.")

    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        return render_template("index.html", error="CSV header row is missing.")

    required = {"Company Name", "Website"}
    missing = required - set(reader.fieldnames)
    if missing:
        return render_template(
            "index.html",
            error=f"CSV is missing required columns: {', '.join(sorted(missing))}."
        )

    rows = [r for r in reader if any((v or "").strip() for v in r.values())]

    if not rows:
        return render_template("index.html", error="CSV looks empty.")

    job_id = _create_job(len(rows), email)
    thread = threading.Thread(target=kick_off, args=(job_id, rows, email), daemon=True)
    thread.start()

    return render_template("success.html", email=email, job_id=job_id)


def kick_off(job_id, rows, email):
    try:
        enriched = run_pipeline(rows, progress_cb=lambda: _increment_job(job_id))
        csv_bytes = build_csv(enriched)
        send_results(email, csv_bytes)
        _complete_job(job_id)
    except Exception as exc:
        _fail_job(job_id, str(exc))
        logger.exception("pipeline failed")


@app.route("/status/<job_id>")
def status(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({"error": "not_found"}), 404
        return jsonify(job)


def build_csv(enriched):
    buf = io.StringIO()
    cols = [
        "Company Name", "Website", "Industry", "Sub-Industry",
        "Primary Product / Service", "Target Customer (ICP)",
        "Estimated Company Size", "Recent News Summary",
        "Key Offering Summary", "Sales Angle 1", "Sales Angle 2",
        "Sales Angle 3", "Risk Signal 1", "Risk Signal 2",
        "Risk Signal 3", "Data Sources Used"
    ]
    writer = csv.DictWriter(buf, fieldnames=cols)
    writer.writeheader()
    for row in enriched:
        writer.writerow({k: row.get(k, "") for k in cols})

    return buf.getvalue().encode("utf-8")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
