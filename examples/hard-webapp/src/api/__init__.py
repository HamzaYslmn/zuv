"""All API routes, mounted under /api by main.py."""
from fastapi import APIRouter

from api import notes, system

router = APIRouter()
router.include_router(notes.router, prefix="/notes", tags=["notes"])
router.include_router(system.router, tags=["system"])
