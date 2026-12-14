"""
UniNexus Multi-Agent Orchestrator (`orchestrator.py`)
-----------------------------------------------------
Coordinates the clear multi-agent workflow requested:
  1. Agent 1 (Query Analyzer) analyzes the student's question and passes it to Agent 2.
  2. Agent 2 searches the connected Excel & SQLite Knowledge Base (`campusmate.db`):
     - If found in Knowledge Base: Agent 2 verifies and generates the grounded KB response.
     - If NOT found in Knowledge Base: Agent 2 passes the question to Gemini AI, and
       Gemini AI generates the answer.
  3. Returns metadata in the exact required order:
     1) Status -> 2) Source -> 3) Category / Tool Used.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from agent1 import QueryUnderstandingAgent
from agent2 import KnowledgeRetrievalVerificationAgent
from agent3 import IntelligentResponseAgent
from database import DB_PATH, log_query_and_communications


class UniNexusOrchestrator:
    def __init__(self, db_path: str = DB_PATH) -> None:
        self.db_path = db_path
        self.agent1 = QueryUnderstandingAgent()
        self.agent2 = KnowledgeRetrievalVerificationAgent(db_path=db_path)
        self.agent3 = IntelligentResponseAgent()

    def process_student_query(
        self,
        student_question: str,
        session_id: str = "default-student-session",
        user_id: Optional[int] = None,
        user_email: Optional[str] = None,
    ) -> Dict[str, Any]:
        question = (student_question or "").strip()
        if not question:
            return {"success": False, "error": "Please enter a valid question."}

        agent_trace: List[Dict[str, Any]] = []

        try:
            # STEP 1: Agent 1 analyzes the question and passes structured query to Agent 2
            agent1_packet = self.agent1.analyze_query(question)
            t1 = datetime.now().strftime("%H:%M:%S")
            agent_trace.append(
                {
                    "step_order": 1,
                    "sender": "Agent 1 (Query Analyzer)",
                    "receiver": "Agent 2 (Knowledge Base Agent)",
                    "summary": agent1_packet["agent_summary"],
                    "payload": {
                        "category": agent1_packet["category"],
                        "intent": agent1_packet["intent"],
                        "keywords": agent1_packet["keywords"],
                    },
                    "status": "completed",
                    "timestamp": t1,
                }
            )

            # STEP 2: Agent 2 searches SQLite / Excel Knowledge Base
            agent2_packet = self.agent2.retrieve_and_verify(agent1_packet)
            final_packet = self.agent3.generate_response(agent2_packet)
            t2 = datetime.now().strftime("%H:%M:%S")

            if not agent2_packet["pass_to_gemini"]:
                # Found in Knowledge Base -> Agent 2 generates verified KB response
                agent_trace.append(
                    {
                        "step_order": 2,
                        "sender": "Agent 2 (Knowledge & Response Agent)",
                        "receiver": "Student Response",
                        "summary": agent2_packet["agent_summary"],
                        "payload": {
                            "matched_records": [r["title"] for r in agent2_packet["retrieved_records"]],
                            "status": final_packet["verification_status"],
                            "source": final_packet["answer_source"],
                            "tool": final_packet["tool_used"],
                        },
                        "status": "warning" if final_packet["verification_status"] == "Outdated" else "completed",
                        "timestamp": t2,
                    }
                )
                if final_packet["recommendations"]:
                    agent_trace.append(
                        {
                            "step_order": 3,
                            "sender": "Agent 3 (Academic Recommendation Tool)",
                            "receiver": "Student Response",
                            "summary": f"Added {len(final_packet['recommendations'])} grounded academic recommendation(s) from university records.",
                            "payload": {
                                "recommended": [r["title"] for r in final_packet["recommendations"]]
                            },
                            "status": "completed",
                            "timestamp": datetime.now().strftime("%H:%M:%S"),
                        }
                    )
            else:
                # NOT Found in Knowledge Base -> Agent 2 passes question to Gemini AI -> Gemini answers
                agent_trace.append(
                    {
                        "step_order": 2,
                        "sender": "Agent 2 (Knowledge Base Check)",
                        "receiver": "Gemini AI",
                        "summary": agent2_packet["agent_summary"],
                        "payload": {"records_found": 0, "handoff": "Gemini AI"},
                        "status": "warning",
                        "timestamp": t2,
                    }
                )
                agent_trace.append(
                    {
                        "step_order": 3,
                        "sender": "Gemini AI",
                        "receiver": "Student Response",
                        "summary": final_packet["agent_summary"],
                        "payload": {
                            "source": final_packet["answer_source"],
                            "tool": final_packet["tool_used"],
                        },
                        "status": "completed",
                        "timestamp": datetime.now().strftime("%H:%M:%S"),
                    }
                )

            query_id = log_query_and_communications(
                session_id=session_id,
                student_question=question,
                detected_category=final_packet["category"],
                detected_intent=final_packet["intent"],
                query_scope=final_packet["query_scope"],
                verification_status=final_packet["verification_status"],
                answer_source=final_packet["answer_source"],
                final_answer=final_packet["final_answer"],
                recommendations=final_packet["recommendations"],
                agent_trace=agent_trace,
                user_id=user_id,
                user_email=user_email,
                tool_used_flag=final_packet["tool_used_flag"],
                tool_names=final_packet["tool_names"],
                tool_purpose=final_packet["tool_purpose"],
                db_path=self.db_path,
            )

            return {
                "success": True,
                "query_id": query_id,
                "question": question,
                "verification_status": final_packet["verification_status"],
                "answer_source": final_packet["answer_source"],
                "category": final_packet["category"],
                "tool_used": final_packet["tool_used"],
                "tool_used_flag": final_packet["tool_used_flag"],
                "tool_names": final_packet["tool_names"],
                "tool_purpose": final_packet["tool_purpose"],
                "category_with_tool": final_packet["category_with_tool"],
                "intent": final_packet["intent"],
                "query_scope": final_packet["query_scope"],
                "pass_to_gemini": final_packet["pass_to_gemini"],
                "final_answer": final_packet["final_answer"],
                "matched_records": final_packet["matched_records"],
                "recommendations": final_packet["recommendations"],
                "agent_trace": agent_trace,
            }

        except Exception as exc:
            return {
                "success": False,
                "question": question,
                "verification_status": "Error",
                "answer_source": "Orchestrator Fallback",
                "category_with_tool": "System • Tool: Error Recovery",
                "final_answer": "An unexpected error occurred while processing your question.",
                "error_detail": str(exc),
                "agent_trace": agent_trace,
            }
