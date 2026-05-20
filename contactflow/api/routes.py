"""FastAPI routes for ContactFlow web workflow."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Literal
from uuid import uuid4

import tomllib
from fastapi import APIRouter, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from contactflow.enricher import enrich_from_linkedin
from contactflow.exporter import export_log, export_vcf
from contactflow.merger import get_review_queue, merge_contacts, run_auto_merge
from contactflow.models import Contact, DuplicatePair, MergeLogEntry
from contactflow.normaliser import normalise_all
from contactflow.parser import load_vcf_files
from contactflow.scorer import find_candidate_pairs

router = APIRouter(prefix="/api")


class ReviewDecisionRequest(BaseModel):
    pair_id: str
    action: Literal["merge", "keep_both", "keep_a", "keep_b", "skip"]


class SessionState(BaseModel):
    session_id: str
    contacts: list[Contact]
    review_pairs: list[DuplicatePair]
    logs: list[MergeLogEntry]
    reviewed_count: int = 0
    total_review_count: int = 0
    auto_merged_count: int = 0
    manual_merged_count: int = 0
    resolved_pair_keys: set[str] = set()
    output_path: Path
    log_path: Path


SESSIONS: dict[str, SessionState] = {}


def _config_path() -> Path:
    return Path(__file__).resolve().parents[2] / "config.toml"


def _load_config() -> dict:
    path = _config_path()
    if not path.exists():
        return {
            "scoring": {"auto_merge_threshold": 0.90, "review_threshold": 0.65},
            "enrichment": {"linkedin_csv_path": ""},
            "export": {"output_path": "contacts_clean.vcf", "log_path": "merge_log.json"},
        }
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _pair_id(pair: DuplicatePair) -> str:
    return f"{pair.contact_a.id}::{pair.contact_b.id}"


def _pair_key_from_ids(a_id: str, b_id: str) -> str:
    left, right = sorted([a_id, b_id])
    return f"{left}|{right}"


def _pair_key(pair: DuplicatePair) -> str:
    return _pair_key_from_ids(pair.contact_a.id, pair.contact_b.id)


def _serialise_pair(pair: DuplicatePair) -> dict:
    data = pair.model_dump(mode="json")
    data["pair_id"] = _pair_id(pair)
    return data


def _recompute_review_queue(state: SessionState, auto_threshold: float, review_threshold: float) -> None:
    all_pairs = find_candidate_pairs(
        state.contacts,
        thresholds={
            "auto_merge_threshold": auto_threshold,
            "review_threshold": review_threshold,
        },
    )
    review_pairs = get_review_queue(all_pairs, auto_threshold=auto_threshold, review_threshold=review_threshold)
    state.review_pairs = [p for p in review_pairs if _pair_key(p) not in state.resolved_pair_keys]
    state.total_review_count = max(state.total_review_count, state.reviewed_count + len(state.review_pairs))


def _stats(state: SessionState) -> dict:
    return {
        "total": len(state.contacts),
        "auto_merged": state.auto_merged_count,
        "manual_merged": state.manual_merged_count,
        "pending_review": len(state.review_pairs),
        "reviewed": state.reviewed_count,
        "review_total": state.total_review_count,
    }


@router.post("/import")
async def import_contacts(files: list[UploadFile] = File(...)):
    config = _load_config()
    scoring = config.get("scoring", {})
    enrichment = config.get("enrichment", {})
    export_cfg = config.get("export", {})

    auto_threshold = float(scoring.get("auto_merge_threshold", 0.90))
    review_threshold = float(scoring.get("review_threshold", 0.65))
    linkedin_csv = str(enrichment.get("linkedin_csv_path", "") or "").strip()

    with tempfile.TemporaryDirectory(prefix="contactflow_import_") as tmp:
        temp_paths: list[Path] = []
        for file in files:
            if not file.filename:
                continue
            target = Path(tmp) / Path(file.filename).name
            content = await file.read()
            target.write_bytes(content)
            temp_paths.append(target)

        contacts = load_vcf_files(temp_paths)

    contacts = normalise_all(contacts)
    if linkedin_csv:
        contacts = enrich_from_linkedin(contacts, Path(linkedin_csv))

    pairs = find_candidate_pairs(
        contacts,
        thresholds={
            "auto_merge_threshold": auto_threshold,
            "review_threshold": review_threshold,
        },
    )

    contacts_after_auto, auto_logs = run_auto_merge(contacts, pairs, threshold=auto_threshold)

    session_id = str(uuid4())
    output_path = Path(str(export_cfg.get("output_path", "contacts_clean.vcf")))
    log_path = Path(str(export_cfg.get("log_path", "merge_log.json")))

    state = SessionState(
        session_id=session_id,
        contacts=contacts_after_auto,
        review_pairs=[],
        logs=auto_logs,
        reviewed_count=0,
        total_review_count=0,
        auto_merged_count=len(auto_logs),
        manual_merged_count=0,
        resolved_pair_keys=set(),
        output_path=output_path,
        log_path=log_path,
    )
    _recompute_review_queue(state, auto_threshold=auto_threshold, review_threshold=review_threshold)
    SESSIONS[session_id] = state

    return {
        "session_id": session_id,
        "contacts": [c.model_dump(mode="json") for c in state.contacts],
        "pairs": [_serialise_pair(p) for p in state.review_pairs],
        "stats": _stats(state),
    }


@router.get("/review/{session_id}")
def next_review_pair(session_id: str):
    state = SESSIONS.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if not state.review_pairs:
        return Response(status_code=204)
    pair = state.review_pairs[0]
    return {
        "pair": _serialise_pair(pair),
        "progress": {
            "reviewed": state.reviewed_count,
            "total": state.total_review_count,
        },
    }


@router.post("/review/{session_id}/decision")
def review_decision(session_id: str, body: ReviewDecisionRequest):
    config = _load_config()
    scoring = config.get("scoring", {})
    auto_threshold = float(scoring.get("auto_merge_threshold", 0.90))
    review_threshold = float(scoring.get("review_threshold", 0.65))

    state = SESSIONS.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")

    target = next((p for p in state.review_pairs if _pair_id(p) == body.pair_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Pair not found or no longer pending")

    if body.action == "skip":
        state.review_pairs = [p for p in state.review_pairs if _pair_id(p) != body.pair_id] + [target]
        return {
            "ok": True,
            "stats": _stats(state),
            "skipped": True,
        }

    state.review_pairs = [p for p in state.review_pairs if _pair_id(p) != body.pair_id]
    state.resolved_pair_keys.add(_pair_key(target))

    contacts_by_id = {contact.id: contact for contact in state.contacts}
    a = contacts_by_id.get(target.contact_a.id)
    b = contacts_by_id.get(target.contact_b.id)

    if body.action == "merge" and a and b:
        state.contacts = [c for c in state.contacts if c.id not in {a.id, b.id}]
        merged = merge_contacts(a, b)
        state.contacts.append(merged)
        state.logs.append(
            MergeLogEntry(
                contact_a_id=a.id,
                contact_b_id=b.id,
                score=target.score,
                result_contact=merged,
                auto=False,
            )
        )
        state.manual_merged_count += 1
    elif body.action == "keep_a" and a and b:
        state.contacts = [c for c in state.contacts if c.id != b.id]
    elif body.action == "keep_b" and a and b:
        state.contacts = [c for c in state.contacts if c.id != a.id]
    elif body.action == "keep_both":
        pass

    state.reviewed_count += 1
    _recompute_review_queue(state, auto_threshold=auto_threshold, review_threshold=review_threshold)

    return {
        "ok": True,
        "stats": _stats(state),
    }


@router.post("/export/{session_id}")
def export_session(session_id: str):
    state = SESSIONS.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")

    export_vcf(state.contacts, state.output_path)
    export_log(state.logs, state.log_path)
    return FileResponse(
        path=state.output_path,
        media_type="text/vcard",
        filename=state.output_path.name,
    )


@router.get("/status/{session_id}")
def session_status(session_id: str):
    state = SESSIONS.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return _stats(state)


@router.get("/log/{session_id}")
def session_log(session_id: str):
    state = SESSIONS.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return [entry.model_dump(mode="json") for entry in state.logs]


def create_app() -> FastAPI:
    app = FastAPI(title="ContactFlow")
    app.include_router(router)

    static_dir = Path(__file__).resolve().parent / "static"
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app


app = create_app()
