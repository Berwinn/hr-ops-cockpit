import csv
import io
import os
from datetime import datetime, timedelta
from flask import Flask, jsonify, request, send_from_directory, Response, session
from flask_cors import CORS
from werkzeug.security import check_password_hash

from database import init_db, get_connection, get_dashboard_metrics
from ai_assistant import (
    auto_triage_ticket,
    ask_sop_assistant,
    ask_data_sql,
    generate_executive_report,
    get_gemini_api_key,
    set_gemini_api_key,
    test_gemini_connection,
)
from automation import run_sla_escalation

app = Flask(__name__, static_folder="static")
app.secret_key = os.environ.get("SECRET_KEY", "hr-ops-cockpit-dev-secret-2026")
CORS(app, supports_credentials=True)

init_db()


def get_current_user():
    emp_id = session.get("employee_id")
    if not emp_id:
        return None
    conn = get_connection()
    row = conn.execute(
        "SELECT employee_id, name, department, role, email, is_admin FROM employees WHERE employee_id = ?",
        (emp_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "service": "Unified HR & Facility Ops Cockpit"})


# -------------------- AUTHENTICATION --------------------

@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(force=True)
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    conn = get_connection()
    row = conn.execute("SELECT * FROM employees WHERE lower(email) = ?", (email,)).fetchone()
    conn.close()

    if not row or not check_password_hash(row["password_hash"], password):
        return jsonify({"error": "Invalid email or password"}), 401

    session["employee_id"] = row["employee_id"]
    user = {
        "employee_id": row["employee_id"],
        "name": row["name"],
        "department": row["department"],
        "role": row["role"],
        "email": row["email"],
        "is_admin": bool(row["is_admin"]),
    }
    return jsonify({"user": user})


@app.route("/api/auth/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    return jsonify({"user": get_current_user()})


# -------------------- FREE AI API KEY SETTINGS --------------------

@app.route("/api/settings/ai", methods=["GET"])
def get_ai_settings():
    key = get_gemini_api_key()
    masked = (key[:6] + "..." + key[-4:]) if len(key) > 12 else ("Set" if key else "")
    return jsonify({"configured": bool(key), "masked_key": masked})


@app.route("/api/settings/ai", methods=["POST"])
def save_ai_settings():
    data = request.get_json(force=True)
    api_key = (data.get("api_key") or "").strip()
    if not api_key:
        set_gemini_api_key("", persist=True)
        return jsonify({"ok": True, "configured": False, "message": "Offline mode active."})

    test_res = test_gemini_connection(api_key)
    if test_res["ok"]:
        set_gemini_api_key(api_key, persist=True)
    return jsonify({"configured": test_res["ok"], **test_res})


# -------------------- DASHBOARD & EMPLOYEES --------------------

@app.route("/api/dashboard", methods=["GET"])
def dashboard():
    return jsonify(get_dashboard_metrics())


@app.route("/api/employees", methods=["GET"])
def list_employees():
    conn = get_connection()
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT employee_id, name, department, role, email, is_admin FROM employees ORDER BY employee_id"
        ).fetchall()
    ]
    conn.close()
    return jsonify(rows)


# -------------------- TICKETS & AI AUTO-TRIAGE --------------------

@app.route("/api/tickets/triage-preview", methods=["POST"])
def triage_preview():
    data = request.get_json(force=True)
    return jsonify(auto_triage_ticket(data.get("title", ""), data.get("description", "")))


@app.route("/api/tickets", methods=["GET"])
def list_tickets():
    status_filter = request.args.get("status", "").strip()
    category_filter = request.args.get("category", "").strip()

    query = """
        SELECT t.*, e.name AS employee_name, e.department
        FROM tickets t
        INNER JOIN employees e ON t.employee_id = e.employee_id
        WHERE 1=1
    """
    params = []
    if status_filter:
        query += " AND t.status = ?"
        params.append(status_filter)
    if category_filter:
        query += " AND t.category = ?"
        params.append(category_filter)
    query += " ORDER BY CASE t.status WHEN 'Escalated' THEN 1 WHEN 'Open' THEN 2 WHEN 'In Progress' THEN 3 ELSE 4 END, t.ticket_id DESC"

    conn = get_connection()
    rows = [dict(r) for r in conn.execute(query, params).fetchall()]
    conn.close()
    return jsonify(rows)


