"""
UniNexus High-Precision Knowledge Retrieval & NLP Tools (`tools.py`)
--------------------------------------------------------------------
Guarantees that EVERY student question searches all 148 records in the
Excel/SQLite Knowledge Base FIRST using:
- Course-code exact detection (`CS-204`, `AI-301`, etc.)
- 2-letter academic acronym preservation (`cs`, `ai`, `se`, `ds`, `cy`, `ee`, `it`, `os`, `ml`)
- Singular/plural normalization (`fees` -> `fee`, `scholarships` -> `scholarship`, etc.)
- Domain synonym expansion (`dbms` -> `database systems`, `canteen` -> `cafeteria`, etc.)
- Strict relevance threshold so questions genuinely absent from the Knowledge Base
  cleanly pass to Gemini AI.
"""

import re
from typing import Any, Dict, List, Set, Tuple

from database import DB_PATH, evaluate_freshness, get_all_records

STOPWORDS: Set[str] = {
    "a", "an", "the", "is", "are", "was", "were", "am", "be", "been", "being",
    "what", "which", "who", "whom", "whose", "where", "when", "why", "how",
    "can", "could", "should", "would", "will", "shall", "may", "might", "must",
    "do", "does", "did", "have", "has", "had", "i", "me", "my", "we", "our",
    "you", "your", "it", "its", "they", "them", "their", "this", "that", "these",
    "those", "to", "for", "of", "in", "on", "at", "by", "with", "from", "about",
    "into", "before", "after", "and", "or", "but", "if", "so", "than", "too",
    "very", "please", "tell", "give", "know", "want", "need", "help",
    "uninexus", "university", "student", "students", "taking", "take", "study",
    "studying", "get", "find", "explain", "show", "much", "many", "official",
    "there", "any", "details", "information", "info", "describe", "list",
}

ALLOWED_SHORT_TOKENS: Set[str] = {
    "cs", "ai", "se", "ds", "cy", "ee", "it", "os", "ml", "dl", "ta", "id", "cv", "ms", "bs", "be",
}

TYPO_CORRECTIONS: Dict[str, str] = {
    "fess": "fees",
    "feese": "fees",
    "feee": "fees",
    "feses": "fees",
    "tution": "tuition",
    "tuton": "tuition",
    "tuitions": "tuition",
    "departemnt": "department",
    "departemnts": "departments",
    "deparment": "department",
    "deparments": "departments",
    "dept": "department",
    "depts": "departments",
    "courss": "courses",
    "cources": "courses",
    "corse": "course",
    "corses": "courses",
    "scholorship": "scholarship",
    "scholorships": "scholarships",
    "scolarship": "scholarship",
    "scolarships": "scholarships",
    "addmission": "admission",
    "addmissions": "admissions",
    "admision": "admission",
    "attendence": "attendance",
    "atendance": "attendance",
    "facilty": "facility",
    "facilties": "facilities",
    "facilitie": "facilities",
    "libary": "library",
    "librery": "library",
    "hostle": "hostel",
    "hostal": "hostel",
    "prereq": "prerequisite",
    "prereqs": "prerequisites",
    "prequisite": "prerequisite",
    "prequisites": "prerequisites",
    "timming": "timing",
    "timmings": "timings",
    "semster": "semester",
    "semestr": "semester",
    "polices": "policies",
}

