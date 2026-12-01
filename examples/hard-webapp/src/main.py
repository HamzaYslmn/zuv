"""Notes web app. main.py only wires things together:

    api/             routes (notes.py, system.py), mounted under /api
    modules/         config from env vars + SQLite storage
    cython_helpers/  optional Cython module with a pure-Python fallback
    static/          the web page
"""
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from api import router
from modules.config import HOST, PORT

app = FastAPI(title="zuv notes")
app.include_router(router, prefix="/api")
app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))

if __name__ == "__main__":
    print(f"notes running on http://{HOST}:{PORT}")
    uvicorn.run(app, host=HOST, port=PORT)
