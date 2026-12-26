"""What one account may use. AI calls have their own limits in agents/provider.py."""
import time

from ..agents.provider import setting
from . import owners

APPS=20
IMPORTS=100
PER_MINUTE=60


class LimitReached(Exception):
    """The message is written for the user. wait is in seconds, None when waiting does not help."""

    def __init__(self,message,wait=None):
        super().__init__(message)
        self.wait=wait


def apps_limit():
    return setting("SHEETFORGE_APPS_LIMIT",APPS)


def imports_limit():
    return setting("SHEETFORGE_IMPORTS_DAILY_LIMIT",IMPORTS)


def minute_limit():
    return setting("SHEETFORGE_REQUESTS_PER_MINUTE",PER_MINUTE)


def too_many_apps():
    return LimitReached(f"Tu as atteint la limite de {apps_limit()} applications. Supprime-en une pour en créer une autre.")


def room_for_app(user_id):
    if len(owners.user_apps(user_id))>=apps_limit():
        raise too_many_apps()


def count_import(user_id):
    if not owners.take_use(user_id,"import",owners.today(),imports_limit()):
        raise LimitReached(f"Tu as atteint la limite de {imports_limit()} analyses de classeur pour aujourd’hui. Elle repart à zéro à minuit UTC.",
                           86400-int(time.time())%86400)


def count_request(user_id):
    """Each of these requests reads a whole workbook, whatever the route."""
    now=int(time.time())
    if not owners.take_use(user_id,"minute",str(now//60),minute_limit()):
        raise LimitReached("Trop de demandes en peu de temps. Réessaie dans une minute.",60-now%60)


def usage(user_id):
    return dict(apps=dict(used=len(owners.user_apps(user_id)),limit=apps_limit()),
                imports=dict(used=owners.uses(user_id,"import",owners.today()),limit=imports_limit()))