@app.route("/api/tickets", methods=["POST"])
def create_ticket():
    data = request.get_json(force=True)
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    user = get_current_user()
    employee_id = data.get("employee_id") or (user["employee_id"] if user else "EMP001")

    if not title:
        return jsonify({"error": "Title is required"}), 400

    triage = auto_triage_ticket(title, description)
    now = datetime.now()
    created_at = now.isoformat(timespec="seconds")
    sla_due_at = (now + timedelta(hours=triage["sla_hours"])).isoformat(timespec="seconds")

    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tickets
        (employee_id, category, sub_category, title, description, priority, status, assigned_team, sla_hours, created_at, sla_due_at, escalation_level)
        VALUES (?, ?, ?, ?, ?, ?, 'Open', ?, ?, ?, ?, 0)
        """,
        (employee_id, triage["category"], triage["sub_category"], title, description, triage["priority"], triage["assigned_team"], triage["sla_hours"], created_at, sla_due_at),
    )
    ticket_id = cur.lastrowid

    cur.execute(
        "INSERT INTO automation_logs (workflow_name, target_ref, action_taken, status, created_at) VALUES (?, ?, ?, ?, ?)",
        ("AI Auto-Triage", f"TICKET-{ticket_id}", f"Routed to {triage['assigned_team']} ({triage['priority']}, SLA {triage['sla_hours']}h).", "Success", created_at),
    )
    conn.commit()
    new_row = dict(cur.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone())
    conn.close()
    return jsonify({"ticket": new_row, "triage": triage}), 201


@app.route("/api/tickets/<int:ticket_id>", methods=["PATCH"])
def update_ticket(ticket_id):
    data = request.get_json(force=True)
    new_status = data.get("status")
    if new_status not in ("Open", "In Progress", "Escalated", "Resolved"):
        return jsonify({"error": "Invalid status"}), 400

    conn = get_connection()
    cur = conn.cursor()
    resolved_at = datetime.now().isoformat(timespec="seconds") if new_status == "Resolved" else None
    cur.execute(
        "UPDATE tickets SET status = ?, resolved_at = COALESCE(?, resolved_at) WHERE ticket_id = ?",
        (new_status, resolved_at, ticket_id),
    )
    if cur.rowcount == 0:
        conn.close()
        return jsonify({"error": "Ticket not found"}), 404
    conn.commit()
    updated = dict(cur.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone())
    conn.close()
    return jsonify(updated)


# -------------------- OFFICE OPS: ROOMS, ATTENDANCE, PARKING, PANTRY --------------------

@app.route("/api/rooms", methods=["GET"])
def list_rooms():
    conn = get_connection()
    rows = [dict(r) for r in conn.execute("SELECT * FROM meeting_rooms ORDER BY capacity ASC").fetchall()]
    conn.close()
    return jsonify(rows)


@app.route("/api/bookings", methods=["GET"])
def list_bookings():
    date_filter = request.args.get("date") or datetime.now().strftime("%Y-%m-%d")
    conn = get_connection()
    rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT rb.*, mr.room_name, mr.size_category, mr.floor, e.name AS employee_name
            FROM room_bookings rb
            INNER JOIN meeting_rooms mr ON rb.room_id = mr.room_id
            INNER JOIN employees e ON rb.employee_id = e.employee_id
            WHERE rb.booking_date = ?
            ORDER BY rb.start_hour ASC, mr.room_id ASC
            """,
            (date_filter,),
        ).fetchall()
    ]
    conn.close()
    return jsonify(rows)


