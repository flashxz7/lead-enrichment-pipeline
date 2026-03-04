import os
import base64
import requests


def _get_sendgrid_config():
    sendgrid_key = os.environ.get("SENDGRID_API_KEY", "").strip()
    from_email = os.environ.get("FROM_EMAIL", "").strip()
    if not sendgrid_key:
        raise RuntimeError("Missing SENDGRID_API_KEY.")
    if not from_email:
        raise RuntimeError("Missing FROM_EMAIL.")
    if "@" not in from_email:
        raise RuntimeError("FROM_EMAIL is not a valid email address.")
    return sendgrid_key, from_email


def send_results(recipient, csv_bytes):
    sendgrid_key, from_email = _get_sendgrid_config()

    encoded = base64.b64encode(csv_bytes).decode("utf-8")

    payload = {
        "personalizations": [{"to": [{"email": recipient}]}],
        "from": {"email": from_email},
        "subject": "Your Enriched Company Data",
        "content": [
            {
                "type": "text/html",
                "value": (
                    "<p>Hi there,</p>"
                    "<p>The pipeline has finished processing your companies and the "
                    "enriched CSV is attached below. Each row includes industry data, "
                    "customer profiles, sales angles, and risk signals pulled from live sources.</p>"
                    "<p>&mdash; Amogh</p>"
                )
            }
        ],
        "attachments": [
            {
                "content": encoded,
                "filename": "enriched_companies.csv",
                "type": "text/csv"
            }
        ]
    }

    resp = requests.post(
        "https://api.sendgrid.com/v3/mail/send",
        headers={
            "Authorization": f"Bearer {sendgrid_key}",
            "Content-Type": "application/json"
        },
        json=payload,
        timeout=15
    )

    if resp.status_code not in (200, 201, 202):
        raise RuntimeError(f"email failed ({resp.status_code}): {resp.text}")

