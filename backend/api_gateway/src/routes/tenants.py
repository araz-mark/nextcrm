"""Tenants routes mounted on the API gateway."""

from backend.services.tenants.src.api.routers import router

__all__ = ["router"]
