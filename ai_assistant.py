import os
import re
import requests
from database import execute_safe_readonly_sql

BASE_DIR = os.path.dirname(__file__)
SOP_PATH = os.path.join(BASE_DIR, "docs", "OFFICE_HR_SOP.md")
ENV_PATH = os.path.join(BASE_DIR, ".env")

_RUNTIME_API_KEY = ""
GEMINI_MODELS = ["gemini-3.8-flash", "gemini-2.5-flash", "gemini-flash-latest"]
_CACHED_MODEL = None

SCHEMA_CONTEXT = """
SQLite Tables:
- employees(employee_id, name, department, role, email, is_admin)
- meeting_rooms(room_id, room_name, floor, size_category, capacity, has_vc)
- room_bookings(booking_id, room_id, employee_id, title, booking_date, start_hour, duration_hours, attendees, status, created_at)
- tickets(ticket_id, employee_id, category, sub_category, title, description, priority, status, assigned_team, sla_hours, created_at, sla_due_at, resolved_at, escalation_level)
- attendance_logs(attendance_id, employee_id, work_date, weekday_name, work_mode, checkin_time)
- parking_slots(slot_id, zone, status, occupied_by, updated_at)
- pantry_inventory(item_id, item_name, floor, stock_pct, reorder_threshold, auto_ticket_created, updated_at)
"""


def _read_env_file_key():
    if not os.path.exists(ENV_PATH):
        return ""
    try:
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("GEMINI_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return ""


def get_gemini_api_key():
    return _RUNTIME_API_KEY or os.environ.get("GEMINI_API_KEY", "").strip() or _read_env_file_key()


def set_gemini_api_key(key: str, persist: bool = True):
    global _RUNTIME_API_KEY, _CACHED_MODEL
    key = (key or "").strip()
    _RUNTIME_API_KEY = key
    _CACHED_MODEL = None
    if persist:
        lines = []
        if os.path.exists(ENV_PATH):
            with open(ENV_PATH, "r", encoding="utf-8") as f:
                lines = [l for l in f.readlines() if not l.strip().startswith("GEMINI_API_KEY=")]
        lines.append(f"GEMINI_API_KEY={key}\n")
        with open(ENV_PATH, "w", encoding="utf-8") as f:
            f.writelines(lines)


def _discover_flash_model(api_key: str, timeout: int = 15):
    global _CACHED_MODEL
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
        resp = requests.get(url, timeout=timeout)
        if resp.status_code != 200:
            err = resp.json().get("error", {}).get("message", f"HTTP {resp.status_code}")
            return False, err
        models = resp.json().get("models", [])
        available = [
            m["name"].replace("models/", "")
            for m in models
            if "generateContent" in m.get("supportedGenerationMethods", [])
        ]
        for pref in GEMINI_MODELS:
            if pref in available:
                _CACHED_MODEL = pref
                return True, pref
        for m in available:
            if "flash" in m.lower() and "tts" not in m.lower() and "image" not in m.lower():
                _CACHED_MODEL = m
                return True, m
        if available:
            _CACHED_MODEL = available[0]
            return True, available[0]
        return False, "No text generation models available for this API key."
    except Exception as e:
        return False, str(e)


def _call_gemini(api_key: str, prompt_text: str, timeout: int = 30):
    global _CACHED_MODEL
    if not _CACHED_MODEL:
        ok, model_or_err = _discover_flash_model(api_key, timeout=15)
        if not ok:
            return False, model_or_err, "none"

    candidates = [_CACHED_MODEL] + [m for m in GEMINI_MODELS if m != _CACHED_MODEL]
    last_err = "Unknown error"
    for model in candidates:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt_text}]}],
                "generationConfig": {"maxOutputTokens": 512, "temperature": 0.2},
            }
            resp = requests.post(url, json=payload, timeout=timeout)
            if resp.status_code == 200:
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                _CACHED_MODEL = model
                return True, text, model
            last_err = resp.json().get("error", {}).get("message", f"HTTP {resp.status_code}")
            if resp.status_code in (400, 401, 403) and "API key" in last_err:
                return False, last_err, model
        except Exception as e:
            last_err = str(e)
    return False, last_err, candidates[0]


