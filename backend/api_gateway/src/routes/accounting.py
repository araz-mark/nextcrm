"""Accounting routes mounted on the API gateway."""

from backend.services.accounting.src.api.routers import router

__all__ = ["router"]