@app.route("/api/bookings", methods=["POST"])
def create_booking():
    data = request.get_json(force=True)
    room_id = data.get("room_id")
    user = get_current_user()
    employee_id = data.get("employee_id") or (user["employee_id"] if user else "EMP001")
    title = (data.get("title") or "Team Sync").strip()
    booking_date = data.get("booking_date") or datetime.now().strftime("%Y-%m-%d")
    start_hour = int(data.get("start_hour", 10))
    attendees = int(data.get("attendees", 3))

    conn = get_connection()
    cur = conn.cursor()
    conflict = cur.execute(
        "SELECT booking_id, title FROM room_bookings WHERE room_id = ? AND booking_date = ? AND start_hour = ? AND status = 'Confirmed'",
        (room_id, booking_date, start_hour),
    ).fetchone()

    if conflict:
        alternatives = [
            dict(r)
            for r in cur.execute(
                """
                SELECT * FROM meeting_rooms
                WHERE capacity >= ? AND room_id NOT IN (
                    SELECT room_id FROM room_bookings WHERE booking_date = ? AND start_hour = ? AND status = 'Confirmed'
                ) ORDER BY capacity ASC
                """,
                (attendees, booking_date, start_hour),
            ).fetchall()
        ]
        conn.close()
        return jsonify({"error": f"Room {room_id} already booked at {start_hour:02d}:00.", "suggested_rooms": alternatives}), 409

    now_str = datetime.now().isoformat(timespec="seconds")
    cur.execute(
        "INSERT INTO room_bookings (room_id, employee_id, title, booking_date, start_hour, duration_hours, attendees, status, created_at) VALUES (?, ?, ?, ?, ?, 1, ?, 'Confirmed', ?)",
        (room_id, employee_id, title, booking_date, start_hour, attendees, now_str),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Booked"}), 201


@app.route("/api/office/overview", methods=["GET"])
def office_overview():
    today_str = datetime.now().strftime("%Y-%m-%d")
    conn = get_connection()
    parking = [dict(r) for r in conn.execute("SELECT * FROM parking_slots ORDER BY slot_id").fetchall()]
    pantry = [dict(r) for r in conn.execute("SELECT * FROM pantry_inventory ORDER BY stock_pct ASC").fetchall()]
    today_att = [
        dict(r)
        for r in conn.execute(
            """
            SELECT a.*, e.name, e.department
            FROM attendance_logs a INNER JOIN employees e ON a.employee_id = e.employee_id
            WHERE a.work_date = ? ORDER BY a.attendance_id DESC
            """,
            (today_str,),
        ).fetchall()
    ]
    conn.close()
    return jsonify({"parking": parking, "pantry": pantry, "today_attendance": today_att})


@app.route("/api/office/checkin", methods=["POST"])
def office_checkin():
    data = request.get_json(force=True)
    mode = data.get("work_mode", "On-Site")
    if mode not in ("On-Site", "WFH"):
        return jsonify({"error": "Invalid mode"}), 400
    user = get_current_user()
    emp_id = user["employee_id"] if user else "EMP001"
    now = datetime.now()
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    today_str = now.strftime("%Y-%m-%d")

    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM attendance_logs WHERE employee_id = ? AND work_date = ?", (emp_id, today_str))
    cur.execute(
        "INSERT INTO attendance_logs (employee_id, work_date, weekday_name, work_mode, checkin_time) VALUES (?, ?, ?, ?, ?)",
        (emp_id, today_str, day_names[now.weekday()], mode, now.strftime("%H:%M")),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": f"Checked in as {mode}", "work_mode": mode})


@app.route("/api/office/parking/<slot_id>/toggle", methods=["POST"])
def toggle_parking(slot_id):
    user = get_current_user()
    emp_name = user["name"] if user else "Staff"
    now_str = datetime.now().isoformat(timespec="seconds")

    conn = get_connection()
    cur = conn.cursor()
    row = cur.execute("SELECT * FROM parking_slots WHERE slot_id = ?", (slot_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Slot not found"}), 404

    if row["status"] == "Available":
        cur.execute("UPDATE parking_slots SET status='Occupied', occupied_by=?, updated_at=? WHERE slot_id=?", (emp_name, now_str, slot_id))
        new_status = "Occupied"
    else:
        cur.execute("UPDATE parking_slots SET status='Available', occupied_by=NULL, updated_at=? WHERE slot_id=?", (now_str, slot_id))
        new_status = "Available"

    conn.commit()
    conn.close()
    return jsonify({"slot_id": slot_id, "status": new_status})


@app.route("/api/office/pantry/<item_id>/consume", methods=["POST"])
def consume_pantry(item_id):
    """Decreases pantry stock by 10% and auto-creates a GA restock ticket when <= threshold."""
    now = datetime.now()
    now_str = now.isoformat(timespec="seconds")
    user = get_current_user()
    emp_id = user["employee_id"] if user else "EMP005"

    conn = get_connection()
    cur = conn.cursor()
    row = cur.execute("SELECT * FROM pantry_inventory WHERE item_id = ?", (item_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Item not found"}), 404

    new_stock = max(0, row["stock_pct"] - 10)
    auto_triggered = False

    if new_stock <= row["reorder_threshold"] and row["auto_ticket_created"] == 0:
        auto_triggered = True
        sla_due = (now + timedelta(hours=24)).isoformat(timespec="seconds")
        cur.execute(
            """
            INSERT INTO tickets
            (employee_id, category, sub_category, title, description, priority, status, assigned_team, sla_hours, created_at, sla_due_at, escalation_level)
            VALUES (?, 'GA & Pantry', 'Pantry Restock', ?, ?, 'Medium', 'Open', 'GA Team', 24, ?, ?, 0)
            """,
            (emp_id, f"[Auto-Restock] {row['item_name']} (Fl.{row['floor']})", f"Stock dropped to {new_stock}% (threshold {row['reorder_threshold']}%).", now_str, sla_due),
        )
        tid = cur.lastrowid
        cur.execute(
            "INSERT INTO automation_logs (workflow_name, target_ref, action_taken, status, created_at) VALUES (?, ?, ?, ?, ?)",
            ("Pantry Auto-Restock", item_id, f"{row['item_name']} hit {new_stock}%. Auto-created Ticket #{tid} for GA Team.", "Triggered", now_str),
        )
        cur.execute("UPDATE pantry_inventory SET stock_pct=?, auto_ticket_created=1, updated_at=? WHERE item_id=?", (new_stock, now_str, item_id))
    else:
        cur.execute("UPDATE pantry_inventory SET stock_pct=?, updated_at=? WHERE item_id=?", (new_stock, now_str, item_id))

    conn.commit()
    conn.close()
    return jsonify({"item_id": item_id, "stock_pct": new_stock, "auto_ticket_triggered": auto_triggered})


@app.route("/api/office/pantry/<item_id>/restock", methods=["POST"])
def restock_pantry(item_id):
    now_str = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    conn.execute("UPDATE pantry_inventory SET stock_pct=100, auto_ticket_created=0, updated_at=? WHERE item_id=?", (now_str, item_id))
    conn.commit()
    conn.close()
    return jsonify({"item_id": item_id, "stock_pct": 100})


# -------------------- AUTOMATION, AI & BI EXPORT --------------------

@app.route("/api/automation/run-escalation", methods=["POST"])
def trigger_escalation():
    return jsonify(run_sla_escalation())


@app.route("/api/automation/logs", methods=["GET"])
def get_automation_logs():
    conn = get_connection()
    rows = [dict(r) for r in conn.execute("SELECT * FROM automation_logs ORDER BY log_id DESC LIMIT 30").fetchall()]
    conn.close()
    return jsonify(rows)


@app.route("/api/ai/chat", methods=["POST"])
def ai_chat():
    data = request.get_json(force=True)
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Question is required"}), 400
    return jsonify(ask_sop_assistant(question, lang=data.get("lang", "th")))


@app.route("/api/ai/ask-data", methods=["POST"])
def ai_ask_data():
    data = request.get_json(force=True)
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Question is required"}), 400
    return jsonify(ask_data_sql(question, lang=data.get("lang", "th")))


@app.route("/api/ai/executive-report", methods=["POST"])
def ai_executive_report():
    data = request.get_json(silent=True) or {}
    metrics = get_dashboard_metrics()
    return jsonify(generate_executive_report(metrics, lang=data.get("lang", "th")))


@app.route("/api/export/<table_name>", methods=["GET"])
def export_csv(table_name):
    queries = {
        "tickets": "SELECT * FROM tickets",
        "room_bookings": "SELECT * FROM room_bookings",
        "meeting_rooms": "SELECT * FROM meeting_rooms",
        "employees": "SELECT employee_id, name, department, role, email, is_admin FROM employees",
        "attendance_logs": "SELECT * FROM attendance_logs",
        "parking_slots": "SELECT * FROM parking_slots",
        "pantry_inventory": "SELECT * FROM pantry_inventory",
        "automation_logs": "SELECT * FROM automation_logs",
    }
    if table_name not in queries:
        return jsonify({"error": f"Allowed tables: {sorted(queries.keys())}"}), 400

    conn = get_connection()
    cur = conn.execute(queries[table_name])
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(cols)
    for row in rows:
        writer.writerow([row[c] for c in cols])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={table_name}.csv"},
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    print(f"Starting Unified HR & Facility Ops Cockpit at http://{host}:{port}")
    app.run(host=host, port=port, debug=False)
