import platform

from fastapi import APIRouter

from modules import db
from modules.config import DATA
from cython_helpers import ENGINE, word_count

router = APIRouter()


@router.get("/health")
def health():
    return {"ok": True, "python": platform.python_version(), "data": str(DATA.resolve())}


@router.get("/stats")
def stats():
    notes = db.all_notes()
    return {"notes": len(notes), "words": sum(word_count(n["text"]) for n in notes), "engine": ENGINE}