DOMAIN_TOOL_CATALOG: Dict[str, Tuple[str, str]] = {
    "Fees": (
        "University Fee & Scholarship Lookup Tool",
        "Retrieved official tuition rates, semester fee structures, and scholarship policies from the University Knowledge Base.",
    ),
    "Departments": (
        "Department Directory & Faculty Lookup Tool",
        "Retrieved official department office locations, Heads of Department (HODs), programs offered, and contact details.",
    ),
    "Courses": (
        "Course Catalog & Prerequisite Lookup Tool",
        "Retrieved official course codes, credit hours, prerequisites, and syllabus details from the University Knowledge Base.",
    ),
    "Academic Advisory": (
        "Academic Advisor & Curriculum Roadmap Tool",
        "Retrieved recommended course sequences and personalized study guidance from the University Knowledge Base.",
    ),
    "Facilities": (
        "Campus Facility & Schedule Lookup Tool",
        "Retrieved official campus facility locations, operating timings, and student services from the University Knowledge Base.",
    ),
    "Admissions": (
        "Admissions & Deadline Verification Tool",
        "Retrieved official admission eligibility criteria, deadlines, and verified record date freshness.",
    ),
    "Academic Policies": (
        "Academic Policy & Compliance Lookup Tool",
        "Retrieved official attendance, grading, CGPA, and registration rules from the University Knowledge Base.",
    ),
    "General": (
        "University Knowledge Base Lookup Tool",
        "Retrieved verified official university service and administrative records from the University Knowledge Base.",
    ),
}

GREETING_PATTERNS: Set[str] = {
    "hi", "hello", "hey", "salam", "assalamualaikum", "good morning",
    "good afternoon", "good evening", "thanks", "thank you", "bye", "goodbye",
}

SYNONYM_EXPANSIONS: Dict[str, List[str]] = {
    "pf": ["programming fundamentals", "cs-101"],
    "oop": ["object-oriented programming", "object oriented programming", "cs-102"],
    "dsa": ["data structures and algorithms", "data structures", "cs-201"],
    "dbms": ["database systems", "sql", "cs-204"],
    "sql": ["database systems", "cs-204"],
    "coal": ["computer organization and assembly language", "cs-203"],
    "daa": ["design and analysis of algorithms", "cs-301"],
    "dld": ["digital logic design", "ee-104"],
    "fyp": ["final year capstone project", "capstone", "cs-491"],
    "hci": ["human-computer interaction", "cs-308"],
    "sqa": ["software quality assurance", "se-304"],
    "nlp": ["natural language processing", "ai-403"],
    "canteen": ["cafeteria", "food court"],
    "food": ["cafeteria", "mess"],
    "dorm": ["hostel", "accommodation"],
    "room": ["hostel", "accommodation"],
    "bus": ["transport", "shuttle"],
    "van": ["transport", "shuttle"],
    "wifi": ["eduroam", "internet", "it helpdesk"],
    "internet": ["wifi", "eduroam"],
    "doctor": ["medical clinic", "health"],
    "hospital": ["medical clinic", "ambulance"],
    "gym": ["sports complex", "fitness"],
    "coding": ["programming"],
    "tuition": ["fee", "semester fee"],
    "cost": ["fee", "charges"],
    "price": ["fee", "charges"],
    "marks": ["grading", "weightage", "gpa"],
    "grades": ["grading", "gpa", "cgpa"],
    "clubs": ["student societies", "extracurricular"],
    "societies": ["student societies", "clubs"],
}

CATEGORY_LEXICON: Dict[str, List[str]] = {
    "Courses": [
        "course", "prerequisite", "subject", "credit hour", "syllabus",
        "cs-", "ai-", "se-", "ds-", "cy-", "ee-", "mt-", "hu-", "mg-", "af-", "mk-", "ph-",
        "database", "data structures", "programming fundamentals", "oop",
        "operating systems", "machine learning", "deep learning", "networks",
        "web engineering", "compiler", "automata", "calculus", "linear algebra", "fyp", "capstone",
    ],
    "Departments": [
        "department", "hod", "head of department", "dean", "school of business",
        "oric", "programs offered",
    ],
    "Fees": [
        "fee", "tuition", "cost", "charges", "scholarship", "financial aid",
        "installment", "challan", "refund", "waiver", "stipend", "discount", "concession",
    ],
    "Admissions": [
        "admission", "apply", "application", "deadline", "entry test", "unat",
        "merit list", "eligibility", "transfer", "migration", "orientation", "deferment", "visa",
    ],
    "Academic Policies": [
        "attendance", "75%", "grading", "gpa", "cgpa", "probation", "add drop",
        "withdrawal", "repeat", "makeup", "retake", "plagiarism", "turnitin",
        "semester freeze", "graduation", "academic calendar", "exam", "midterm", "gold medal",
    ],
    "Academic Advisory": [
        "recommend", "recommendation", "advice", "advisor", "improve", "skills",
        "roadmap", "career track", "focus on", "which subjects", "prepare",
        "tutoring", "programming clinic", "elective", "internship prep",
    ],
    "Facilities": [
        "library", "lab", "gpu", "wifi", "eduroam", "hostel", "dorm",
        "cafeteria", "canteen", "medical", "clinic", "counseling", "sports", "gym",
        "incubation", "auditorium", "bus", "shuttle", "parking", "bookstore", "printing",
    ],
    "General": [
        "registrar", "bonafide", "transcript", "society", "societies", "clubs",
        "hackathon", "techfest", "lms", "portal", "lost and found", "security",
        "harassment", "exchange", "erasmus", "alumni", "laptop", "convocation",
    ],
}

