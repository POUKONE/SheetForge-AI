"""Check Supabase access tokens. Sign-up, passwords and e-mails are handled by Supabase."""
from functools import lru_cache
import logging
import os

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from backend.app.agents.provider import account
from backend.app.services.limits import count_request

log=logging.getLogger("uvicorn.error")
bearer=HTTPBearer(auto_error=False,description="Jeton d’accès Supabase")
ALGORITHMS=["ES256","RS256"]


@lru_cache(maxsize=4)
def key_client(issuer):
    # Same 10 minutes as Supabase's own cache, so revoked keys are dropped.
    return jwt.PyJWKClient(issuer+"/.well-known/jwks.json",lifespan=600,timeout=5)


def signing_key(token,issuer):
    return key_client(issuer).get_signing_key_from_jwt(token).key


def current_user(credentials:HTTPAuthorizationCredentials|None=Depends(bearer)):
    if not credentials:
        raise HTTPException(401,"Connecte-toi pour continuer.")
    url=os.environ.get("SUPABASE_URL","").strip().rstrip("/")
    if not url:
        log.warning("Comptes non configurés. Renseigne SUPABASE_URL.")
        raise HTTPException(503,"La connexion est indisponible pour le moment. Réessaie plus tard.")
    issuer=url+"/auth/v1"
    token=credentials.credentials
    try:
        algorithm=jwt.get_unverified_header(token).get("alg")
        if algorithm not in ALGORITHMS:
            if algorithm=="HS256":
                log.warning("Jeton HS256 refusé. Active les « JWT signing keys » asymétriques du projet Supabase.")
            raise jwt.InvalidAlgorithmError
        claims=jwt.decode(token,signing_key(token,issuer),algorithms=ALGORITHMS,audience="authenticated",
                          issuer=issuer,leeway=10,options={"require":["exp","sub","iss","aud"]})
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(503,"Vérification du compte impossible. Réessaie dans un instant.") from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(401,"Session expirée ou invalide. Reconnecte-toi.") from exc
    return {"id":claims["sub"],"email":claims.get("email") or ""}


async def remember_account(user=Depends(current_user)):
    """Tell the AI layer whose quota is used. Async, so the value reaches the route."""
    account.set(str(user["id"]))


def paced(request:Request,user=Depends(current_user)):
    """Limit the requests that read a workbook, so that one account cannot slow the others."""
    if request.method=="POST":
        count_request(user["id"])
