from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat


def probe_video(path: str) -> Dict:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,profile,pix_fmt,width,height,r_frame_rate,time_base,nb_read_frames,duration",
        "-of", "json", path,
    ], text=True)
    st = json.loads(out)["streams"][0]
    return {
        "codec": st.get("codec_name"),
        "profile": st.get("profile"),
        "pix_fmt": st.get("pix_fmt"),
        "width": int(st["width"]),
        "height": int(st["height"]),
        "fps": st.get("r_frame_rate"),
        "time_base": st.get("time_base"),
        "frames": int(st.get("nb_read_frames") or 0),
        "duration": float(st.get("duration") or 0.0),
    }


def detect_hard_cut_near(video_path: str, target_frame: int, radius: int = 6) -> Tuple[int, float]:
    """Detect the exact hard-cut frame around target_frame using downscaled RGB pixel diffs."""
    a = max(0, target_frame - radius)
    b = target_frame + radius + 1
    with tempfile.TemporaryDirectory(prefix="cb_cut_") as tmp:
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", video_path,
            "-vf", f"trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,scale=160:90",
            os.path.join(tmp, "f_%03d.png"),
        ], check=True)
        files = sorted(os.listdir(tmp))
        if len(files) < 2:
            return target_frame, 0.0
        imgs = [Image.open(os.path.join(tmp, f)).convert("RGB") for f in files]
        diffs = [
            (a + i, sum(ImageStat.Stat(ImageChops.difference(imgs[i], imgs[i - 1])).mean) / 3.0)
            for i in range(1, len(imgs))
        ]
        best_f, best_diff = max(diffs, key=lambda x: x[1])
        return best_f, round(best_diff, 2)


def build_three_point_qc_sheet(
    video_path: str,
    out_jpg_path: str,
    title: str = "",
    timestamps: Optional[List[Tuple[float, str]]] = None,
    include_edge_crops: bool = True,
) -> str:
    """Build a 'What Right Looks Like' 3-Point + Periphery-Edge QC Contact Sheet.

    Row 1: 3 full frames (Start/Solo, Mid/Peak, Tail/Reply)
    Row 2 (optional): Zoomed Left-Edge (180px), Center-Faces, Right-Edge (180px) crops from Mid frame
    so periphery leaks (like Mom/pot on far left!) and footwear/hair locks jump out immediately.
    """
    info = probe_video(video_path)
    dur = max(0.4, info["duration"] or (info["frames"] / 24.0))
    if not timestamps:
        timestamps = [
            (round(dur * 0.22, 2), f"START ({dur * 0.22:.2f}s)"),
            (round(dur * 0.52, 2), f"MID ({dur * 0.52:.2f}s)"),
            (round(dur * 0.84, 2), f"TAIL ({dur * 0.84:.2f}s)"),
        ]

    tw, th, hdr = 640, 360, 28
    rows = 2 if include_edge_crops else 1
    sheet = Image.new("RGB", (tw * 3, rows * (th + hdr)), (16, 18, 24))
    draw = ImageDraw.Draw(sheet)

    with tempfile.TemporaryDirectory(prefix="cb_qc_") as tmp:
        raw_imgs: List[Image.Image] = []
        for c, (t, lbl) in enumerate(timestamps[:3]):
            fp = os.path.join(tmp, f"p_{c}.png")
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-ss", f"{min(dur - 0.04, max(0.0, t)):.3f}",
                "-i", video_path, "-frames:v", "1", fp,
            ], check=True)
            im = Image.open(fp).convert("RGB")
            raw_imgs.append(im)
            sheet.paste(im.resize((tw, th), Image.Resampling.LANCZOS), (c * tw, hdr))
            draw.text((c * tw + 8, 6), f"{title} | {lbl}", fill=(255, 228, 125))

        if include_edge_crops and len(raw_imgs) >= 2:
            mid = raw_imgs[1]
            w, h = mid.size
            y_off = th + hdr
            # 1) Far-left periphery strip (0..260px zoomed cleanly!)
            left_crop = mid.crop((0, 0, min(w, int(w * 0.24)), h)).resize((tw, th), Image.Resampling.LANCZOS)
            # 2) Center faces & feet zoom
            ctr_crop = mid.crop((int(w * 0.18), int(h * 0.14), int(w * 0.82), int(h * 0.96))).resize((tw, th), Image.Resampling.LANCZOS)
            # 3) Far-right periphery strip
            right_crop = mid.crop((max(0, int(w * 0.76)), 0, w, h)).resize((tw, th), Image.Resampling.LANCZOS)

            for c, (crop_im, lbl) in enumerate([
                (left_crop, "PERIPHERY QC: Left Edge (24%)"),
                (ctr_crop, "CHARACTER & LIP-SYNC ZOOM: Center"),
                (right_crop, "PERIPHERY QC: Right Edge (24%)"),
            ]):
                sheet.paste(crop_im, (c * tw, y_off + hdr))
                draw.text((c * tw + 8, y_off + 6), lbl, fill=(140, 235, 255))

    Path(out_jpg_path).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_jpg_path, "JPEG", quality=90)
    return out_jpg_path