UNIVERSITY_OFFICIAL_MARKERS = [
    "fee", "tuition", "charges", "deadline", "last date", "attendance", "policy",
    "hod", "head of department", "credit hour", "prerequisite", "admission",
    "scholarship", "hostel", "shuttle", "registrar", "transcript", "cgpa",
    "probation", "refund", "convocation", "semester", "department",
]

ADVISORY_MARKERS = [
    "which subjects", "what subjects", "recommend", "suggest", "advice",
    "improve", "focus on", "should i study", "should i take", "before taking",
    "roadmap", "career track", "prepare for", "low cgpa",
]

GENERIC_QUERY_NOUNS = {
    "fee", "fees", "semester", "tuition", "course", "courses", "department",
    "departments", "deadline", "deadlines", "admission", "admissions",
    "prerequisite", "prerequisites", "subject", "subjects", "cost", "charges",
    "structure", "program", "programs", "degree", "policy", "policies", "rule",
    "rules", "timing", "timings", "hour", "hours", "date", "dates", "office",
    "location", "contact", "schedule", "requirement", "requirements", "criteria",
}


def correct_query_typos(text: str) -> str:
    """Fix common student spelling typos (e.g. 'Fess' -> 'fees', 'departemnts' -> 'departments')."""
    if not text:
        return ""

    def _replace_word(match: re.Match) -> str:
        word = match.group(0)
        low = word.lower()
        if low in TYPO_CORRECTIONS:
            return TYPO_CORRECTIONS[low]
        return word

    return re.sub(r"\b[A-Za-z]+\b", _replace_word, text)


def is_conversational_greeting(text: str) -> bool:
    cleaned = re.sub(r"[^a-z\s]", "", (text or "").lower()).strip()
    cleaned = " ".join(cleaned.split())
    return cleaned in GREETING_PATTERNS


def resolve_domain_tool(
    category: str,
    question: str = "",
    record_count: int = 1,
    has_recommendations: bool = False,
    verification_status: str = "Verified",
) -> Tuple[str, str]:
    """Return clean readable tool name(s) and purpose matching Image 3 telemetry style."""
    base_name, base_purpose = DOMAIN_TOOL_CATALOG.get(category, DOMAIN_TOOL_CATALOG["General"])
    names = [base_name]
    purposes = [base_purpose]

    if has_recommendations and "Academic Advisor" not in base_name:
        names.append("Academic Advisor & Curriculum Roadmap Tool")
        purposes.append("Generated grounded academic preparation recommendations.")

    if verification_status == "Outdated":
        names.append("Record Freshness Verification Tool")
        purposes.append("Verified record last-updated timestamp and flagged outdated dates.")

    return ", ".join(names), " ".join(purposes)


def normalize_token(word: str) -> str:
    """Lightweight singularization + typo fix so plurals and typos match KB terms cleanly."""
    w = word.lower().strip()
    if w in TYPO_CORRECTIONS:
        w = TYPO_CORRECTIONS[w]
    if len(w) <= 3:
        return w
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith(("sses", "xes", "zes", "ches", "shes")) and len(w) > 4:
        return w[:-2]
    if w.endswith("s") and not w.endswith(("ss", "us", "is", "cs", "ds", "ms", "bs", "os")):
        return w[:-1]
    return w


