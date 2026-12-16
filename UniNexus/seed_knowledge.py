"""
UniNexus Columnar Excel Knowledge Base Loader & Migration Utility (`seed_knowledge.py`)
---------------------------------------------------------------------------------------
Organizes `knowledge_base.xlsx` in true structured COLUMNAR format across 8 domain sheets:
  1. `Courses`           (course_code, course_title, credit_hours, department, prerequisites, description, last_updated, keywords)
  2. `Fees`              (fee_item, program_or_group, rate_or_waiver, semester_or_total_fee, extra_charges, payment_and_eligibility, last_updated, keywords)
  3. `Departments`       (department_name, hod_or_dean, office_location, office_hours, programs_offered, contact_email, focus_areas_and_labs, last_updated, keywords)
  4. `Facilities`        (facility_name, location, operating_timings, access_or_cost, services_and_equipment, last_updated, keywords)
  5. `Admissions`        (admission_topic, eligibility_criteria, key_dates_or_fee, procedure_details, last_updated, keywords)
  6. `Academic_Policies` (policy_title, key_rule_or_threshold, policy_details, last_updated, keywords)
  7. `Academic_Advisory` (advisory_title, target_track, recommended_courses, advisory_guidance, last_updated, keywords)
  8. `General_Services`  (service_or_topic, office_or_platform, timings_or_contact, service_details, last_updated, keywords)
"""

import io
import os
import re
from typing import Any, Dict, List, Tuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

EXCEL_FILENAME = "knowledge_base.xlsx"
COLUMNAR_EXCEL_FILENAME = "knowledge_base_columnar.xlsx"

SHEET_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "Courses": {
        "category": "Courses",
        "title_col": "course_title",
        "columns": [
            "course_code",
            "course_title",
            "credit_hours",
            "department",
            "prerequisites",
            "description",
            "last_updated",
            "keywords",
        ],
    },
    "Fees": {
        "category": "Fees",
        "title_col": "fee_item",
        "columns": [
            "fee_item",
            "program_or_group",
            "rate_or_waiver",
            "semester_or_total_fee",
            "extra_charges",
            "payment_and_eligibility",
            "last_updated",
            "keywords",
        ],
    },
    "Departments": {
        "category": "Departments",
        "title_col": "department_name",
        "columns": [
            "department_name",
            "hod_or_dean",
            "office_location",
            "office_hours",
            "programs_offered",
            "contact_email",
            "focus_areas_and_labs",
            "last_updated",
            "keywords",
        ],
    },
    "Facilities": {
        "category": "Facilities",
        "title_col": "facility_name",
        "columns": [
            "facility_name",
            "location",
            "operating_timings",
            "access_or_cost",
            "services_and_equipment",
            "last_updated",
            "keywords",
        ],
    },
    "Admissions": {
        "category": "Admissions",
        "title_col": "admission_topic",
        "columns": [
            "admission_topic",
            "eligibility_criteria",
            "key_dates_or_fee",
            "procedure_details",
            "last_updated",
            "keywords",
        ],
    },
    "Academic_Policies": {
        "category": "Academic Policies",
        "title_col": "policy_title",
        "columns": [
            "policy_title",
            "key_rule_or_threshold",
            "policy_details",
            "last_updated",
            "keywords",
        ],
    },
    "Academic_Advisory": {
        "category": "Academic Advisory",
        "title_col": "advisory_title",
        "columns": [
            "advisory_title",
            "target_track",
            "recommended_courses",
            "advisory_guidance",
            "last_updated",
            "keywords",
        ],
    },
    "General_Services": {
        "category": "General",
        "title_col": "service_or_topic",
        "columns": [
            "service_or_topic",
            "office_or_platform",
            "timings_or_contact",
            "service_details",
            "last_updated",
            "keywords",
        ],
    },
}

CATEGORY_TO_SHEET = {cfg["category"]: sheet for sheet, cfg in SHEET_SCHEMAS.items()}


def _extract_date_and_clean(details: str) -> Tuple[str, str]:
    m = re.search(r"\[Last Updated:\s*(\d{4}-\d{2}-\d{2})\]", details or "", re.I)
    dt = m.group(1) if m else "2026-09-01"
    clean = re.sub(r"\s*\[Last Updated:\s*\d{4}-\d{2}-\d{2}\]\s*", "", details or "").strip()
    return dt, clean


