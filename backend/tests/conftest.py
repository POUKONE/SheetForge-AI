"""Most tests exercise calculations, so they run signed in. Tests that call
isolate_accounts() get the real authentication instead."""
import os

import pytest

# Whatever .env says, tests never reach a hosted model.
os.environ["SHEETFORGE_AI"]="qwen"

from backend.app.api.auth import current_user
from backend.app.main import app


@pytest.fixture(autouse=True)
def signed_in():
    app.dependency_overrides[current_user]=lambda:{"id":0,"email":"test@exemple.fr"}
    yield
    app.dependency_overrides.pop(current_user,None)
