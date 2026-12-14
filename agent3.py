"""
UniNexus Agent 3: Knowledge Response Formatter & Gemini AI Handler (`agent3.py`)
--------------------------------------------------------------------------------
- When Agent 2 finds records in the Excel/SQLite Knowledge Base:
  Formats the exact Knowledge Base record(s) cleanly and attaches grounded
  academic recommendations.
- When Agent 2 reports `pass_to_gemini = True` (Question not found in DB):
  Executes the Gemini AI response (`gemini-3.5-flash`) while maintaining
  academic reliability safeguards on unlisted official university fees/policies.
"""

import re
from datetime import datetime
from typing import Any, Dict, List, Tuple

from gemini_service import gemini_service


def synthesize_record_prose(rec: Dict[str, Any]) -> str:
    """
    Synthesize a clean, natural conversational paragraph from a Knowledge Base record's
    structured columns — NO bullet-field dumps (Image 1) and NO raw pipe tables (Image 2).
    """
    title = (rec.get("title") or "").strip()
    cat = (rec.get("category") or "General").strip()
    cols = rec.get("columns") or {}
    det = (rec.get("clean_details") or "").strip()

    if cat == "Courses":
        code = cols.get("course_code") or ""
        credits = cols.get("credit_hours") or "3"
        dept = cols.get("department") or "Computing"
        prereq = cols.get("prerequisites") or "None"
        desc = (cols.get("description") or "").strip()
        if not desc:
            kv, extras = _parse_pipe_kv(det)
            code = code or kv.get("course code", "")
            credits = kv.get("credit hours") or credits
            dept = kv.get("department") or dept
            prereq = kv.get("prerequisites") or prereq
            desc = kv.get("description") or (" ".join(extras) if extras else det)
        prereq_sentence = (
            "It has no prerequisites"
            if prereq.lower() in {"none", "n/a", "nil", ""}
            else f"Its official prerequisites are **{prereq}**"
        )
        code_note = f" (Course Code: {code})" if code and code not in title else ""
        return (
            f"**{title}**{code_note} is a **{credits}** credit-hour course offered by the **{dept}** department. "
            f"{prereq_sentence}. {desc}"
        ).strip()

    if cat == "Departments":
        hod = cols.get("hod_or_dean") or ""
        loc = cols.get("office_location") or ""
        hrs = cols.get("office_hours") or ""
        progs = cols.get("programs_offered") or ""
        email = cols.get("contact_email") or ""
        focus = cols.get("focus_areas_and_labs") or ""
        if not hod:
            kv, _ = _parse_pipe_kv(det)
            hod = kv.get("head of department") or kv.get("dean") or kv.get("director") or "Department Chair"
            loc = kv.get("location") or "Main Campus"
            progs = kv.get("programs offered") or kv.get("role") or ""
            email = kv.get("contact") or ""
            focus = kv.get("focus areas") or kv.get("specializations") or kv.get("labs") or ""
        contact_part = f" (Office Hours: {hrs}; Email: `{email}`)" if hrs and email else (f" (Email: `{email}`)" if email else "")
        prog_part = f" It offers {progs}." if progs else ""
        focus_part = f" Key focus areas and facilities include {focus.rstrip('.')}." if focus and focus != progs else ""
        return (
            f"**{title}** is headed by **{hod}** and located at **{loc}**{contact_part}.{prog_part}{focus_part}"
        ).strip()

    if cat == "Fees":
        prose = cols.get("payment_and_eligibility") or det.replace(" | ", ". ")
        return f"**{title}:** {prose}".strip()

    if cat == "Facilities":
        prose = cols.get("services_and_equipment") or det
        clean_prose = prose.replace(" | ", ". ")
        return f"**{title}:** {clean_prose}".strip()

    if cat == "Admissions":
        prose = cols.get("procedure_details") or det
        return f"**{title}:** {prose.replace(' | ', '. ')}".strip()

    if cat == "Academic Policies":
        prose = cols.get("policy_details") or det
        return f"**{title}:** {prose.replace(' | ', '. ')}".strip()

    if cat == "Academic Advisory":
        prose = cols.get("advisory_guidance") or det
        return f"**{title}:** {prose.replace(' | ', '. ')}".strip()

    prose = cols.get("service_details") or det
    return f"**{title}:** {prose.replace(' | ', '. ')}".strip()


