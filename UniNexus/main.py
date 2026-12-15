"""
UniNexus Main Project Execution & Integration Entrypoint (`main.py`)
--------------------------------------------------------------------
Supports:
  1. Web Server Mode (default): Initializes Excel -> SQLite knowledge sync and
     launches the UniNexus Flask multi-agent web application on http://127.0.0.1:5000
  2. CLI Demo / Test Mode (`python main.py --demo`): Runs all 6 presentation
     demonstration scenarios through the Orchestrator and prints inter-agent
     communication traces directly in the terminal.
"""

import argparse
import sys

from app import app
from database import get_dashboard_stats, init_database
from orchestrator import UniNexusOrchestrator


def run_cli_demo() -> None:
    print("=" * 78)
    print("  UniNexus - Multi-Agent Intelligent University Assistance System (CLI Demo)")
    print("=" * 78)
    init_info = init_database()
    stats = get_dashboard_stats()
    print(f"Excel Records : {init_info['excel']['record_count']} (Worksheet: Knowledge)")
    print(f"SQLite Records: {stats['total_records']} (Verified: {stats['verified_records']}, Outdated: {stats['outdated_records']})")
    print("-" * 78)

    demo_questions = [
        ("Test 1: Department Info Retrieval", "Tell me about the Department of Computer Science and its office location."),
        ("Test 2A: General Educational Fallback (Gemini AI)", "What is artificial intelligence, and how does machine learning work?"),
        ("Test 2B: Missing Official University Fact (No Guessing)", "What is the official semester fee for Aerospace Dentistry?"),
        ("Test 3: Outdated Information Verification", "What is the undergraduate admission application deadline?"),
        ("Test 4: Personalized Academic Recommendation", "I am studying Computer Science. Which subjects should I focus on to improve my programming skills?"),
        ("Test 6: Course Prerequisites & Multi-Agent Collaboration", "What are the prerequisites for Database Systems, and which subjects should I study before taking it?"),
    ]

    orch = UniNexusOrchestrator()
    for label, q in demo_questions:
        print(f"\n>>> {label}")
        print(f"Student Question: {q}")
        res = orch.process_student_query(q, session_id="cli-presentation-demo")
        print("Multi-Agent Communication Trace:")
        for step in res["agent_trace"]:
            print(f"  [{step['step_order']}] {step['sender']} -> {step['receiver']}: {step['summary']}")
        print(f"Source      : {res['answer_source']}")
        print(f"Verification: {res['verification_status']}")
        print("-" * 78)


def main() -> None:
    parser = argparse.ArgumentParser(description="UniNexus Multi-Agent University Assistance Platform")
    parser.add_argument("--demo", action="store_true", help="Run CLI multi-agent demonstration scenarios")
    parser.add_argument("--port", type=int, default=5000, help="Port for the Flask web server (default: 5000)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Host interface (default: 127.0.0.1)")
    args = parser.parse_args()

    init_database()

    if args.demo:
        run_cli_demo()
        sys.exit(0)

    print(f"\nUniNexus Web Platform starting at http://{args.host}:{args.port}")
    print("Admin Dashboard default passcode: admin123\n")
    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
