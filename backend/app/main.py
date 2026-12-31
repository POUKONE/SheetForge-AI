import os

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from backend.app.api.auth import paced, remember_account
from backend.app.services.cloud import StorageUnavailable, TooLarge
from backend.app.services.limits import LimitReached
from backend.app.api.upload import router as upload_router

from backend.app.api.chat import router as chat_router
from backend.app.api.simulation import (
    router as simulation_router,
)


app = FastAPI(
    title="SheetForge AI",
    description="AI-powered spreadsheet to business application builder",
    version="0.1.0",
)

# Origines autorisées. En production : SHEETFORGE_ORIGINS=https://app.exemple.fr
origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "SHEETFORGE_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]



app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)



@app.exception_handler(LimitReached)
def limit_reached(_, error):
    headers = {"Retry-After": str(error.wait)} if error.wait else None
    return JSONResponse({"detail": str(error)}, 429 if error.wait else 409, headers)


@app.exception_handler(StorageUnavailable)
def storage_unavailable(_, error):
    return JSONResponse({"detail": str(error)}, 503, {"Retry-After": "10"})


@app.exception_handler(TooLarge)
def too_large(_, error):
    return JSONResponse({"detail": str(error)}, 413)


@app.get("/", tags=["General"])
def root():
    return {
        "application": "SheetForge AI",
        "version": "0.1.0",
        "status": "running",
    }


@app.get("/health", tags=["Monitoring"])
def health_check():
    return {
        "status": "healthy",
        "service": "SheetForge AI Backend",
    }

# L'analyse et l'assistant exigent un compte.
signed_in = [Depends(remember_account), Depends(paced)]
app.include_router(upload_router, dependencies=signed_in)
app.include_router(chat_router, dependencies=signed_in)
app.include_router(simulation_router, dependencies=signed_in)

from backend.app.api.apps import router as apps_router
app.include_router(apps_router)
from backend.app.api.account import router as account_router
app.include_router(account_router)