def _parse_pipe_kv(clean_details: str) -> Tuple[Dict[str, str], List[str]]:
    kv: Dict[str, str] = {}
    extras: List[str] = []
    for part in [p.strip() for p in clean_details.split(" | ") if p.strip()]:
        if ":" in part and len(part.split(":", 1)[0]) < 36:
            k, v = part.split(":", 1)
            kv[k.strip().lower()] = v.strip()
        else:
            extras.append(part)
    return kv, extras


def extract_table_schema_and_row(rec: Dict[str, Any], schema_cat: str) -> Tuple[List[str], List[str]]:
    """
    Convert any Knowledge Base record into structured multi-column table headers and row cells
    so Fees, Departments, Courses, Facilities, Policies, Admissions, Advisory, and General
    always display in a crisp spreadsheet-style columnar table.
    """
    title = rec.get("title", "")
    cat = rec.get("category", "General")
    det = rec.get("clean_details", "")
    status = rec.get("verification_status", "Verified")
    updated = rec.get("last_updated") or "2026-09-01"
    kv, extras = _parse_pipe_kv(det)

    if schema_cat == "Courses":
        headers = ["Course Code", "Course Title", "Credit Hours", "Department", "Prerequisites", "Description"]
        code_match = re.search(r"\b([A-Z]{2}-\d{3})\b", title + " " + det)
        code = kv.get("course code") or (code_match.group(1) if code_match else "—")
        credits = kv.get("credit hours") or "3"
        dept = kv.get("department") or "Computing"
        prereq = kv.get("prerequisites") or "None"
        desc = kv.get("description") or (" • ".join(extras) if extras else det)
        return headers, [_safe_cell(code), _safe_cell(title), _safe_cell(credits), _safe_cell(dept), _safe_cell(prereq), _safe_cell(desc)]

    if schema_cat == "Departments":
        headers = ["Department / Office", "Head / Dean", "Location", "Programs Offered / Role", "Contact & Highlights"]
        head = kv.get("head of department") or kv.get("dean") or kv.get("director") or "—"
        loc = kv.get("location") or "Main Campus"
        progs = kv.get("programs offered") or kv.get("role") or "—"
        highlights_parts = []
        for k in ("contact", "office hours", "focus areas", "specializations", "dedicated facilities", "dedicated lab", "labs"):
            if kv.get(k):
                highlights_parts.append(kv[k])
        if extras:
            highlights_parts.extend(extras)
        if not highlights_parts and "contact:" in det.lower():
            highlights_parts.append(det.split("Contact:", 1)[-1].strip())
        highlights = " • ".join(highlights_parts) if highlights_parts else det
        return headers, [_safe_cell(title), _safe_cell(head), _safe_cell(loc), _safe_cell(progs), _safe_cell(highlights)]

    if schema_cat == "Fees":
        headers = ["Fee / Scholarship Item", "Rate / Waiver", "Semester / Total Amount", "Official Breakdown & Conditions", "Status"]
        rate = kv.get("rate") or kv.get("tuition fee") or ""
        total = kv.get("total") or kv.get("semester total") or ""

        if not rate:
            m_cr = re.search(r"(USD\s*[\d,]+\s*(?:per|/)\s*credit\s*hour)", det, re.I)
            m_pct = re.search(r"(\d+%\s*(?:to|–|-)\s*\d+%\s*(?:tuition\s*)?(?:waiver|discount|of\s*tuition)|\d+%\s*tuition\s*(?:waiver|discount))", det, re.I)
            m_wk = re.search(r"(USD\s*[\d,]+\s*per\s*week)", det, re.I)
            m_sem = re.search(r"(USD\s*[\d,]+\s*per\s*semester)", det, re.I)
            m_usd = re.findall(r"USD\s*[\d,]+", det)
            if m_cr:
                rate = m_cr.group(1)
            elif m_pct:
                rate = m_pct.group(1)
            elif "40%" in det and "30%" in det:
                rate = "40% + 30% + 30% Plan"
            elif "100% tuition refund" in det.lower():
                rate = "100% / 75% / 50% / 0%"
            elif m_wk:
                rate = m_wk.group(1)
            elif m_sem:
                rate = m_sem.group(1)
            elif m_usd:
                rate = m_usd[0]
            else:
                rate = "Official Schedule"

        if not total:
            m_tot = re.search(r"Total[^:]*:\s*(USD\s*[\d,]+(?:–[\d,]+)?)", det, re.I)
            m_rng = re.search(r"(USD\s*[\d,]+\s*[–-]\s*[\d,]+)", det)
            all_usd = re.findall(r"USD\s*[\d,]+", det)
            if m_tot:
                total = f"{m_tot.group(1)} / Sem"
            elif m_rng:
                total = m_rng.group(1)
            elif "capped at usd 75" in det.lower():
                total = "Capped at USD 75"
            elif "8 credit hours" in det.lower():
                total = "Up to 8 Cr. Hrs + USD 45"
            elif len(all_usd) >= 2:
                total = f"{all_usd[0]} – {all_usd[-1]}"
            elif len(all_usd) == 1:
                total = all_usd[0]
            elif "gpa" in det.lower() or "cgpa" in det.lower():
                m_gpa = re.search(r"((?:C?GPA|SGPA)\s*(?:>=|>|≥)\s*\d\.\d+)", det, re.I)
                total = m_gpa.group(1) if m_gpa else "Merit / Need Based"
            else:
                total = "Per Semester Policy"

        return headers, [_safe_cell(title), _safe_cell(rate), _safe_cell(total), _safe_cell(det), _safe_cell(status)]

    if schema_cat == "Facilities":
        headers = ["Facility / Campus Center", "Location", "Timings / Access", "Services & Equipment", "Status"]
        loc = kv.get("location") or ""
        hours = kv.get("hours") or kv.get("timings") or kv.get("medical clinic hours") or kv.get("24/7 emergency extension") or ""
        if not loc:
            m_loc = re.search(r"(?:located at|Location:?)\s*([^.|]+)", det, re.I)
            if m_loc:
                loc = m_loc.group(1).strip()
            elif "(" in det and ")" in det:
                paren = det.split("(", 1)[1].split(")", 1)[0]
                if "," in paren:
                    loc = paren.split(",", 1)[0].strip()
        if not hours:
            m_hr = re.search(r"(\d{1,2}:\d{2}\s*[AP]M\s*[–-]\s*\d{1,2}:\d{2}\s*[AP]M|24/7[^.|]*)", det, re.I)
            hours = m_hr.group(1).strip() if m_hr else "Campus Operating Hours"
        if not loc:
            loc = "UniNexus Main Campus"

        rem_parts = [v for k, v in kv.items() if k not in {"location", "hours", "timings", "medical clinic hours"}]
        rem_parts.extend(extras)
        services = " • ".join(rem_parts) if rem_parts else det
        return headers, [_safe_cell(title), _safe_cell(loc), _safe_cell(hours), _safe_cell(services), _safe_cell(status)]

    # Admissions, Academic Policies, Academic Advisory, General, or Mixed Categories
    headers = ["Record / Topic", "Category", "Key Rule / Highlight", "Official University Details", "Updated", "Status"]
    highlight = ""
    if kv:
        first_k, first_v = next(iter(kv.items()))
        highlight = f"{first_k.title()}: {first_v[:65]}"
    else:
        m_rule = re.search(r"(\d+%\s*[A-Za-z]+|CGPA\s*[<>=≥]+\s*\d\.\d+|Weeks?\s*\d+(?:\s*(?:and|to|–|-)\s*\d+)?|USD\s*[\d,]+|\d+–\d+\s*credit\s*hours|4\.00)", det, re.I)
        if m_rule:
            highlight = m_rule.group(1)
        else:
            highlight = det.split(".")[0][:68]
    return headers, [_safe_cell(title), _safe_cell(cat), _safe_cell(highlight), _safe_cell(det), _safe_cell(updated), _safe_cell(status)]


