"""Public LMS router; financial transaction processing is not part of Phase 1."""
from app.modules.lms.api.router import create_router

__all__ = ["create_router"]
