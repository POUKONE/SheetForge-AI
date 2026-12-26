"""What an account has used, and the deletion of everything stored for it.

The sign-in itself lives in Supabase. The browser closes it with delete_my_account,
installed by docs/supabase_delete_account.sql, so this server needs no secret key.
"""
from fastapi import APIRouter, Depends, HTTPException, Response

from .apps import erase
from .auth import current_user
from ..services import business, catalog, discovery, limits, owners

router=APIRouter(prefix="/api/account",tags=["Compte"])


@router.get("")
def account(response:Response,user=Depends(current_user)):
    response.headers["Cache-Control"]="no-store"
    return limits.usage(user["id"])


@router.delete("")
def delete_data(confirmed:bool=False,user=Depends(current_user)):
    """Safe to repeat: what is already gone is skipped."""
    if not confirmed:
        raise HTTPException(409,"Confirmation requise.")
    apps=owners.user_apps(user["id"])
    for a in apps:
        erase(a["key"])
    owners.forget_user(user["id"])
    # Recent workbooks are kept in memory by content, without their owner: drop them all.
    for cache in (business,catalog,discovery):
        cache.forget()
    return {"deleted":True,"apps":len(apps)}
