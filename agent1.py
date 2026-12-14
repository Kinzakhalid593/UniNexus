"""
UniNexus Agent 1: Query Analyzer & Classification Agent (`agent1.py`)
---------------------------------------------------------------------
Step 1 of the Multi-Agent Pipeline:
- Analyzes the student's raw question.
- Identifies Category, Intent, Keywords, and Recommended Tool/Feature.
- Passes a structured query packet to Agent 2.
"""

from datetime import datetime
from typing import Any, Dict

from tools import (
    classify_category_and_scope,
    correct_query_typos,
    is_conversational_greeting,
    resolve_domain_tool,
    tokenize_keywords,
)


class QueryUnderstandingAgent:
    AGENT_NAME = "Agent 1 (Query Analyzer)"

    def analyze_query(self, student_question: str) -> Dict[str, Any]:
        cleaned_question = " ".join((student_question or "").strip().split())
        corrected_question = correct_query_typos(cleaned_question)
        if is_conversational_greeting(corrected_question):
            return {
                "packet_type": "AGENT1_TO_AGENT2_ANALYZED_QUERY",
                "sender": self.AGENT_NAME,
                "receiver": "Agent 2 (Knowledge & Response Agent)",
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "original_question": cleaned_question,
                "corrected_question": corrected_question,
                "category": "General",
                "intent": "Conversational Greeting",
                "query_scope": "conversational",
                "keywords": [],
                "is_greeting": True,
                "needs_recommendations": False,
                "selected_tool": "None",
                "agent_summary": "Detected conversational greeting → No specialized database tool needed.",
            }

        keywords = tokenize_keywords(corrected_question)
        category, intent, query_scope, needs_recommendations = classify_category_and_scope(
            corrected_question, keywords
        )

        selected_tool, _ = resolve_domain_tool(
            category=category,
            question=corrected_question,
            has_recommendations=needs_recommendations,
        )

        return {
            "packet_type": "AGENT1_TO_AGENT2_ANALYZED_QUERY",
            "sender": self.AGENT_NAME,
            "receiver": "Agent 2 (Knowledge & Response Agent)",
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "original_question": cleaned_question,
            "corrected_question": corrected_question,
            "category": category,
            "intent": intent,
            "query_scope": query_scope,
            "keywords": keywords,
            "is_greeting": False,
            "needs_recommendations": needs_recommendations,
            "selected_tool": selected_tool,
            "agent_summary": (
                f"Analyzed question → Category: '{category}', Intent: '{intent}', "
                f"Candidate Tool: '{selected_tool}', "
                f"Keywords: [{', '.join(keywords[:6]) if keywords else 'general'}] → "
                f"Passed structured query to Agent 2."
            ),
        }
