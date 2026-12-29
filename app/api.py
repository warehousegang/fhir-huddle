"""HTTP endpoints for the huddle board: read one clinic day, mark an action done."""

from datetime import date

from fastapi import APIRouter, HTTPException

from app import db, huddle

router = APIRouter()


@router.get("/huddle")
def get_huddle(date: date):
    """Run the rules for `date` (idempotent) and return that day's appointments and items."""
    conn = db.connect()
    try:
        return huddle.huddle_view(conn, date.isoformat())
    finally:
        conn.close()


@router.post("/items/{item_id}/done")
def post_item_done(item_id: int):
    """Mark an item done. Repeating the call returns the item with its first done_at."""
    conn = db.connect()
    try:
        item = huddle.mark_done(conn, item_id)
    finally:
        conn.close()
    if item is None:
        raise HTTPException(status_code=404, detail="item not found")
    return item
