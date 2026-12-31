"""Most tests exercise calculations, so they run signed in. Tests that call
isolate_accounts() get the real authentication instead."""
import os

import pytest

# Whatever .env says, tests never reach a hosted model.
os.environ["SHEETFORGE_AI"]="qwen"
# Nor the real storage: a non-empty value here wins over .env.
os.environ.update(SHEETFORGE_STORAGE="local",SUPABASE_SECRET_KEY="absente")
# Tests send many requests with one account. Those about limits set their own values.
os.environ.update(SHEETFORGE_REQUESTS_PER_MINUTE="100000",SHEETFORGE_IMPORTS_DAILY_LIMIT="100000",SHEETFORGE_APPS_LIMIT="20")

from backend.app.api.auth import current_user
from backend.app.main import app


@pytest.fixture(autouse=True)
def signed_in(tmp_path,monkeypatch):
    # Never the real accounts and apps of this computer.
    monkeypatch.setenv("SHEETFORGE_OWNERS_DB",str(tmp_path/"owners.sqlite3"))
    monkeypatch.setenv("SHEETFORGE_APPS_DIR",str(tmp_path/"apps"))
    app.dependency_overrides[current_user]=lambda:{"id":0,"email":"test@exemple.fr"}
    yield
    app.dependency_overrides.pop(current_user,None)
