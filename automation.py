import os
from datetime import datetime
import requests
from database import get_connection


def run_sla_escalation():
    """
    Automated Escalation Engine:
    Scans all non-resolved tickets whose sla_due_at < now, escalates them to
    status='Escalated' (incrementing escalation_level), records an audit log,
    and optionally pushes a webhook alert (Slack/Discord/Custom).
    """
    conn = get_connection()
    cur = conn.cursor()
    now_str = datetime.now().isoformat(timespec="seconds")

    overdue_rows = cur.execute(
        """
        SELECT ticket_id, title, category, priority, assigned_team, sla_due_at, escalation_level
        FROM tickets
        WHERE status IN ('Open', 'In Progress')
          AND sla_due_at < ?
        ORDER BY sla_due_at ASC;
        """,
        (now_str,),
    ).fetchall()

    escalated = []
    webhook_url = os.environ.get("ESCALATION_WEBHOOK_URL", "").strip()

    for row in overdue_rows:
        new_level = row["escalation_level"] + 1
        cur.execute(
            """
            UPDATE tickets
            SET status = 'Escalated', escalation_level = ?
            WHERE ticket_id = ?;
            """,
            (new_level, row["ticket_id"]),
        )

        action_msg = (
            f"Ticket #{row['ticket_id']} ('{row['title']}') breached SLA ({row['sla_due_at']}). "
            f"Auto-escalated to Level {new_level} ({row['assigned_team']} Lead)."
        )
        cur.execute(
            """
            INSERT INTO automation_logs (workflow_name, target_ref, action_taken, status, created_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            ("SLA Escalation Bot", f"TICKET-{row['ticket_id']}", action_msg, "Escalated", now_str),
        )

        if webhook_url:
            try:
                requests.post(webhook_url, json={"content": f"[SLA ALERT] {action_msg}"}, timeout=5)
            except Exception:
                pass

        escalated.append(
            {
                "ticket_id": row["ticket_id"],
                "title": row["title"],
                "assigned_team": row["assigned_team"],
                "escalation_level": new_level,
                "sla_due_at": row["sla_due_at"],
            }
        )

    if not escalated:
        cur.execute(
            """
            INSERT INTO automation_logs (workflow_name, target_ref, action_taken, status, created_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            ("SLA Escalation Bot", "ALL_TICKETS", "Scan completed. 0 overdue tickets found.", "Clean", now_str),
        )

    conn.commit()
    conn.close()

    return {
        "scanned_at": now_str,
        "escalated_count": len(escalated),
        "escalated_tickets": escalated,
    }
