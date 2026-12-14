from __future__ import annotations

from contextlib import asynccontextmanager
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from .audio_engine import build_vocal_envelope, measure_audio_rms, slice_shot_audio
from .importer import build_we_been_nice_project, load_project, save_project
from .linter import lint_project
from .media_engine import (
    apply_feathered_mask_fix,
    build_three_point_qc_sheet,
    detect_hard_cut_near,
    probe_video,
)
from .schemas import ProjectConfig, ShotQCResult

STUDIO_ROOT = Path(__file__).resolve().parent.parent
PROJECTS_ROOT = STUDIO_ROOT / "projects"
WEB_INDEX = STUDIO_ROOT / "web" / "index.html"
ALLOWED_MEDIA_ROOTS = [
    STUDIO_ROOT.resolve(),
    Path("/Users/macminim4/.gemini/antigravity/scratch").resolve(),
]


def _is_under_allowed_root(path: Path) -> bool:
    for root in ALLOWED_MEDIA_ROOTS:
        try:
            path.relative_to(root)
            return True
        except ValueError:
            continue
    return False
ALLOWED_MEDIA_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mp3"}


def _slugify(val: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", val.strip().lower()).strip("_")
    return slug or "untitled_project"


def ensure_seed_project() -> None:
    PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    seed_file = PROJECTS_ROOT / "we_been_nice" / "project.json"
    if not seed_file.exists():
        proj = build_we_been_nice_project()
        save_project(proj, PROJECTS_ROOT)


def _get_project_or_404(project_id: str) -> ProjectConfig:
    pfile = PROJECTS_ROOT / project_id / "project.json"
    if not pfile.exists():
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")
    return load_project(project_id, PROJECTS_ROOT)


def _compute_gates(project: ProjectConfig) -> List[Dict[str, Any]]:
    report = lint_project(project)
    has_audio = bool(project.full_audio_path and Path(project.full_audio_path).exists())
    has_vocals = bool(project.vocals_audio_path and Path(project.vocals_audio_path).exists())
    chars_ready = bool(project.characters) and all(c.front_ref_id for c in project.characters.values())
    sets_ready = bool(project.sets) and all(s.plate_ref_id for s in project.sets.values())
    shots_ready = len(project.shots) > 0
    blend_ready = bool(project.blend_file_path and Path(project.blend_file_path).exists())
    qc_passed = sum(1 for s in project.shots if s.qc.status in ("pass", "mask_fixed"))
    qc_failed = sum(1 for s in project.shots if s.qc.status == "fail")

    return [
        {
            "gate": 1,
            "name": "Audio Truth & Vocals",
            "status": "pass" if (has_audio and has_vocals) else ("warn" if has_audio else "pending"),
            "detail": f"Full MP3: {'OK' if has_audio else 'Missing'} | Vocal Stem: {'OK' if has_vocals else 'Missing'}",
        },
        {
            "gate": 2,
            "name": "Asset & Empty Set Lock",
            "status": "pass" if (chars_ready and sets_ready) else "warn",
            "detail": f"{len(project.characters)} characters, {len(project.sets)} canonical set plates, {len(project.props)} prop rules",
        },
        {
            "gate": 3,
            "name": "Shot Graph & Speaker Map",
            "status": "pass" if shots_ready else "pending",
            "detail": f"{len(project.shots)} shots mapped ({report.total_duration_sec:.1f}s)",
        },
        {
            "gate": 4,
            "name": "Blender Ground-Truth Sync",
            "status": "pass" if blend_ready else "warn",
            "detail": Path(project.blend_file_path).name if project.blend_file_path else "No .blend bound yet",
        },
        {
            "gate": 5,
            "name": "8-Rule Pre-Flight Linter",
            "status": "pass" if report.passed else "fail",
            "detail": f"{report.error_count} errors, {report.warning_count} warnings (~{report.estimated_total_credits} cr)",
        },
        {
            "gate": 6,
            "name": "AI Video Batch Export",
            "status": "pass" if report.passed and shots_ready else "blocked",
            "detail": "Unlocked — ready to export Higgsfield batch JSON" if report.passed else "BLOCKED until all Linter ERRORs are fixed",
        },
        {
            "gate": 7,
            "name": "5-Axis QC & Mastering",
            "status": "fail" if qc_failed else ("pass" if shots_ready and qc_passed == len(project.shots) else "warn"),
            "detail": f"{qc_passed}/{len(project.shots)} shots verified ({qc_failed} failed)",
        },
    ]


class NewProjectRequest(BaseModel):
    project_id: str = ""
    title: str
    fps: int = 24
    width: int = 1920
    height: int = 1080
    total_frames: int = 2400
    style_bible: Optional[str] = None


class LintRequest(BaseModel):
    shot_ids: Optional[List[str]] = None


class CutDetectRequest(BaseModel):
    source_video_path: Optional[str] = None
    radius: int = 6


class MaskFixRequest(BaseModel):
    target_video_path: str
    donor_video_path: str
    out_video_path: str
    start_frame: int = Field(..., ge=0)
    end_frame: int = Field(..., ge=0)
    cx_start: float
    cy_start: float
    cx_end: float
    cy_end: float
    rx: float = Field(..., gt=1.0)
    ry: float = Field(..., gt=1.0)
    blur: int = Field(16, ge=0, le=64)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    ensure_seed_project()
    yield


app = FastAPI(title="ClayBridge Studio API", version="1.0.0", lifespan=_lifespan)


@app.get("/", response_class=HTMLResponse)
def serve_index() -> HTMLResponse:
    if not WEB_INDEX.exists():
        raise HTTPException(status_code=500, detail="web/index.html missing")
    return HTMLResponse(WEB_INDEX.read_text(encoding="utf-8"))


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "studio_root": str(STUDIO_ROOT)}


