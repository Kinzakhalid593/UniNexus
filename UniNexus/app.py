"""
UniNexus Flask Web Application Backend (`app.py`)
-------------------------------------------------
- Login / Register First Gate (`/auth`, `/logout`).
- Clean ScamShield-inspired emerald & white interface across all UniNexus modules:
    * Home (`/`)
    * Student Dashboard (`/dashboard`)
    * Multi-Agent AI Chatbot (`/chat`) with delete single chat & clear chat
    * Personalized Academic Advisor (`/advisor`)
    * Knowledge Search (`/knowledge`)
    * Chat History (`/history`) with delete single item & clear all history
    * Agent Activity (`/activity`)
    * Admin Dashboard (`/admin`)
- Ready for Vercel Python Serverless deployment (`vercel.json` + `api/index.py`).
"""

import os
import uuid
from functools import wraps
from typing import Optional

from dotenv import load_dotenv
from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from database import (
    DB_PATH,
    EXCEL_PATH,
    add_knowledge_record,
    authenticate_user,
    delete_all_queries,
    delete_knowledge_record,
    delete_single_query,
    get_all_categories,
    get_all_records,
    get_dashboard_stats,
    get_missing_queries,
    get_recent_agent_activity,
    get_recent_queries,
    get_record_by_id,
    init_database,
    is_valid_email,
    register_user,
    resolve_missing_query,
    sync_excel_to_sqlite,
    update_knowledge_record,
)
from gemini_service import gemini_service
from orchestrator import UniNexusOrchestrator

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "static"),
)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "uninexus-multi-agent-secret-2026")
ADMIN_PASSCODE = os.getenv("ADMIN_PASSCODE", "admin123")

# Initialize Excel -> SQLite connection & Orchestrator
boot_info = init_database()
orchestrator = UniNexusOrchestrator()


def get_student_session_id() -> str:
    if "student_session_id" not in session:
        session["student_session_id"] = f"stu-{uuid.uuid4().hex[:10]}"
    return session["student_session_id"]


def current_user() -> Optional[dict]:
    """Return currently signed-in user profile from signed session cookie (stateless-friendly for Vercel)."""
    user_data = session.get("user")
    if not user_data or not isinstance(user_data, dict):
        return None
    return user_data


@app.context_processor
def inject_global_user():
    return {"current_user": current_user()}


@app.after_request
def apply_no_cache_for_private_pages(response):
    if not request.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("auth_page"))
        return fn(*args, **kwargs)
    return wrapper