def apply_feathered_mask_fix(
    target_video_path: str,
    donor_video_path: str,
    out_video_path: str,
    start_frame: int,
    end_frame: int,
    cx_start: float,
    cy_start: float,
    cx_end: float,
    cy_end: float,
    rx: float,
    ry: float,
    blur: int = 16,
) -> Dict:
    """Zero-credit luminance-matched elliptical feathered composite from a pixel-aligned donor video.

    Fixes localized background defects (e.g. character hair/prop glitch) while leaving 100% of
    foreground lip-sync and framing untouched.
    """
    with tempfile.TemporaryDirectory(prefix="cb_mask_") as tmp:
        d_dst = os.path.join(tmp, "dst")
        d_src = os.path.join(tmp, "src")
        os.makedirs(d_dst)
        os.makedirs(d_src)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", target_video_path, os.path.join(d_dst, "f_%05d.png")], check=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", donor_video_path, "-vf", "scale=1920:1080", os.path.join(d_src, "f_%05d.png")], check=True)

        dst_files = sorted(os.listdir(d_dst))
        src_files = sorted(os.listdir(d_src))
        n = len(dst_files)
        f0 = max(0, start_frame)
        f1 = min(n - 1, end_frame)
        span = max(1, f1 - f0)

        for i in range(f0, f1 + 1):
            si = min(i, len(src_files) - 1)
            pd = os.path.join(d_dst, dst_files[i])
            ps = os.path.join(d_src, src_files[si])
            im_d = Image.open(pd).convert("RGB")
            im_s = Image.open(ps).convert("RGB")
            u = (i - f0) / float(span)
            cx = cx_start + (cx_end - cx_start) * u
            cy = cy_start + (cy_end - cy_start) * u

            box = (
                max(0, int(cx - rx - blur - 6)),
                max(0, int(cy - ry - blur - 6)),
                min(im_d.width, int(cx + rx + blur + 6)),
                min(im_d.height, int(cy + ry + blur + 6)),
            )
            dc = im_d.crop(box)
            sc = im_s.crop(box)
            sd = ImageStat.Stat(dc).mean
            ss = ImageStat.Stat(sc).mean
            gains = [max(0.88, min(1.12, sd[c] / max(1.0, ss[c]))) for c in range(3)]
            r, g, b = sc.split()
            sc_adj = Image.merge("RGB", (
                r.point(lambda v: min(255, int(v * gains[0]))),
                g.point(lambda v: min(255, int(v * gains[1]))),
                b.point(lambda v: min(255, int(v * gains[2]))),
            ))
            mask = Image.new("L", dc.size, 0)
            ImageDraw.Draw(mask).ellipse(
                (cx - box[0] - rx, cy - box[1] - ry, cx - box[0] + rx, cy - box[1] + ry), fill=255
            )
            mask = mask.filter(ImageFilter.GaussianBlur(blur))
            blended = Image.composite(sc_adj, dc, mask)
            im_d.paste(blended, (box[0], box[1]))
            im_d.save(pd)

        Path(out_video_path).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            "ffmpeg", "-y", "-v", "warning", "-framerate", "24",
            "-i", os.path.join(d_dst, "f_%05d.png"),
            "-c:v", "libx264", "-preset", "medium", "-crf", "16",
            "-pix_fmt", "yuv420p", "-r", "24", "-video_track_timescale", "12288",
            "-an", out_video_path,
        ], check=True)

    return probe_video(out_video_path)


def splice_clips_exact(
    clip_specs: List[Tuple[str, int]],
    out_video_path: str,
    audio_path: Optional[str] = None,
) -> Dict:
    """Conform every clip to exact 1920x1080, 24fps, tb=1/12288, exact frame count, and stitch cleanly."""
    inputs: List[str] = []
    fc_parts: List[str] = []
    labels: List[str] = []
    total_expected = 0

    for idx, (path, target_frames) in enumerate(clip_specs):
        inputs += ["-i", path]
        lbl = f"v{idx}"
        labels.append(f"[{lbl}]")
        total_expected += target_frames
        fc_parts.append(
            f"[{idx}:v]tpad=stop_mode=clone:stop_duration=0.4,fps=24,"
            f"trim=start_frame=0:end_frame={target_frames},setpts=PTS-STARTPTS,"
            f"scale=1920:1080,setsar=1[{lbl}]"
        )

    fc_parts.append(f"{''.join(labels)}concat=n={len(clip_specs)}:v=1:a=0[vout]")
    fc = ";".join(fc_parts)

    cmd = ["ffmpeg", "-y", "-v", "warning"] + inputs
    if audio_path:
        cmd += ["-i", audio_path]
        audio_idx = len(clip_specs)
        cmd += [
            "-filter_complex", fc, "-map", "[vout]", "-map", f"{audio_idx}:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "16",
            "-pix_fmt", "yuv420p", "-r", "24", "-video_track_timescale", "12288",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", "-shortest", out_video_path,
        ]
    else:
        cmd += [
            "-filter_complex", fc, "-map", "[vout]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "16",
            "-pix_fmt", "yuv420p", "-r", "24", "-video_track_timescale", "12288",
            "-an", out_video_path,
        ]

    Path(out_video_path).parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    info = probe_video(out_video_path)
    assert info["frames"] == total_expected, f"Expected {total_expected} frames, got {info['frames']}"
    assert info["time_base"] == "1/12288", f"Unexpected time_base {info['time_base']}"
    return info
