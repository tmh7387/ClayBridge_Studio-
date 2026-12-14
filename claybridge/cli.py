from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Tuple

import uvicorn

from .audio_engine import build_vocal_envelope, measure_audio_rms, slice_shot_audio
from .importer import build_we_been_nice_project, load_project, save_project
from .linter import lint_project
from .media_engine import (
    apply_feathered_mask_fix,
    build_three_point_qc_sheet,
    detect_hard_cut_near,
    splice_clips_exact,
)
from .schemas import ProjectConfig
from .server import PROJECTS_ROOT, ensure_seed_project


def cmd_init(args: argparse.Namespace) -> int:
    proj = ProjectConfig(
        project_id=args.project_id,
        title=args.title or args.project_id,
        fps=args.fps,
        total_frames=args.total_frames,
    )
    p = save_project(proj, PROJECTS_ROOT)
    print(f"Created project '{proj.project_id}' -> {p}")
    return 0


def cmd_import_wbn(args: argparse.Namespace) -> int:
    proj = build_we_been_nice_project(args.dollhouse_dir)
    p = save_project(proj, PROJECTS_ROOT)
    print(f"Imported 'we_been_nice' ({len(proj.characters)} chars, {len(proj.sets)} sets, {len(proj.shots)} shots) -> {p}")
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    ensure_seed_project()
    proj = load_project(args.project_id, PROJECTS_ROOT)
    shot_ids = args.shots.split(",") if args.shots else None
    rep = lint_project(proj, shot_ids=shot_ids)

    status = "PASS" if rep.passed else "BLOCKED (ERRORS FOUND)"
    print(f"\n=== ClayBridge 8-Rule Pre-Flight Linter: {proj.title} ===")
    print(f"Status: {status} | Shots: {rep.total_shots} | Duration: {rep.total_duration_sec:.2f}s | Est. Credits: {rep.estimated_total_credits:.1f}")
    print(f"Errors: {rep.error_count} | Warnings: {rep.warning_count}\n")
    for iss in rep.issues:
        tag = f"[{iss.severity}] {iss.rule_id} ({iss.shot_id or 'project'})"
        print(f"  {tag}: {iss.message}")
        print(f"     -> Fix: {iss.fix_hint}")
    if not rep.issues:
        print("  Zero issues! All 8 pre-flight rules passed cleanly.")
    return 0 if rep.passed else 1


def cmd_compile(args: argparse.Namespace) -> int:
    ensure_seed_project()
    proj = load_project(args.project_id, PROJECTS_ROOT)
    shot_ids = args.shots.split(",") if args.shots else None
    rep = lint_project(proj, shot_ids=shot_ids)
    if not rep.passed:
        print(f"BLOCKED: Cannot export batch payload — {rep.error_count} pre-flight error(s) found.", file=sys.stderr)
        for iss in rep.issues:
            if iss.severity == "ERROR":
                print(f"  [ERROR] {iss.rule_id} ({iss.shot_id}): {iss.message}", file=sys.stderr)
        return 1

    batch = {
        "project_id": proj.project_id,
        "estimated_total_credits": rep.estimated_total_credits,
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
                for c in rep.compiled_payloads
            ]
        },
    }
    text = json.dumps(batch, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"Exported {len(rep.compiled_payloads)} verified jobs (~{rep.estimated_total_credits} cr) -> {args.out}")
    else:
        print(text)
    return 0


def cmd_audio_truth(args: argparse.Namespace) -> int:
    if args.envelope:
        env = build_vocal_envelope(args.vocals, args.out, fps=args.fps)
        print(f"Vocal envelope written ({env['frames']} frames, {env['duration_sec']}s) -> {args.out}")
        return 0
    rms, tail_rms = slice_shot_audio(
        vocals_audio_path=args.vocals or "",
        out_mp3_path=args.out,
        t0=args.t0,
        dur_sec=args.dur,
        is_silent=args.silent,
        tail_mute_after_sec=args.tail_mute,
    )
    print(f"Shot audio written -> {args.out} | overall_rms={rms:.6f} | tail_rms={tail_rms}")
    return 0


def cmd_detect_cuts(args: argparse.Namespace) -> int:
    bf, diff = detect_hard_cut_near(args.video, args.frame, radius=args.radius)
    verdict = "HARD CUT" if diff >= 20.0 else "MID-MOTION (DO NOT SPLICE!)"
    print(f"Nearest peak near f={args.frame}: frame={bf}, diff={diff:.2f} -> {verdict}")
    return 0


def cmd_qc_sheet(args: argparse.Namespace) -> int:
    out = build_three_point_qc_sheet(
        video_path=args.video,
        out_jpg_path=args.out,
        title=args.title or Path(args.video).stem,
        include_edge_crops=not args.no_edge_crops,
    )
    print(f"3-Point + Periphery-Edge QC Sheet saved -> {out}")
    return 0


