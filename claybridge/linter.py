from __future__ import annotations

from typing import List
from .compiler import compile_shot
from .schemas import CompiledShotPayload, LintIssue, LintReport, ProjectConfig, ShotSpec


def lint_project(project: ProjectConfig, shot_ids: List[str] | None = None) -> LintReport:
    """Run all 8 hard pre-flight lint rules across the project (or a subset of shots).

    Blocks cloud batch submission whenever error_count > 0.
    """
    issues: List[LintIssue] = []
    compiled: List[CompiledShotPayload] = []

    target_shots = [s for s in project.shots if not shot_ids or s.id in shot_ids]

    for shot in target_shots:
        payload = compile_shot(project, shot)
        compiled.append(payload)
        t0 = shot.f0 / float(project.fps)
        t1 = (shot.f1 + 1) / float(project.fps)
        dur = shot.duration_sec

        # ------------------------------------------------------------------
        # RULE 1: RULE_NO_UNPROMPTED_SPEAKERS
        # ------------------------------------------------------------------
        if not shot.is_silent_shot and not shot.speaker_timeline:
            issues.append(LintIssue(
                rule_id="RULE_NO_UNPROMPTED_SPEAKERS",
                severity="ERROR",
                shot_id=shot.id,
                message=f"Shot '{shot.id}' has neither is_silent_shot=True nor any speaker_timeline turns.",
                fix_hint="Explicitly mark is_silent_shot=True or add SpeakerTurn entries naming exact active speakers.",
            ))
        else:
            # Verify prompt actually includes CLOSED-LIP guard whenever any solo or silent turn exists
            has_solo_or_silent = shot.is_silent_shot or any(
                (t.mode in ("solo", "silent") or len(t.speakers) < len(shot.visible_chars))
                for t in shot.speaker_timeline
            )
            if has_solo_or_silent and "STRICTLY CLOSED" not in payload.prompt:
                issues.append(LintIssue(
                    rule_id="RULE_NO_UNPROMPTED_SPEAKERS",
                    severity="ERROR",
                    shot_id=shot.id,
                    message=f"Shot '{shot.id}' contains solo/silent beats but compiled prompt lacks 'STRICTLY CLOSED' guard.",
                    fix_hint="Verify visible_chars includes all non-speaking characters so closed-lip guards are generated.",
                ))

        # ------------------------------------------------------------------
        # RULE 2: RULE_DIRECTIONAL_CHAR_REFS
        # ------------------------------------------------------------------
        for vc in shot.visible_chars:
            ch = project.characters.get(vc.char_id)
            if not ch:
                issues.append(LintIssue(
                    rule_id="RULE_DIRECTIONAL_CHAR_REFS",
                    severity="ERROR",
                    shot_id=shot.id,
                    message=f"Unknown character '{vc.char_id}' in shot '{shot.id}'.",
                    fix_hint="Register character in Asset Vault before referencing in Shot Graph.",
                ))
                continue
            if vc.facing == "back":
                if not ch.back_ref_id:
                    issues.append(LintIssue(
                        rule_id="RULE_DIRECTIONAL_CHAR_REFS",
                        severity="WARNING",
                        shot_id=shot.id,
                        message=(
                            f"Character '{ch.name}' faces AWAY in shot '{shot.id}' with no back_ref_id "
                            f"(front_ref_id safely omitted to avoid cloning, but hair/clothing drift may occur)."
                        ),
                        fix_hint=f"Crop and upload a clean back-view reference for '{ch.name}' into Asset Vault -> back_ref_id.",
                    ))
                # Ensure front_ref_id was NEVER attached for a back-facing char
                attached_ids = {m["value"] for m in payload.medias if m["role"] == "image_references"}
                if ch.front_ref_id and ch.front_ref_id in attached_ids:
                    issues.append(LintIssue(
                        rule_id="RULE_DIRECTIONAL_CHAR_REFS",
                        severity="ERROR",
                        shot_id=shot.id,
                        message=f"Front-view ref for '{ch.name}' attached on back-facing shot '{shot.id}' (cloning risk!).",
                        fix_hint="Use back_ref_id instead of front_ref_id for back-facing characters.",
                    ))
            else:
                if vc.temp_state and vc.temp_state not in ch.temp_state_refs:
                    issues.append(LintIssue(
                        rule_id="RULE_DIRECTIONAL_CHAR_REFS",
                        severity="ERROR",
                        shot_id=shot.id,
                        message=f"Temp state '{vc.temp_state}' missing from character '{ch.name}' temp_state_refs.",
                        fix_hint=f"Upload reference image for '{ch.name}:{vc.temp_state}' in Asset Vault.",
                    ))
                elif not vc.temp_state and not ch.front_ref_id:
                    issues.append(LintIssue(
                        rule_id="RULE_DIRECTIONAL_CHAR_REFS",
                        severity="ERROR",
                        shot_id=shot.id,
                        message=f"Character '{ch.name}' has no front_ref_id in Asset Vault.",
                        fix_hint=f"Upload front character sheet for '{ch.name}'.",
                    ))

        # ------------------------------------------------------------------
        # RULE 3: RULE_INVARIANTS_INJECTED
        # ------------------------------------------------------------------
        if not shot.room_ids:
            issues.append(LintIssue(
                rule_id="RULE_INVARIANTS_INJECTED",
                severity="ERROR",
                shot_id=shot.id,
                message=f"Shot '{shot.id}' has no Canonical Empty Set Plate assigned in room_ids.",
                fix_hint="Attach at least one Canonical Empty Set Plate (e.g. 'living', 'kitchen') to prevent room drift.",
            ))
        for rid in shot.room_ids:
            room = project.sets.get(rid)
            if not room:
                issues.append(LintIssue(
                    rule_id="RULE_INVARIANTS_INJECTED",
                    severity="ERROR",
                    shot_id=shot.id,
                    message=f"Shot '{shot.id}' references unregistered set '{rid}'.",
                    fix_hint="Create the Canonical Empty Set Plate in Asset Vault first.",
                ))
            elif not room.plate_ref_id:
                issues.append(LintIssue(
                    rule_id="RULE_INVARIANTS_INJECTED",
                    severity="ERROR",
                    shot_id=shot.id,
                    message=f"Set '{room.name}' is missing its confirmed cloud plate_ref_id.",
                    fix_hint="Upload the character-free Canonical Empty Set Plate and store its UUID.",
                ))
        for vc in shot.visible_chars:
            ch = project.characters.get(vc.char_id)
            if ch:
                for inv in ch.invariants:
                    if inv not in payload.prompt:
                        issues.append(LintIssue(
                            rule_id="RULE_INVARIANTS_INJECTED",
                            severity="ERROR",
                            shot_id=shot.id,
                            message=f"Character invariant '{inv}' missing from compiled prompt on '{shot.id}'.",
                            fix_hint="Check compiler template.",
                        ))

        # ------------------------------------------------------------------
        # RULE 4: RULE_PROP_STATE_CONTINUITY
        # ------------------------------------------------------------------
        for pid in shot.active_prop_ids:
            prop = project.props.get(pid)
            if not prop:
                issues.append(LintIssue(
                    rule_id="RULE_PROP_STATE_CONTINUITY",
                    severity="ERROR",
                    shot_id=shot.id,
                    message=f"Shot '{shot.id}' references unknown prop '{pid}'.",
                    fix_hint="Register prop in project.props.",
                ))
                continue
            if t1 < prop.reveal_sec - 0.1:
                issues.append(LintIssue(
                    rule_id="RULE_PROP_STATE_CONTINUITY",
                    severity="ERROR",
                    shot_id=shot.id,
                    message=f"Prop '{prop.name}' is active in '{shot.id}' ({t0:.1f}-{t1:.1f}s) BEFORE its reveal_sec ({prop.reveal_sec:.1f}s)!",
                    fix_hint=f"Remove '{pid}' from active_prop_ids on shot '{shot.id}'.",
                ))
            if prop.end_sec is not None and t0 > prop.end_sec + 0.1:
                issues.append(LintIssue(
                    rule_id="RULE_PROP_STATE_CONTINUITY",
                    severity="ERROR",
                    shot_id=shot.id,
                    message=f"Temporary prop '{prop.name}' is still active in '{shot.id}' AFTER its end_sec ({prop.end_sec:.1f}s)!",
                    fix_hint=f"Remove '{pid}' (and any matching temp_state) from shot '{shot.id}'.",
                ))
        # Also verify no temp_state leaks outside its prop window
        for vc in shot.visible_chars:
            if vc.temp_state:
                matching = [
                    p for p in project.props.values()
                    if p.character_temp_state and p.character_temp_state.get(vc.char_id) == vc.temp_state
                ]
                for mp in matching:
                    if mp.end_sec is not None and t0 > mp.end_sec + 0.1:
                        issues.append(LintIssue(
                            rule_id="RULE_PROP_STATE_CONTINUITY",
                            severity="ERROR",
                            shot_id=shot.id,
                            message=f"Temp state '{vc.temp_state}' on '{vc.char_id}' leaked past {mp.end_sec:.1f}s into shot '{shot.id}'!",
                            fix_hint="Clear temp_state back to None so clean character reference is used.",
                        ))

        # ------------------------------------------------------------------
        # RULE 5: RULE_DURATION_SOLO_CAP
        # ------------------------------------------------------------------
        has_solo_handoff = any(t.mode == "solo" for t in shot.speaker_timeline)
        if has_solo_handoff and dur > project.max_solo_shot_sec and not shot.is_continuous_camera_move:
            issues.append(LintIssue(
                rule_id="RULE_DURATION_SOLO_CAP",
                severity="ERROR",
                shot_id=shot.id,
                message=(
                    f"Shot '{shot.id}' contains solo speaker handoffs and is {dur:.2f}s "
                    f"(exceeds {project.max_solo_shot_sec:.1f}s cap — HappyWan drops solo lock on long multi-switch clips!)."
                ),
                fix_hint="Split into shorter 2-5s hard-cut shots (or mark is_continuous_camera_move=True if un-splittable zoom).",
            ))
        if dur < 2.0:
            issues.append(LintIssue(
                rule_id="RULE_DURATION_SOLO_CAP",
                severity="WARNING",
                shot_id=shot.id,
                message=f"Shot '{shot.id}' is {dur:.2f}s (< 2.0s HappyWan minimum); compiler flagged padded_for_min_2s=True.",
                fix_hint="Pad 2-4 cloned frames on source MP4 before upload and trim back to exact frame_count during splice.",
            ))

        # ------------------------------------------------------------------
        # RULE 6: RULE_AUDIO_SILENCE_VERIFY
        # ------------------------------------------------------------------
        if shot.is_silent_shot and shot.audio_rms_measured is not None and shot.audio_rms_measured >= 1e-4:
            issues.append(LintIssue(
                rule_id="RULE_AUDIO_SILENCE_VERIFY",
                severity="ERROR",
                shot_id=shot.id,
                message=(
                    f"Silent shot '{shot.id}' audio_rms_measured={shot.audio_rms_measured:.5f} != 0.00000 "
                    f"(non-zero audio will trigger false mouth movement!)."
                ),
                fix_hint="Run 'claybridge audio-truth' to regenerate shot audio with anullsrc digital silence.",
            ))
        if shot.tail_mute_after_sec is not None and shot.tail_rms_measured is not None and shot.tail_rms_measured >= 1e-4:
            issues.append(LintIssue(
                rule_id="RULE_AUDIO_SILENCE_VERIFY",
                severity="ERROR",
                shot_id=shot.id,
                message=f"Shot '{shot.id}' muted tail after {shot.tail_mute_after_sec:.2f}s has RMS={shot.tail_rms_measured:.5f} (not silent!).",
                fix_hint="Re-slice shot audio with hard volume=0 mute filter after tail_mute_after_sec.",
            ))

        # ------------------------------------------------------------------
        # RULE 7: RULE_HARD_CUT_BOUNDARY
        # ------------------------------------------------------------------
        if not shot.is_continuous_camera_move:
            if shot.cut_diff_start is not None and shot.f0 > 0 and shot.cut_diff_start < project.min_hard_cut_diff:
                issues.append(LintIssue(
                    rule_id="RULE_HARD_CUT_BOUNDARY",
                    severity="ERROR",
                    shot_id=shot.id,
                    message=(
                        f"Start boundary of '{shot.id}' (f={shot.f0}) has pixel diff={shot.cut_diff_start:.1f} "
                        f"< {project.min_hard_cut_diff:.1f} — mid-zoom/pan splice will create a visible seam!"
                    ),
                    fix_hint="Move f0 to a verified hard cut or re-render the full continuous camera move.",
                ))
            if shot.cut_diff_end is not None and shot.f1 < project.total_frames - 2 and shot.cut_diff_end < project.min_hard_cut_diff:
                issues.append(LintIssue(
                    rule_id="RULE_HARD_CUT_BOUNDARY",
                    severity="ERROR",
                    shot_id=shot.id,
                    message=(
                        f"End boundary of '{shot.id}' (f={shot.f1}) has pixel diff={shot.cut_diff_end:.1f} "
                        f"< {project.min_hard_cut_diff:.1f} — mid-zoom/pan splice will create a visible seam!"
                    ),
                    fix_hint="Move f1 to a verified hard cut or re-render the full continuous camera move.",
                ))

        # ------------------------------------------------------------------
        # RULE 8: RULE_ZERO_TEXT_IN_AI
        # ------------------------------------------------------------------
        if "zero captions" not in payload.prompt.lower() or "zero watermarks" not in payload.prompt.lower():
            issues.append(LintIssue(
                rule_id="RULE_ZERO_TEXT_IN_AI",
                severity="ERROR",
                shot_id=shot.id,
                message=f"Shot '{shot.id}' compiled prompt is missing the zero-captions/zero-watermarks guard.",
                fix_hint="Ensure compiler appends zero-text suffix.",
            ))

    err_cnt = sum(1 for i in issues if i.severity == "ERROR")
    warn_cnt = sum(1 for i in issues if i.severity == "WARNING")
    tot_dur = round(sum(c.duration_sec for c in compiled), 2)
    tot_cr = round(sum(c.estimated_credits for c in compiled), 1)

    return LintReport(
        project_id=project.project_id,
        passed=(err_cnt == 0),
        error_count=err_cnt,
        warning_count=warn_cnt,
        total_shots=len(target_shots),
        total_duration_sec=tot_dur,
        estimated_total_credits=tot_cr,
        issues=issues,
        compiled_payloads=compiled,
    )
