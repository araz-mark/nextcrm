"""Invoice routes mounted on the API gateway."""

from backend.services.invoices.src.api.routers import router

__all__ = ["router"]