def cmd_mask_fix(args: argparse.Namespace) -> int:
    info = apply_feathered_mask_fix(
        target_video_path=args.target,
        donor_video_path=args.donor,
        out_video_path=args.out,
        start_frame=args.f0,
        end_frame=args.f1,
        cx_start=args.cx0,
        cy_start=args.cy0,
        cx_end=args.cx1,
        cy_end=args.cy1,
        rx=args.rx,
        ry=args.ry,
        blur=args.blur,
    )
    print(f"0-Credit Feathered Mask-Fix complete -> {args.out} ({info['frames']} frames, tb={info['time_base']})")
    return 0


def cmd_splice(args: argparse.Namespace) -> int:
    specs: List[Tuple[str, int]] = []
    for item in args.clips:
        path, frames = item.rsplit(":", 1)
        specs.append((path, int(frames)))
    info = splice_clips_exact(specs, args.out, audio_path=args.audio)
    print(f"Exact splice verified -> {args.out} ({info['width']}x{info['height']}, {info['frames']} frames, tb={info['time_base']})")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    ensure_seed_project()
    print(f"Launching ClayBridge Studio at http://{args.host}:{args.port}")
    uvicorn.run("claybridge.server:app", host=args.host, port=args.port, reload=args.reload)
    return 0


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="claybridge", description="ClayBridge Studio — Three.js -> Blender -> AI Video Production Bridge")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="Create a new blank project")
    p.add_argument("project_id")
    p.add_argument("--title", default="")
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--total-frames", type=int, default=2400)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("import-we-been-nice", help="Import/reset the verified 'We Been Nice' project")
    p.add_argument("--dollhouse-dir", default="/Users/macminim4/.gemini/antigravity/scratch/dollhouse")
    p.set_defaults(func=cmd_import_wbn)

    p = sub.add_parser("lint", help="Run the 8-Rule Pre-Flight Linter (exits 1 if blocked)")
    p.add_argument("project_id")
    p.add_argument("--shots", default="", help="Comma-separated subset of shot IDs")
    p.set_defaults(func=cmd_lint)

    p = sub.add_parser("compile", help="Export Higgsfield batch JSON (strictly gated on 0 lint errors)")
    p.add_argument("project_id")
    p.add_argument("--shots", default="")
    p.add_argument("--out", default="")
    p.set_defaults(func=cmd_compile)

    p = sub.add_parser("audio-truth", help="Build 24fps vocal envelope OR slice gated/silent shot MP3")
    p.add_argument("--vocals", default="")
    p.add_argument("--out", required=True)
    p.add_argument("--envelope", action="store_true")
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--t0", type=float, default=0.0)
    p.add_argument("--dur", type=float, default=2.0)
    p.add_argument("--silent", action="store_true")
    p.add_argument("--tail-mute", type=float, default=None)
    p.set_defaults(func=cmd_audio_truth)

    p = sub.add_parser("detect-cuts", help="Verify whether a frame boundary is a true hard cut")
    p.add_argument("video")
    p.add_argument("--frame", type=int, required=True)
    p.add_argument("--radius", type=int, default=6)
    p.set_defaults(func=cmd_detect_cuts)

    p = sub.add_parser("qc-sheet", help="Generate a 3-Point + Left/Center/Right Periphery-Edge QC sheet")
    p.add_argument("video")
    p.add_argument("--out", required=True)
    p.add_argument("--title", default="")
    p.add_argument("--no-edge-crops", action="store_true")
    p.set_defaults(func=cmd_qc_sheet)

    p = sub.add_parser("mask-fix", help="0-credit luminance-matched feathered mask composite from donor video")
    p.add_argument("--target", required=True)
    p.add_argument("--donor", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--f0", type=int, required=True)
    p.add_argument("--f1", type=int, required=True)
    p.add_argument("--cx0", type=float, required=True)
    p.add_argument("--cy0", type=float, required=True)
    p.add_argument("--cx1", type=float, required=True)
    p.add_argument("--cy1", type=float, required=True)
    p.add_argument("--rx", type=float, required=True)
    p.add_argument("--ry", type=float, required=True)
    p.add_argument("--blur", type=int, default=16)
    p.set_defaults(func=cmd_mask_fix)

    p = sub.add_parser("splice", help="Exact 1920x1080 24fps tb=1/12288 splice of path:frames specs")
    p.add_argument("clips", nargs="+", help="List of video_path:exact_frame_count")
    p.add_argument("--out", required=True)
    p.add_argument("--audio", default=None)
    p.set_defaults(func=cmd_splice)

    p = sub.add_parser("serve", help="Start the local ClayBridge Web Studio server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--reload", action="store_true")
    p.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
