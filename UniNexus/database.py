"""
UniNexus SQLite Database, Auth & Knowledge Synchronization Module (`database.py`)
---------------------------------------------------------------------------------
- Automatically generates and maintains `campusmate.db`.
- Vercel Serverless Ready: Automatically places `campusmate.db` in `/tmp/campusmate.db`
  when deployed on Vercel's read-only serverless filesystem while reading the bundled
  `knowledge_base.xlsx` (`Knowledge` worksheet, 148 records) safely.
- Supports Student & Admin Registration/Login (`users` table with hashed passwords).
- Supports Deleting single chats and Clearing full chat history (`student_queries` &
  cascading `agent_communications`).
"""

import json
import os
import re
import sqlite3
import tempfile
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from werkzeug.security import check_password_hash, generate_password_hash
from seed_knowledge import (
    EXCEL_FILENAME,
    convert_legacy_row_to_columns,
    ensure_excel_knowledge_base,
    read_excel_records,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EXCEL_PATH = os.path.join(BASE_DIR, EXCEL_FILENAME)


EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def is_valid_email(email: str) -> bool:
    if not email:
        return False
    return bool(EMAIL_REGEX.match(email.strip()))


def _resolve_db_path() -> str:
    """Use `/tmp/campusmate.db` on Vercel serverless; local `campusmate.db` otherwise."""
    if os.environ.get("VERCEL") or not os.access(BASE_DIR, os.W_OK):
        return os.path.join(tempfile.gettempdir(), "campusmate.db")
    return os.path.join(BASE_DIR, "campusmate.db")


DB_PATH = _resolve_db_path()
OUTDATED_THRESHOLD_DAYS = 365


def get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def extract_update_date(details_text: str) -> Optional[str]:
    if not details_text:
        return None
    match = re.search(r"\[Last Updated:\s*(\d{4}-\d{2}-\d{2})\]", details_text, re.IGNORECASE)
    return match.group(1) if match else None


def strip_update_tag(details_text: str) -> str:
    if not details_text:
        return ""
    return re.sub(r"\s*\[Last Updated:\s*\d{4}-\d{2}-\d{2}\]\s*", "", details_text).strip()


def evaluate_freshness(last_updated: Optional[str], details_text: str = "") -> str:
    if not last_updated:
        return "Unverified"
    try:
        updated_dt = datetime.strptime(last_updated, "%Y-%m-%d")
        if (datetime.now() - updated_dt) > timedelta(days=OUTDATED_THRESHOLD_DAYS):
            return "Outdated"
        return "Verified"
    except ValueError:
        return "Unverified"


def init_database(db_path: str = DB_PATH, excel_path: str = EXCEL_PATH) -> Dict[str, Any]:
    """
    Create SQLite tables automatically, ensure schema migrations (`users` table and
    `user_id` column on `student_queries`), seed default demo accounts, and sync Excel.
    """
    excel_info = ensure_excel_knowledge_base(excel_path)

    with get_connection(db_path) as conn:
        cursor = conn.cursor()

        # 1. Users Table (Login & Registration)
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                department TEXT NOT NULL DEFAULT 'Computer Science',
                role TEXT NOT NULL DEFAULT 'student',
                created_at TEXT NOT NULL
            );
            """
        )

        # 2. Knowledge Records Table (Backed by 8 Columnar Excel Worksheets)
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS knowledge_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                sheet_name TEXT NOT NULL DEFAULT 'General_Services',
                title TEXT NOT NULL UNIQUE,
                details TEXT NOT NULL,
                clean_details TEXT NOT NULL,
                columns_json TEXT NOT NULL DEFAULT '{}',
                keywords TEXT NOT NULL,
                source_origin TEXT NOT NULL DEFAULT 'University Excel Knowledge Base',
                last_updated TEXT,
                verification_status TEXT NOT NULL DEFAULT 'Verified',
                is_admin_modified INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        kb_cols = {
            row["name"] for row in cursor.execute("PRAGMA table_info(knowledge_records)").fetchall()
        }
        if "sheet_name" not in kb_cols:
            cursor.execute("ALTER TABLE knowledge_records ADD COLUMN sheet_name TEXT NOT NULL DEFAULT 'General_Services';")
        if "columns_json" not in kb_cols:
            cursor.execute("ALTER TABLE knowledge_records ADD COLUMN columns_json TEXT NOT NULL DEFAULT '{}';")

        # 3. Student Queries & Chat History Table
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS student_queries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                session_id TEXT NOT NULL,
                student_question TEXT NOT NULL,
                detected_category TEXT,
                detected_intent TEXT,
                query_scope TEXT,
                verification_status TEXT,
                answer_source TEXT,
                final_answer TEXT NOT NULL,
                recommendations_json TEXT,
                created_at TEXT NOT NULL
            );
            """
        )

        # Ensure `user_id`, `user_email`, and tool telemetry columns exist if upgrading from earlier local DB
        existing_cols = {
            row["name"] for row in cursor.execute("PRAGMA table_info(student_queries)").fetchall()
        }
        if "user_id" not in existing_cols:
            cursor.execute("ALTER TABLE student_queries ADD COLUMN user_id INTEGER;")
        if "user_email" not in existing_cols:
            cursor.execute("ALTER TABLE student_queries ADD COLUMN user_email TEXT;")
        if "tool_used_flag" not in existing_cols:
            cursor.execute("ALTER TABLE student_queries ADD COLUMN tool_used_flag TEXT DEFAULT 'NO';")
        if "tool_names" not in existing_cols:
            cursor.execute("ALTER TABLE student_queries ADD COLUMN tool_names TEXT DEFAULT 'None';")
        if "tool_purpose" not in existing_cols:
            cursor.execute("ALTER TABLE student_queries ADD COLUMN tool_purpose TEXT DEFAULT 'No tool was required.';")

        # 4. Inter-Agent Activity & Communication Log Table
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_communications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                query_id INTEGER,
                step_order INTEGER NOT NULL,
                sender_agent TEXT NOT NULL,
                receiver_agent TEXT NOT NULL,
                action_summary TEXT NOT NULL,
                payload_json TEXT,
                status TEXT NOT NULL DEFAULT 'completed',
                timestamp TEXT NOT NULL,
                FOREIGN KEY (query_id) REFERENCES student_queries(id) ON DELETE CASCADE
            );
            """
        )

        # 5. Missing Information Review Queue
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS missing_queries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                detected_category TEXT,
                query_scope TEXT,
                handled_by TEXT NOT NULL,
                resolved INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            """
        )

        # Remove legacy seeded demo accounts if present
        cursor.execute(
            "DELETE FROM users WHERE LOWER(email) IN ('student@uninexus.edu', 'admin@uninexus.edu') AND full_name IN ('Student Demo', 'UniNexus Admin')"
        )

        conn.commit()

    sync_stats = sync_excel_to_sqlite(excel_path=excel_path, db_path=db_path)
    return {
        "excel": excel_info,
        "sqlite_path": db_path,
        "sync": sync_stats,
    }