def test_gemini_connection(api_key: str):
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "message": "No API key provided (Offline mode active)."}
    ok, res = _discover_flash_model(key, timeout=15)
    if ok:
        return {"ok": True, "message": f"Connected: {res} (Free Tier)"}
    return {"ok": False, "message": f"Gemini API error: {res}"}


def load_sop_text():
    if os.path.exists(SOP_PATH):
        with open(SOP_PATH, "r", encoding="utf-8") as f:
            return f.read()
    return "Standard Operating Procedures not found."


def auto_triage_ticket(title: str, description: str):
    text = f"{title} {description}".lower()

    if any(k in text for k in ["payroll", "leave", "salary", "social security", "onboard", "hris", "benefit", "medical", "ลา", "เงินเดือน", "ประกันสังคม"]):
        category = "People Services"
        assigned_team = "People Services"
        sub_category = "Payroll & Benefits" if any(k in text for k in ["payroll", "salary", "social security", "benefit", "เงินเดือน"]) else "HR Operations"
    elif any(k in text for k in ["pantry", "coffee", "snack", "drinking water", "courier", "messenger", "stationery", "กาแฟ", "ของว่าง", "ส่งเอกสาร"]):
        category = "GA & Pantry"
        assigned_team = "GA Team"
        sub_category = "Pantry Restock" if any(k in text for k in ["pantry", "coffee", "snack", "drinking water", "กาแฟ"]) else "General Admin"
    else:
        category = "Facility"
        assigned_team = "Facility Ops"
        if any(k in text for k in ["ac", "air", "hot", "cold", "leak", "แอร์", "ร้อน", "รั่ว"]):
            sub_category = "Air Conditioning & Plumbing"
        elif any(k in text for k in ["card", "badge", "access", "บัตร"]):
            sub_category = "Access Card"
        elif any(k in text for k in ["park", "car", "ที่จอดรถ"]):
            sub_category = "Parking"
        else:
            sub_category = "Office Equipment"

    if any(k in text for k in ["urgent", "critical", "emergency", "fire", "leak", "outage", "down", "ด่วน", "ฉุกเฉิน", "เสีย"]):
        priority = "Critical"
        sla_hours = 4
    elif any(k in text for k in ["broken", "stuck", "warm", "damaged", "today", "client", "ค้าง", "พัง"]):
        priority = "High"
        sla_hours = 8
    elif any(k in text for k in ["question", "renew", "request", "need", "สอบถาม", "ขอ"]):
        priority = "Medium"
        sla_hours = 24
    else:
        priority = "Low"
        sla_hours = 48

    return {
        "category": category,
        "sub_category": sub_category,
        "priority": priority,
        "assigned_team": assigned_team,
        "sla_hours": sla_hours,
        "triage_reason": f"{assigned_team} | {priority} | SLA {sla_hours}h",
    }


def ask_sop_assistant(question: str, lang: str = "th"):
    sop_text = load_sop_text()
    api_key = get_gemini_api_key()

    if api_key:
        lang_hint = "Reply very concisely in clear Thai (no emojis)." if lang == "th" else "Reply very concisely in clear English (no emojis)."
        prompt = (
            "You are an HR & Facility Operations Assistant. Answer STRICTLY based on the SOP below. "
            "If not in SOP, politely direct them to raise a ticket. "
            f"{lang_hint}\n\n--- SOP ---\n{sop_text}\n\n--- QUESTION ---\n{question}"
        )
        ok, answer, model = _call_gemini(api_key, prompt, timeout=30)
        if ok:
            return {"answer": answer, "mode": f"{model}"}

    sections = re.split(r"\n(?=## )", sop_text)
    q_tokens = set(re.findall(r"[a-zA-Z0-9ก-๙]{2,}", question.lower()))
    th_map = {
        "sla": ["sla", "ชั่วโมง", "ด่วน", "ฉุกเฉิน", "เร็ว"],
        "escalat": ["ส่งต่อ", "เกินกำหนด", "ค้าง", "หัวหน้า", "ตามงาน"],
        "meeting": ["ห้องประชุม", "จองห้อง", "ประชุม", "ว่าง"],
        "payroll": ["เงินเดือน", "ลา", "ประกันสังคม", "สวัสดิการ", "ที่จอดรถ", "บัตร"],
    }
    for eng_key, th_words in th_map.items():
        if any(w in question.lower() for w in th_words):
            q_tokens.add(eng_key)

    best_section, best_score = None, 0
    for sec in sections:
        score = sum(1 for tok in q_tokens if tok in sec.lower())
        if score > best_score:
            best_score = score
            best_section = sec.strip()

    if best_score == 0 or not best_section:
        msg = "ไม่พบข้อมูลในคู่มือ SOP กรุณาแจ้งเรื่องผ่านแท็บแจ้งเรื่องครับ" if lang == "th" else "Not found in SOP. Please raise a ticket."
        return {"answer": msg, "mode": "Offline SOP"}

    return {"answer": best_section, "mode": "Offline SOP"}


