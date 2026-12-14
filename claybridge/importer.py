from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, List
from .schemas import (
    CharacterAsset,
    ProjectConfig,
    PropRule,
    SetPlateAsset,
    ShotQCResult,
    ShotSpec,
    SpeakerTurn,
    VisibleCharacter,
)


def build_we_been_nice_project(dollhouse_dir: str = "/Users/macminim4/.gemini/antigravity/scratch/dollhouse") -> ProjectConfig:
    """Import our completed, verified 'We Been Nice' production into a canonical ClayBridge ProjectConfig."""
    base = Path(dollhouse_dir)
    kit_dir = base / "happywan_v2_masters" / "locked_house_kit"
    patch_dir = base / "happywan_v3_locked" / "lipsync_patches"

    characters = {
        "matthew": CharacterAsset(
            id="matthew",
            name="Matthew",
            description="oldest boy in red-and-black buffalo plaid flannel, blue jeans, Santa hat",
            front_ref_id="d88dca3f-9fd5-4c81-8d05-01a4c405cbcb",
            local_sheet_path=str(base / "sheets_sliced" / "06_older_boy_front.png"),
            invariants=["bright yellow-gold clay sneakers with white rubber soles (NEVER barefoot)", "consistent warm brown clay skin tone"],
        ),
        "jessica": CharacterAsset(
            id="jessica",
            name="Jessica",
            description="girl in mint holiday dress with red reindeer antlers and twin braids",
            front_ref_id="afac81db-bde6-41cb-8042-aef6425f9a01",
            local_sheet_path=str(base / "sheets_sliced" / "02_girl_front.png"),
            invariants=["natural white upper teeth visible when singing", "brown sneakers with striped socks"],
        ),
        "maxwell": CharacterAsset(
            id="maxwell",
            name="Maxwell",
            description="middle boy in red-and-white gingham shirt, red pants, Santa hat",
            front_ref_id="9af40bb9-6107-45d6-888f-7e17bd1d0560",
            local_sheet_path=str(base / "sheets_sliced" / "05_middle_boy_front.png"),
            invariants=["red-and-white sneakers"],
        ),
        "joseph": CharacterAsset(
            id="joseph",
            name="Joseph",
            description="toddler boy with curly dark hair in red overalls over green plaid shirt, Santa hat",
            front_ref_id="9437b530-00b2-4173-8d77-b885b515f690",
            local_sheet_path=str(base / "sheets_sliced" / "01_toddler_boy_front.png"),
            temp_state_refs={"makeup": "594c3366-ef59-48b4-b03d-37cafbb105b8"},
            invariants=["clean makeup-free face outside Parents Bedroom scene"],
        ),
        "dad": CharacterAsset(
            id="dad",
            name="Dad",
            description="Black father wearing black glasses, teal polo shirt, blue jeans",
            front_ref_id="23b5ea67-8b56-4f6c-bb53-2e5c397f84bb",
            back_ref_id="b0000000-0000-4000-8000-000000000dad",
            local_sheet_path=str(base / "sheets_sliced" / "03_dad_front.png"),
            invariants=["completely smooth BALD head (ZERO hair, ZERO Santa hat)", "bright brushed-silver claw hammer when fixing shelf"],
        ),
        "mom": CharacterAsset(
            id="mom",
            name="Mom",
            description="Asian mother with long wavy dark hair, purple floral dress, red reindeer antlers",
            front_ref_id="35adf484-4230-461b-9746-9c32ca3aef6e",
            local_sheet_path=str(base / "sheets_sliced" / "04_mom_front.png"),
            invariants=["purple floral dress with red reindeer antlers"],
        ),
    }

    sets = {
        "wide_house": SetPlateAsset(
            id="wide_house",
            name="6-Room Cutaway Christmas Dollhouse Exterior",
            plate_ref_id="7338ca88-dd6c-4e68-92be-769e71a0e6bf",
            local_plate_path=str(kit_dir / "CANONICAL_01_WIDE_HOUSE_EMPTY.png"),
            invariants=["warm wooden attic rafters", "snowy pine trees + snowman", "all 6 rooms locked 1:1 to canonical plates"],
            edge_negatives=["front snow yard stays completely empty — no kids stepping outside"],
        ),
        "kitchen": SetPlateAsset(
            id="kitchen",
            name="1F Kitchen & Dining Room",
            plate_ref_id="0d70f56e-3db5-4de4-ac80-d1b44230f054",
            local_plate_path=str(kit_dir / "CANONICAL_02_KITCHEN_EMPTY.png"),
            invariants=["white lower cabinets + maple counter", "stainless sink + white fridge", "red pot strictly on stove", "pink curtains + HOME SWEET HOME sign + wreath", "round oak table + TWO RED CHAIRS"],
            edge_negatives=["far-left Kitchen peek shows ONLY empty oak table edge & red chair — ZERO red pot on table and ZERO Mom at table"],
        ),
        "living": SetPlateAsset(
            id="living",
            name="1F Living Room",
            plate_ref_id="f6d037bd-d921-4723-a4e5-1e6eb871cda6",
            local_plate_path=str(kit_dir / "CANONICAL_03_LIVING_ROOM_EMPTY.png"),
            invariants=["armed blue clay sofa with yellow & red pillows", "woven wicker toy basket by front-left sofa arm", "large framed family portrait on left wall", "clean vertical wood wall behind TV (zero pictures above TV, zero potted plant)", "garland-draped white doorway + light switch on right wall"],
            edge_negatives=["clean wooden floor with ZERO stray shoes on the floor"],
        ),
        "hearth": SetPlateAsset(
            id="hearth",
            name="1F Hearth Room",
            plate_ref_id="2a860c2a-594d-440c-b66c-1f277392dfe9",
            local_plate_path=str(kit_dir / "CANONICAL_04_HEARTH_ROOM_EMPTY.png"),
            invariants=["olive-striped walls", "brick fireplace with sculpted 3D burning logs + stockings + wreath", "armed red armchair + lamp + bookcase + round left side table", "STRICTLY ZERO second Christmas tree"],
        ),
        "bath": SetPlateAsset(
            id="bath",
            name="2F Bathroom",
            plate_ref_id="969b05d4-dbd0-492d-b601-e85ccb5690e3",
            local_plate_path=str(kit_dir / "CANONICAL_05_BATHROOM_EMPTY.png"),
            invariants=["pink glazed upper wall tile + aqua lower tile", "clawfoot tub + curtain + duck painting", "STRICTLY ONE white porcelain toilet", "light blue vanity + walnut mirror + white right door"],
        ),
        "kids_bed": SetPlateAsset(
            id="kids_bed",
            name="2F Kids Bedroom",
            plate_ref_id="110af4e3-437b-4ac8-8b0e-5055ee28c9a5",
            local_plate_path=str(kit_dir / "CANONICAL_06_KIDS_BEDROOM_EMPTY.png"),
            invariants=["green-striped wallpaper", "wooden bunk bed + angled ladder", "blue curtains + moonlit snowy window", "floor mattress + wooden crib", "strictly ONE glass goldfish bowl with orange goldfish + rocketship art"],
        ),
        "parents_bed": SetPlateAsset(
            id="parents_bed",
            name="2F Parents Bedroom",
            plate_ref_id="a158ddec-d469-4437-ba89-2ced4fb1b671",
            local_plate_path=str(kit_dir / "CANONICAL_07_PARENTS_BEDROOM_EMPTY.png"),
            invariants=["warm tan-gold vertical striped walls", "centered snowy mountain painting above bed", "bulb-lit vanity mirror + stool on left", "wooden window on right wall"],
        ),
    }

    props = {
        "sleigh_lr": PropRule(
            id="sleigh_lr", name="Santa Sleigh (3 Reindeer L->R)",
            description="Santa's red-and-gold clay sleigh pulled horizontally in a straight line by ALL THREE brown antlered reindeer with golden sparkle trail.",
            room_id="wide_house", reveal_sec=0.0, ref_id="37acae74-cedc-4a52-948d-dbb5c20bc0f5",
        ),
        "messy_dishes": PropRule(
            id="messy_dishes", name="Messy Food-Stained Dishes",
            description="Chaotic pile of food-stained clay plates, bowls, and mugs cluttered across the round oak dining table.",
            room_id="kitchen", reveal_sec=69.4,
        ),
        "sofa_shoes": PropRule(
            id="sofa_shoes", name="Red High-Top Sneakers on Sofa",
            description="Strictly ONE single pair of red high-top clay sneakers resting on the blue sofa cushion (ZERO floor shoes).",
            room_id="living", reveal_sec=76.0,
        ),
        "wet_towels": PropRule(
            id="wet_towels", name="Crumpled Wet Bath Towels",
            description="Unfolded crumpled wet clay bath towels lying in puddles on the aqua tiled floor in front of the kids.",
            room_id="bath", reveal_sec=78.3,
        ),
        "oven_ipad": PropRule(
            id="oven_ipad", name="Cracked Glowing Blue iPad in Open Oven",
            description="Oven door swung wide open revealing a bright glowing cracked blue clay iPad screen inside with rising steam wisps.",
            room_id="kitchen", reveal_sec=80.5, end_sec=83.0,
        ),
        "joseph_makeup": PropRule(
            id="joseph_makeup", name="Mom's Makeup on Joseph",
            description="Bold bright red clay lipstick smeared across toddler Joseph's lips with pink/red blush marks on cheeks and forehead.",
            room_id="parents_bed", reveal_sec=82.7, end_sec=85.2,
            character_temp_state={"joseph": "makeup"},
        ),
        "tv_lights": PropRule(
            id="tv_lights", name="Christmas Lights Around TV",
            description="Glowing colorful Christmas string lights draped around the dark Living Room TV frame.",
            room_id="living", reveal_sec=85.0,
        ),
    }

    all4_front = [
        VisibleCharacter(char_id="matthew", facing="front"),
        VisibleCharacter(char_id="jessica", facing="front"),
        VisibleCharacter(char_id="maxwell", facing="front"),
        VisibleCharacter(char_id="joseph", facing="front"),
    ]

    passed_qc = ShotQCResult(
        status="pass", lip_sync="pass", character_lock="pass",
        set_prop_lock="pass", periphery_edges="pass", cut_audio_continuity="pass",
        notes="Verified 10/10 in FINAL_REGRESSION_QC_PROOF.jpg",
    )

    shots = [
        ShotSpec(
            id="p01_intro_full", label="Intro Sleigh + Matthew Wishlist Solo",
            f0=0, f1=333, room_ids=["wide_house", "living", "kitchen"],
            visible_chars=all4_front,
            active_prop_ids=["sleigh_lr"], halos_enabled=False,
            is_continuous_camera_move=True,
            speaker_timeline=[
                SpeakerTurn(rel_start=3.5, rel_end=10.2, speakers=["matthew"], lyric="Dear Santa... it's us. Before you check that list.", mode="solo"),
                SpeakerTurn(rel_start=10.3, rel_end=13.9, speakers=[], lyric="", mode="silent"),
            ],
            tail_mute_after_sec=10.3, tail_rms_measured=0.0,
            blender_source_mp4=str(patch_dir / "p01_intro_full_clean.mp4"),
            shot_audio_mp3=str(patch_dir / "p01_intro_full_audio.mp3"),
            ai_output_mp4=str(patch_dir / "p01_intro_full_hw_raw.mp4"),
            cloud_video_ref_id="194a0a0d-9a73-49e1-896c-ada81def52b2",
            cloud_audio_ref_id="469b735c-2b07-4b30-8cd2-e015ce6f7236",
            qc=passed_qc.model_copy(update={"qc_sheet_path": str(patch_dir / "qc_p01_intro.jpg")}),
        ),
        ShotSpec(
            id="e12_s17_chorus1_open", label="Chorus 1 Open (Clean Kitchen Edge)",
            f0=1200, f1=1303, room_ids=["living", "kitchen", "hearth"],
            visible_chars=all4_front, halos_enabled=True,
            speaker_timeline=[
                SpeakerTurn(rel_start=0.0, rel_end=4.33, speakers=["matthew", "jessica", "maxwell", "joseph"], lyric="We been nice! Nice as sugar and spice!", mode="ensemble"),
            ],
            cut_diff_start=37.1, cut_diff_end=37.1,
            ai_output_mp4=str(base / "happywan_v3_locked" / "err4_fixes" / "e12_s17_hw_raw.mp4"),
            qc=passed_qc.model_copy(update={"qc_sheet_path": str(base / "happywan_v3_locked" / "err4_fixes" / "qc_err124.jpg")}),
        ),
        ShotSpec(
            id="p02_s22_pre_dishes", label="Verse 2 Pre-Dishes Silence (4.0s)",
            f0=1666, f1=1762, room_ids=["kitchen"],
            visible_chars=all4_front + [
                VisibleCharacter(char_id="mom", facing="front", action_note="stirs red pot silently"),
                VisibleCharacter(char_id="dad", facing="back", action_note="hammers wall shelf in back-right corner"),
            ],
            active_prop_ids=["messy_dishes"], is_silent_shot=True,
            audio_rms_measured=0.0, cut_diff_start=49.4, cut_diff_end=49.4,
            blender_source_mp4=str(patch_dir / "p02_s22_pre_dishes_clean.mp4"),
            shot_audio_mp3=str(patch_dir / "p02_s22_pre_dishes_audio.mp3"),
            ai_output_mp4=str(patch_dir / "p02_s22_pre_dishes_hw_raw.mp4"),
            qc=ShotQCResult(status="mask_fixed", lip_sync="pass", character_lock="pass", set_prop_lock="pass", periphery_edges="pass", cut_audio_continuity="pass", notes="Bald Dad composited seamlessly from pre-patch v3_06 (0 cr).", qc_sheet_path=str(base / "happywan_v3_locked" / "err4_fixes" / "err3_work" / "qc_err3_bald_dad.jpg")),
        ),
        ShotSpec(
            id="p03_s23_dishes", label="Verse 2: Dirty Dishes -> Wasn't Us!",
            f0=1763, f1=1824, room_ids=["kitchen"],
            visible_chars=all4_front + [
                VisibleCharacter(char_id="mom", facing="front"),
                VisibleCharacter(char_id="dad", facing="back"),
            ],
            active_prop_ids=["messy_dishes"],
            speaker_timeline=[
                SpeakerTurn(rel_start=0.0, rel_end=1.80, speakers=["matthew"], lyric="Dirty dishes on the table?", mode="solo"),
                SpeakerTurn(rel_start=1.85, rel_end=2.55, speakers=["jessica", "maxwell", "joseph"], lyric="Wasn't us!", mode="ensemble"),
            ],
            cut_diff_start=49.4, cut_diff_end=52.0,
            blender_source_mp4=str(patch_dir / "p03_s23_dishes_clean.mp4"),
            shot_audio_mp3=str(patch_dir / "p03_s23_dishes_audio.mp3"),
            ai_output_mp4=str(patch_dir / "p03_s23_dishes_hw_raw.mp4"),
            qc=ShotQCResult(status="mask_fixed", lip_sync="pass", character_lock="pass", set_prop_lock="pass", periphery_edges="pass", cut_audio_continuity="pass", notes="Bald Dad composited seamlessly (0 cr).", qc_sheet_path=str(base / "happywan_v3_locked" / "err4_fixes" / "err3_work" / "qc_err3_bald_dad.jpg")),
        ),
        ShotSpec(
            id="p07_s27_makeup", label="Verse 2: Mama's Makeup on Joseph",
            f0=1987, f1=2041, room_ids=["parents_bed"],
            visible_chars=[
                VisibleCharacter(char_id="matthew", facing="front"),
                VisibleCharacter(char_id="jessica", facing="front"),
                VisibleCharacter(char_id="maxwell", facing="front"),
                VisibleCharacter(char_id="joseph", facing="front", temp_state="makeup"),
            ],
            active_prop_ids=["joseph_makeup"],
            speaker_timeline=[
                SpeakerTurn(rel_start=0.0, rel_end=1.50, speakers=["matthew"], lyric="Mama's makeup's all on Joseph?", mode="solo"),
                SpeakerTurn(rel_start=1.55, rel_end=2.29, speakers=["jessica", "maxwell", "joseph"], lyric="Wasn't us!", mode="ensemble"),
            ],
            cut_diff_start=45.0, cut_diff_end=45.0,
            blender_source_mp4=str(patch_dir / "p07_s27_makeup_clean.mp4"),
            shot_audio_mp3=str(patch_dir / "p07_s27_makeup_audio.mp3"),
            ai_output_mp4=str(patch_dir / "p07_s27_makeup_hw_raw.mp4"),
            qc=passed_qc.model_copy(update={"qc_sheet_path": str(patch_dir / "qc_patches_sheet_1.jpg")}),
        ),
        ShotSpec(
            id="p08_s28_tvlights", label="Verse 2: Christmas Lights Around TV (Matthew Solo)",
            f0=2042, f1=2094, room_ids=["living"],
            visible_chars=all4_front,
            active_prop_ids=["sofa_shoes", "tv_lights"],
            speaker_timeline=[
                SpeakerTurn(rel_start=0.0, rel_end=1.50, speakers=["matthew"], lyric="Christmas lights around the TV?", mode="solo"),
                SpeakerTurn(rel_start=1.55, rel_end=2.21, speakers=[], lyric="", mode="silent"),
            ],
            tail_mute_after_sec=1.56, tail_rms_measured=0.0,
            cut_diff_start=45.0, cut_diff_end=39.9,
            blender_source_mp4=str(patch_dir / "p08_s28_tvlights_clean.mp4"),
            shot_audio_mp3=str(patch_dir / "p08_s28_tvlights_audio.mp3"),
            ai_output_mp4=str(patch_dir / "p08_s28_tvlights_hw_raw.mp4"),
            qc=passed_qc.model_copy(update={"qc_sheet_path": str(patch_dir / "qc_patches_sheet_1.jpg")}),
        ),
        ShotSpec(
            id="p09_s29_ok_thatwasus", label="Verse 2: Okay... That Was Us (Joseph Solo)",
            f0=2095, f1=2148, room_ids=["living"],
            visible_chars=all4_front,
            active_prop_ids=["sofa_shoes", "tv_lights"],
            speaker_timeline=[
                SpeakerTurn(rel_start=0.15, rel_end=2.20, speakers=["joseph"], lyric="Okay... that was us.", mode="solo"),
            ],
            cut_diff_start=39.9, cut_diff_end=41.7,
            blender_source_mp4=str(patch_dir / "p09_s29_ok_thatwasus_clean.mp4"),
            shot_audio_mp3=str(patch_dir / "p09_s29_ok_thatwasus_audio.mp3"),
            ai_output_mp4=str(patch_dir / "p09_s29_ok_thatwasus_hw_raw.mp4"),
            qc=passed_qc.model_copy(update={"qc_sheet_path": str(patch_dir / "qc_patches_sheet_2.jpg")}),
        ),
        ShotSpec(
            id="e4_s36_37_chorus2", label="Chorus 2 Living Room (Matthew Yellow Sneakers)",
            f0=2585, f1=2733, room_ids=["living"],
            visible_chars=all4_front,
            active_prop_ids=["sofa_shoes", "tv_lights"],
            halos_enabled=True,
            speaker_timeline=[
                SpeakerTurn(rel_start=0.0, rel_end=6.21, speakers=["matthew", "jessica", "maxwell", "joseph"], lyric="We been nice! Nice as sugar and spice!", mode="ensemble"),
            ],
            cut_diff_start=60.0, cut_diff_end=61.2,
            ai_output_mp4=str(base / "happywan_v3_locked" / "err4_fixes" / "e4_s36_37_hw_raw.mp4"),
            qc=passed_qc.model_copy(update={"qc_sheet_path": str(base / "happywan_v3_locked" / "err4_fixes" / "qc_err124.jpg")}),
        ),
        ShotSpec(
            id="p13_s46_silence", label="Bridge Silence Pause (2:18-2:19)",
            f0=3298, f1=3343, room_ids=["hearth", "living"],
            visible_chars=all4_front,
            is_silent_shot=True, audio_rms_measured=0.0,
            cut_diff_start=56.8, cut_diff_end=53.8,
            blender_source_mp4=str(patch_dir / "p13_s46_silence_clean.mp4"),
            shot_audio_mp3=str(patch_dir / "p13_s46_silence_audio.mp3"),
            ai_output_mp4=str(patch_dir / "p13_s46_silence_hw_raw.mp4"),
            qc=passed_qc.model_copy(update={"qc_sheet_path": str(patch_dir / "qc_patches_sheet_2.jpg")}),
        ),
        ShotSpec(
            id="p14_s52_naughty_solo", label="Final Chorus: Ain't Nobody Naughty Here (Matthew Solo)",
            f0=3713, f1=3767, room_ids=["living"],
            visible_chars=all4_front,
            active_prop_ids=["sofa_shoes", "tv_lights"],
            halos_enabled=True,
            speaker_timeline=[
                SpeakerTurn(rel_start=0.0, rel_end=1.45, speakers=["matthew"], lyric="Ain't nobody naughty here!", mode="solo"),
                SpeakerTurn(rel_start=1.50, rel_end=2.29, speakers=["jessica", "maxwell", "joseph"], lyric="(no sir!)", mode="ensemble"),
            ],
            cut_diff_start=25.0, cut_diff_end=65.7,
            blender_source_mp4=str(patch_dir / "p14_s52_naughty_solo_clean.mp4"),
            shot_audio_mp3=str(patch_dir / "p14_s52_naughty_solo_audio.mp3"),
            ai_output_mp4=str(patch_dir / "p14_s52_naughty_solo_hw_raw.mp4"),
            qc=passed_qc.model_copy(update={"qc_sheet_path": str(patch_dir / "qc_patches_sheet_2.jpg")}),
        ),
    ]

    return ProjectConfig(
        project_id="we_been_nice",
        title="We Been Nice (6-Room Claymation Music Video)",
        fps=24,
        width=1920,
        height=1080,
        total_frames=4465,
        full_audio_path=str(base / "We Been Nice.mp3"),
        vocals_audio_path=str(base / "we_been_nice_vocals.mp3"),
        blend_file_path=str(base / "dollhouse_shell.blend"),
        final_master_path=str(base / "we_been_nice_happywan_v3_LOCKED_1080p_FINAL.mp4"),
        characters=characters,
        sets=sets,
        props=props,
        shots=shots,
    )


def save_project(project: ProjectConfig, projects_root: Path) -> Path:
    pdir = projects_root / project.project_id
    pdir.mkdir(parents=True, exist_ok=True)
    pfile = pdir / "project.json"
    pfile.write_text(project.model_dump_json(indent=2), encoding="utf-8")
    return pfile


def load_project(project_id: str, projects_root: Path) -> ProjectConfig:
    pfile = projects_root / project_id / "project.json"
    return ProjectConfig.model_validate_json(pfile.read_text(encoding="utf-8"))
