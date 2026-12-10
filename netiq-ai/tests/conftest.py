"""Test configuration and path resolution for NETIQ Agentic AI tests."""

import os
import sys
from pathlib import Path

# Tests always use the stand-in NETIQ replies, even when .env says LIVE for local runs.
# A real environment variable beats .env, and settings are read once on first import.
os.environ["NETIQ_API_MODE"] = "MOCK"

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
