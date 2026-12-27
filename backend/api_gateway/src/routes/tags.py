"""Lead tag routes mounted on the API gateway."""

from backend.services.tags.src.api.routers import router

__all__ = ["router"]
