"""Integration routers (admin config + public webhooks)."""

from backend.services.integrations.src.api.facebook_routers import (
    router as facebook_router,
)
from backend.services.integrations.src.api.routers import router
from backend.services.integrations.src.api.webhooks import router as webhooks_router

__all__ = ["router", "facebook_router", "webhooks_router"]
