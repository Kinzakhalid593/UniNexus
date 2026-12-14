"""
UniNexus Gemini API Service (`gemini_service.py`)
-------------------------------------------------
Provides live access to Google Gemini (`gemini-3.5-flash` / `gemini-3.5-flash-lite`)
using credentials stored securely in `.env`.
Called whenever Agent 2 determines a student's question is NOT present in the
University Excel/SQLite Knowledge Base.
"""

import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class GeminiService:
    def __init__(self) -> None:
        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.preferred_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
        self._client = None

        if self.api_key:
            try:
                from google import genai
                self._client = genai.Client(api_key=self.api_key)
            except Exception:
                self._client = None

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _candidate_models(self) -> List[str]:
        models: List[str] = []
        for m in [self.preferred_model, "gemini-3.5-flash-lite", "gemini-3.5-flash"]:
            if m and m not in models:
                models.append(m)
        return models

    def _call_gemini_rest(self, model_name: str, prompt: str, system_instruction: str) -> Optional[str]:
        if not self.api_key:
            return None
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        payload = {
            "systemInstruction": {"role": "user", "parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.3,
                "maxOutputTokens": 1500,
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
                "User-Agent": "google-genai-sdk/2.10.0 gl-python/3.14",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                candidates = body.get("candidates") or []
                if candidates:
                    parts = (candidates[0].get("content") or {}).get("parts") or []
                    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                    if text:
                        return text
        except Exception:
            return None
        return None

    def _call_gemini(self, prompt: str, system_instruction: str) -> Tuple[Optional[str], str]:
        if not self.api_key:
            return None, self.preferred_model

        candidate_models = self._candidate_models()

        if self._client is not None:
            try:
                from google.genai import types

                for model_name in candidate_models:
                    try:
                        response = self._client.models.generate_content(
                            model=model_name,
                            contents=prompt,
                            config=types.GenerateContentConfig(
                                system_instruction=system_instruction,
                                temperature=0.3,
                                max_output_tokens=1500,
                            ),
                        )
                        if response and getattr(response, "text", None):
                            return response.text.strip(), model_name
                    except Exception:
                        continue
            except Exception:
                pass

        for model_name in candidate_models:
            rest_text = self._call_gemini_rest(model_name, prompt, system_instruction)
            if rest_text:
                return rest_text, model_name

        return None, self.preferred_model

    def answer_unlisted_question(
        self,
        question: str,
        keywords: List[str],
        is_official_uni_topic: bool = False,
    ) -> Dict[str, Any]:
        """
        Invoked when Agent 2 searches the SQLite/Excel Knowledge Base and finds
        NO matching record.
        - If `is_official_uni_topic` is True (e.g. an unlisted program's fee or internal rule),
          Gemini explains clearly that this specific official figure/policy is not listed in
          UniNexus's database, never invents fake university numbers, and provides helpful general guidance.
        - Otherwise, Gemini directly answers the student's academic/general question clearly.
        """
        if is_official_uni_topic:
            system_instruction = (
                "You are the Gemini AI fallback assistant connected to Agent 2 of UniNexus University. "
                "Agent 2 checked the official UniNexus Excel/SQLite Knowledge Base and confirmed this specific "
                "university record is NOT in the database. Clearly state first that this exact official UniNexus "
                "figure/record is unavailable in the university database (never invent fake fees, dates, or room numbers), "
                "advise checking with the UniNexus Registrar/Admissions desk, and briefly provide helpful general academic context."
            )
        else:
            system_instruction = (
                "You are the Gemini AI assistant connected to Agent 2 of UniNexus University. "
                "Agent 2 checked the university Knowledge Base, found no matching record for this question, "
                "and passed the question to you. Answer the student's question directly, accurately, and clearly "
                "in 2 to 3 smooth, well-written paragraphs (around 120-200 words) covering the clear definition, "
                "how it works, and a practical example. Do NOT output markdown pipe tables (`| --- |`) and never invent official UniNexus fees or policies."
            )

        prompt = (
            f"Student Question: {question}\n"
            f"Extracted Keywords: {', '.join(keywords) if keywords else 'General Inquiry'}\n\n"
            "Provide a clear, accurate, complete, student-friendly response."
        )

        text, used_model = self._call_gemini(prompt=prompt, system_instruction=system_instruction)
        if text:
            return {
                "success": True,
                "used_live_api": True,
                "model": used_model,
                "content": text,
            }

        # Offline fallback if sandbox/network has no internet access
        fallback_text = self._offline_synthesis(question, keywords, is_official_uni_topic)
        return {
            "success": True,
            "used_live_api": False,
            "model": f"{self.preferred_model} (Fallback)",
            "content": fallback_text,
        }

    @staticmethod
    def _offline_synthesis(question: str, keywords: List[str], is_official_uni_topic: bool) -> str:
        if is_official_uni_topic:
            return (
                "This specific official record is **not currently listed** in the UniNexus Excel/SQLite Knowledge Base. "
                "To avoid inaccurate figures, UniNexus does not invent official fees, dates, or policies. "
                "Please verify directly with the **UniNexus Registrar or Admissions Helpdesk** (`registrar@uninexus.edu` / `+1-800-555-UNIN`)."
            )
        q_lower = question.lower()
        if "artificial intelligence" in q_lower or "machine learning" in q_lower:
            return (
                "- **Artificial Intelligence (AI)** is the field of computer science dedicated to building systems capable of reasoning, learning, perception, and decision-making.\n"
                "- **Machine Learning (ML)** is a subset of AI where algorithms learn predictive patterns from data through training, loss optimization, and validation rather than explicit hard-coded instructions."
            )
        topic = ", ".join(keywords[:4]) if keywords else question.strip("?. ")
        return (
            f"**Gemini Educational Overview ({topic}):**\n\n"
            f"This question lies outside the internal UniNexus administrative database. "
            f"In academic study, **{topic}** encompasses its core definitions, underlying theoretical principles, "
            f"and practical real-world applications."
        )


gemini_service = GeminiService()
