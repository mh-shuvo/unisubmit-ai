"""The service's HTTP routes, one router per area."""

from . import guideline, rag, system, validation

ROUTERS = (system.router, rag.router, validation.router, guideline.router)
