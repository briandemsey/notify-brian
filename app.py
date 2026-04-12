"""
ASSIST Backend API - handles webhooks and dashboard queries.
Deployed on Render.
"""
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import Flask, request, jsonify
from flask_cors import CORS
from supabase import create_client
from datetime import datetime

app = Flask(__name__)
CORS(app, origins=["https://assist.hallucinations.cloud"])

# Supabase config (service role key for admin access)
SUPABASE_URL = os.getenv("SUPABASE_URL", "https://pfubissplmrtyqleolqe.supabase.co")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")

# Gmail SMTP configuration (same as Hallucinations.cloud)
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "bdemsey@gmail.com")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")
FROM_EMAIL = os.getenv("FROM_EMAIL", "noreply@hallucinations.cloud")
TO_EMAIL = "bdemsey@demsey.com"

# Webhook secret for verification
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")

@app.route("/", methods=["GET"])
def health():
    return jsonify({"status": "ok", "service": "notify-brian"})

@app.route("/webhook", methods=["POST"])
def handle_webhook():
    """Handle Supabase Database Webhook for new VTA requests."""
    try:
        # Verify webhook secret if configured
        auth_header = request.headers.get("Authorization", "")
        if WEBHOOK_SECRET and auth_header != f"Bearer {WEBHOOK_SECRET}":
            return jsonify({"error": "Unauthorized"}), 401

        data = request.json

        # Supabase sends: {"type": "INSERT", "table": "vta_requests", "record": {...}, "old_record": null}
        if data.get("type") != "INSERT":
            return jsonify({"status": "ignored", "reason": "not an insert"})

        record = data.get("record", {})

        # Extract request details
        subject = record.get("subject", "No subject")
        request_body = record.get("request_body", "No details provided")
        expected_date = record.get("user_expected_completion", "Not specified")
        created_at = record.get("created_at", datetime.now().isoformat())

        # Send email notification
        send_notification_email(subject, request_body, expected_date, created_at)

        return jsonify({"status": "success", "message": "Notification sent"})

    except Exception as e:
        print(f"Webhook error: {e}")
        return jsonify({"error": str(e)}), 500

def send_notification_email(subject, request_body, expected_date, created_at):
    """Send email notification to Brian."""
    if not SMTP_PASSWORD:
        print("SMTP_PASSWORD not configured, skipping email")
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"[ASSIST] New Request: {subject}"
    msg["From"] = FROM_EMAIL
    msg["To"] = TO_EMAIL

    # Plain text version
    text = f"""
New ASSIST Request

Subject: {subject}

Request:
{request_body}

Expected Completion: {expected_date}
Submitted: {created_at}

---
View in dashboard: https://assist.hallucinations.cloud/dashboard.html
"""

    # HTML version
    html = f"""
<html>
<body style="font-family: Georgia, serif; max-width: 600px; margin: 0 auto; padding: 20px;">
    <div style="background: #1a2744; color: white; padding: 20px; border-radius: 8px 8px 0 0;">
        <h2 style="margin: 0; color: #c8a45a;">New ASSIST Request</h2>
    </div>
    <div style="background: #f8f5ef; padding: 20px; border: 1px solid #e8e0d0; border-radius: 0 0 8px 8px;">
        <p><strong>Subject:</strong> {subject}</p>
        <p><strong>Request:</strong></p>
        <div style="background: white; padding: 15px; border-radius: 6px; border: 1px solid #e8e0d0;">
            {request_body}
        </div>
        <p style="margin-top: 15px;"><strong>Expected Completion:</strong> {expected_date}</p>
        <p><strong>Submitted:</strong> {created_at}</p>
        <hr style="border: none; border-top: 1px solid #e8e0d0; margin: 20px 0;">
        <p><a href="https://assist.hallucinations.cloud/dashboard.html" style="color: #1a2744;">View in Dashboard</a></p>
    </div>
</body>
</html>
"""

    msg.attach(MIMEText(text, "plain"))
    msg.attach(MIMEText(html, "html"))

    # Send via Gmail SMTP
    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(SMTP_USERNAME, SMTP_PASSWORD)
        server.sendmail(FROM_EMAIL, TO_EMAIL, msg.as_string())

    print(f"Email sent to {TO_EMAIL}")

def get_supabase():
    """Get Supabase client with service role key."""
    if not SUPABASE_KEY:
        raise Exception("SUPABASE_SERVICE_KEY not configured")
    return create_client(SUPABASE_URL, SUPABASE_KEY)

# ── DASHBOARD API ENDPOINTS ──

@app.route("/api/queue", methods=["GET"])
def get_queue():
    """Get all requests from vta_queue view."""
    try:
        sb = get_supabase()
        result = sb.table("vta_queue").select("*").order("queue_position", desc=False).execute()
        return jsonify({"data": result.data})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/request/<request_id>", methods=["PATCH"])
def update_request(request_id):
    """Update a request (status, brian_notes, etc.)."""
    try:
        sb = get_supabase()
        updates = request.json
        result = sb.table("vta_requests").update(updates).eq("id", request_id).execute()
        return jsonify({"data": result.data})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/request/<request_id>", methods=["DELETE"])
def delete_request(request_id):
    """Delete a request and its exchanges."""
    try:
        sb = get_supabase()
        # Exchanges are deleted automatically via CASCADE
        result = sb.table("vta_requests").delete().eq("id", request_id).execute()
        return jsonify({"data": result.data, "deleted": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/exchange", methods=["POST"])
def add_exchange():
    """Add a new exchange (Brian's reply)."""
    try:
        sb = get_supabase()
        data = request.json
        result = sb.table("vta_exchanges").insert(data).execute()
        return jsonify({"data": result.data})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/exchanges/<request_id>", methods=["GET"])
def get_exchanges(request_id):
    """Get all exchanges for a request."""
    try:
        sb = get_supabase()
        result = sb.table("vta_exchanges").select("*").eq("request_id", request_id).order("created_at").execute()
        return jsonify({"data": result.data})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
