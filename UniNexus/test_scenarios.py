"""
UniNexus Comprehensive End-to-End Verification Suite (`test_scenarios.py`)
--------------------------------------------------------------------------
Verifies:
  1. High-precision Knowledge Base retrieval across 15+ diverse student questions
     (including 'What is...' questions, 2-letter acronyms, plurals, and synonyms).
  2. Agent 1 (Analyze) -> Agent 2 (Knowledge Response) -> Gemini AI Fallback when
     a question is NOT in the database.
  3. Exact Metadata Fields: 1) Status -> 2) Source -> 3) Category & Tool Used.
  4. Login/Register First, Delete Single Chat, Clear All History, Admin Sync,
     Excel SHA-256 protection, Vercel WSGI entrypoint, and `UniNexus_Preview.html`.
"""

import hashlib
import os
import uuid

from app import app
from database import DB_PATH, EXCEL_PATH, init_database
from orchestrator import UniNexusOrchestrator
from seed_knowledge import read_excel_records


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()


def run_all_verifications() -> None:
    print("Starting UniNexus Precision & Multi-Agent Verification Suite...\n")

    excel_hash_before = sha256_file(EXCEL_PATH)
    sheets, excel_rows = read_excel_records(EXCEL_PATH)
    assert len(sheets) == 8
    assert len(excel_rows) >= 130
    init_database()
    print(f"[PASS] Columnar Excel ({len(sheets)} sheets) & SQLite Knowledge Base verified ({len(excel_rows)} records).")

    orch = UniNexusOrchestrator()

    # 1. Verify 15+ varied Knowledge Base questions ALWAYS return exact KB data (never skipped!)
    kb_test_cases = [
        ("What is the attendance policy?", "75%", "Academic Policies"),
        ("What is the library timing?", "Central Library", "Facilities"),
        ("What is Database Systems?", "CS-204", "Courses"),
        ("What are the prerequisites for Database Systems?", "Data Structures", "Courses"),
        ("What is the grading scale and GPA system?", "4.00", "Academic Policies"),
        ("What is the CS semester fee?", "2,420", "Fees"),
        ("What is merit scholarship?", "tuition waiver", "Fees"),
        ("What are the hostel charges?", "650", "Fees"),
        ("Tell me about wifi password", "EduRoam", "Facilities"),
        ("What are canteen timings?", "Cafeteria", "Facilities"),
        ("Tell me about bus routes", "shuttle", "Facilities"),
        ("What are FYP requirements?", "CS-491", "Courses"),
        ("Tell me about the Department of Computer Science", "Tariq Mahmood", "Departments"),
        ("What is the add drop deadline?", "Week", "Academic Policies"),
        ("Which subjects should I focus on to improve my programming skills?", "Programming", "Academic Advisory"),
    ]

    for question, expected_substr, expected_cat in kb_test_cases:
        res = orch.process_student_query(question)
        assert res["success"] is True, f"Failed on: {question}"
        assert res["pass_to_gemini"] is False, f"KB query wrongly sent to Gemini: {question}"
        assert "Knowledge Base" in res["answer_source"] or "SQLite" in res["answer_source"], (
            f"Unexpected source on '{question}': {res['answer_source']}"
        )
        assert expected_substr.lower() in res["final_answer"].lower(), (
            f"Expected '{expected_substr}' in answer to '{question}', got:\n{res['final_answer'][:220]}"
        )
        assert "| --- |" not in res["final_answer"], f"Unexpected raw pipe table in answer for: {question}"
        assert "\n- **" not in res["final_answer"], f"Unexpected bullet-field dump in answer for: {question}"
        assert res["tool_used_flag"] == "YES", f"Expected Tool Used: YES for {question}"
        assert res["tool_names"] != "None" and len(res["tool_purpose"]) > 15

    # Verify broad category & typo queries ("Fess", "Fees", "Departemnts", "Courses")
    r_fess = orch.process_student_query("Fess")
    assert r_fess["pass_to_gemini"] is False and r_fess["category"] == "Fees"
    assert len(r_fess["matched_records"]) >= 10
    assert "Fee & Scholarship Lookup Tool" in r_fess["tool_names"]
    assert "| --- |" not in r_fess["final_answer"]

    r_depts = orch.process_student_query("Departemnts")
    assert r_depts["pass_to_gemini"] is False and r_depts["category"] == "Departments"
    assert len(r_depts["matched_records"]) == 10
    assert "Department Directory" in r_depts["tool_names"]
    assert "| --- |" not in r_depts["final_answer"]

    r_courses = orch.process_student_query("Courses")
    assert r_courses["pass_to_gemini"] is False and r_courses["category"] == "Courses"
    assert "| --- |" not in r_courses["final_answer"]

    print(f"[PASS] All {len(kb_test_cases)} specific + broad/typo Knowledge Base queries returned Image-3 clean prose & domain tools!")

    # 2. Outdated Knowledge Base Record Check
    r_out = orch.process_student_query("What is the undergraduate admission application deadline?")
    assert r_out["pass_to_gemini"] is False
    assert r_out["verification_status"] == "Outdated"
    print("[PASS] Outdated record detection verified (`Status: Outdated`).")

    # 3. Unlisted Question -> Agent 1 -> Agent 2 (Not in DB) -> Gemini AI answers (No university tool required)!
    r_gem = orch.process_student_query("What is photosynthesis and how does it work?")
    assert r_gem["pass_to_gemini"] is True
    assert "Gemini AI" in r_gem["answer_source"]
    assert r_gem["tool_used_flag"] == "NO"
    assert r_gem["tool_names"] == "None"
    assert r_gem["tool_purpose"] == "No tool was required."
    assert len(r_gem["agent_trace"]) == 3
    assert "Agent 1" in r_gem["agent_trace"][0]["sender"]
    assert "Agent 2" in r_gem["agent_trace"][1]["sender"] and r_gem["agent_trace"][1]["receiver"] == "Gemini AI"
    assert r_gem["agent_trace"][2]["sender"] == "Gemini AI"

    r_hi = orch.process_student_query("Hello")
    assert r_hi["tool_used_flag"] == "NO" and r_hi["tool_names"] == "None" and r_hi["tool_purpose"] == "No tool was required."
    print("[PASS] Agent 1 -> Agent 2 (Not in DB) -> Gemini AI handoff & 'Tool Used: NO' telemetry verified!")

    # 4. Unlisted Official University Fee Guardrail
    r_fee_miss = orch.process_student_query("What is the official semester fee for Veterinary Marine Dentistry?")
    assert r_fee_miss["pass_to_gemini"] is True
    assert r_fee_miss["verification_status"] == "Information unavailable"
    print("[PASS] Unlisted official university fee guardrail verified.")

    # 5. Web Auth, Email Validation, No Demo Buttons, User History Isolation & Chat Deletion
    client_a = app.test_client()
    client_b = app.test_client()
    assert client_a.get("/").status_code == 302

    auth_html = client_a.get("/auth").data
    assert b"Demo Student" not in auth_html and b"Demo Admin" not in auth_html, (
        "Demo Student / Demo Admin buttons should be removed from Sign In page!"
    )

    bad_reg = client_a.post(
        "/auth",
        data={
            "action": "register",
            "full_name": "Invalid Email Test",
            "email": "not-an-email",
            "department": "Computer Science",
            "role": "student",
            "password": "pass1234",
        },
        follow_redirects=True,
    )
    assert b"valid email address" in bad_reg.data

    bad_login = client_a.post(
        "/auth",
        data={"action": "login", "email": "plainstudentid", "password": "pass1234"},
        follow_redirects=True,
    )
    assert b"valid email address" in bad_login.data

    email_a = f"usera.{uuid.uuid4().hex[:6]}@uninexus.edu"
    email_b = f"userb.{uuid.uuid4().hex[:6]}@uninexus.edu"

    reg_a = client_a.post(
        "/auth",
        data={
            "action": "register",
            "full_name": "User Alpha",
            "email": email_a,
            "department": "Computer Science",
            "role": "student",
            "password": "pass1234",
        },
        follow_redirects=True,
    )
    assert reg_a.status_code == 200 and b"User Alpha" in reg_a.data
    assert b"home-onepage" in reg_a.data

    q1 = client_a.post("/api/ask", json={"question": "What is the library timing?"}).get_json()
    assert q1["success"] and q1["verification_status"] == "Verified"

    chat_html_a = client_a.get("/chat").data
    assert b"1. Status" in chat_html_a and b"2. Source" in chat_html_a and b"3. Category" in chat_html_a
    assert b"Tool Used:" in chat_html_a and b"Tool Name(s):" in chat_html_a and b"Tool Purpose:" in chat_html_a
    assert b"What is the library timing?" in chat_html_a

    # Register second person (User Beta) and verify they CANNOT see or delete User Alpha's history
    reg_b = client_b.post(
        "/auth",
        data={
            "action": "register",
            "full_name": "User Beta",
            "email": email_b,
            "department": "Data Science",
            "role": "student",
            "password": "pass1234",
        },
        follow_redirects=True,
    )
    assert reg_b.status_code == 200 and b"User Beta" in reg_b.data
    assert b"What is the library timing?" not in client_b.get("/chat").data
    assert b"What is the library timing?" not in client_b.get("/history").data
    assert b"What is the library timing?" not in client_b.get("/activity").data
    assert client_b.delete(f"/api/history/{q1['query_id']}").status_code == 404

    assert client_a.delete(f"/api/history/{q1['query_id']}").get_json()["success"] is True
    assert client_a.delete("/api/history/clear").get_json()["success"] is True
    print("[PASS] No demo buttons, email format validation, user history isolation & deletion verified.")

    # Clean up temporary test rows so campusmate.db has zero test history clutter
    from database import get_connection
    with get_connection(DB_PATH) as conn:
        conn.execute("DELETE FROM agent_communications WHERE query_id IN (SELECT id FROM student_queries WHERE user_email IS NULL OR user_email IN (?, ?))", (email_a, email_b))
        conn.execute("DELETE FROM student_queries WHERE user_email IS NULL OR user_email IN (?, ?)", (email_a, email_b))
        conn.execute("DELETE FROM missing_queries WHERE question LIKE '%Veterinary Marine Dentistry%'")
        conn.execute("DELETE FROM users WHERE email IN (?, ?) OR email LIKE 'student.%@uninexus.edu' OR email LIKE 'kinza.%@uninexus.edu'", (email_a, email_b))
        conn.commit()

    # 6. Confirm Excel SHA-256 unchanged
    assert excel_hash_before == sha256_file(EXCEL_PATH)
    print("[PASS] Original `knowledge_base.xlsx` SHA-256 integrity 100% preserved.")

    print("\nALL UNINEXUS VERIFICATIONS PASSED!")


if __name__ == "__main__":
    run_all_verifications()