def tokenize_keywords(text: str) -> List[str]:
    """Extract course codes, multi-word concepts, short CS acronyms, and normalized tokens."""
    if not text:
        return []

    cleaned = correct_query_typos(text).lower()
    extracted: List[str] = []

    # 1. Course codes (e.g. cs-204, ai-301)
    for code in re.findall(r"\b[a-z]{2}-\d{3}\b", cleaned):
        if code not in extracted:
            extracted.append(code)

    # 2. Multi-word university phrases
    important_phrases = [
        "database systems", "data structures", "object-oriented programming",
        "object oriented programming", "programming fundamentals", "operating systems",
        "artificial intelligence", "machine learning", "deep learning",
        "natural language processing", "computer science", "software engineering",
        "cyber security", "data science", "electrical engineering", "computer engineering",
        "business administration", "computer networks", "web engineering",
        "mobile application", "information security", "ethical hacking",
        "cloud computing", "compiler construction", "theory of automata",
        "software quality assurance", "software design", "human-computer interaction",
        "linear algebra", "probability and statistics", "calculus", "digital logic design",
        "embedded systems", "technical writing", "professional ethics", "final year",
        "capstone project", "programming skills", "admission deadline", "semester fee",
        "tuition fee", "attendance policy", "grading scale", "academic calendar",
        "merit scholarship", "financial aid", "need-based", "central library",
        "programming clinic", "hostel fee", "transport fee", "credit transfer",
        "add drop", "semester freeze", "mandatory internship", "student societies",
        "career services", "registrar", "medical clinic", "sports complex",
        "incubation center", "laptop",
    ]
    for phrase in important_phrases:
        if phrase in cleaned and phrase not in extracted:
            extracted.append(phrase)

    # 3. Individual words + acronym expansions
    raw_words = re.findall(r"[a-z0-9\+\#]+", cleaned)
    for w in raw_words:
        if w in STOPWORDS:
            continue
        if len(w) >= 3 or w in ALLOWED_SHORT_TOKENS:
            if w not in extracted:
                extracted.append(w)
            norm = normalize_token(w)
            if norm != w and norm not in STOPWORDS and norm not in extracted:
                extracted.append(norm)
            if w in SYNONYM_EXPANSIONS:
                for syn in SYNONYM_EXPANSIONS[w]:
                    if syn not in extracted:
                        extracted.append(syn)

    return extracted[:16]


def classify_category_and_scope(question: str, keywords: List[str]) -> Tuple[str, str, str, bool]:
    """
    Classify primary category, human-readable intent, query_scope, and recommendation flag.
    """
    q_lower = correct_query_typos(question).lower().strip()
    joined_kw = " ".join(keywords).lower()
    combined = f"{q_lower} {joined_kw}"

    cat_scores: Dict[str, int] = {cat: 0 for cat in CATEGORY_LEXICON}
    for cat, triggers in CATEGORY_LEXICON.items():
        for trig in triggers:
            if trig in combined:
                cat_scores[cat] += 3 if " " in trig else 2

    best_cat = max(cat_scores, key=cat_scores.get)
    if cat_scores[best_cat] == 0:
        best_cat = "General"

    has_advisory = any(m in q_lower for m in ADVISORY_MARKERS)
    has_official = any(m in combined for m in UNIVERSITY_OFFICIAL_MARKERS) or bool(
        re.search(r"\b[a-z]{2}-\d{3}\b", q_lower)
    )

    if has_advisory:
        query_scope = "academic_advisory"
    elif has_official:
        query_scope = "university_official"
    else:
        query_scope = "general_educational"

    if has_advisory and has_official:
        intent = f"{best_cat} Lookup & Academic Advisory"
    elif has_advisory:
        intent = "Personalized Academic Recommendation"
    elif query_scope == "university_official":
        intent = f"University {best_cat} Record Lookup"
    else:
        intent = "General Educational / Conceptual Inquiry"

    return best_cat, intent, query_scope, has_advisory