def ask_data_sql(question: str, lang: str = "th"):
    """
    Natural Language to SQL (Ask Data with AI):
    Converts a plain Thai/English question into a safe read-only SQLite query,
    executes it against hr_ops.db, and returns SQL + result table + short summary.
    """
    api_key = get_gemini_api_key()
    q_lower = question.lower()
    sql = ""
    mode = "Offline SQL Router"

    if api_key:
        prompt = (
            "Convert the user's question into a SINGLE valid SQLite read-only SELECT query using ONLY this schema. "
            "Never select password_hash. Return ONLY raw SQL without markdown fences or explanation.\n"
            f"{SCHEMA_CONTEXT}\nQuestion: {question}"
        )
        ok, raw_sql, model = _call_gemini(api_key, prompt, timeout=25)
        if ok:
            candidate = re.sub(r"```sql|```", "", raw_sql, flags=re.IGNORECASE).strip()
            if candidate.upper().startswith(("SELECT", "WITH")):
                sql = candidate
                mode = f"{model} (Text-to-SQL)"

    # Deterministic offline SQL templates if no API key or invalid LLM SQL
    if not sql:
        if any(k in q_lower for k in ["แผนก", "department", "ใคร", "พนักงาน"]):
            sql = (
                "SELECT e.department, COUNT(t.ticket_id) AS total_tickets, "
                "SUM(CASE WHEN t.status != 'Resolved' THEN 1 ELSE 0 END) AS open_tickets "
                "FROM tickets t INNER JOIN employees e ON t.employee_id = e.employee_id "
                "GROUP BY e.department ORDER BY total_tickets DESC;"
            )
        elif any(k in q_lower for k in ["ห้องประชุม", "room", "จอง", "booking"]):
            sql = (
                "SELECT mr.room_name, mr.size_category, COUNT(rb.booking_id) AS bookings, "
                "ROUND(AVG(rb.attendees), 1) AS avg_pax "
                "FROM room_bookings rb INNER JOIN meeting_rooms mr ON rb.room_id = mr.room_id "
                "GROUP BY mr.room_id ORDER BY bookings DESC;"
            )
        elif any(k in q_lower for k in ["เข้าออฟฟิศ", "วันไหน", "attendance", "wfh", "เข้างาน"]):
            sql = (
                "SELECT weekday_name, COUNT(*) AS total_logs, "
                "SUM(CASE WHEN work_mode = 'On-Site' THEN 1 ELSE 0 END) AS onsite_count, "
                "ROUND(100.0 * SUM(CASE WHEN work_mode = 'On-Site' THEN 1 ELSE 0 END) / COUNT(*), 1) AS onsite_pct "
                "FROM attendance_logs GROUP BY weekday_name ORDER BY onsite_pct DESC;"
            )
        elif any(k in q_lower for k in ["pantry", "กาแฟ", "ของว่าง", "สต็อก", "stock"]):
            sql = (
                "SELECT item_name, floor, stock_pct, reorder_threshold, "
                "CASE WHEN stock_pct <= reorder_threshold THEN 'Low Stock' ELSE 'Healthy' END AS stock_status "
                "FROM pantry_inventory ORDER BY stock_pct ASC;"
            )
        elif any(k in q_lower for k in ["จอดรถ", "parking", "รถ"]):
            sql = (
                "SELECT zone, COUNT(*) AS total_slots, "
                "SUM(CASE WHEN status = 'Occupied' THEN 1 ELSE 0 END) AS occupied, "
                "SUM(CASE WHEN status = 'Available' THEN 1 ELSE 0 END) AS available "
                "FROM parking_slots GROUP BY zone;"
            )
        else:
            sql = (
                "SELECT category, priority, COUNT(*) AS ticket_count, "
                "SUM(CASE WHEN status != 'Resolved' THEN 1 ELSE 0 END) AS open_count "
                "FROM tickets GROUP BY category, priority ORDER BY ticket_count DESC LIMIT 10;"
            )

    try:
        cols, rows = execute_safe_readonly_sql(sql)
    except Exception as e:
        return {"error": str(e), "sql": sql, "columns": [], "rows": [], "summary": str(e), "mode": mode}

    if lang == "th":
        summary = f"พบผลลัพธ์ {len(rows)} แถว จากฐานข้อมูลจริง" if rows else "ไม่พบข้อมูลที่ตรงกับคำถาม"
    else:
        summary = f"Returned {len(rows)} row(s) from live SQL database." if rows else "No matching records found."

    return {
        "sql": sql,
        "columns": cols,
        "rows": rows,
        "summary": summary,
        "mode": mode,
    }