def sync_excel_to_sqlite(excel_path: str = EXCEL_PATH, db_path: str = DB_PATH) -> Dict[str, int]:
    """
    Import structured columnar records from `knowledge_base.xlsx` (8 domain worksheets) into SQLite.
    """
    _, records = read_excel_records(excel_path)
    inserted = 0
    skipped_existing = 0
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        for row in records:
            category = row["category"] or "General"
            sheet_name = row.get("sheet_name", "General_Services")
            title = row["title"]
            details = row["details"]
            clean_text = row.get("clean_details") or strip_update_tag(details)
            col_json = json.dumps(row.get("columns") or {}, ensure_ascii=False)
            keywords = row["keywords"]
            last_updated = row.get("last_updated") or extract_update_date(details)
            v_status = evaluate_freshness(last_updated, details)

            existing = cursor.execute(
                "SELECT id, is_admin_modified FROM knowledge_records WHERE LOWER(title) = LOWER(?)",
                (title,),
            ).fetchone()

            if existing is None:
                cursor.execute(
                    """
                    INSERT INTO knowledge_records
                    (category, sheet_name, title, details, clean_details, columns_json, keywords, source_origin,
                     last_updated, verification_status, is_admin_modified, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        category,
                        sheet_name,
                        title,
                        details,
                        clean_text,
                        col_json,
                        keywords,
                        f"Excel Knowledge Base (Sheet: {sheet_name})",
                        last_updated,
                        v_status,
                        now_iso,
                        now_iso,
                    ),
                )
                inserted += 1
            else:
                if not existing["is_admin_modified"]:
                    cursor.execute(
                        """
                        UPDATE knowledge_records
                        SET sheet_name = ?,
                            columns_json = ?,
                            clean_details = ?,
                            details = ?,
                            source_origin = ?,
                            last_updated = ?,
                            verification_status = ?
                        WHERE id = ?
                        """,
                        (
                            sheet_name,
                            col_json,
                            clean_text,
                            details,
                            f"Excel Knowledge Base (Sheet: {sheet_name})",
                            last_updated,
                            v_status,
                            existing["id"],
                        ),
                    )
                skipped_existing += 1

        conn.commit()
        total = cursor.execute("SELECT COUNT(*) AS cnt FROM knowledge_records").fetchone()["cnt"]

    return {
        "inserted": inserted,
        "existing_preserved": skipped_existing,
        "total_sqlite_records": total,
    }


# ===================== USER AUTHENTICATION OPERATIONS =====================

def register_user(
    full_name: str,
    email: str,
    password: str,
    department: str = "Computer Science",
    role: str = "student",
    db_path: str = DB_PATH,
) -> Dict[str, Any]:
    clean_email = (email or "").strip().lower()
    if not is_valid_email(clean_email):
        raise ValueError("Please enter a valid email address (e.g. name@university.edu).")
    clean_name = full_name.strip()
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE LOWER(email) = LOWER(?)", (clean_email,)
        ).fetchone()
        if existing:
            raise ValueError("An account with this email address already exists. Please Sign In.")

        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO users (full_name, email, password_hash, department, role, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                clean_name,
                clean_email,
                generate_password_hash(password),
                department.strip() or "Computer Science",
                role if role in {"student", "admin"} else "student",
                now_iso,
            ),
        )
        conn.commit()
        user_id = cur.lastrowid
        row = conn.execute(
            "SELECT id, full_name, email, department, role, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row)


def authenticate_user(email: str, password: str, db_path: str = DB_PATH) -> Optional[Dict[str, Any]]:
    clean_email = (email or "").strip().lower()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (clean_email,)
        ).fetchone()
        if not row:
            return None
        if not check_password_hash(row["password_hash"], password or ""):
            return None
        return {
            "id": row["id"],
            "full_name": row["full_name"],
            "email": row["email"],
            "department": row["department"],
            "role": row["role"],
        }


def get_user_by_id(user_id: int, db_path: str = DB_PATH) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, full_name, email, department, role FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


# ===================== RETRIEVAL & SEARCH OPERATIONS =====================

def get_all_categories(db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT category, COUNT(*) AS count
            FROM knowledge_records
            GROUP BY category
            ORDER BY count DESC, category ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_records(
    category: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    db_path: str = DB_PATH,
) -> List[Dict[str, Any]]:
    query = "SELECT * FROM knowledge_records WHERE 1=1"
    params: List[Any] = []

    if category and category.lower() != "all":
        query += " AND LOWER(category) = LOWER(?)"
        params.append(category)

    if status and status.lower() != "all":
        query += " AND LOWER(verification_status) = LOWER(?)"
        params.append(status)

    if search:
        like_term = f"%{search.strip()}%"
        query += " AND (title LIKE ? OR clean_details LIKE ? OR keywords LIKE ? OR category LIKE ?)"
        params.extend([like_term, like_term, like_term, like_term])

    query += " ORDER BY category ASC, title ASC"

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["columns"] = json.loads(d.get("columns_json") or "{}")
            except Exception:
                d["columns"] = {}
            out.append(d)
        return out


def get_record_by_id(record_id: int, db_path: str = DB_PATH) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM knowledge_records WHERE id = ?", (record_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["columns"] = json.loads(d.get("columns_json") or "{}")
        except Exception:
            d["columns"] = {}
        return d


# ===================== ADMIN CRUD OPERATIONS =====================

def add_knowledge_record(
    category: str,
    title: str,
    details: str,
    keywords: str,
    last_updated: Optional[str] = None,
    verification_status: Optional[str] = None,
    db_path: str = DB_PATH,
) -> Dict[str, Any]:
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    today_date = last_updated or datetime.now().strftime("%Y-%m-%d")
    clean_text = strip_update_tag(details)
    full_details = f"{clean_text} [Last Updated: {today_date}]"
    v_status = verification_status or evaluate_freshness(today_date, full_details)
    sheet_name, col_dict = convert_legacy_row_to_columns(category.strip(), title.strip(), full_details, keywords.strip())
    col_json = json.dumps(col_dict, ensure_ascii=False)

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO knowledge_records
            (category, sheet_name, title, details, clean_details, columns_json, keywords, source_origin,
             last_updated, verification_status, is_admin_modified, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'SQLite Database (Admin Verified Record)', ?, ?, 1, ?, ?)
            """,
            (
                category.strip(),
                sheet_name,
                title.strip(),
                full_details,
                clean_text,
                col_json,
                keywords.strip(),
                today_date,
                v_status,
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        new_id = cursor.lastrowid

    return get_record_by_id(new_id, db_path=db_path)


def update_knowledge_record(
    record_id: int,
    category: str,
    title: str,
    details: str,
    keywords: str,
    last_updated: Optional[str] = None,
    verification_status: Optional[str] = None,
    db_path: str = DB_PATH,
) -> Optional[Dict[str, Any]]:
    existing = get_record_by_id(record_id, db_path=db_path)
    if not existing:
        return None

    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    updated_date = last_updated or datetime.now().strftime("%Y-%m-%d")
    clean_text = strip_update_tag(details)
    full_details = f"{clean_text} [Last Updated: {updated_date}]"
    v_status = verification_status or evaluate_freshness(updated_date, full_details)
    sheet_name, col_dict = convert_legacy_row_to_columns(category.strip(), title.strip(), full_details, keywords.strip())
    col_json = json.dumps(col_dict, ensure_ascii=False)

    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE knowledge_records
            SET category = ?,
                sheet_name = ?,
                title = ?,
                details = ?,
                clean_details = ?,
                columns_json = ?,
                keywords = ?,
                source_origin = 'SQLite Database (Admin Updated)',
                last_updated = ?,
                verification_status = ?,
                is_admin_modified = 1,
                updated_at = ?
            WHERE id = ?
            """,
            (
                category.strip(),
                sheet_name,
                title.strip(),
                full_details,
                clean_text,
                col_json,
                keywords.strip(),
                updated_date,
                v_status,
                now_iso,
                record_id,
            ),
        )
        conn.commit()

    return get_record_by_id(record_id, db_path=db_path)


def delete_knowledge_record(record_id: int, db_path: str = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM knowledge_records WHERE id = ?", (record_id,))
        conn.commit()
        return cursor.rowcount > 0


# ===================== CHAT HISTORY, DELETION & AGENT TELEMETRY =====================

def log_query_and_communications(
    session_id: str,
    student_question: str,
    detected_category: str,
    detected_intent: str,
    query_scope: str,
    verification_status: str,
    answer_source: str,
    final_answer: str,
    recommendations: List[Dict[str, Any]],
    agent_trace: List[Dict[str, Any]],
    user_id: Optional[int] = None,
    user_email: Optional[str] = None,
    tool_used_flag: str = "NO",
    tool_names: str = "None",
    tool_purpose: str = "No tool was required.",
    db_path: str = DB_PATH,
) -> int:
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    clean_user_email = user_email.strip().lower() if user_email else None
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO student_queries
            (user_id, user_email, session_id, student_question, detected_category, detected_intent, query_scope,
             verification_status, answer_source, final_answer, recommendations_json,
             tool_used_flag, tool_names, tool_purpose, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                clean_user_email,
                session_id,
                student_question,
                detected_category,
                detected_intent,
                query_scope,
                verification_status,
                answer_source,
                final_answer,
                json.dumps(recommendations, ensure_ascii=False),
                tool_used_flag,
                tool_names,
                tool_purpose,
                now_iso,
            ),
        )
        query_id = cursor.lastrowid

        for idx, step in enumerate(agent_trace, start=1):
            cursor.execute(
                """
                INSERT INTO agent_communications
                (query_id, step_order, sender_agent, receiver_agent, action_summary,
                 payload_json, status, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    query_id,
                    step.get("step_order", idx),
                    step.get("sender", "Orchestrator"),
                    step.get("receiver", "System"),
                    step.get("summary", ""),
                    json.dumps(step.get("payload", {}), ensure_ascii=False),
                    step.get("status", "completed"),
                    step.get("timestamp", now_iso),
                ),
            )

        if verification_status == "Information unavailable":
            cursor.execute(
                """
                INSERT INTO missing_queries
                (question, detected_category, query_scope, handled_by, resolved, created_at)
                VALUES (?, ?, ?, ?, 0, ?)
                """,
                (student_question, detected_category, query_scope, answer_source, now_iso),
            )

        conn.commit()
        return query_id


def get_recent_queries(
    limit: int = 30,
    session_id: Optional[str] = None,
    user_id: Optional[int] = None,
    user_email: Optional[str] = None,
    db_path: str = DB_PATH,
) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        if user_email:
            rows = conn.execute(
                "SELECT * FROM student_queries WHERE LOWER(user_email) = LOWER(?) ORDER BY id DESC LIMIT ?",
                (user_email.strip().lower(), limit),
            ).fetchall()
        elif user_id is not None:
            rows = conn.execute(
                "SELECT * FROM student_queries WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        elif session_id:
            rows = conn.execute(
                "SELECT * FROM student_queries WHERE session_id = ? AND user_id IS NULL AND user_email IS NULL ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        else:
            return []

        results = []
        for r in rows:
            item = dict(r)
            item["recommendations"] = json.loads(item.get("recommendations_json") or "[]")
            traces = conn.execute(
                "SELECT * FROM agent_communications WHERE query_id = ? ORDER BY step_order ASC",
                (item["id"],),
            ).fetchall()
            item["agent_trace"] = [
                {
                    **dict(t),
                    "payload": json.loads(t["payload_json"] or "{}"),
                }
                for t in traces
            ]
            results.append(item)
        return results


def delete_single_query(
    query_id: int,
    user_id: Optional[int] = None,
    user_email: Optional[str] = None,
    is_admin: bool = False,
    db_path: str = DB_PATH,
) -> bool:
    """Delete an individual chat/history item belonging strictly to the signed-in user."""
    with get_connection(db_path) as conn:
        if user_email:
            row = conn.execute(
                "SELECT id FROM student_queries WHERE id = ? AND LOWER(user_email) = LOWER(?)",
                (query_id, user_email.strip().lower()),
            ).fetchone()
        elif user_id is not None:
            row = conn.execute(
                "SELECT id FROM student_queries WHERE id = ? AND user_id = ?",
                (query_id, user_id),
            ).fetchone()
        else:
            row = None
        if not row:
            return False
        conn.execute("DELETE FROM agent_communications WHERE query_id = ?", (query_id,))
        cur = conn.execute("DELETE FROM student_queries WHERE id = ?", (query_id,))
        conn.commit()
        return cur.rowcount > 0


def delete_all_queries(
    user_id: Optional[int] = None,
    user_email: Optional[str] = None,
    session_id: Optional[str] = None,
    clear_all_global: bool = False,
    db_path: str = DB_PATH,
) -> int:
    """Clear all chats/history strictly for the logged-in user."""
    with get_connection(db_path) as conn:
        if clear_all_global:
            conn.execute("DELETE FROM agent_communications")
            cur = conn.execute("DELETE FROM student_queries")
        elif user_email:
            clean_em = user_email.strip().lower()
            conn.execute(
                "DELETE FROM agent_communications WHERE query_id IN (SELECT id FROM student_queries WHERE LOWER(user_email) = LOWER(?))",
                (clean_em,),
            )
            cur = conn.execute("DELETE FROM student_queries WHERE LOWER(user_email) = LOWER(?)", (clean_em,))
        elif user_id is not None:
            conn.execute(
                "DELETE FROM agent_communications WHERE query_id IN (SELECT id FROM student_queries WHERE user_id = ?)",
                (user_id,),
            )
            cur = conn.execute("DELETE FROM student_queries WHERE user_id = ?", (user_id,))
        elif session_id:
            conn.execute(
                "DELETE FROM agent_communications WHERE query_id IN (SELECT id FROM student_queries WHERE session_id = ? AND user_id IS NULL AND user_email IS NULL)",
                (session_id,),
            )
            cur = conn.execute(
                "DELETE FROM student_queries WHERE session_id = ? AND user_id IS NULL AND user_email IS NULL",
                (session_id,),
            )
        else:
            return 0
        conn.commit()
        return cur.rowcount


def get_recent_agent_activity(
    limit: int = 50,
    user_id: Optional[int] = None,
    user_email: Optional[str] = None,
    db_path: str = DB_PATH,
) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        if user_email:
            rows = conn.execute(
                """
                SELECT ac.*, sq.student_question, sq.answer_source, sq.verification_status AS query_verification
                FROM agent_communications ac
                INNER JOIN student_queries sq ON ac.query_id = sq.id
                WHERE LOWER(sq.user_email) = LOWER(?)
                ORDER BY ac.id DESC
                LIMIT ?
                """,
                (user_email.strip().lower(), limit),
            ).fetchall()
        elif user_id is not None:
            rows = conn.execute(
                """
                SELECT ac.*, sq.student_question, sq.answer_source, sq.verification_status AS query_verification
                FROM agent_communications ac
                INNER JOIN student_queries sq ON ac.query_id = sq.id
                WHERE sq.user_id = ?
                ORDER BY ac.id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        else:
            return []
        result = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.get("payload_json") or "{}")
            result.append(d)
        return result


def get_missing_queries(include_resolved: bool = False, db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        if include_resolved:
            rows = conn.execute("SELECT * FROM missing_queries ORDER BY id DESC LIMIT 50").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM missing_queries WHERE resolved = 0 ORDER BY id DESC LIMIT 50"
            ).fetchall()
        return [dict(r) for r in rows]


def resolve_missing_query(missing_id: int, db_path: str = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.execute("UPDATE missing_queries SET resolved = 1 WHERE id = ?", (missing_id,))
        conn.commit()
        return cur.rowcount > 0


def get_dashboard_stats(db_path: str = DB_PATH) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        total_records = conn.execute("SELECT COUNT(*) FROM knowledge_records").fetchone()[0]
        verified_records = conn.execute(
            "SELECT COUNT(*) FROM knowledge_records WHERE verification_status = 'Verified'"
        ).fetchone()[0]
        outdated_records = conn.execute(
            "SELECT COUNT(*) FROM knowledge_records WHERE verification_status = 'Outdated'"
        ).fetchone()[0]
        unverified_records = conn.execute(
            "SELECT COUNT(*) FROM knowledge_records WHERE verification_status = 'Unverified'"
        ).fetchone()[0]
        total_queries = conn.execute("SELECT COUNT(*) FROM student_queries").fetchone()[0]
        total_agent_msgs = conn.execute("SELECT COUNT(*) FROM agent_communications").fetchone()[0]
        unresolved_missing = conn.execute(
            "SELECT COUNT(*) FROM missing_queries WHERE resolved = 0"
        ).fetchone()[0]
        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    return {
        "total_records": total_records,
        "verified_records": verified_records,
        "outdated_records": outdated_records,
        "unverified_records": unverified_records,
        "total_queries": total_queries,
        "total_agent_messages": total_agent_msgs,
        "unresolved_missing": unresolved_missing,
        "total_users": total_users,
        "categories": get_all_categories(db_path=db_path),
    }


if __name__ == "__main__":
    info = init_database()
    print("Database initialized:", json.dumps(info, indent=2))