@app.get("/api/projects")
def list_projects() -> List[Dict[str, Any]]:
    ensure_seed_project()
    out: List[Dict[str, Any]] = []
    for pdir in sorted(PROJECTS_ROOT.iterdir()):
        pfile = pdir / "project.json"
        if not pdir.is_dir() or not pfile.exists():
            continue
        proj = load_project(pdir.name, PROJECTS_ROOT)
        rep = lint_project(proj)
        qc_ok = sum(1 for s in proj.shots if s.qc.status in ("pass", "mask_fixed"))
        out.append({
            "project_id": proj.project_id,
            "title": proj.title,
            "shot_count": len(proj.shots),
            "character_count": len(proj.characters),
            "set_count": len(proj.sets),
            "lint_passed": rep.passed,
            "error_count": rep.error_count,
            "warning_count": rep.warning_count,
            "estimated_credits": rep.estimated_total_credits,
            "qc_passed": qc_ok,
        })
    return out


@app.post("/api/projects")
def create_project(req: NewProjectRequest) -> Dict[str, Any]:
    pid = _slugify(req.project_id or req.title)
    pfile = PROJECTS_ROOT / pid / "project.json"
    if pfile.exists():
        raise HTTPException(status_code=409, detail=f"Project '{pid}' already exists")
    kwargs: Dict[str, Any] = {
        "project_id": pid,
        "title": req.title.strip() or pid,
        "fps": req.fps,
        "width": req.width,
        "height": req.height,
        "total_frames": req.total_frames,
    }
    if req.style_bible:
        kwargs["style_bible"] = req.style_bible
    proj = ProjectConfig(**kwargs)
    save_project(proj, PROJECTS_ROOT)
    return {"project": proj.model_dump(), "gates": _compute_gates(proj)}


@app.post("/api/projects/import-dollhouse")
def reimport_dollhouse() -> Dict[str, Any]:
    proj = build_we_been_nice_project()
    save_project(proj, PROJECTS_ROOT)
    return {"project": proj.model_dump(), "gates": _compute_gates(proj)}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> Dict[str, Any]:
    proj = _get_project_or_404(project_id)
    return {"project": proj.model_dump(), "gates": _compute_gates(proj)}


@app.put("/api/projects/{project_id}")
def update_project(project_id: str, project: ProjectConfig) -> Dict[str, Any]:
    if project.project_id != project_id:
        project.project_id = project_id
    save_project(project, PROJECTS_ROOT)
    return {"project": project.model_dump(), "gates": _compute_gates(project)}