def generate_executive_report(metrics: dict, lang: str = "th"):
    """Generates a crisp, executive-ready weekly summary with Hours Saved metrics."""
    k = metrics["kpis"]
    insights = metrics.get("insights", [])
    api_key = get_gemini_api_key()

    if api_key:
        lang_hint = "Write in crisp, bullet-point executive Thai (NO emojis, max 6 short lines)." if lang == "th" else "Write in crisp executive English bullets (NO emojis, max 6 short lines)."
        prompt = (
            f"Summarize these weekly HR & Facility Ops KPIs for executives. {lang_hint}\n"
            f"KPIs: {k}\nInsights: {insights}"
        )
        ok, text, model = _call_gemini(api_key, prompt, timeout=25)
        if ok:
            return {"report": text, "mode": model}

    if lang == "th":
        report = (
            f"สรุปรายงานผู้บริหารประจำสัปดาห์ (HR & Facility Ops)\n"
            f"- ปิดงานทันเวลา (SLA): {k['sla_compliance_pct']}% | ค้างดำเนินการ: {k['active_tickets']} รายการ (เกินกำหนด {k['overdue_open_tickets']})\n"
            f"- อัตราใช้ห้องประชุม: {k['overall_room_utilization_pct']}% | ที่จอดรถใช้งาน: {k['parking_occupied']}/{k['parking_total']} ช่อง\n"
            f"- สต็อก Pantry ใกล้หมด: {k['pantry_low_count']} รายการ (ระบบเปิดใบเบิกอัตโนมัติพร้อมทำงาน)\n"
            f"- เวลาทำงานที่ประหยัดได้จาก Automation: {k['hours_saved']} ชั่วโมง/สัปดาห์\n"
            f"- ข้อเสนอแนะหลัก: {insights[0] if insights else 'ระบบทำงานปกติ'}"
        )
    else:
        report = (
            f"Weekly Executive Summary (HR & Facility Ops)\n"
            f"- SLA Compliance: {k['sla_compliance_pct']}% | Active Tickets: {k['active_tickets']} ({k['overdue_open_tickets']} overdue)\n"
            f"- Room Utilization: {k['overall_room_utilization_pct']}% | Parking Occupied: {k['parking_occupied']}/{k['parking_total']}\n"
            f"- Low-Stock Pantry Items: {k['pantry_low_count']} (auto-restock active)\n"
            f"- Estimated Time Saved via Automation: {k['hours_saved']} hrs/week\n"
            f"- Key Recommendation: {insights[0] if insights else 'Operations healthy'}"
        )
    return {"report": report, "mode": "Automated SQL Summary"}
