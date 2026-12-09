"""Record the eval sentences in your own voice, for the speech-model experiment.

    python eval/record_server.py        then open http://localhost:8010 in Chrome or Edge

The page shows one sentence from eval/cases.jsonl at a time; you read it aloud
and save it. Each clip is stored as eval/audio/<case id>.webm on this computer
only (eval/audio/ is never committed). Nothing is sent anywhere else.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

HERE = Path(__file__).resolve().parent
AUDIO = HERE / "audio"
CASES = HERE / "cases.jsonl"
MAX_CLIP_BYTES = 5 * 1024 * 1024
SAFE_ID = re.compile(r"^[a-z]+-\d{2}$")

app = FastAPI(title="Maag: record eval sentences")


def load_cases() -> list[dict]:
    with CASES.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


@app.get("/")
def page():
    return FileResponse(HERE / "recorder.html")


@app.get("/cases")
def cases():
    return [{"id": c["id"], "group": c["language_group"], "transcript": c["transcript"],
             "recorded": (AUDIO / f"{c['id']}.webm").exists()} for c in load_cases()]


@app.post("/clips/{case_id}")
async def save_clip(case_id: str, request: Request):
    if not SAFE_ID.match(case_id) or case_id not in {c["id"] for c in load_cases()}:
        raise HTTPException(404, "unknown sentence")
    body = await request.body()
    if not body or len(body) > MAX_CLIP_BYTES:
        raise HTTPException(422, "empty or too long")
    AUDIO.mkdir(exist_ok=True)
    (AUDIO / f"{case_id}.webm").write_bytes(body)
    return {"saved": case_id, "bytes": len(body)}


@app.get("/clips/{case_id}")
def get_clip(case_id: str):
    path = AUDIO / f"{case_id}.webm"
    if not SAFE_ID.match(case_id) or not path.exists():
        raise HTTPException(404, "not recorded yet")
    return FileResponse(path, media_type="audio/webm")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8010)