@app.post("/api/projects/{project_id}/lint")
def run_lint(project_id: str, req: Optional[LintRequest] = None) -> Dict[str, Any]:
    proj = _get_project_or_404(project_id)
    shot_ids = req.shot_ids if req else None
    report = lint_project(proj, shot_ids=shot_ids)

    higgsfield_batch = None
    if report.passed:
        higgsfield_batch = {
            "tool": "higgsfield:generate_video_batch",
            "arguments": {
                "jobs": [
                    {
                        "label": c.shot_id,
                        "model": c.model,
                        "mode": c.mode,
                        "resolution": c.resolution,
                        "aspect_ratio": c.aspect_ratio,
                        "duration": max(2, int(round(c.duration_sec))),
                        "generate_audio": c.generate_audio,
                        "prompt": c.prompt,
                        "medias": c.medias,
                    }
                    for c in report.compiled_payloads
                ]
            },
        }

    return {
        "report": report.model_dump(),
        "higgsfield_batch": higgsfield_batch,
        "gates": _compute_gates(proj),
    }


@app.post("/api/projects/{project_id}/shots/{shot_id}/qc-sheet")
def generate_shot_qc_sheet(project_id: str, shot_id: str) -> Dict[str, Any]:
    proj = _get_project_or_404(project_id)
    shot = next((s for s in proj.shots if s.id == shot_id), None)
    if not shot:
        raise HTTPException(status_code=404, detail=f"Shot '{shot_id}' not found")
    video_path = shot.ai_output_mp4 or shot.blender_source_mp4
    if not video_path or not Path(video_path).exists():
        raise HTTPException(
            status_code=400,
            detail=f"No existing video file on shot '{shot_id}' (checked ai_output_mp4 and blender_source_mp4)",
        )
    out_jpg = PROJECTS_ROOT / project_id / "qc" / f"{shot_id}_3pt_qc.jpg"
    build_three_point_qc_sheet(
        video_path=video_path,
        out_jpg_path=str(out_jpg),
        title=f"{shot.id} ({shot.label[:28]})",
        include_edge_crops=True,
    )
    shot.qc.qc_sheet_path = str(out_jpg)
    save_project(proj, PROJECTS_ROOT)
    return {
        "shot_id": shot_id,
        "qc_sheet_path": str(out_jpg),
        "media_url": f"/api/media?path={out_jpg}",
        "qc": shot.qc.model_dump(),
    }


@app.put("/api/projects/{project_id}/shots/{shot_id}/qc")
def update_shot_qc(project_id: str, shot_id: str, qc: ShotQCResult) -> Dict[str, Any]:
    proj = _get_project_or_404(project_id)
    shot = next((s for s in proj.shots if s.id == shot_id), None)
    if not shot:
        raise HTTPException(status_code=404, detail=f"Shot '{shot_id}' not found")
    shot.qc = qc
    save_project(proj, PROJECTS_ROOT)
    return {"shot": shot.model_dump(), "gates": _compute_gates(proj)}


@app.post("/api/projects/{project_id}/shots/{shot_id}/audio-truth")
def generate_shot_audio_truth(project_id: str, shot_id: str) -> Dict[str, Any]:
    proj = _get_project_or_404(project_id)
    shot = next((s for s in proj.shots if s.id == shot_id), None)
    if not shot:
        raise HTTPException(status_code=404, detail=f"Shot '{shot_id}' not found")

    if shot.shot_audio_mp3 and Path(shot.shot_audio_mp3).exists() and not proj.vocals_audio_path:
        rms = measure_audio_rms(shot.shot_audio_mp3)
        shot.audio_rms_measured = round(rms, 6)
        save_project(proj, PROJECTS_ROOT)
        return {"shot_id": shot_id, "audio_path": shot.shot_audio_mp3, "audio_rms_measured": shot.audio_rms_measured}

    vocals = proj.vocals_audio_path or proj.full_audio_path
    if not shot.is_silent_shot and (not vocals or not Path(vocals).exists()):
        raise HTTPException(status_code=400, detail="Project vocals_audio_path/full_audio_path missing")

    out_mp3 = PROJECTS_ROOT / project_id / "audio" / f"{shot.id}_audio.mp3"
    t0 = shot.f0 / float(proj.fps)
    overall_rms, tail_rms = slice_shot_audio(
        vocals_audio_path=vocals or "",
        out_mp3_path=str(out_mp3),
        t0=t0,
        dur_sec=shot.duration_sec,
        is_silent=shot.is_silent_shot,
        tail_mute_after_sec=shot.tail_mute_after_sec,
    )
    shot.shot_audio_mp3 = str(out_mp3)
    shot.audio_rms_measured = round(overall_rms, 6)
    if tail_rms is not None:
        shot.tail_rms_measured = round(tail_rms, 6)
    save_project(proj, PROJECTS_ROOT)
    return {
        "shot_id": shot_id,
        "audio_path": str(out_mp3),
        "audio_rms_measured": shot.audio_rms_measured,
        "tail_rms_measured": shot.tail_rms_measured,
        "gates": _compute_gates(proj),
    }