def _parse_pipe_map(clean: str) -> Tuple[Dict[str, str], List[str]]:
    kv: Dict[str, str] = {}
    rest: List[str] = []
    for part in [p.strip() for p in clean.split(" | ") if p.strip()]:
        if ":" in part and len(part.split(":", 1)[0]) < 36:
            k, v = part.split(":", 1)
            kv[k.strip().lower()] = v.strip()
        else:
            rest.append(part)
    return kv, rest


def convert_legacy_row_to_columns(category: str, title: str, details: str, keywords: str) -> Tuple[str, Dict[str, str]]:
    """Transform a legacy row-based FAQ entry into its structured sheet & dedicated column dict."""
    last_updated, clean = _extract_date_and_clean(details)
    kv, rest = _parse_pipe_map(clean)
    sheet = CATEGORY_TO_SHEET.get(category, "General_Services")

    if sheet == "Courses":
        code_m = re.search(r"\b([A-Z]{2}-\d{3})\b", title + " " + clean)
        return sheet, {
            "course_code": kv.get("course code") or (code_m.group(1) if code_m else "—"),
            "course_title": title,
            "credit_hours": kv.get("credit hours") or "3",
            "department": kv.get("department") or "Computing",
            "prerequisites": kv.get("prerequisites") or "None",
            "description": kv.get("description") or (" ".join(rest) if rest else clean),
            "last_updated": last_updated,
            "keywords": keywords,
        }

    if sheet == "Fees":
        prog = "All Students"
        if "(" in title and ")" in title:
            prog = title.split("(", 1)[1].split(")", 1)[0].strip()
        elif "engineering" in title.lower():
            prog = "BE Electrical / Computer Engineering"
        elif "hostel" in title.lower():
            prog = "On-Campus Residents"
        elif "transport" in title.lower():
            prog = "City Commuter Students"
        elif "summer" in title.lower():
            prog = "Summer Session Enrollees"
        elif "scholarship" in title.lower() or "aid" in title.lower() or "concession" in title.lower():
            prog = "Eligible Undergraduate / Graduate Students"

        m_cr = re.search(r"(USD\s*[\d,]+\s*(?:per|/)\s*credit\s*hour)", clean, re.I)
        m_pct = re.search(r"(\d+%\s*(?:to|–|-)\s*\d+%\s*(?:tuition\s*)?(?:waiver|discount|of\s*tuition)|\d+%\s*tuition\s*(?:waiver|discount))", clean, re.I)
        m_wk = re.search(r"(USD\s*[\d,]+\s*per\s*week)", clean, re.I)
        m_sem = re.search(r"(USD\s*[\d,]+\s*per\s*semester)", clean, re.I)
        all_usd = re.findall(r"USD\s*[\d,]+", clean)

        if m_cr:
            rate = m_cr.group(1)
        elif m_pct:
            rate = m_pct.group(1)
        elif "40%" in clean and "30%" in clean:
            rate = "40% Upfront + 30% Midterm + 30% Final"
        elif "100% tuition refund" in clean.lower():
            rate = "100% (Wk 1) / 75% (Wk 2) / 50% (Wk 3)"
        elif m_wk:
            rate = m_wk.group(1)
        elif m_sem:
            rate = m_sem.group(1)
        elif all_usd:
            rate = all_usd[0]
        else:
            rate = "Official Policy Schedule"

        m_tot = re.search(r"Total[^:]*:\s*(USD\s*[\d,]+(?:–[\d,]+)?)", clean, re.I)
        m_rng = re.search(r"(USD\s*[\d,]+\s*[–-]\s*[\d,]+)", clean)
        if m_tot:
            total_fee = f"{m_tot.group(1)} per semester"
        elif m_rng:
            total_fee = m_rng.group(1)
        elif "capped at usd 75" in clean.lower():
            total_fee = "Max USD 75 Cap"
        elif "8 credit hours" in clean.lower():
            total_fee = "Up to 8 Credit Hours"
        elif len(all_usd) >= 2:
            total_fee = f"{all_usd[0]} – {all_usd[-1]}"
        elif len(all_usd) == 1:
            total_fee = all_usd[0]
        else:
            total_fee = "Varies by Eligibility"

        extra_m = re.findall(r"([A-Za-z &/\-]+Fee:\s*USD\s*[\d,]+(?:\s*per\s*semester)?|Security(?:\s*Deposit)?:\s*USD\s*[\d,]+|Mess[^:]*:\s*USD\s*[\d,]+)", clean)
        extras = "; ".join(e.strip() for e in extra_m[:3]) if extra_m else "Included / None"

        return sheet, {
            "fee_item": title,
            "program_or_group": prog,
            "rate_or_waiver": rate,
            "semester_or_total_fee": total_fee,
            "extra_charges": extras,
            "payment_and_eligibility": clean,
            "last_updated": last_updated,
            "keywords": keywords,
        }

    if sheet == "Departments":
        hod = kv.get("head of department") or kv.get("dean") or kv.get("director") or "Department Chair"
        loc = kv.get("location") or "Main Academic Campus"
        hrs = kv.get("office hours") or "Mon–Fri 8:30 AM – 4:30 PM"
        progs = kv.get("programs offered") or kv.get("role") or "Undergraduate & Graduate Courses"
        email_m = re.search(r"([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)", clean)
        email = kv.get("contact") or (email_m.group(1) if email_m else "info@uninexus.edu")
        focus_parts = [
            kv[k] for k in ("focus areas", "specializations", "dedicated facilities", "dedicated lab", "labs")
            if kv.get(k)
        ] + rest
        focus = "; ".join(focus_parts) if focus_parts else progs
        return sheet, {
            "department_name": title,
            "hod_or_dean": hod,
            "office_location": loc,
            "office_hours": hrs,
            "programs_offered": progs,
            "contact_email": email,
            "focus_areas_and_labs": focus,
            "last_updated": last_updated,
            "keywords": keywords,
        }

    if sheet == "Facilities":
        loc = kv.get("location") or ""
        if not loc:
            m_loc = re.search(r"(?:located at|Location:?)\s*([^.|]+)", clean, re.I)
            if m_loc:
                loc = m_loc.group(1).strip()
            elif "(" in clean and "," in clean.split("(", 1)[1].split(")", 1)[0]:
                loc = clean.split("(", 1)[1].split(",", 1)[0].strip()
            else:
                loc = "UniNexus Main Campus"
        hrs = kv.get("hours") or kv.get("timings") or kv.get("medical clinic hours") or ""
        if not hrs:
            m_hr = re.search(r"((?:Mon[–-]Sat|Mon[–-]Fri)?\s*\d{1,2}:\d{2}\s*[AP]M\s*[–-]\s*\d{1,2}:\d{2}\s*[AP]M|24/7[^.|]*)", clean, re.I)
            hrs = m_hr.group(1).strip() if m_hr else "8:30 AM – 5:00 PM"
        cost_m = re.search(r"(Free[^.|]*|USD\s*[\d,]+[^.|]*|subsidized[^.|]*)", clean, re.I)
        access = kv.get("cost") or (cost_m.group(1).strip() if cost_m else "Open to Enrolled Students (ID Card)")
        return sheet, {
            "facility_name": title,
            "location": loc,
            "operating_timings": hrs,
            "access_or_cost": access,
            "services_and_equipment": clean,
            "last_updated": last_updated,
            "keywords": keywords,
        }

    if sheet == "Admissions":
        crit_m = re.search(r"(Minimum\s*\d+%[^.|]*|CGPA\s*[>=≥]+\s*\d\.\d+[^.|]*|SAT[^.|]*|HEC[^.|]*|First-year[^.|]*)", clean, re.I)
        crit = crit_m.group(1).strip() if crit_m else (kv.get("eligibility") or "Official Admission Requirement")
        dt_m = re.search(r"((?:July|August|October|November|December|Weeks?|days?)[^.|]*\d{4}?|USD\s*[\d,]+|\d+\s*MCQs[^.|]*)", clean, re.I)
        dates = kv.get("timings") or (dt_m.group(1).strip() if dt_m else f"Updated {last_updated}")
        return sheet, {
            "admission_topic": title,
            "eligibility_criteria": crit,
            "key_dates_or_fee": dates,
            "procedure_details": clean,
            "last_updated": last_updated,
            "keywords": keywords,
        }

    if sheet == "Academic_Policies":
        rule_m = re.search(r"(at least 75%[^.|]*|CGPA[^.|]*\d\.\d+|Weeks?\s*\d+[^.|]*|\d+[–-]\d+\s*credit\s*hours|4\.00[^.|]*|Turnitin[^.|]*|\d+%\s*[^.|]*)", clean, re.I)
        rule = rule_m.group(1).strip() if rule_m else clean.split(".")[0][:80]
        return sheet, {
            "policy_title": title,
            "key_rule_or_threshold": rule,
            "policy_details": clean,
            "last_updated": last_updated,
            "keywords": keywords,
        }

    if sheet == "Academic_Advisory":
        codes = re.findall(r"[A-Z]{2}-\d{3}", clean)
        rec_courses = ", ".join(dict.fromkeys(codes)) if codes else "Core & Elective Curriculum"
        track = "All Undergraduate Students"
        for dept_label in ("Computer Science", "Artificial Intelligence", "Cyber Security", "Data Science", "Software", "Hardware", "Freshman", "Probation", "Capstone"):
            if dept_label.lower() in (title + " " + clean).lower():
                track = f"{dept_label} Track"
                break
        return sheet, {
            "advisory_title": title,
            "target_track": track,
            "recommended_courses": rec_courses,
            "advisory_guidance": clean,
            "last_updated": last_updated,
            "keywords": keywords,
        }

    # General_Services
    off = kv.get("location") or "UniNexus Administration / Student Portal"
    if "portal.uninexus.edu" in clean:
        off = "portal.uninexus.edu"
    tc = kv.get("hours") or kv.get("24/7 emergency extension") or "Official University Service"
    return "General_Services", {
        "service_or_topic": title,
        "office_or_platform": off,
        "timings_or_contact": tc,
        "service_details": clean,
        "last_updated": last_updated,
        "keywords": keywords,
    }


