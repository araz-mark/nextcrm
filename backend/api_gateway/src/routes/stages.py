"""Lead pipeline stage routes mounted on the API gateway."""

from backend.services.stages.src.api.routers import router

__all__ = ["router"]
