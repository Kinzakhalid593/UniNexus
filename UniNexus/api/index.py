"""
Vercel Python Serverless WSGI Entrypoint (`api/index.py`)
---------------------------------------------------------
Exposes the UniNexus Flask `app` object so Vercel deploys the full
Python Multi-Agent Flask backend, SQLite `/tmp` sync, and Excel knowledge base.
"""

import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import app  # noqa: E402, F401
