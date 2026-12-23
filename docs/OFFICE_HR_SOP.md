# Office, Facility & HR Operations Standard Operating Procedure (SOP)

**Document Version:** 1.0  
**Owner:** HR Systems Automation & Facility Operations Team  
**Scope:** Facility Management, People Services, and General Administration (GA & Pantry)

---

## 1. Service Level Agreement (SLA) Matrix

All incoming employee requests submitted via the **Unified HR & Facility Ops Cockpit** are automatically triaged by AI into priority tiers:

| Priority | Response & Resolution SLA | Examples | Assigned Team |
| :--- | :--- | :--- | :--- |
| **Critical** | **4 Hours** | Office AC outage, water leak, new-hire onboarding blocker on Day 1, security card lockout | Facility Ops / People Services |
| **High** | **8 Hours** | Broken meeting room AV/projector, stuck urgent leave approval, client courier | Facility Ops / People Services / GA |
| **Medium** | **24 Hours** | Access card activation, payroll/social security inquiry, standard courier dispatch | People Services / Facility Ops |
| **Low** | **48 Hours** | Pantry coffee/snack restock, monthly parking sticker renewal | GA Team / Facility Ops |

---

## 2. Automated Escalation Workflow

To eliminate manual follow-ups and prevent SLA breaches, the **SLA Escalation Bot** monitors all open tickets automatically:

```mermaid
flowchart TD
    A[Employee Submits Request] --> B[AI Auto-Triage Classifies Category & SLA]
    B --> C[Ticket Routed to Assigned Team]
    C --> D{Resolved Within SLA?}
    D -- Yes --> E[Close Ticket & Log Resolution Time]
    D -- No --> F[SLA Escalation Bot Detects Overdue]
    F --> G[Upgrade Status to 'Escalated' Level 1]
    G --> H[Notify Team Lead via Webhook / Alert]
    H --> I[Record Action in Automation Audit Log]
```

* **Level 1 Escalation (SLA Breached):** Ticket status is upgraded to `Escalated`, highlighted at the top of the Service Desk, and an alert is dispatched to the Team Lead.
* **Auditability:** Every automated triage and escalation event is recorded in `automation_logs` for monthly HR Ops review.

---

## 3. Meeting Room & Space Utilization Policy

* **Smart Sizing:** Teams of 2–4 people should book **Small (4 pax)** rooms. Large rooms (16 pax) are reserved for townhalls or cross-functional reviews (≥ 8 attendees).
* **Auto-Release Rule:** If a booked room is unoccupied 15 minutes past the start time, the booking is automatically released to reduce ghost bookings.
* **Conflict Resolution:** When a requested room is unavailable, the Cockpit automatically suggests the closest available room matching attendee capacity.

---

## 4. People Services & Benefits FAQ

* **Payroll & Social Security Claims:** Employees can submit dental/medical reimbursement inquiries via the **People Services** category. Standard processing SLA is 24 hours.
* **Emergency Leave:** If a leave approval is pending for more than 8 business hours, raise a High-priority ticket so HRBP can intervene.
* **Parking & Access Card:** Monthly parking renewals require submitting vehicle license plate details at least 5 business days before month-end.
