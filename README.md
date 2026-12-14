# ClayBridge Studio

A local production studio & CLI reinforcing the **Three.js → Blender → AI Video (HappyWan Prime)** workflow built during *We Been Nice*.

ClayBridge eliminates guesswork for both human directors and AI agents by enforcing **7 Production Gates**, an **8-Rule Pre-Flight Linter** that blocks broken cloud submissions before credits are spent, **deterministic prompt + `medias[]` compilation**, **3-Point + Left/Center/Right Periphery-Edge QC Contact Sheets**, and **0-credit surgical feathered mask-fix compositing**.

---

## Quick Start

### 1. Launch the Local Web Studio UI (`http://127.0.0.1:8787`)
```bash
cd /Users/macminim4/.gemini/antigravity/scratch/claybridge-studio
./start_studio.sh
```
Open **http://127.0.0.1:8787** in your browser. The verified **We Been Nice** project is pre-loaded automatically so you can browse real characters, canonical empty set plates, shots, 8-rule linter outputs, compiled Higgsfield prompts, and 3-point + edge-crop QC sheets right away.

### 2. CLI Commands (For Human & AI Agent Automation)
```bash
cd /Users/macminim4/.gemini/antigravity/scratch/claybridge-studio

# Run the 8-Rule Pre-Flight Linter (exits non-zero if ANY ERROR exists)
./.venv/bin/python -m claybridge.cli lint we_been_nice

# Compile & export verified Higgsfield generate_video_batch JSON (blocked if lint fails)
./.venv/bin/python -m claybridge.cli compile we_been_nice --out projects/we_been_nice/batch_export.json

# Generate a 24fps RMS/ZCR/syllable ground-truth envelope from isolated vocals
./.venv/bin/python -m claybridge.cli audio-truth --vocals /path/to/vocals.mp3 --envelope --out env.json

# Slice noise-gated vocal audio (or pure anullsrc digital silence) with verified RMS
./.venv/bin/python -m claybridge.cli audio-truth --out silent.mp3 --dur 4.0 --silent

# Verify whether a frame boundary is a true hard cut (diff >= 20)
./.venv/bin/python -m claybridge.cli detect-cuts /path/to/video.mp4 --frame 149

# Generate a 3-Point (Start/Mid/Tail) + 24% Left/Center/Right Edge-Crop QC sheet
./.venv/bin/python -m claybridge.cli qc-sheet /path/to/clip.mp4 --out clip_qc.jpg --title "Shot 23"

# Run a 0-credit luminance-matched feathered mask composite from a pixel-aligned donor
./.venv/bin/python -m claybridge.cli mask-fix --target bad.mp4 --donor good.mp4 --out fixed.mp4 \
  --f0 0 --f1 96 --cx0 1420 --cy0 380 --cx1 1420 --cy1 380 --rx 110 --ry 120 --blur 16

# Exact 1920x1080 24fps tb=1/12288 splice with +-0 frame assertion
./.venv/bin/python -m claybridge.cli splice clip1.mp4:72 clip2.mp4:96 --audio master.mp3 --out final.mp4
```

## The 8 Hard Pre-Flight Linter Rules
1. `RULE_NO_UNPROMPTED_SPEAKERS` — Every shot must declare `is_silent_shot=True` OR explicit `speaker_timeline` turns with `"STRICTLY CLOSED"` non-speaker guards.
2. `RULE_DIRECTIONAL_CHAR_REFS` — Back-facing characters never receive `front_ref_id` (eliminates character cloning) and warn if `back_ref_id` is missing.
3. `RULE_INVARIANTS_INJECTED` — Every shot binds at least one locked Canonical Empty Set Plate (`plate_ref_id`) and injects all character invariants (hair/baldness, footwear, eyewear).
4. `RULE_PROP_STATE_CONTINUITY` — Blocks props used before `reveal_sec` and temporary states (like makeup) leaked past `end_sec`.
5. `RULE_DURATION_SOLO_CAP` — Blocks solo lip-sync shots longer than `max_solo_shot_sec` (`6.0s`) unless explicitly flagged `is_continuous_camera_move=True`, and flags `< 2.0s` clips for padding.
6. `RULE_AUDIO_SILENCE_VERIFY` — Blocks silent shots or muted tails whose measured RMS is `>= 0.0001`.
7. `RULE_HARD_CUT_BOUNDARY` — Blocks mid-zoom/pan splices (`cut_diff < 20.0`).
8. `RULE_ZERO_TEXT_IN_AI` — Guarantees `"Zero captions, zero subtitles, zero watermarks"` is present on every AI render prompt.

## Running Tests
```bash
cd /Users/macminim4/.gemini/antigravity/scratch/claybridge-studio
./.venv/bin/pytest -v
```