def _synthesize_clean_details(sheet: str, col_data: Dict[str, str]) -> str:
    """Create a human-readable pipe summary from structured columns for unified indexing."""
    cfg = SHEET_SCHEMAS[sheet]
    skip = {cfg["title_col"], "last_updated", "keywords"}
    parts = []
    for c in cfg["columns"]:
        if c in skip:
            continue
        val = (col_data.get(c) or "").strip()
        if val and val != "—":
            label = c.replace("_", " ").title()
            parts.append(f"{label}: {val}")
    return " | ".join(parts)


def migrate_excel_to_columnar_sheets(excel_path: str = EXCEL_FILENAME) -> bool:
    """
    If `knowledge_base.xlsx` is still in legacy single-sheet row format (`Knowledge` sheet only),
    upgrade it into the 8 styled multi-column domain worksheets while preserving all 148 records.
    """
    if not os.path.exists(excel_path):
        return False

    with open(excel_path, "rb") as f:
        raw_bytes = f.read()

    wb_check = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    sheet_names = list(wb_check.sheetnames)
    if all(s in sheet_names for s in SHEET_SCHEMAS):
        wb_check.close()
        return False

    if "Knowledge" not in sheet_names:
        wb_check.close()
        return False

    ws_old = wb_check["Knowledge"]
    rows_iter = ws_old.iter_rows(values_only=True)
    old_headers = [str(h or "").strip() for h in next(rows_iter)]
    idx_map = {col: old_headers.index(col) for col in ["category", "title", "details", "keywords"]}

    grouped: Dict[str, List[Dict[str, str]]] = {s: [] for s in SHEET_SCHEMAS}
    for row in rows_iter:
        if not row:
            continue
        title = str(row[idx_map["title"]] or "").strip()
        if not title:
            continue
        cat = str(row[idx_map["category"]] or "General").strip()
        det = str(row[idx_map["details"]] or "").strip()
        kw = str(row[idx_map["keywords"]] or "").strip()
        sheet_target, col_dict = convert_legacy_row_to_columns(cat, title, det, kw)
        grouped[sheet_target].append(col_dict)
    wb_check.close()

    wb_new = Workbook()
    # Remove default blank sheet
    wb_new.remove(wb_new.active)

    header_fill = PatternFill(start_color="1D4B7A", end_color="1D4B7A", fill_type="solid")
    alt_fill = PatternFill(start_color="F4F8FF", end_color="F4F8FF", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    cell_font = Font(name="Calibri", size=10, color="0F172A")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
    thin_side = Side(border_style="thin", color="CBD5E1")
    grid_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    for sheet_name, cfg in SHEET_SCHEMAS.items():
        ws = wb_new.create_sheet(title=sheet_name)
        cols = cfg["columns"]
        ws.append(cols)
        for col_idx in range(1, len(cols) + 1):
            c = ws.cell(row=1, column=col_idx)
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = grid_border
        ws.row_dimensions[1].height = 26

        for r_offset, item in enumerate(grouped[sheet_name], start=2):
            ws.append([item.get(col_key, "") for col_key in cols])
            for col_idx in range(1, len(cols) + 1):
                cell = ws.cell(row=r_offset, column=col_idx)
                cell.font = bold_font if col_idx in (1, 2) else cell_font
                if r_offset % 2 == 1:
                    cell.fill = alt_fill
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                cell.border = grid_border

        # Auto-size column widths cleanly
        for col_idx, col_key in enumerate(cols, start=1):
            letter = get_column_letter(col_idx)
            sample_max = max(
                [len(col_key)] + [min(len(str(it.get(col_key, ""))), 48) for it in grouped[sheet_name]]
            )
            ws.column_dimensions[letter].width = max(15, sample_max + 4)
        ws.freeze_panes = "A2"

    columnar_companion = os.path.join(os.path.dirname(os.path.abspath(excel_path)), COLUMNAR_EXCEL_FILENAME)
    saved_any = False
    for target_p in (excel_path, columnar_companion):
        try:
            wb_new.save(target_p)
            saved_any = True
        except PermissionError:
            continue
    return saved_any


def read_excel_records(excel_path: str = EXCEL_FILENAME) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Read all structured columnar sheets from `knowledge_base.xlsx` (or `knowledge_base_columnar.xlsx`)."""
    migrate_excel_to_columnar_sheets(excel_path)

    columnar_companion = os.path.join(os.path.dirname(os.path.abspath(excel_path)), COLUMNAR_EXCEL_FILENAME)
    active_path = columnar_companion if os.path.exists(columnar_companion) else excel_path

    with open(active_path, "rb") as f:
        raw_bytes = f.read()

    wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    records: List[Dict[str, Any]] = []
    sheet_list = [s for s in SHEET_SCHEMAS if s in wb.sheetnames]

    if sheet_list:
        for sheet_name in sheet_list:
            cfg = SHEET_SCHEMAS[sheet_name]
            ws = wb[sheet_name]
            rows_iter = ws.iter_rows(values_only=True)
            headers = [str(h or "").strip() for h in next(rows_iter)]
            for row in rows_iter:
                if not row:
                    continue
                col_data = {
                    headers[i]: str(row[i] if i < len(row) and row[i] is not None else "").strip()
                    for i in range(len(headers))
                    if headers[i]
                }
                title = col_data.get(cfg["title_col"], "").strip()
                if not title:
                    continue
                last_upd = col_data.get("last_updated") or "2026-09-01"
                clean_det = _synthesize_clean_details(sheet_name, col_data)
                records.append(
                    {
                        "sheet_name": sheet_name,
                        "category": cfg["category"],
                        "title": title,
                        "columns": col_data,
                        "clean_details": clean_det,
                        "details": f"{clean_det} [Last Updated: {last_upd}]",
                        "last_updated": last_upd,
                        "keywords": col_data.get("keywords", ""),
                    }
                )
    elif "Knowledge" in wb.sheetnames:
        ws_old = wb["Knowledge"]
        rows_iter = ws_old.iter_rows(values_only=True)
        old_headers = [str(h or "").strip() for h in next(rows_iter)]
        idx_map = {col: old_headers.index(col) for col in ["category", "title", "details", "keywords"]}
        sheet_list = list(SHEET_SCHEMAS.keys())
        for row in rows_iter:
            if not row:
                continue
            title = str(row[idx_map["title"]] or "").strip()
            if not title:
                continue
            cat = str(row[idx_map["category"]] or "General").strip()
            det = str(row[idx_map["details"]] or "").strip()
            kw = str(row[idx_map["keywords"]] or "").strip()
            sh, col_data = convert_legacy_row_to_columns(cat, title, det, kw)
            last_upd = col_data.get("last_updated") or "2026-09-01"
            clean_det = _synthesize_clean_details(sh, col_data)
            records.append(
                {
                    "sheet_name": sh,
                    "category": SHEET_SCHEMAS[sh]["category"],
                    "title": title,
                    "columns": col_data,
                    "clean_details": clean_det,
                    "details": f"{clean_det} [Last Updated: {last_upd}]",
                    "last_updated": last_upd,
                    "keywords": kw,
                }
            )

    wb.close()
    return sheet_list, records


def ensure_excel_knowledge_base(excel_path: str = EXCEL_FILENAME) -> dict:
    """Ensure `knowledge_base.xlsx` is present and structured in columnar worksheets."""
    if os.path.exists(excel_path):
        sheets, records = read_excel_records(excel_path)
        return {
            "created": False,
            "path": excel_path,
            "sheets": sheets,
            "record_count": len(records),
        }
    raise FileNotFoundError(f"Required Excel knowledge base not found at {excel_path}")
