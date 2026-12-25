"""Sign a local script in through Supabase. The password is asked for, never stored."""
import getpass
import os

from dotenv import load_dotenv


def sign_in(session):
    load_dotenv()
    url=os.environ.get("SUPABASE_URL","").rstrip("/")
    key=os.environ.get("SUPABASE_PUBLISHABLE_KEY","")
    if not url or not key:
        raise SystemExit("Renseigne SUPABASE_URL et SUPABASE_PUBLISHABLE_KEY dans .env.")
    email=os.environ.get("SHEETFORGE_EMAIL") or input("E-mail SheetForge : ")
    password=os.environ.get("SHEETFORGE_PASSWORD") or getpass.getpass("Mot de passe : ")
    response=session.post(url+"/auth/v1/token?grant_type=password",headers={"apikey":key},
                          json={"email":email,"password":password},timeout=30)
    if response.status_code!=200:
        raise SystemExit(f"Connexion refusée · HTTP {response.status_code} · {response.text[:200]}")
    session.headers["Authorization"]="Bearer "+response.json()["access_token"]
    return session
