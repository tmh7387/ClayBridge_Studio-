from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from PIL import Image
import pytest
from fastapi.testclient import TestClient

from claybridge.audio_engine import measure_audio_rms, slice_shot_audio
from claybridge.compiler import compile_shot
from claybridge.importer import build_we_been_nice_project, save_project
from claybridge.linter import lint_project
from claybridge.media_engine import build_three_point_qc_sheet, detect_hard_cut_near
from claybridge.schemas import ShotSpec, SpeakerTurn, VisibleCharacter
from claybridge.server import PROJECTS_ROOT, app

DOLLHOUSE = Path("/Users/macminim4/.gemini/antigravity/scratch/dollhouse")


def test_we_been_nice_baseline_passes_all_8_rules():
    proj = build_we_been_nice_project()
    rep = lint_project(proj)
    assert rep.passed is True, f"Unexpected errors: {[i for i in rep.issues if i.severity == 'ERROR']}"
    assert rep.error_count == 0
    assert rep.total_shots == len(proj.shots)
    # p13_s46_silence is 46 frames = 1.917s (< 2.0s) so it should emit a helpful padding WARNING
    warn_ids = {(i.rule_id, i.shot_id) for i in rep.issues if i.severity == "WARNING"}
    assert ("RULE_DURATION_SOLO_CAP", "p13_s46_silence") in warn_ids


def test_rule1_blocks_unprompted_speakers():
    proj = build_we_been_nice_project()
    bad = deepcopy(proj.shots[1])
    bad.id = "bad_no_speakers"
    bad.is_silent_shot = False
    bad.speaker_timeline = []
    proj.shots = [bad]
    rep = lint_project(proj)
    assert rep.passed is False
    assert any(i.rule_id == "RULE_NO_UNPROMPTED_SPEAKERS" and i.severity == "ERROR" for i in rep.issues)


def test_rule2_directional_back_ref_never_attaches_front_ref():
    proj = build_we_been_nice_project()
    # p03_s23_dishes has Dad facing='back'
    shot = next(s for s in proj.shots if s.id == "p03_s23_dishes")
    payload = compile_shot(proj, shot)
    attached = {m["value"] for m in payload.medias if m["role"] == "image_references"}
    dad = proj.characters["dad"]
    assert dad.front_ref_id not in attached, "Back-facing Dad MUST NEVER receive front_ref_id!"
    assert dad.back_ref_id in attached, "Back-facing Dad should receive back_ref_id!"

    # Now remove Dad's back_ref_id -> linter should emit WARNING (not silent failure)
    proj.characters["dad"].back_ref_id = None
    rep = lint_project(proj, shot_ids=["p03_s23_dishes"])
    assert any(i.rule_id == "RULE_DIRECTIONAL_CHAR_REFS" and i.severity == "WARNING" for i in rep.issues)

    # Remove Matthew's front_ref_id -> linter MUST emit ERROR
    proj.characters["matthew"].front_ref_id = None
    rep2 = lint_project(proj, shot_ids=["p03_s23_dishes"])
    assert rep2.passed is False
    assert any(i.rule_id == "RULE_DIRECTIONAL_CHAR_REFS" and i.severity == "ERROR" for i in rep2.issues)


def test_rule3_invariants_and_empty_room_plate_required():
    proj = build_we_been_nice_project()
    # Verify Matthew's sneaker invariant and Dad's bald invariant are compiled into prompt
    shot = next(s for s in proj.shots if s.id == "p03_s23_dishes")
    payload = compile_shot(proj, shot)
    assert "bright yellow-gold clay sneakers" in payload.prompt
    assert "completely smooth BALD head" in payload.prompt

    # Missing room_ids MUST fail RULE_INVARIANTS_INJECTED
    shot.room_ids = []
    rep = lint_project(proj, shot_ids=["p03_s23_dishes"])
    assert rep.passed is False
    assert any(i.rule_id == "RULE_INVARIANTS_INJECTED" and i.severity == "ERROR" for i in rep.issues)


def test_rule4_blocks_premature_prop_and_leaked_makeup_temp_state():
    proj = build_we_been_nice_project()
    # 1) Premature prop: sofa_shoes (reveal 76.0s) injected at frame 1200..1303 (50-54s)
    s_early = deepcopy(next(s for s in proj.shots if s.id == "e12_s17_chorus1_open"))
    s_early.active_prop_ids.append("sofa_shoes")
    # 2) Leaked makeup temp_state on Joseph after 85.2s (e.g. shot p08 at 85.1-87.3s -> let's test at Chorus 2 107.7s)
    s_leak = deepcopy(next(s for s in proj.shots if s.id == "e4_s36_37_chorus2"))
    for vc in s_leak.visible_chars:
        if vc.char_id == "joseph":
            vc.temp_state = "makeup"
    proj.shots = [s_early, s_leak]
    rep = lint_project(proj)
    assert rep.passed is False
    r4 = [i for i in rep.issues if i.rule_id == "RULE_PROP_STATE_CONTINUITY" and i.severity == "ERROR"]
    assert len(r4) >= 2


def test_rule5_blocks_long_solo_shot_over_6s():
    proj = build_we_been_nice_project()
    long_solo = ShotSpec(
        id="bad_long_solo",
        label="Too-long 9s solo handoff",
        f0=1763,
        f1=1763 + 216,  # 9.04s > 6.0s cap
        room_ids=["living"],
        visible_chars=[
            VisibleCharacter(char_id="matthew", facing="front"),
            VisibleCharacter(char_id="jessica", facing="front"),
        ],
        speaker_timeline=[
            SpeakerTurn(rel_start=0.0, rel_end=4.0, speakers=["matthew"], lyric="Line 1", mode="solo"),
            SpeakerTurn(rel_start=4.5, rel_end=8.5, speakers=["jessica"], lyric="Line 2", mode="solo"),
        ],
        is_continuous_camera_move=False,
    )
    proj.shots = [long_solo]
    rep = lint_project(proj)
    assert rep.passed is False
    assert any(i.rule_id == "RULE_DURATION_SOLO_CAP" and i.severity == "ERROR" for i in rep.issues)


