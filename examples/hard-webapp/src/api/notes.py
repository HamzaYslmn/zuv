from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from modules import db

router = APIRouter()


class NoteIn(BaseModel):
    text: str


@router.get("")
def list_notes():
    return db.all_notes()


@router.post("", status_code=201)
def add_note(note: NoteIn):
    if not note.text.strip():
        raise HTTPException(422, "note is empty")
    return db.add(note.text.strip())


@router.delete("/{note_id}", status_code=204)
def delete_note(note_id: int):
    if not db.delete(note_id):
        raise HTTPException(404, "no such note")
