"""Tenant company profile routes mounted on the API gateway."""

from backend.services.tenants.src.api.profile_routers import router

__all__ = ["router"]