def test_rule6_blocks_nonzero_audio_rms_on_silent_shot():
    proj = build_we_been_nice_project()
    s = deepcopy(next(x for x in proj.shots if x.id == "p02_s22_pre_dishes"))
    s.audio_rms_measured = 0.045  # Leaked music/bleed!
    proj.shots = [s]
    rep = lint_project(proj)
    assert rep.passed is False
    assert any(i.rule_id == "RULE_AUDIO_SILENCE_VERIFY" and i.severity == "ERROR" for i in rep.issues)


def test_rule7_blocks_mid_zoom_splice_below_cut_threshold():
    proj = build_we_been_nice_project()
    s = deepcopy(next(x for x in proj.shots if x.id == "p03_s23_dishes"))
    s.cut_diff_start = 4.2  # Mid-zoom! Not a hard cut!
    proj.shots = [s]
    rep = lint_project(proj)
    assert rep.passed is False
    assert any(i.rule_id == "RULE_HARD_CUT_BOUNDARY" and i.severity == "ERROR" for i in rep.issues)


def test_rule8_compiler_injects_zero_text_and_strictly_closed_guards():
    proj = build_we_been_nice_project()
    s = next(x for x in proj.shots if x.id == "p09_s29_ok_thatwasus")
    payload = compile_shot(proj, s)
    assert "STRICTLY CLOSED" in payload.prompt
    assert "Zero captions, zero subtitles, zero watermarks" in payload.prompt
    assert "ONLY Joseph speak/sing" in payload.prompt


def test_real_media_audio_rms_cut_detect_and_qc_sheet(tmp_path: Path):
    silent_mp3 = DOLLHOUSE / "happywan_v3_locked" / "lipsync_patches" / "p02_s22_pre_dishes_audio.mp3"
    vocal_mp3 = DOLLHOUSE / "happywan_v3_locked" / "lipsync_patches" / "p03_s23_dishes_audio.mp3"
    if silent_mp3.exists() and vocal_mp3.exists():
        assert measure_audio_rms(str(silent_mp3)) < 1e-5
        assert measure_audio_rms(str(vocal_mp3)) > 0.02

    # Also test generating digital silence via slice_shot_audio
    gen_sil = tmp_path / "test_silence.mp3"
    rms, tail_rms = slice_shot_audio("", str(gen_sil), 0.0, 2.0, is_silent=True)
    assert rms < 1e-5
    assert tail_rms == 0.0

    # Real hard-cut detection on Chorus 2 master
    c2_clean = DOLLHOUSE / "happywan_v3_locked" / "v3_11_chorus2_MASTER_1080p_clean.mp4"
    if c2_clean.exists():
        bf, diff = detect_hard_cut_near(str(c2_clean), 149, radius=6)
        assert abs(bf - 149) <= 2
        assert diff > 30.0

    # Real 3-Point + Left/Center/Right Periphery-Edge QC Sheet generation
    sample_clip = DOLLHOUSE / "happywan_v3_locked" / "err4_fixes" / "e12_s17_hw_raw.mp4"
    if sample_clip.exists():
        out_jpg = tmp_path / "e12_s17_qc_3pt.jpg"
        build_three_point_qc_sheet(str(sample_clip), str(out_jpg), title="e12_s17_chorus1_open")
        assert out_jpg.exists()
        with Image.open(out_jpg) as im:
            assert im.size == (1920, 776)


def test_fastapi_server_endpoints_and_media_security():
    with TestClient(app) as client:
        # 1) HTML SPA root
        r_idx = client.get("/")
        assert r_idx.status_code == 200
        assert "ClayBridge Studio" in r_idx.text

        # 2) Seed project present
        r_list = client.get("/api/projects")
        assert r_list.status_code == 200
        pids = [p["project_id"] for p in r_list.json()]
        assert "we_been_nice" in pids

        # 3) Lint endpoint passes and unlocks Higgsfield batch JSON
        r_lint = client.post("/api/projects/we_been_nice/lint", json={})
        assert r_lint.status_code == 200
        body = r_lint.json()
        assert body["report"]["passed"] is True
        assert body["higgsfield_batch"] is not None
        assert len(body["higgsfield_batch"]["arguments"]["jobs"]) == body["report"]["total_shots"]

        # 4) Live 3-point + periphery-edge QC sheet generation on real clip
        r_qc = client.post("/api/projects/we_been_nice/shots/e12_s17_chorus1_open/qc-sheet")
        assert r_qc.status_code == 200
        qc_path = Path(r_qc.json()["qc_sheet_path"])
        assert qc_path.exists()

        # 5) Media endpoint serves valid local image and BLOCKS path traversal
        r_img = client.get("/api/media", params={"path": str(qc_path)})
        assert r_img.status_code == 200
        assert r_img.headers["content-type"].startswith("image/")

        r_bad = client.get("/api/media", params={"path": "/etc/passwd"})
        assert r_bad.status_code == 403

        # 6) New project creation + cleanup
        r_new = client.post("/api/projects", json={"project_id": "pytest_tmp_proj", "title": "Pytest Temp"})
        assert r_new.status_code == 200
        tmp_dir = PROJECTS_ROOT / "pytest_tmp_proj"
        if (tmp_dir / "project.json").exists():
            (tmp_dir / "project.json").unlink()
            tmp_dir.rmdir()