@app.post("/api/projects/{project_id}/shots/{shot_id}/detect-cuts")
def detect_shot_cuts(project_id: str, shot_id: str, req: Optional[CutDetectRequest] = None) -> Dict[str, Any]:
    proj = _get_project_or_404(project_id)
    shot = next((s for s in proj.shots if s.id == shot_id), None)
    if not shot:
        raise HTTPException(status_code=404, detail=f"Shot '{shot_id}' not found")
    src = (req.source_video_path if req and req.source_video_path else None) or proj.final_master_path
    if not src or not Path(src).exists():
        raise HTTPException(status_code=400, detail="No valid source_video_path or project.final_master_path found")
    radius = req.radius if req else 6
    bf0, d0 = detect_hard_cut_near(src, shot.f0, radius=radius)
    bf1, d1 = detect_hard_cut_near(src, shot.f1 + 1, radius=radius)
    shot.cut_diff_start = d0
    shot.cut_diff_end = d1
    save_project(proj, PROJECTS_ROOT)
    return {
        "shot_id": shot_id,
        "start_best_frame": bf0,
        "cut_diff_start": d0,
        "end_best_frame": bf1,
        "cut_diff_end": d1,
        "gates": _compute_gates(proj),
    }


@app.post("/api/projects/{project_id}/mask-fix")
def run_mask_fix(project_id: str, req: MaskFixRequest) -> Dict[str, Any]:
    _get_project_or_404(project_id)
    for label, p in [("target_video_path", req.target_video_path), ("donor_video_path", req.donor_video_path)]:
        resolved = Path(p).resolve()
        if not _is_under_allowed_root(resolved):
            raise HTTPException(status_code=403, detail=f"{label} outside allowed project roots")
        if not resolved.exists():
            raise HTTPException(status_code=400, detail=f"{label} does not exist: {p}")
    out_resolved = Path(req.out_video_path).resolve()
    if not _is_under_allowed_root(out_resolved):
        raise HTTPException(status_code=403, detail="out_video_path outside allowed project roots")

    info = apply_feathered_mask_fix(
        target_video_path=req.target_video_path,
        donor_video_path=req.donor_video_path,
        out_video_path=req.out_video_path,
        start_frame=req.start_frame,
        end_frame=req.end_frame,
        cx_start=req.cx_start,
        cy_start=req.cy_start,
        cx_end=req.cx_end,
        cy_end=req.cy_end,
        rx=req.rx,
        ry=req.ry,
        blur=req.blur,
    )
    return {"status": "ok", "output_info": info, "out_video_path": req.out_video_path}


@app.get("/api/media")
def serve_local_media(path: str = Query(..., description="Absolute path under allowed scratch root")) -> FileResponse:
    try:
        resolved = Path(path).resolve()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid media path")
    # Strict path traversal check across allowed roots
    if not _is_under_allowed_root(resolved):
        raise HTTPException(status_code=403, detail="Access denied: path outside allowed project directories")
    if resolved.suffix.lower() not in ALLOWED_MEDIA_EXTS:
        raise HTTPException(status_code=403, detail="Unsupported media file extension")
    if not resolved.exists() or not resolved.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")
    return FileResponse(str(resolved))
