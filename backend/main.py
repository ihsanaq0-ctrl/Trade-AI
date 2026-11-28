from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.middleware import rate_limit_middleware
from app.routers import health, accounts, bots, trades, analytics, payments, admin, ai_agents
from app.services.crypto_utils import validate_encryption_config

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Validate critical server configuration, resume running bots, and clean up on shutdown."""
    validate_encryption_config()
    from app.services.bot_engine import resume_running_bots, stop_all_bots
    await resume_running_bots()
    try:
        yield
    finally:
        await stop_all_bots()


app = FastAPI(title="Trade-AI API", version="1.0.0", lifespan=lifespan)

_origins = [o.strip().rstrip("/") for o in (settings.cors_origins or "").split(",") if o.strip()]
app.add_middleware(BaseHTTPMiddleware, dispatch=rate_limit_middleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(accounts.router)
app.include_router(bots.router)
app.include_router(trades.router)
app.include_router(analytics.router)
app.include_router(payments.router)
app.include_router(admin.router)
app.include_router(ai_agents.router)
