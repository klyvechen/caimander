import json
import os
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse

ROOT = Path(__file__).resolve().parent
STATUSES = {"Backlog", "In progress", "Waiting for approval", "Done"}
FIELDS = ("id", "project", "title", "status", "updated_at")

LABELED_SECRET = re.compile(
    r"""(?i)(\b(?:api[_ -]?key|access[_ -]?token|auth[_ -]?token|"""
    r"""token|secret|password|authorization)\b["']?\s*(?:[:=]|\bis\b)\s*)"""
    r"""(?:bearer\s+)?(?:"[^"]*"|'[^']*'|[^\s,;]+)"""
)
AUTH_PATTERN = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
KNOWN_SECRET = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9_]{8,}|"
    r"github_pat_[A-Za-z0-9_]{8,}|xox[baprs]-[A-Za-z0-9-]{8,}|"
    r"AKIA[A-Z0-9]{16}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b"
)
LONG_TOKEN = re.compile(r"\b[A-Za-z0-9_+/=-]{24,}\b")


def redact(value):
    value = LABELED_SECRET.sub(r"\1[REDACTED]", str(value))
    value = AUTH_PATTERN.sub("[REDACTED]", value)
    value = KNOWN_SECRET.sub("[REDACTED]", value)
    return LONG_TOKEN.sub("[REDACTED]", value)


def load_cards():
    path = Path(os.environ.get("CAIMANDER_DATA_FILE", ROOT / "cards.json"))
    try:
        with path.open(encoding="utf-8") as file:
            cards = json.load(file)
        if not isinstance(cards, list):
            raise ValueError
        result = []
        for card in cards:
            if not isinstance(card, dict) or any(
                field not in card or not isinstance(card[field], (str, int))
                or isinstance(card[field], bool)
                for field in FIELDS
            ) or card["status"] not in STATUSES:
                raise ValueError
            result.append({field: redact(card[field]) for field in FIELDS})
        return result
    except (OSError, UnicodeError, ValueError):
        raise HTTPException(status_code=503, detail="Unable to load card data") from None


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/")
def index():
    return FileResponse(ROOT / "index.html")


@app.get("/api/cards")
def cards():
    return JSONResponse(load_cards(), headers={"Cache-Control": "no-store"})
