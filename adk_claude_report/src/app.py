"""FastAPI Application"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.actions.run import router as run_router
from src.actions.session import router as session_router

app = FastAPI(title="ADK Claude Report Agent", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(run_router, prefix="/api/run", tags=["run"])
app.include_router(session_router, prefix="/api/session", tags=["session"])


@app.get("/health")
async def health():
    return {"status": "ok"}
