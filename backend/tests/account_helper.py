"""Real token checks with a throwaway signing key and an isolated ownership database."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from cryptography.hazmat.primitives.asymmetric import ec
import jwt

from backend.app.api.auth import current_user
from backend.app.main import app

PROJECT="https://projet-test.supabase.co"
KEY=ec.generate_private_key(ec.SECP256R1())


def isolate_accounts(case):
    folder=TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    for change in (patch.dict(os.environ,{"SHEETFORGE_OWNERS_DB":str(Path(folder.name)/"owners.sqlite3"),"SUPABASE_URL":PROJECT}),
                   patch("backend.app.api.auth.signing_key",lambda token,issuer:KEY.public_key())):
        change.start()
        case.addCleanup(change.stop)
    app.dependency_overrides.pop(current_user,None)


def make_token(email="fondateur@exemple.fr",key=KEY,algorithm="ES256",**changes):
    claims=dict(sub=str(uuid5(NAMESPACE_URL,email)),email=email,aud="authenticated",role="authenticated",
                iss=PROJECT+"/auth/v1",exp=int(time.time())+3600)
    claims.update(changes)
    return jwt.encode({k:v for k,v in claims.items() if v is not None},key,algorithm=algorithm)


def sign_in(client,email="fondateur@exemple.fr"):
    client.headers["Authorization"]="Bearer "+make_token(email)
