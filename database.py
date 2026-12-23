import os
import re
import sqlite3
import random
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash

DB_PATH = os.path.join(os.path.dirname(__file__), "hr_ops.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    conn = get_connection()
    cur = conn.cursor()

    cur.executescript(
        """
        -- Dimension Table: Employees
        CREATE TABLE IF NOT EXISTS employees (
            employee_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            department TEXT NOT NULL,
            role TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0
        );

        -- Dimension Table: Meeting Rooms
        CREATE TABLE IF NOT EXISTS meeting_rooms (
            room_id TEXT PRIMARY KEY,
            room_name TEXT NOT NULL,
            floor INTEGER NOT NULL,
            size_category TEXT NOT NULL,
            capacity INTEGER NOT NULL,
            has_vc INTEGER NOT NULL DEFAULT 1
        );

        -- Fact Table: Room Bookings
        CREATE TABLE IF NOT EXISTS room_bookings (
            booking_id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id TEXT NOT NULL,
            employee_id TEXT NOT NULL,
            title TEXT NOT NULL,
            booking_date TEXT NOT NULL,
            start_hour INTEGER NOT NULL,
            duration_hours INTEGER NOT NULL DEFAULT 1,
            attendees INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Confirmed',
            created_at TEXT NOT NULL,
            FOREIGN KEY (room_id) REFERENCES meeting_rooms(room_id),
            FOREIGN KEY (employee_id) REFERENCES employees(employee_id)
        );

        -- Fact Table: Unified HR / Facility / GA Tickets
        CREATE TABLE IF NOT EXISTS tickets (
            ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id TEXT NOT NULL,
            category TEXT NOT NULL,
            sub_category TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            priority TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Open',
            assigned_team TEXT NOT NULL,
            sla_hours INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            sla_due_at TEXT NOT NULL,
            resolved_at TEXT,
            escalation_level INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (employee_id) REFERENCES employees(employee_id)
        );

        -- Fact Table: Office Attendance (Hybrid Check-in)
        CREATE TABLE IF NOT EXISTS attendance_logs (
            attendance_id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id TEXT NOT NULL,
            work_date TEXT NOT NULL,
            weekday_name TEXT NOT NULL,
            work_mode TEXT NOT NULL, -- 'On-Site', 'WFH'
            checkin_time TEXT NOT NULL,
            FOREIGN KEY (employee_id) REFERENCES employees(employee_id)
        );

        -- Operational Table: Parking Slots
        CREATE TABLE IF NOT EXISTS parking_slots (
            slot_id TEXT PRIMARY KEY,
            zone TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Available', -- 'Available', 'Occupied'
            occupied_by TEXT,
            updated_at TEXT NOT NULL
        );

        -- Operational Table: Pantry Inventory (Auto-Restock)
        CREATE TABLE IF NOT EXISTS pantry_inventory (
            item_id TEXT PRIMARY KEY,
            item_name TEXT NOT NULL,
            floor INTEGER NOT NULL,
            stock_pct INTEGER NOT NULL,
            reorder_threshold INTEGER NOT NULL DEFAULT 20,
            auto_ticket_created INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );

        -- Audit Table: Automation Logs
        CREATE TABLE IF NOT EXISTS automation_logs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            workflow_name TEXT NOT NULL,
            target_ref TEXT NOT NULL,
            action_taken TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )

    conn.commit()
    seed_if_empty(conn)
    conn.close()


def seed_if_empty(conn):
    cur = conn.cursor()
    if cur.execute("SELECT COUNT(*) FROM employees").fetchone()[0] > 0:
        return

    default_pw = generate_password_hash("demo1234")
    employees = [
        ("EMP001", "Nattapong S.", "Engineering", "Software Engineer", "nattapong@company.co.th", default_pw, 0),
        ("EMP002", "Pimchanok K.", "People Ops", "HRBP Specialist", "pimchanok@company.co.th", default_pw, 1),
        ("EMP003", "Tanakorn W.", "Operations", "SPX Ops Lead", "tanakorn@company.co.th", default_pw, 0),
        ("EMP004", "Siriporn M.", "Marketing", "Campaign Manager", "siriporn@company.co.th", default_pw, 0),
        ("EMP005", "Kittipong R.", "Facility & GA", "Facility Coordinator", "kittipong@company.co.th", default_pw, 1),
        ("EMP006", "Chutima L.", "Data & BI", "Data Analyst", "chutima@company.co.th", default_pw, 0),
        ("EMP007", "Worawut P.", "Finance", "Financial Analyst", "worawut@company.co.th", default_pw, 0),
        ("EMP008", "Araya T.", "Product", "Product Manager", "araya@company.co.th", default_pw, 0),
    ]
    cur.executemany("INSERT INTO employees VALUES (?, ?, ?, ?, ?, ?, ?)", employees)

    rooms = [
        ("RM-S1", "Chao Phraya (Small)", 12, "Small (4 pax)", 4, 1),
        ("RM-S2", "Siam (Small)", 12, "Small (4 pax)", 4, 1),
        ("RM-S3", "Asoke (Small)", 14, "Small (4 pax)", 4, 0),
        ("RM-M1", "Sukhumvit (Medium)", 14, "Medium (8 pax)", 8, 1),
        ("RM-M2", "Silom (Medium)", 15, "Medium (8 pax)", 8, 1),
        ("RM-L1", "Rasa Townhall (Large)", 16, "Large (16 pax)", 16, 1),
    ]
    cur.executemany("INSERT INTO meeting_rooms VALUES (?, ?, ?, ?, ?, ?)", rooms)

    random.seed(42)
    now = datetime.now()
    now_str = now.isoformat(timespec="seconds")

    # 1. Seed Room Bookings (14 days)
    bookings = []
    titles = [
        "Sprint Standup", "1-on-1 Sync", "HRBP Alignment", "Vendor Review",
        "Data Pipeline Sync", "Ops Bottleneck Review", "Design Critique", "Weekly KPI Check"
    ]
    for day_offset in range(-13, 1):
        d_str = (now + timedelta(days=day_offset)).strftime("%Y-%m-%d")
        for rm_id, _, _, size_cat, cap, _ in rooms:
            for hour in range(9, 17):
                if size_cat.startswith("Small"):
                    prob = 0.85 if hour in (10, 11, 14) else 0.45
                elif size_cat.startswith("Medium"):
                    prob = 0.60 if hour in (10, 11, 14, 15) else 0.30
                else:
                    prob = 0.28 if hour in (10, 14) else 0.12
                if random.random() < prob:
                    emp = random.choice(employees)[0]
                    attendees = random.randint(2, min(cap, 4 if size_cat.startswith("Small") else cap))
                    bookings.append((
                        rm_id, emp, random.choice(titles), d_str, hour, 1, attendees,
                        "Confirmed", (now + timedelta(days=day_offset - 1)).isoformat(timespec="seconds")
                    ))

    cur.executemany(
        """INSERT INTO room_bookings
           (room_id, employee_id, title, booking_date, start_hour, duration_hours, attendees, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        bookings,
    )

    # 2. Seed Attendance Logs (14 weekdays — Tue-Thu peak on-site)
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    att_rows = []
    for day_offset in range(-13, 1):
        dt = now + timedelta(days=day_offset)
        wd = dt.weekday()
        if wd >= 5:
            continue
        d_str = dt.strftime("%Y-%m-%d")
        onsite_prob = 0.88 if wd in (1, 2, 3) else 0.55
        for emp in employees:
            mode = "On-Site" if random.random() < onsite_prob else "WFH"
            checkin = f"08:{random.randint(35, 59):02d}" if mode == "On-Site" else f"09:{random.randint(0, 15):02d}"
            att_rows.append((emp[0], d_str, day_names[wd], mode, checkin))
    cur.executemany(
        "INSERT INTO attendance_logs (employee_id, work_date, weekday_name, work_mode, checkin_time) VALUES (?, ?, ?, ?, ?)",
        att_rows,
    )

    # 3. Seed Parking Slots (12 slots across Zones A & B)
    parking = []
    for i in range(1, 13):
        zone = "Zone A (B1)" if i <= 6 else "Zone B (B2)"
        occupied = i <= 8
        emp_ref = employees[(i - 1) % len(employees)][1] if occupied else None
        parking.append((f"P-{i:02d}", zone, "Occupied" if occupied else "Available", emp_ref, now_str))
    cur.executemany("INSERT INTO parking_slots VALUES (?, ?, ?, ?, ?)", parking)

    # 4. Seed Pantry Inventory (one item at 25% so 1 click drops it below 20% -> Auto-Ticket!)
    pantry = [
        ("PNT-01", "Arabica Coffee Beans", 12, 25, 20, 0, now_str),
        ("PNT-02", "Oat Milk (1L Cartons)", 12, 30, 20, 0, now_str),
        ("PNT-03", "Drinking Water Bottles", 14, 75, 20, 0, now_str),
        ("PNT-04", "Office Snacks & Biscuits", 14, 60, 20, 0, now_str),
        ("PNT-05", "Paper Coffee Cups", 15, 45, 20, 0, now_str),
    ]
    cur.executemany("INSERT INTO pantry_inventory VALUES (?, ?, ?, ?, ?, ?, ?)", pantry)

    # 5. Seed Tickets
    ticket_templates = [
        ("Facility", "Air Conditioning", "AC warm on Floor 14 Zone B", "Meeting room Asoke feels warm after 11 AM.", "High", "Facility Ops", 4),
        ("Facility", "Access Card", "New intern access card activation", "Need floor 12-16 access for new joiner.", "Medium", "Facility Ops", 24),
        ("Facility", "Parking", "Monthly parking sticker renewal", "License plate 1กข-4521 renewal.", "Low", "Facility Ops", 48),
        ("People Services", "Payroll & Benefits", "Social security dental claim", "Need guidance on reimbursement form.", "Medium", "People Services", 24),
        ("People Services", "Leave Request", "Emergency leave approval stuck", "Manager hasn't received alert.", "High", "People Services", 8),
        ("People Services", "Onboarding", "New hire HRIS & laptop setup", "Starts Monday, needs portal access.", "Critical", "People Services", 4),
        ("GA & Pantry", "Pantry Restock", "Coffee beans out of stock Fl.12", "Coffee machine empty since morning.", "Low", "GA Team", 24),
        ("GA & Pantry", "Equipment", "Projector HDMI cable damaged", "Flickers during presentation.", "High", "Facility Ops", 4),
        ("GA & Pantry", "Courier", "Urgent contract dispatch Silom", "Need pickup before 3 PM.", "Medium", "GA Team", 8),
    ]

    seeded_tickets = []
    for i in range(42):
        cat, sub, title, desc, prio, team, sla_h = random.choice(ticket_templates)
        emp = random.choice(employees)[0]
        days_ago = random.randint(1, 20)
        created = now - timedelta(days=days_ago, hours=random.randint(0, 8))
        sla_due = created + timedelta(hours=sla_h)

        if i < 32:
            status = "Resolved"
            res_delta = random.uniform(0.5, sla_h * 0.9) if random.random() < 0.8 else random.uniform(sla_h * 1.1, sla_h * 1.8)
            resolved = created + timedelta(hours=res_delta)
            esc_lvl = 1 if res_delta > sla_h else 0
            resolved_str = resolved.isoformat(timespec="seconds")
        elif i < 37:
            created = now - timedelta(hours=sla_h + random.randint(2, 18))
            sla_due = created + timedelta(hours=sla_h)
            status = "Open"
            resolved_str = None
            esc_lvl = 0
        else:
            created = now - timedelta(hours=random.randint(0, max(1, sla_h // 2)))
            sla_due = created + timedelta(hours=sla_h)
            status = "In Progress" if i % 2 == 0 else "Open"
            resolved_str = None
            esc_lvl = 0

        seeded_tickets.append((
            emp, cat, sub, f"{title} #{100 + i}", desc, prio, status, team, sla_h,
            created.isoformat(timespec="seconds"), sla_due.isoformat(timespec="seconds"),
            resolved_str, esc_lvl
        ))

    cur.executemany(
        """INSERT INTO tickets
           (employee_id, category, sub_category, title, description, priority, status, assigned_team,
            sla_hours, created_at, sla_due_at, resolved_at, escalation_level)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        seeded_tickets,
    )

    cur.execute(
        """INSERT INTO automation_logs (workflow_name, target_ref, action_taken, status, created_at)
           VALUES (?, ?, ?, ?, ?)""",
        (
            "System Bootstrap",
            "hr_ops.db",
            f"Loaded {len(seeded_tickets)} tickets, {len(bookings)} bookings, {len(att_rows)} attendance logs, {len(parking)} parking slots, {len(pantry)} pantry items.",
            "Success",
            now_str,
        ),
    )

    conn.commit()


def execute_safe_readonly_sql(sql_query: str):
    """Executes strictly read-only SELECT / WITH SQL queries safely for Ask Data."""
    cleaned = (sql_query or "").strip().rstrip(";")
    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise ValueError("Only read-only SELECT queries are permitted.")
    forbidden = ["INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "PRAGMA ", "ATTACH ", "REPLACE ", "CREATE "]
    if any(tok in upper for tok in forbidden) or ";" in cleaned:
        raise ValueError("Unsafe SQL keyword detected.")
    if "PASSWORD_HASH" in upper:
        raise ValueError("Access to password_hash is restricted.")

    conn = get_connection()
    cur = conn.execute(cleaned)
    cols = [d[0] for d in cur.description] if cur.description else []
    rows = [dict(r) for r in cur.fetchmany(25)]
    conn.close()
    return cols, rows


def get_dashboard_metrics():
    """Executes analytical SQL queries (JOIN, GROUP BY, CASE WHEN, CTE) for the Cockpit."""
    conn = get_connection()
    cur = conn.cursor()
    now_str = datetime.now().isoformat(timespec="seconds")

    kpi_row = cur.execute(
        """
        WITH ticket_eval AS (
            SELECT
                ticket_id,
                status,
                created_at,
                sla_due_at,
                resolved_at,
                CASE
                    WHEN status = 'Resolved' AND resolved_at <= sla_due_at THEN 1
                    WHEN status != 'Resolved' AND ? <= sla_due_at THEN 1
                    ELSE 0
                END AS is_within_sla,
                CASE
                    WHEN resolved_at IS NOT NULL
                    THEN (julianday(resolved_at) - julianday(created_at)) * 24.0
                    ELSE NULL
                END AS resolution_hours
            FROM tickets
        )
        SELECT
            COUNT(*) AS total_tickets,
            SUM(CASE WHEN status IN ('Open', 'In Progress', 'Escalated') THEN 1 ELSE 0 END) AS active_tickets,
            SUM(CASE WHEN status = 'Escalated' THEN 1 ELSE 0 END) AS escalated_tickets,
            SUM(CASE WHEN status != 'Resolved' AND ? > sla_due_at THEN 1 ELSE 0 END) AS overdue_open_tickets,
            ROUND(100.0 * SUM(is_within_sla) / NULLIF(COUNT(*), 0), 1) AS sla_compliance_pct,
            ROUND(AVG(resolution_hours), 1) AS avg_resolution_hours
        FROM ticket_eval;
        """,
        (now_str, now_str),
    ).fetchone()

    by_category = [
        dict(r)
        for r in cur.execute(
            """
            SELECT category, COUNT(*) AS total,
                   SUM(CASE WHEN status != 'Resolved' THEN 1 ELSE 0 END) AS open_count
            FROM tickets GROUP BY category ORDER BY total DESC;
            """
        ).fetchall()
    ]

    room_util = [
        dict(r)
        for r in cur.execute(
            """
            WITH room_counts AS (
                SELECT size_category, COUNT(*) AS num_rooms FROM meeting_rooms GROUP BY size_category
            ),
            booking_hours AS (
                SELECT mr.size_category, SUM(rb.duration_hours) AS booked_hours, ROUND(AVG(rb.attendees), 1) AS avg_attendees
                FROM room_bookings rb
                INNER JOIN meeting_rooms mr ON rb.room_id = mr.room_id
                GROUP BY mr.size_category
            )
            SELECT
                rc.size_category, rc.num_rooms,
                COALESCE(bh.booked_hours, 0) AS booked_hours,
                (rc.num_rooms * 14 * 8) AS capacity_hours,
                ROUND(100.0 * COALESCE(bh.booked_hours, 0) / (rc.num_rooms * 14 * 8), 1) AS utilization_pct,
                COALESCE(bh.avg_attendees, 0) AS avg_attendees
            FROM room_counts rc
            LEFT JOIN booking_hours bh ON rc.size_category = bh.size_category
            ORDER BY utilization_pct DESC;
            """
        ).fetchall()
    ]

    # Weekday On-Site Attendance Trend (Mon-Fri)
    weekday_att = [
        dict(r)
        for r in cur.execute(
            """
            SELECT
                weekday_name,
                ROUND(100.0 * SUM(CASE WHEN work_mode = 'On-Site' THEN 1 ELSE 0 END) / COUNT(*), 1) AS onsite_pct,
                SUM(CASE WHEN work_mode = 'On-Site' THEN 1 ELSE 0 END) AS onsite_count
            FROM attendance_logs
            GROUP BY weekday_name
            ORDER BY CASE weekday_name WHEN 'Mon' THEN 1 WHEN 'Tue' THEN 2 WHEN 'Wed' THEN 3 WHEN 'Thu' THEN 4 ELSE 5 END;
            """
        ).fetchall()
    ]

    parking_stats = cur.execute(
        """
        SELECT COUNT(*) AS total_slots,
               SUM(CASE WHEN status = 'Occupied' THEN 1 ELSE 0 END) AS occupied_slots
        FROM parking_slots;
        """
    ).fetchone()

    pantry_low = cur.execute(
        "SELECT COUNT(*) AS low_count FROM pantry_inventory WHERE stock_pct <= reorder_threshold;"
    ).fetchone()["low_count"]

    auto_count = cur.execute("SELECT COUNT(*) FROM automation_logs;").fetchone()[0]
    hours_saved = round(kpi_row["total_tickets"] * 0.25 + auto_count * 0.5, 1)

    overall_util = round(
        sum(r["booked_hours"] for r in room_util) / max(1, sum(r["capacity_hours"] for r in room_util)) * 100, 1
    )

    conn.close()

    insights = []
    if room_util:
        insights.append(
            f"Room Balance: {room_util[0]['size_category']} at {room_util[0]['utilization_pct']}% vs {room_util[-1]['size_category']} at {room_util[-1]['utilization_pct']}%."
        )
    if weekday_att:
        peak_day = max(weekday_att, key=lambda x: x["onsite_pct"])
        insights.append(
            f"Peak Office Day: {peak_day['weekday_name']} ({peak_day['onsite_pct']}% on-site) — align parking & pantry stock."
        )
    if kpi_row["overdue_open_tickets"] and kpi_row["overdue_open_tickets"] > 0:
        insights.append(
            f"SLA Alert: {kpi_row['overdue_open_tickets']} overdue ticket(s) waiting for escalation."
        )
    if pantry_low > 0:
        insights.append(f"Pantry Alert: {pantry_low} item(s) below 20% threshold (auto-restock active).")

    return {
        "kpis": {
            "total_tickets": kpi_row["total_tickets"],
            "active_tickets": kpi_row["active_tickets"],
            "escalated_tickets": kpi_row["escalated_tickets"],
            "overdue_open_tickets": kpi_row["overdue_open_tickets"],
            "sla_compliance_pct": kpi_row["sla_compliance_pct"] or 0,
            "avg_resolution_hours": kpi_row["avg_resolution_hours"] or 0,
            "overall_room_utilization_pct": overall_util,
            "parking_occupied": parking_stats["occupied_slots"] or 0,
            "parking_total": parking_stats["total_slots"] or 0,
            "pantry_low_count": pantry_low,
            "hours_saved": hours_saved,
        },
        "tickets_by_category": by_category,
        "room_utilization": room_util,
        "weekday_attendance": weekday_att,
        "insights": insights,
    }