def _is_pure_conceptual_definition_query(q_lower: str) -> bool:
    """
    Detect if the student is asking how a general scientific/CS concept works in theory
    (e.g., 'What is artificial intelligence, and how does machine learning work?')
    RATHER than asking about the university's AI course, credits, prerequisites, lab, or department.
    """
    conceptual_triggers = [
        "how does", "how do", "work?", "works?", "difference between",
        "define ", "explain the concept", "in general",
    ]
    uni_specific_words = [
        "course", "courses", "credit", "credits", "prerequisite", "prerequisites",
        "department", "hod", "fee", "fees", "tuition", "lab", "labs", "semester",
        "enroll", "register", "syllabus", "code", "cs-", "ai-", "se-", "ds-", "cy-",
        "ee-", "mt-", "uninexus", "deadline", "policy", "rule", "library", "hostel",
        "scholarship", "timing", "timings", "hours", "office", "advisor", "subjects",
    ]
    if any(u in q_lower for u in uni_specific_words):
        return False
    return any(ct in q_lower for ct in conceptual_triggers)


BROAD_CATEGORY_MAP: Dict[str, Tuple[str, int]] = {
    "fee": ("Fees", 16),
    "tuition": ("Fees", 16),
    "scholarship": ("Fees", 6),
    "department": ("Departments", 10),
    "course": ("Courses", 15),
    "subject": ("Courses", 15),
    "facility": ("Facilities", 16),
    "admission": ("Admissions", 12),
    "policy": ("Academic Policies", 15),
    "rule": ("Academic Policies", 15),
}

FEES_PRIORITY_ORDER: List[str] = [
    "Undergraduate Computing Tuition Fee",
    "Electrical and Computer Engineering Tuition Fee",
    "Business Administration",
    "Graduate Programs",
    "Summer Semester Tuition Fee",
    "One-Time Admission",
    "Hostel and Campus Accommodation",
    "University Transport",
    "Merit Scholarship",
    "Need-Based Financial Aid",
    "Sibling, Alumni, and Sports",
    "Fee Installment Plan",
    "Tuition Fee Refund",
    "Late Fee Fine",
    "Transcript, Degree Verification",
    "Undergraduate Teaching Assistant",
]


