# Unified HR & Facility Ops Cockpit

An end-to-end **HR Operations, Facility Management, and General Administration (GA)** web platform built to consolidate scattered workplace data, automate repetitive workflows, and turn daily operations into executive insights.

---

## Key Capabilities

1. **Unified Service Desk & AI Auto-Triage**
   - Employees submit Facility, People Services (HR), and GA/Pantry requests in one portal.
   - AI automatically classifies the request, assigns the responsible team, and sets SLA deadlines (4h / 8h / 24h / 48h).
2. **Automated SLA Escalation Bot**
   - Scans open tickets against SLA deadlines, automatically escalates overdue cases, logs every event in an audit trail, and supports Webhook alerts.
3. **4 Consolidated Workplace Data Streams**
   - **Meeting Rooms:** Smart booking with conflict detection and automatic alternative room suggestions.
   - **Hybrid Attendance:** One-click On-Site / WFH check-in with Mon–Fri office occupancy analytics.
   - **Parking Management:** Interactive parking slot grid (reserve/release in 1 click).
   - **Pantry Auto-Restock:** Live stock tracking that automatically opens a GA restock ticket when stock drops to `<= 20%`.
4. **Ask Data with AI (Text-to-SQL) & SOP Assistant**
   - Ask business questions in plain Thai or English; the system generates and executes safe read-only SQL queries against the live database.
   - Grounded SOP Policy Assistant powered by **Google Gemini Free Tier** (with automatic offline fallback).
5. **1-Click Executive Weekly Report & BI Export**
   - Generates a printable executive summary with estimated **Hours Saved**.
   - One-click CSV export for all tables (`tickets`, `room_bookings`, `attendance_logs`, `parking_slots`, `pantry_inventory`, `employees`) ready for **Power BI** and **Tableau**.
6. **Role-Based Login & Bilingual UI (TH / EN)**
   - Session-based authentication (`HR Ops Admin` and `Employee` demo accounts) with instant Thai/English switching.

---

## System Architecture

```mermaid
flowchart LR
    UI["Infographic Cockpit UI (TH/EN)"] <--> API["Flask REST API + Auth"]
    API <--> DB[("SQLite Star-Schema DB")]
    API --> AI["Gemini Free API / Offline SQL & SOP"]
    API --> BOT["SLA Escalation & Pantry Auto-Restock"]
    DB --> BI["CSV Export -> Power BI & Tableau"]
```

---

## Quick Start

```bash
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5050**

### Demo Accounts (Password: `demo1234`)
* **HR Ops Admin:** `pimchanok@company.co.th`
* **Employee:** `nattapong@company.co.th`

### Optional Free Gemini API Key
Click **AI Key** in the top bar and paste a free key from [Google AI Studio](https://aistudio.google.com/apikey), or leave blank to use Offline Mode.
