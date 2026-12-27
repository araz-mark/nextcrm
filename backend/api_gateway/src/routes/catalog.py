"""Products & services catalog routes mounted on the API gateway."""

from backend.services.catalog.src.api.routers import router

__all__ = ["router"]