class IntelligentResponseAgent:
    AGENT_NAME = "Agent 3 / Gemini AI Engine"

    def generate_response(self, agent2_packet: Dict[str, Any]) -> Dict[str, Any]:
        question = agent2_packet.get("original_question", "")
        category = agent2_packet.get("category", "General")
        intent = agent2_packet.get("intent", "")
        query_scope = agent2_packet.get("query_scope", "university_official")
        keywords = agent2_packet.get("keywords", [])
        records: List[Dict[str, Any]] = agent2_packet.get("retrieved_records", [])
        recommendations: List[Dict[str, str]] = agent2_packet.get("grounded_recommendations", [])
        pass_to_gemini: bool = agent2_packet.get("pass_to_gemini", False)
        is_greeting: bool = agent2_packet.get("is_greeting", False)
        tool_used = agent2_packet.get("tool_used", "None")
        tool_used_flag = agent2_packet.get("tool_used_flag", "NO")
        tool_names = agent2_packet.get("tool_names", "None")
        tool_purpose = agent2_packet.get("tool_purpose", "No tool was required.")

        # PATH 0: Conversational Greeting (No Tool Required)
        if is_greeting:
            v_status = "AI Generated (Not in University DB)"
            answer_source = "UniNexus Multi-Agent Assistant"
            category = "General"
            tool_used_flag = "NO"
            tool_names = "None"
            tool_purpose = "No tool was required."
            final_text = (
                "Hello! Welcome to **UniNexus Multi-Agent University Assistant**. "
                "You can ask about official courses, prerequisites, semester fees, departments, campus facilities, "
                "admissions, or academic policies, or ask any general academic topic and Gemini AI will answer it directly."
            )
            summary_note = "Responded to conversational greeting without invoking external tools."

        # PATH A: Question FOUND in Excel / SQLite Knowledge Base
        elif not pass_to_gemini and records:
            v_status = agent2_packet.get("verification_status", "Verified")
            answer_source = agent2_packet.get(
                "knowledge_source", "Excel & SQLite Knowledge Base (knowledge_base.xlsx)"
            )
            final_text = self._format_kb_response(
                records=records,
                verification_status=v_status,
                recommendations=recommendations,
            )
            summary_note = (
                f"Delivered verified response from the University Knowledge Base using {tool_names}."
            )

        # PATH B: Question NOT in Knowledge Base -> Agent 2 passed question to Gemini AI
        else:
            is_official_missing = query_scope == "university_official"
            gemini_res = gemini_service.answer_unlisted_question(
                question=question,
                keywords=keywords,
                is_official_uni_topic=is_official_missing,
            )
            if is_official_missing:
                v_status = "Information unavailable"
                answer_source = f"Gemini AI ({gemini_res['model']}) — Official DB Record Unavailable"
                category_display = category
                tool_used_flag = "YES"
                tool_names = "University Knowledge Base Verification Tool"
                tool_purpose = "Checked all official university records in the Knowledge Base to prevent hallucinating unlisted university figures."
            else:
                v_status = "AI Generated (Not in University DB)"
                answer_source = f"Gemini AI ({gemini_res['model']})"
                category_display = "General Education" if category == "General" else category
                tool_used_flag = "NO"
                tool_names = "None"
                tool_purpose = "No tool was required."
            category = category_display
            tool_used = tool_names

            final_text = gemini_res["content"]
            summary_note = (
                f"Gemini AI ({gemini_res['model']}) answered the question passed by Agent 2."
            )

        return {
            "packet_type": "FINAL_RESPONSE_PACKET",
            "sender": self.AGENT_NAME,
            "receiver": "Student Website",
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "question": question,
            "category": category,
            "tool_used": tool_names,
            "tool_used_flag": tool_used_flag,
            "tool_names": tool_names,
            "tool_purpose": tool_purpose,
            "category_with_tool": f"{category} • Tool: {tool_names}",
            "intent": intent,
            "query_scope": query_scope,
            "pass_to_gemini": pass_to_gemini,
            "verification_status": v_status,
            "verification_notes": agent2_packet.get("verification_notes", ""),
            "answer_source": answer_source,
            "final_answer": final_text,
            "matched_records": records,
            "recommendations": recommendations,
            "agent_summary": summary_note,
        }

    @staticmethod
    def _format_pipe_details(clean_details: str) -> str:
        """Turn pipe-separated Knowledge Base fields (`A: 1 | B: 2`) into crisp bullet points."""
        if " | " not in clean_details:
            return clean_details
        parts = [p.strip() for p in clean_details.split(" | ") if p.strip()]
        formatted_lines = []
        for p in parts:
            if ":" in p and len(p.split(":", 1)[0]) < 35:
                key, val = p.split(":", 1)
                formatted_lines.append(f"- **{key.strip()}:** {val.strip()}")
            else:
                formatted_lines.append(f"- {p}")
        return "\n".join(formatted_lines)

    @classmethod
    def _format_kb_response(
        cls,
        records: List[Dict[str, Any]],
        verification_status: str,
        recommendations: List[Dict[str, str]],
    ) -> str:
        paragraphs: List[str] = []

        if verification_status == "Outdated":
            paragraphs.append(
                "⚠️ **Outdated Record Alert:** This record in the knowledge base has an older update date "
                f"(`{records[0]['last_updated']}`). Please confirm current dates with the relevant university office."
            )

        primary = records[0]
        # Broad category overview (e.g., "Fees", "Departments", "Courses", "Facilities")
        if len(records) > 4:
            cat = primary["category"]
            if cat == "Fees":
                summaries = []
                for r in records[:8]:
                    cols = r.get("columns") or {}
                    rate = cols.get("rate_or_waiver") or ""
                    tot = cols.get("semester_or_total_fee") or ""
                    summaries.append(f"**{r['title']}** ({rate}; {tot})".replace("(; )", ""))
                paragraphs.append(
                    "Official UniNexus Fee & Scholarship overview from the Knowledge Base: "
                    + "; ".join(summaries)
                    + "."
                )
            elif cat == "Departments":
                summaries = []
                for r in records:
                    cols = r.get("columns") or {}
                    hod = cols.get("hod_or_dean") or ""
                    loc = cols.get("office_location") or ""
                    summaries.append(f"**{r['title']}** (Head: {hod}, {loc})")
                paragraphs.append(
                    f"UniNexus includes {len(records)} official departments and academic offices: "
                    + "; ".join(summaries)
                    + "."
                )
            elif cat == "Courses":
                summaries = []
                for r in records[:10]:
                    cols = r.get("columns") or {}
                    cr = cols.get("credit_hours") or "3"
                    pr = cols.get("prerequisites") or "None"
                    summaries.append(f"**{r['title']}** ({cr} Cr. Hrs, Prereq: {pr})")
                paragraphs.append(
                    "Official courses offered in the UniNexus Knowledge Base include: "
                    + "; ".join(summaries)
                    + "."
                )
            else:
                summaries = [synthesize_record_prose(r) for r in records[:5]]
                paragraphs.extend(summaries)
        else:
            paragraphs.append(synthesize_record_prose(primary))

        if recommendations:
            rec_sentences = []
            for rec in recommendations[:2]:
                clean_reason = (rec.get("reason") or "").replace(" | ", ". ")
                rec_sentences.append(f"**{rec['title']}** — {clean_reason}")
            paragraphs.append("**Academic Advisor Guidance:** " + " ".join(rec_sentences))

        return "\n\n".join(paragraphs).strip()