def _try_broad_category_retrieval(
    norm_tokens: List[str],
    specific_tokens: List[str],
    all_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Handle broad category queries like 'Fees', 'Fess', 'All fees', 'Fee structure',
    'Departments', 'All courses', 'Facilities', 'Scholarships', 'Admissions', 'Policies'
    by returning a clean, prioritized multi-record set for that category.
    """
    filler_words = {
        "all", "full", "complete", "list", "structure", "structures", "detail",
        "overview", "summary", "chart", "table", "schedule", "directory",
        "available", "offered", "campus", "academic", "semester", "program",
    }
    meaningful = [t for t in norm_tokens if t not in filler_words]
    if not meaningful:
        return []

    # Check if every meaningful token maps to the SAME broad category (e.g. ['fee'], ['tuition', 'fee'], ['department'])
    mapped_cats = []
    only_scholarships = False
    for tok in meaningful:
        if tok in BROAD_CATEGORY_MAP:
            mapped_cats.append(BROAD_CATEGORY_MAP[tok])
            if tok == "scholarship":
                only_scholarships = True
        else:
            return []

    target_cat, max_rows = mapped_cats[0]
    if any(c != target_cat for c, _ in mapped_cats):
        return []

    cat_rows = [dict(r) for r in all_rows if r["category"].lower() == target_cat.lower()]
    if only_scholarships:
        cat_rows = [
            r for r in cat_rows
            if any(k in (r["title"] + " " + r["keywords"]).lower() for k in ("scholarship", "aid", "waiver", "concession", "stipend"))
        ]
    elif target_cat == "Fees":
        def _fee_rank(rec: Dict[str, Any]) -> int:
            for idx, prefix in enumerate(FEES_PRIORITY_ORDER):
                if prefix.lower() in rec["title"].lower():
                    return idx
            return 99
        cat_rows.sort(key=_fee_rank)

    results = []
    for idx, rec in enumerate(cat_rows[:max_rows]):
        if not rec.get("is_admin_modified"):
            rec["verification_status"] = evaluate_freshness(
                rec.get("last_updated"), rec.get("details", "")
            )
        rec["relevance_score"] = round(35.0 - idx * 0.2, 2)
        results.append(rec)
    return results


def search_sqlite_knowledge(
    question: str,
    category: str,
    keywords: List[str],
    query_scope: str,
    top_k: int = 4,
    db_path: str = DB_PATH,
) -> List[Dict[str, Any]]:
    """
    ALWAYS searches all records in SQLite (`knowledge_records`) with high accuracy.
    Supports typo correction, broad category tables (Fees, Departments, Courses, etc.),
    and high-precision specific record matching.
    """
    q_lower = correct_query_typos(question).lower().strip()
    if is_conversational_greeting(q_lower) or _is_pure_conceptual_definition_query(q_lower):
        return []

    all_rows = get_all_records(db_path=db_path)

    # Extract distinct query tokens (preserving 2-letter dept acronyms like cs, ai, se)
    raw_tokens = [
        w for w in re.findall(r"[a-z0-9\+\#\-]+", q_lower)
        if (len(w) >= 3 or w in ALLOWED_SHORT_TOKENS) and w not in STOPWORDS
    ]
    norm_tokens = list(dict.fromkeys([normalize_token(t) for t in raw_tokens]))

    # Identify specific subject/entity tokens (non-generic words like 'dentistry', 'database', 'library', 'cs')
    specific_tokens = [t for t in norm_tokens if t not in GENERIC_QUERY_NOUNS]

    # Check if this is a broad category overview query (e.g. "Fees", "Fess", "Departments", "Courses", "Facilities")
    broad_records = _try_broad_category_retrieval(norm_tokens, specific_tokens, all_rows)
    if broad_records:
        return broad_records

    uni_context_words = [
        "course", "courses", "credit", "credits", "prerequisite", "prerequisites",
        "department", "hod", "fee", "fees", "tuition", "charges", "lab", "labs",
        "semester", "enroll", "register", "registrar", "syllabus", "uninexus",
        "deadline", "deadlines", "policy", "75%", "library", "hostel", "dorm",
        "scholarship", "timing", "timings", "hours", "office", "advisor",
        "subject", "subjects", "canteen", "cafeteria", "wifi", "eduroam",
        "bus", "shuttle", "route", "routes", "fyp", "capstone", "gpa", "cgpa",
        "grading", "attendance", "admission", "add drop",
    ]
    has_uni_context = any(u in q_lower for u in uni_context_words) or bool(
        re.search(r"\b[a-z]{2}-\d{3}\b", q_lower)
    )

    scored: List[Tuple[float, Dict[str, Any]]] = []

    for row in all_rows:
        score = 0.0
        title_l = row["title"].lower()
        kw_l = row["keywords"].lower()
        det_l = row["clean_details"].lower()
        cat_l = row["category"].lower()
        full_haystack = f"{title_l} {kw_l} {det_l} {cat_l}"

        # 1. Exact course code match (highest priority: e.g., cs-204, ai-301)
        codes_in_title = re.findall(r"\b[a-z]{2}-\d{3}\b", title_l)
        for code in codes_in_title:
            if code in q_lower or code in keywords:
                score += 30.0

        # 2. Core title phrase match (e.g. "database systems", "central library", "attendance requirement")
        clean_title_core = re.sub(r"\s*\([^)]*\)\s*", " ", title_l).strip()
        if clean_title_core and len(clean_title_core) >= 5 and clean_title_core in q_lower:
            score += 24.0

        # 3. Phrase & expanded keyword matching
        title_or_kw_hits = 0
        for kw in keywords:
            kw_norm = kw.lower().strip()
            if " " in kw_norm:
                if kw_norm in title_l:
                    score += 15.0
                    title_or_kw_hits += 2
                elif kw_norm in kw_l:
                    score += 12.0
                    title_or_kw_hits += 2
                elif kw_norm in det_l:
                    score += 5.5
            else:
                pat = rf"\b{re.escape(kw_norm)}s?\b"
                if re.search(pat, title_l):
                    score += 7.0
                    title_or_kw_hits += 1
                elif re.search(pat, kw_l):
                    score += 5.5
                    title_or_kw_hits += 1
                elif re.search(pat, det_l):
                    score += 2.0

        # 4. Query token coverage & entity verification
        matched_norm = 0
        matched_specific = 0
        for tok in norm_tokens:
            expanded_candidates = [tok] + SYNONYM_EXPANSIONS.get(tok, [])
            tok_hit = False
            for cand in expanded_candidates:
                if " " in cand:
                    if cand in full_haystack:
                        tok_hit = True
                        break
                elif re.search(rf"\b{re.escape(cand)}s?\b", full_haystack):
                    tok_hit = True
                    break
            if tok_hit:
                matched_norm += 1
                if tok in specific_tokens:
                    matched_specific += 1

        if norm_tokens:
            coverage = matched_norm / len(norm_tokens)
            score += coverage * 8.0

        # Guard against returning unrelated records when the student asks about an
        # unlisted entity or general conceptual topic not in the university database
        if specific_tokens:
            if matched_specific == 0:
                score = 0.0
            elif not has_uni_context and matched_specific < len(specific_tokens):
                score = 0.0
            elif len(specific_tokens) >= 2 and (matched_specific / len(specific_tokens)) < 0.5 and score < 22.0:
                score = 0.0

        # Require at least one hit in Title or Keywords unless coverage is very high
        if title_or_kw_hits == 0 and matched_norm < max(2, len(norm_tokens)):
            score *= 0.4

        # Category alignment bonus
        if score > 0 and category and cat_l == category.lower():
            score += 3.5

        if score >= 8.0:
            rec_copy = dict(row)
            if not rec_copy.get("is_admin_modified"):
                rec_copy["verification_status"] = evaluate_freshness(
                    rec_copy.get("last_updated"), rec_copy.get("details", "")
                )
            rec_copy["relevance_score"] = round(score, 2)
            scored.append((score, rec_copy))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored[:top_k]]


def build_grounded_recommendations(
    question: str,
    primary_records: List[Dict[str, Any]],
    keywords: List[str],
    db_path: str = DB_PATH,
) -> List[Dict[str, str]]:
    q_lower = question.lower()
    all_rows = get_all_records(db_path=db_path)
    primary_ids = {r["id"] for r in primary_records}
    recommendations: List[Dict[str, str]] = []

    if "database" in q_lower or any("cs-204" in r["title"].lower() for r in primary_records):
        target_titles = [
            "Preparation Guide Before Taking Database Systems (CS-204)",
            "Data Structures and Algorithms (CS-201)",
            "Discrete Structures (CS-103)",
            "Web Engineering and Full-Stack Development (CS-306)",
        ]
        for row in all_rows:
            if row["title"] in target_titles and row["id"] not in primary_ids:
                recommendations.append(
                    {
                        "title": row["title"],
                        "category": row["category"],
                        "type": "Academic Recommendation",
                        "reason": row["clean_details"],
                    }
                )

    if any(k in q_lower for k in ["programming", "coding", "skills", "improve"]):
        target_titles = [
            "Roadmap to Improve Programming and Problem-Solving Skills",
            "Programming Fundamentals (CS-101)",
            "Object-Oriented Programming (CS-102)",
            "Data Structures and Algorithms (CS-201)",
            "Programming Clinic and Peer Tutoring Resource Center",
        ]
        for row in all_rows:
            if row["title"] in target_titles and row["id"] not in primary_ids:
                if not any(r["title"] == row["title"] for r in recommendations):
                    recommendations.append(
                        {
                            "title": row["title"],
                            "category": row["category"],
                            "type": "Academic Recommendation",
                            "reason": row["clean_details"],
                        }
                    )

    return recommendations[:3]