def login_required_api(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return jsonify({"success": False, "error": "Please sign in first."}), 401
        return fn(*args, **kwargs)
    return wrapper


def admin_required_api(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not (session.get("is_admin") or (user and user.get("role") == "admin")):
            return jsonify({"success": False, "error": "Administrator privileges required."}), 401
        return fn(*args, **kwargs)
    return wrapper


# ===================== AUTHENTICATION (LOGIN / REGISTER FIRST) =====================

@app.route("/auth", methods=["GET", "POST"])
def auth_page():
    if request.method == "GET" and current_user():
        return redirect(url_for("home_page"))

    error = None
    active_tab = request.args.get("tab", "login")

    if request.method == "POST":
        action = request.form.get("action", "login")
        active_tab = action

        if action == "register":
            full_name = (request.form.get("full_name") or "").strip()
            email = (request.form.get("email") or "").strip()
            password = (request.form.get("password") or "").strip()
            department = (request.form.get("department") or "Computer Science").strip()
            role = (request.form.get("role") or "student").strip()
            admin_code = (request.form.get("admin_code") or "").strip()

            if not (full_name and email and password):
                error = "Please fill in your full name, email address, and password."
            elif not is_valid_email(email):
                error = "Please enter a valid email address (e.g. name@university.edu or name@gmail.com)."
            elif len(password) < 4:
                error = "Password must be at least 4 characters."
            elif role == "admin" and admin_code != ADMIN_PASSCODE:
                error = "Invalid Admin Access Code for Administrator registration (default: admin123)."
            else:
                try:
                    new_user = register_user(
                        full_name=full_name,
                        email=email,
                        password=password,
                        department=department,
                        role=role,
                    )
                    session.clear()
                    session["user"] = {
                        "id": new_user["id"],
                        "full_name": new_user["full_name"],
                        "email": new_user["email"],
                        "department": new_user["department"],
                        "role": new_user["role"],
                    }
                    session["is_admin"] = new_user["role"] == "admin"
                    return redirect(url_for("home_page"))
                except ValueError as exc:
                    error = str(exc)
        else:
            email = (request.form.get("email") or "").strip()
            password = (request.form.get("password") or "").strip()
            if not is_valid_email(email):
                error = "Please enter a valid email address (e.g. name@university.edu or name@gmail.com)."
            else:
                user = authenticate_user(email=email, password=password)
                if not user:
                    error = "Incorrect email address or password. You can also register a new account."
                else:
                    session.clear()
                    session["user"] = user
                    session["is_admin"] = user["role"] == "admin"
                    return redirect(url_for("home_page"))

    return render_template("auth.html", error=error, active_tab=active_tab)


@app.route("/logout")
def logout_page():
    session.clear()
    return redirect(url_for("auth_page"))


# ===================== MAIN WEBSITE PAGES (PROTECTED BY LOGIN) =====================

@app.route("/")
@login_required
def home_page():
    stats = get_dashboard_stats()
    return render_template("home.html", stats=stats, active_page="home")


@app.route("/dashboard")
@login_required
def student_dashboard():
    user = current_user()
    stats = get_dashboard_stats()
    recent = get_recent_queries(limit=6, user_id=user["id"], user_email=user.get("email"))
    return render_template(
        "dashboard.html",
        stats=stats,
        recent_queries=recent,
        gemini_ready=gemini_service.is_configured,
        active_page="dashboard",
    )


@app.route("/chat")
@login_required
def chatbot_page():
    user = current_user()
    history = get_recent_queries(limit=25, user_id=user["id"], user_email=user.get("email"))
    return render_template(
        "chat.html",
        chat_history=list(reversed(history)),
        active_page="chat",
    )


@app.route("/activity")
@login_required
def agent_activity_page():
    user = current_user()
    recent_queries = get_recent_queries(limit=15, user_id=user["id"], user_email=user.get("email"))
    return render_template(
        "activity.html",
        recent_queries=recent_queries,
        active_page="activity",
    )


@app.route("/advisor")
@login_required
def academic_advisor_page():
    advisory_records = get_all_records(category="Academic Advisory")
    return render_template(
        "advisor.html",
        advisory_records=advisory_records,
        active_page="advisor",
    )


@app.route("/knowledge")
@login_required
def knowledge_search_page():
    category = request.args.get("category", "All")
    status = request.args.get("status", "All")
    search = request.args.get("q", "").strip()
    records = get_all_records(category=category, status=status, search=search)
    categories = get_all_categories()
    return render_template(
        "knowledge.html",
        records=records,
        categories=categories,
        selected_category=category,
        selected_status=status,
        search_query=search,
        active_page="knowledge",
    )


@app.route("/history")
@login_required
def chat_history_page():
    user = current_user()
    user_history = get_recent_queries(limit=50, user_id=user["id"], user_email=user.get("email"))
    return render_template(
        "history.html",
        queries=user_history,
        active_page="history",
    )


@app.route("/admin", methods=["GET", "POST"])
@login_required
def admin_dashboard_page():
    user = current_user()
    login_error = None

    if user and user.get("role") == "admin":
        session["is_admin"] = True

    if request.method == "POST":
        passcode = request.form.get("passcode", "").strip()
        if passcode == ADMIN_PASSCODE:
            session["is_admin"] = True
            return redirect(url_for("admin_dashboard_page"))
        login_error = "Invalid administrator passcode. (Default passcode: admin123)"

    if not session.get("is_admin"):
        return render_template("admin_login.html", error=login_error, active_page="admin")

    stats = get_dashboard_stats()
    records = get_all_records()
    outdated_records = [r for r in records if r["verification_status"] == "Outdated"]
    missing_list = get_missing_queries(include_resolved=False)
    categories = get_all_categories()

    return render_template(
        "admin.html",
        stats=stats,
        records=records,
        outdated_records=outdated_records,
        missing_queries=missing_list,
        categories=categories,
        excel_path=os.path.basename(EXCEL_PATH),
        db_path=os.path.basename(DB_PATH),
        active_page="admin",
    )


@app.route("/admin/logout")
def admin_logout():
    session.pop("is_admin", None)
    return redirect(url_for("home_page"))


# ===================== MULTI-AGENT, CHAT DELETION & KNOWLEDGE REST API =====================

@app.route("/api/ask", methods=["POST"])
@login_required_api
def api_ask_agents():
    payload = request.get_json(silent=True) or {}
    question = (payload.get("question") or "").strip()
    if not question:
        return jsonify({"success": False, "error": "Please enter a question for UniNexus."}), 400

    user = current_user()
    sid = get_student_session_id()
    result = orchestrator.process_student_query(
        student_question=question,
        session_id=sid,
        user_id=user["id"] if user else None,
        user_email=user.get("email") if user else None,
    )
    return jsonify(result)


@app.route("/api/preview_ask", methods=["POST", "OPTIONS"])
def api_preview_ask():
    """CORS-friendly endpoint so standalone `UniNexus_Preview.html` can also query live Python + Gemini."""
    if request.method == "OPTIONS":
        resp = jsonify({"ok": True})
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        return resp

    payload = request.get_json(silent=True) or {}
    question = (payload.get("question") or "").strip()
    preview_email = (payload.get("user_email") or "").strip().lower() or None
    if not question:
        return jsonify({"success": False, "error": "Please enter a question."}), 400

    result = orchestrator.process_student_query(
        student_question=question,
        session_id="html-preview-session",
        user_id=None,
        user_email=preview_email,
    )
    resp = jsonify(result)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


@app.route("/api/history/<int:query_id>", methods=["DELETE"])
@login_required_api
def api_delete_single_chat(query_id: int):
    user = current_user()
    deleted = delete_single_query(
        query_id=query_id,
        user_id=user["id"] if user else None,
        user_email=user.get("email") if user else None,
    )
    if not deleted:
        return jsonify({"success": False, "error": "Chat item not found."}), 404
    return jsonify({"success": True, "deleted_id": query_id})


@app.route("/api/history/clear", methods=["DELETE", "POST"])
@login_required_api
def api_clear_all_chats():
    user = current_user()
    sid = get_student_session_id()
    deleted_count = delete_all_queries(
        user_id=user["id"] if user else None,
        user_email=user.get("email") if user else None,
        session_id=sid,
    )
    return jsonify({"success": True, "deleted_count": deleted_count})


@app.route("/api/advisor/recommend", methods=["POST"])
@login_required_api
def api_advisor_recommend():
    payload = request.get_json(silent=True) or {}
    user = current_user()
    department = (payload.get("department") or (user.get("department") if user else "Computer Science")).strip()
    goal = (payload.get("goal") or "improve my programming skills").strip()
    semester = (payload.get("semester") or "Semester 3-4").strip()
    custom_note = (payload.get("notes") or "").strip()

    synthesized_question = (
        f"I am a {semester} student studying {department}. "
        f"Which subjects and academic resources should I focus on to {goal}?"
    )
    if custom_note:
        synthesized_question += f" Additional context: {custom_note}"

    sid = get_student_session_id()
    result = orchestrator.process_student_query(
        student_question=synthesized_question,
        session_id=sid,
        user_id=user["id"] if user else None,
        user_email=user.get("email") if user else None,
    )
    return jsonify(result)


@app.route("/api/knowledge", methods=["GET"])
def api_search_knowledge():
    category = request.args.get("category", "All")
    status = request.args.get("status", "All")
    search = request.args.get("q", "").strip()
    records = get_all_records(category=category, status=status, search=search)
    return jsonify({"success": True, "count": len(records), "records": records})


# ===================== ADMIN KNOWLEDGE MANAGEMENT API =====================

@app.route("/api/admin/records", methods=["POST"])
@admin_required_api
def api_admin_add_record():
    data = request.get_json(silent=True) or {}
    category = (data.get("category") or "").strip()
    title = (data.get("title") or "").strip()
    details = (data.get("details") or "").strip()
    keywords = (data.get("keywords") or "").strip()
    last_updated = (data.get("last_updated") or "").strip() or None
    verification_status = (data.get("verification_status") or "").strip() or None

    if not (category and title and details and keywords):
        return jsonify({"success": False, "error": "Category, title, details, and keywords are all required."}), 400

    try:
        record = add_knowledge_record(
            category=category,
            title=title,
            details=details,
            keywords=keywords,
            last_updated=last_updated,
            verification_status=verification_status,
        )
        return jsonify({"success": True, "record": record})
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@app.route("/api/admin/records/<int:record_id>", methods=["GET"])
@admin_required_api
def api_admin_get_record(record_id: int):
    rec = get_record_by_id(record_id)
    if not rec:
        return jsonify({"success": False, "error": "Record not found."}), 404
    return jsonify({"success": True, "record": rec})


@app.route("/api/admin/records/<int:record_id>", methods=["PUT"])
@admin_required_api
def api_admin_update_record(record_id: int):
    data = request.get_json(silent=True) or {}
    category = (data.get("category") or "").strip()
    title = (data.get("title") or "").strip()
    details = (data.get("details") or "").strip()
    keywords = (data.get("keywords") or "").strip()
    last_updated = (data.get("last_updated") or "").strip() or None
    verification_status = (data.get("verification_status") or "").strip() or None

    if not (category and title and details and keywords):
        return jsonify({"success": False, "error": "Category, title, details, and keywords are required."}), 400

    try:
        updated = update_knowledge_record(
            record_id=record_id,
            category=category,
            title=title,
            details=details,
            keywords=keywords,
            last_updated=last_updated,
            verification_status=verification_status,
        )
        if not updated:
            return jsonify({"success": False, "error": "Record not found."}), 404
        return jsonify({"success": True, "record": updated})
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@app.route("/api/admin/records/<int:record_id>", methods=["DELETE"])
@admin_required_api
def api_admin_delete_record(record_id: int):
    deleted = delete_knowledge_record(record_id)
    if not deleted:
        return jsonify({"success": False, "error": "Record not found."}), 404
    return jsonify({"success": True, "deleted_id": record_id})


@app.route("/api/admin/sync", methods=["POST"])
@admin_required_api
def api_admin_sync_excel():
    sync_result = sync_excel_to_sqlite()
    return jsonify({"success": True, "sync": sync_result})


@app.route("/api/admin/missing/<int:missing_id>/resolve", methods=["POST"])
@admin_required_api
def api_admin_resolve_missing(missing_id: int):
    ok = resolve_missing_query(missing_id)
    return jsonify({"success": ok})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
