from __future__ import annotations

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class CharacterAsset(BaseModel):
    id: str = Field(..., description="Stable character slug, e.g. 'matthew', 'dad'")
    name: str
    description: str = Field(..., description="Short concise visual description for prompts")
    front_ref_id: Optional[str] = Field(None, description="Cloud media UUID for front/3-4 sheet")
    back_ref_id: Optional[str] = Field(None, description="Cloud media UUID for back-facing view (prevents cloning!)")
    local_sheet_path: Optional[str] = None
    temp_state_refs: Dict[str, str] = Field(
        default_factory=dict,
        description="Named temporary state ref UUIDs, e.g. {'makeup': '<uuid>'}",
    )
    invariants: List[str] = Field(
        default_factory=list,
        description="Immutable appearance rules auto-injected into every prompt, e.g. 'smooth bald head, no hat'",
    )


class SetPlateAsset(BaseModel):
    id: str = Field(..., description="Stable set/room slug, e.g. 'living', 'kitchen', 'wide_house'")
    name: str
    plate_ref_id: Optional[str] = Field(None, description="Cloud media UUID for character-free Canonical Empty Set Plate")
    local_plate_path: Optional[str] = None
    invariants: List[str] = Field(
        default_factory=list,
        description="Immutable set/architecture rules, e.g. 'strictly ONE toilet', 'zero potted plant'",
    )
    edge_negatives: List[str] = Field(
        default_factory=list,
        description="Adjacent-room periphery guards when this room is glimpsed at frame edges",
    )


class PropRule(BaseModel):
    id: str
    name: str
    description: str
    room_id: str
    reveal_sec: float = 0.0
    end_sec: Optional[float] = Field(None, description="None = lingers permanently after reveal_sec")
    ref_id: Optional[str] = None
    character_temp_state: Optional[Dict[str, str]] = Field(
        None, description="Optional {char_id: state_key} active only during [reveal_sec, end_sec]"
    )


class VisibleCharacter(BaseModel):
    char_id: str
    facing: Literal["front", "back", "profile"] = "front"
    temp_state: Optional[str] = Field(None, description="Key in CharacterAsset.temp_state_refs")
    action_note: str = ""


class SpeakerTurn(BaseModel):
    rel_start: float = Field(..., ge=0.0, description="Seconds from shot start")
    rel_end: float = Field(..., gt=0.0, description="Seconds from shot start")
    speakers: List[str] = Field(
        default_factory=list,
        description="List of char_ids speaking in this window; empty [] = STRICT SILENCE",
    )
    lyric: str = ""
    mode: Literal["solo", "ensemble", "silent"] = "solo"


class ShotQCResult(BaseModel):
    status: Literal["pending", "pass", "fail", "mask_fixed"] = "pending"
    lip_sync: Literal["pending", "pass", "fail"] = "pending"
    character_lock: Literal["pending", "pass", "fail"] = "pending"
    set_prop_lock: Literal["pending", "pass", "fail"] = "pending"
    periphery_edges: Literal["pending", "pass", "fail"] = "pending"
    cut_audio_continuity: Literal["pending", "pass", "fail"] = "pending"
    notes: str = ""
    qc_sheet_path: Optional[str] = None


class ShotSpec(BaseModel):
    id: str
    label: str
    f0: int = Field(..., ge=0, description="Global start frame (inclusive)")
    f1: int = Field(..., ge=0, description="Global end frame (inclusive)")
    room_ids: List[str] = Field(default_factory=list, description="Primary + visible adjacent rooms")
    visible_chars: List[VisibleCharacter] = Field(default_factory=list)
    speaker_timeline: List[SpeakerTurn] = Field(default_factory=list)
    active_prop_ids: List[str] = Field(default_factory=list)
    halos_enabled: bool = False
    is_silent_shot: bool = False
    is_continuous_camera_move: bool = False
    action_summary: str = ""
    extra_edge_rule: str = ""
    # Local/Cloud artifact bindings
    blender_source_mp4: Optional[str] = None
    shot_audio_mp3: Optional[str] = None
    ai_output_mp4: Optional[str] = None
    cloud_video_ref_id: Optional[str] = None
    cloud_audio_ref_id: Optional[str] = None
    cloud_job_id: Optional[str] = None
    # Verification metadata
    cut_diff_start: Optional[float] = None
    cut_diff_end: Optional[float] = None
    audio_rms_measured: Optional[float] = None
    tail_mute_after_sec: Optional[float] = None
    tail_rms_measured: Optional[float] = None
    qc: ShotQCResult = Field(default_factory=ShotQCResult)

    @property
    def frame_count(self) -> int:
        return max(0, self.f1 - self.f0 + 1)

    @property
    def duration_sec(self) -> float:
        return self.frame_count / 24.0


class LintIssue(BaseModel):
    rule_id: str
    severity: Literal["ERROR", "WARNING"]
    shot_id: Optional[str] = None
    message: str
    fix_hint: str


class CompiledShotPayload(BaseModel):
    shot_id: str
    duration_sec: float
    padded_for_min_2s: bool
    estimated_credits: float
    prompt: str
    medias: List[Dict[str, str]]
    model: str = "happy_wan_prime"
    mode: str = "video_edit"
    resolution: str = "1080p"
    aspect_ratio: str = "16:9"
    generate_audio: bool = False


class ProjectConfig(BaseModel):
    project_id: str
    title: str
    fps: int = 24
    width: int = 1920
    height: int = 1080
    total_frames: int = 4465
    credit_rate_per_sec: float = 6.5
    max_solo_shot_sec: float = 6.0
    min_hard_cut_diff: float = 20.0
    style_bible: str = (
        "Handcrafted stop-motion claymation miniature matching the attached locked empty set reference plates 1:1 "
        "(smooth sculpted matte plasticine clay and painted miniature wood walls, cabinets, and furniture; "
        "exact room architecture, colors, and decor preserved strictly from the empty room plates and input video "
        "without inventing extra props, plants, wall pictures, or shoes)."
    )
    full_audio_path: Optional[str] = None
    vocals_audio_path: Optional[str] = None
    blend_file_path: Optional[str] = None
    final_master_path: Optional[str] = None
    characters: Dict[str, CharacterAsset] = Field(default_factory=dict)
    sets: Dict[str, SetPlateAsset] = Field(default_factory=dict)
    props: Dict[str, PropRule] = Field(default_factory=dict)
    shots: List[ShotSpec] = Field(default_factory=list)


class LintReport(BaseModel):
    project_id: str
    passed: bool
    error_count: int
    warning_count: int
    total_shots: int
    total_duration_sec: float
    estimated_total_credits: float
    issues: List[LintIssue] = Field(default_factory=list)
    compiled_payloads: List[CompiledShotPayload] = Field(default_factory=list)
