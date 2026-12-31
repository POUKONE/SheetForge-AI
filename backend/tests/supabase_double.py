"""Stands in for Supabase, behind the same HTTP requests.

By default a small Python version of docs/supabase_storage.sql. To run the real SQL file in
PostgreSQL instead, start storage_server.mjs and set SHEETFORGE_TEST_STORAGE to its address.
"""
import os
from threading import Lock
import time
from unittest.mock import patch

import requests

from backend.app.services import cloud

SECRET="sb_secret_test"
real_post=requests.post


class Answer:
    def __init__(self,status_code,data=None):
        self.status_code,self.data=status_code,data

    def json(self):
        return self.data


class Supabase:
    def __init__(self):
        self.apps,self.ai,self.used,self.requests={},{},{},[]
        self.accounts=[]
        self.lock=Lock()
        self.server=os.environ.get("SHEETFORGE_TEST_STORAGE","")

    def set_accounts(self,*accounts):
        """What auth.users contains: (id, e-mail, confirmed)."""
        self.accounts=accounts
        if self.server:
            requests.post(self.server+"/accounts",json=accounts,timeout=30).raise_for_status()

    def post(self,url,headers,json,timeout,allow_redirects):
        name=url.rsplit("/sheetforge_",1)[1]
        self.requests.append(name)
        if self.server:
            return real_post(f"{self.server}/rest/v1/rpc/sheetforge_{name}",headers=headers,json=json,timeout=timeout)
        if headers!={"apikey":SECRET}:
            return Answer(401)
        with self.lock:
            return Answer(200,getattr(self,name)(**json))

    def app_owner(self,p_key):
        return self.apps[p_key]["user"] if p_key in self.apps else None

    def attach_app(self,p_key,p_user,p_title,p_limit,p_version,p_data):
        if p_key in self.apps or p_limit is not None and len(self.user_apps(p_user))>=p_limit:
            return False
        self.apps[p_key]=dict(user=p_user,title=p_title,created=time.time(),version=p_version,data=p_data)
        return True

    def read_app(self,p_key,p_known):
        found=self.apps.get(p_key)
        return found and dict(version=found["version"],data=None if found["version"]==p_known else found["data"])

    def save_app(self,p_key,p_old,p_new,p_data):
        found=self.apps.get(p_key)
        if not found or found["version"]!=p_old:
            return False
        found.update(version=p_new,data=p_data)
        return True

    def rename_app(self,p_key,p_title):
        if p_key in self.apps:
            self.apps[p_key]["title"]=p_title
        return p_key in self.apps

    def detach_app(self,p_key):
        return self.apps.pop(p_key,None) is not None

    def user_apps(self,p_user):
        return [dict(key=k,title=a["title"],created=a["created"]) for k,a in reversed(self.apps.items()) if a["user"]==p_user]

    def list_apps(self):
        emails={a[0]:a[1] for a in self.accounts}
        return [dict(key=k,user_id=a["user"],email=emails.get(a["user"]),title=a["title"],created=a["created"])
                for k,a in self.apps.items()]

    def restore_app(self,p_key,p_user,p_email,p_title,p_created,p_version,p_data,p_confirmed):
        if p_key in self.apps:
            return "exists"
        owner=next((i for i,_,_ in self.accounts if i==p_user),None) or next(
            (i for i,e,ok in self.accounts if ok and p_email and e.lower()==p_email.lower()),None)
        if not owner:
            return "no_account"
        if p_confirmed:
            self.apps[p_key]=dict(user=owner,title=p_title,created=p_created,version=p_version,data=p_data)
        return "added"

    def forget_user(self,p_user):
        self.apps={k:a for k,a in self.apps.items() if a["user"]!=p_user}
        self.used={k:v for k,v in self.used.items() if k[0]!=p_user}
        for user,day in [k for k in self.ai if k[0]==p_user]:
            self.ai["",day]=self.ai.get(("",day),0)+self.ai.pop((user,day))
        return True

    def take_use(self,p_user,p_kind,p_slot,p_limit):
        slot,calls=self.used.get((p_user,p_kind),(p_slot,0))
        calls=calls if slot==p_slot else 0
        if calls>=p_limit:
            return False
        self.used[p_user,p_kind]=p_slot,calls+1
        return True

    def uses(self,p_user,p_kind,p_slot):
        slot,calls=self.used.get((p_user,p_kind),("",0))
        return calls if slot==p_slot else 0

    def take_call(self,p_user,p_day,p_limit,p_total):
        self.ai={k:v for k,v in self.ai.items() if k[1]>=p_day}
        if self.calls(None,p_day)>=p_total or self.calls(p_user,p_day)>=p_limit:
            return False
        self.ai[p_user,p_day]=self.calls(p_user,p_day)+1
        return True

    def give_back(self,p_user,p_day):
        if not self.ai.get((p_user,p_day)):
            return False
        self.ai[p_user,p_day]-=1
        return True

    def calls(self,p_user,p_day):
        return sum(v for (u,d),v in self.ai.items() if d==p_day and p_user in (None,u))


def use_supabase(case):
    double=Supabase()
    if double.server:
        requests.post(double.server+"/reset",timeout=60).raise_for_status()
    cloud._cache.clear()
    for change in (patch.dict(os.environ,{"SHEETFORGE_STORAGE":"supabase","SUPABASE_SECRET_KEY":SECRET,
                                          "SUPABASE_URL":"https://projet-test.supabase.co"}),
                   patch.object(cloud.http,"post",double.post)):
        change.start()
        case.addCleanup(change.stop)
    return double
