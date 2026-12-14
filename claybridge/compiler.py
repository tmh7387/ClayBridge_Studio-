from __future__ import annotations

from typing import Dict, List
from .schemas import CompiledShotPayload, ProjectConfig, ShotSpec


def compile_shot(project: ProjectConfig, shot: ShotSpec) -> CompiledShotPayload:
    """Deterministically compile a HappyWan Prime video_edit request from structured project data.

    Eliminates freehand prompt drift by auto-injecting:
    - Locked empty room plate invariants & periphery edge negatives
    - Direction-aware character references (front vs back vs temp_state)
    - Immutable character invariants (hair/baldness, footwear, eyewear)
    - Explicit active-speaker AND closed-lip non-speaker clauses (or strict silence)
    - Halo gating and zero-text guard
    """
    medias: List[Dict[str, str]] = []
    seen_img_ids = set()

    # 1) Driving video + isolated vocal / silence audio
    medias.append({
        "role": "video_references",
        "value": shot.cloud_video_ref_id or f"<UPLOAD_REQUIRED:{shot.id}_clean.mp4>",
    })
    medias.append({
        "role": "audio_references",
        "value": shot.cloud_audio_ref_id or f"<UPLOAD_REQUIRED:{shot.id}_audio.mp3>",
    })

    # 2) Locked Canonical Empty Room Plates
    room_clauses: List[str] = []
    edge_clauses: List[str] = []
    for rid in shot.room_ids:
        room = project.sets.get(rid)
        if not room:
            continue
        if room.plate_ref_id and room.plate_ref_id not in seen_img_ids:
            medias.append({"role": "image_references", "value": room.plate_ref_id})
            seen_img_ids.add(room.plate_ref_id)
        inv = "; ".join(room.invariants)
        if inv:
            room_clauses.append(f"{room.name} ({inv})")
        else:
            room_clauses.append(room.name)
        if room.edge_negatives:
            edge_clauses.extend(room.edge_negatives)

    # 3) Active props + prop reference IDs
    prop_clauses: List[str] = []
    for pid in shot.active_prop_ids:
        prop = project.props.get(pid)
        if not prop:
            continue
        prop_clauses.append(prop.description)
        if prop.ref_id and prop.ref_id not in seen_img_ids:
            medias.append({"role": "image_references", "value": prop.ref_id})
            seen_img_ids.add(prop.ref_id)

    # 4) Visible characters — direction-aware reference selection + invariant injection!
    char_clauses: List[str] = []
    visible_names: Dict[str, str] = {}
    for vc in shot.visible_chars:
        ch = project.characters.get(vc.char_id)
        if not ch:
            continue
        visible_names[vc.char_id] = ch.name
        chosen_ref = None
        if vc.temp_state and vc.temp_state in ch.temp_state_refs:
            chosen_ref = ch.temp_state_refs[vc.temp_state]
        elif vc.facing == "back":
            # NEVER attach front_ref_id for a back-facing character (prevents cloning!)
            chosen_ref = ch.back_ref_id
        else:
            chosen_ref = ch.front_ref_id

        if chosen_ref and chosen_ref not in seen_img_ids:
            medias.append({"role": "image_references", "value": chosen_ref})
            seen_img_ids.add(chosen_ref)

        inv_txt = ", ".join(ch.invariants)
        facing_txt = "facing AWAY from the camera" if vc.facing == "back" else ""
        parts = [f"{ch.name} ({ch.description}"]
        if inv_txt:
            parts[-1] += f"; MUST preserve: {inv_txt}"
        parts[-1] += ")"
        if facing_txt:
            parts.append(facing_txt)
        if vc.temp_state:
            parts.append(f"[active state: {vc.temp_state}]")
        if vc.action_note:
            parts.append(vc.action_note)
        char_clauses.append(" ".join(parts))

    # 5) Explicit lip-sync / silence directive
    lip_clauses: List[str] = []
    all_vis_ids = [vc.char_id for vc in shot.visible_chars]
    if shot.is_silent_shot or (shot.speaker_timeline and all(len(t.speakers) == 0 for t in shot.speaker_timeline)):
        who = ", ".join(visible_names.values()) or "ALL visible characters"
        lip_clauses.append(
            f"STRICT SILENCE RULE: This entire {shot.duration_sec:.2f}s clip is SILENT with ZERO spoken dialogue. "
            f"{who} ALL KEEP THEIR LIPS STRICTLY CLOSED in quiet expressions/smiles for the ENTIRE clip — "
            f"NOBODY opens their mouth, speaks, or sings at any moment!"
        )
    elif shot.speaker_timeline:
        turn_lines = []
        for turn in shot.speaker_timeline:
            if not turn.speakers:
                turn_lines.append(
                    f"From {turn.rel_start:.2f}-{turn.rel_end:.2f}s (SILENT PAUSE): ALL visible characters keep their lips STRICTLY CLOSED."
                )
            else:
                spk_names = ", ".join(visible_names.get(s, s) for s in turn.speakers)
                silent_ids = [cid for cid in all_vis_ids if cid not in turn.speakers]
                silent_names = ", ".join(visible_names.get(s, s) for s in silent_ids)
                lyr = f" ('{turn.lyric}')" if turn.lyric else ""
                if silent_names:
                    turn_lines.append(
                        f"From {turn.rel_start:.2f}-{turn.rel_end:.2f}s: ONLY {spk_names} speak/sing{lyr} "
                        f"with expressive clay mouth shapes synced to the vocal audio and input video, "
                        f"while {silent_names} keep their lips STRICTLY CLOSED listening quietly."
                    )
                else:
                    turn_lines.append(
                        f"From {turn.rel_start:.2f}-{turn.rel_end:.2f}s: {spk_names} sing joyfully together{lyr} "
                        f"synced to the vocal audio and input video."
                    )
        lip_clauses.append("STRICT LIP-SYNC DIRECTION: " + " ".join(turn_lines))

    # 6) Assemble final deterministic prompt
    sections = [project.style_bible]
    if room_clauses:
        sections.append("LOCKED SET ARCHITECTURE: " + " | ".join(room_clauses) + ".")
    if prop_clauses:
        sections.append("ACTIVE PROPS: " + " ".join(prop_clauses))
    if char_clauses:
        sections.append("CHARACTER LOCK & BLOCKING: " + " ".join(char_clauses))
    if shot.action_summary:
        sections.append(f"SHOT ACTION: {shot.action_summary}")
    if shot.extra_edge_rule:
        sections.append(f"PERIPHERY EDGE RULE: {shot.extra_edge_rule}")
    elif edge_clauses:
        sections.append("PERIPHERY EDGE GUARD: " + "; ".join(edge_clauses) + ".")
    if lip_clauses:
        sections.extend(lip_clauses)

    halo_txt = (
        "Bright glowing warm golden angel halos float cleanly above the four kids' heads."
        if shot.halos_enabled
        else "Strictly ZERO angel halos."
    )
    sections.append(f"{halo_txt} Strict preservation of camera motion and cuts from the input video. Zero captions, zero subtitles, zero watermarks.")

    dur = shot.duration_sec
    padded = dur < 2.0
    billable_sec = max(2.0, dur)
    est_credits = round(billable_sec * project.credit_rate_per_sec, 1)

    return CompiledShotPayload(
        shot_id=shot.id,
        duration_sec=round(dur, 3),
        padded_for_min_2s=padded,
        estimated_credits=est_credits,
        prompt=" ".join(s.strip() for s in sections if s and s.strip()),
        medias=medias,
    )
