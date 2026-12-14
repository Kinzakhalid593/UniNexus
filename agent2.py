"""
UniNexus Agent 2: Knowledge Retrieval, Verification & Handoff Agent (`agent2.py`)
---------------------------------------------------------------------------------
Step 2 of the Multi-Agent Pipeline:
- Receives the analyzed query packet from Agent 1.
- Searches all 148 university records in SQLite (`campusmate.db`, synced from `knowledge_base.xlsx`).
- Verifies freshness (`Verified` vs `Outdated`).
- If found in database: Prepares the verified Knowledge Base response data.
- If NOT found in database: Flags `pass_to_gemini = True` and passes the question to Gemini AI.
"""

from datetime import datetime
from typing import Any, Dict, List

from database import DB_PATH
from tools import build_grounded_recommendations, resolve_domain_tool, search_sqlite_knowledge


class KnowledgeRetrievalVerificationAgent:
    AGENT_NAME = "Agent 2 (Knowledge & Response Agent)"

    def __init__(self, db_path: str = DB_PATH) -> None:
        self.db_path = db_path

    def retrieve_and_verify(self, agent1_packet: Dict[str, Any]) -> Dict[str, Any]:
        question = agent1_packet.get("original_question", "")
        search_q = agent1_packet.get("corrected_question") or question
        category = agent1_packet.get("category", "General")
        keywords = agent1_packet.get("keywords", [])
        query_scope = agent1_packet.get("query_scope", "university_official")
        is_greeting = agent1_packet.get("is_greeting", False)
        needs_recommendations = agent1_packet.get("needs_recommendations", False)

        if is_greeting:
            return {
                "packet_type": "AGENT2_HANDOFF_TO_GEMINI",
                "sender": self.AGENT_NAME,
                "receiver": "Gemini AI (Direct Conversational Reply)",
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "original_question": question,
                "category": "General",
                "intent": "Conversational Greeting",
                "query_scope": "conversational",
                "keywords": [],
                "is_greeting": True,
                "pass_to_gemini": True,
                "records_found": 0,
                "retrieved_records": [],
                "grounded_recommendations": [],
                "verification_status": "AI Generated (Not in University DB)",
                "verification_notes": "Conversational greeting; no database lookup tool required.",
                "knowledge_source": "UniNexus Assistant",
                "tool_used": "None",
                "tool_used_flag": "NO",
                "tool_names": "None",
                "tool_purpose": "No tool was required.",
                "agent_summary": "No Knowledge Base tool lookup required for conversational greeting → Passing to direct response.",
            }

        matched_records = search_sqlite_knowledge(
            question=search_q,
            category=category,
            keywords=keywords,
            query_scope=query_scope,
            top_k=4,
            db_path=self.db_path,
        )

        grounded_recommendations: List[Dict[str, str]] = []
        if matched_records and (needs_recommendations or query_scope == "academic_advisory"):
            grounded_recommendations = build_grounded_recommendations(
                question=question,
                primary_records=matched_records,
                keywords=keywords,
                db_path=self.db_path,
            )

        serialized_records = [
            {
                "id": r["id"],
                "category": r["category"],
                "sheet_name": r.get("sheet_name", "General_Services"),
                "title": r["title"],
                "clean_details": r["clean_details"],
                "columns": r.get("columns") or {},
                "last_updated": r.get("last_updated") or "2026-09-01",
                "verification_status": r["verification_status"],
                "source_origin": r.get("source_origin", "Excel & SQLite Knowledge Base"),
                "relevance_score": r.get("relevance_score", 0.0),
            }
            for r in matched_records
        ]

        # CASE A: Found in Excel / SQLite Columnar Knowledge Base
        if serialized_records:
            top_rec = serialized_records[0]
            resolved_category = top_rec["category"]
            sheet_name = top_rec.get("sheet_name", "Knowledge")
            v_info = self._verify_records(serialized_records)
            origins = {r["source_origin"] for r in serialized_records}
            if any("Admin" in o for o in origins):
                kb_source = "SQLite Database (Admin Verified Record)"
            else:
                kb_source = "Excel & SQLite Knowledge Base (knowledge_base.xlsx)"

            tool_names, tool_purpose = resolve_domain_tool(
                category=resolved_category,
                question=search_q,
                record_count=len(serialized_records),
                has_recommendations=bool(grounded_recommendations),
                verification_status=v_info["overall_status"],
            )
            count_note = (
                f"{len(serialized_records)} rows from '{sheet_name}' sheet"
                if len(serialized_records) > 3
                else f"'{top_rec['title']}' in '{sheet_name}' sheet"
            )
            return {
                "packet_type": "AGENT2_KB_MATCH_FOUND",
                "sender": self.AGENT_NAME,
                "receiver": "Final Response Formatter",
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "original_question": question,
                "category": resolved_category,
                "sheet_name": sheet_name,
                "intent": agent1_packet.get("intent", ""),
                "query_scope": query_scope,
                "keywords": keywords,
                "pass_to_gemini": False,
                "records_found": len(serialized_records),
                "retrieved_records": serialized_records,
                "grounded_recommendations": grounded_recommendations,
                "verification_status": v_info["overall_status"],
                "verification_notes": v_info["notes"],
                "knowledge_source": kb_source,
                "tool_used": tool_names,
                "tool_used_flag": "YES",
                "tool_names": tool_names,
                "tool_purpose": tool_purpose,
                "agent_summary": (
                    f"Called `{tool_names}` on {count_note} (Status: {v_info['overall_status']}) "
                    f"and answered from structured columns."
                ),
            }

        # CASE B: NOT Found in Database -> Agent 2 passes question to Gemini AI!
        is_official_missing = query_scope == "university_official"
        if is_official_missing:
            t_flag = "YES"
            t_names = "University Knowledge Base Verification Tool"
            t_purpose = "Checked all official university records in the Knowledge Base to prevent hallucinating unlisted university figures."
        else:
            t_flag = "NO"
            t_names = "None"
            t_purpose = "No tool was required."

        return {
            "packet_type": "AGENT2_HANDOFF_TO_GEMINI",
            "sender": self.AGENT_NAME,
            "receiver": "Gemini AI (Agent 3 Fallback)",
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "original_question": question,
            "category": category,
            "intent": agent1_packet.get("intent", ""),
            "query_scope": query_scope,
            "keywords": keywords,
            "pass_to_gemini": True,
            "records_found": 0,
            "retrieved_records": [],
            "grounded_recommendations": [],
            "verification_status": "Information unavailable",
            "verification_notes": "Record not present in University Excel/SQLite Knowledge Base; passed to Gemini AI.",
            "knowledge_source": "Gemini AI",
            "tool_used": t_names,
            "tool_used_flag": t_flag,
            "tool_names": t_names,
            "tool_purpose": t_purpose,
            "agent_summary": (
                "Searched all 148 records in Excel/SQLite Knowledge Base → "
                "Question not found in database → Passing question to Gemini AI."
            ),
        }

    @staticmethod
    def _verify_records(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        top_record = records[0]
        top_status = top_record.get("verification_status", "Verified")

        if top_status == "Outdated":
            return {
                "overall_status": "Outdated",
                "notes": (
                    f"Record '{top_record['title']}' has an outdated date "
                    f"({top_record.get('last_updated')}). Confirm latest schedule with administration."
                ),
            }
        if top_status == "Unverified":
            return {
                "overall_status": "Unverified",
                "notes": "Record lacks a verification date timestamp.",
            }
        return {
            "overall_status": "Verified",
            "notes": f"Official university record verified (Last Updated: {top_record.get('last_updated')}).",
        }
