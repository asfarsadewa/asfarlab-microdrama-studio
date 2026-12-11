"""Data model for a series: the show bible in YAML, validated.

Hierarchy: Series -> Episode -> Clip -> Shot -> Line.
A *clip* is one video-model render (HappyWan caps a render at 45 s); a *shot* is a camera
set-up inside a clip; a *line* is one piece of dialogue. Cast and locations live in a
shared library that every episode references by id, which is what keeps episode 300
looking like episode 1.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- library ---------------------------------------------------------------------------

class Voice(_Strict):
    provider: Literal["gemini-tts", "model"] = "model"  # "model": let the video model voice it
    voice: str | None = None  # provider voice id, fixed for the whole series
    style: str = ""  # delivery notes always sent with this character's lines


class Character(_Strict):
    id: str
    name: str
    role: str
    age: int | None = None
    look: str  # face, build, hair: what must never drift
    wardrobe: dict[str, str]  # wardrobe id -> description; episodes pick one per clip
    voice: Voice = Voice()
    sheet: str | None = None  # approved reference sheet (relative to the series dir); fallback for any wardrobe
    sheets: dict[str, str] = Field(default_factory=dict)  # wardrobe id -> approved sheet in that costume
    notes: str = ""

    def sheet_for(self, wardrobe: str | None) -> str | None:
        return self.sheets.get(wardrobe or "") or self.sheet


class Location(_Strict):
    id: str
    name: str
    look: str
    sheet: str | None = None


class Prop(_Strict):
    """A plot object that must look the same in every shot and episode (a ring, a letter, a lamp).
    Its sheet is usually a frame from an approved earlier render, copied into the library."""
    id: str
    name: str
    look: str
    sheet: str | None = None


# --- episodes --------------------------------------------------------------------------

class Line(_Strict):
    who: str  # character id, or "vo:<character id>" for voice-over
    text: str  # in the series' dialogue language
    translation: dict[str, str] = Field(default_factory=dict)  # language code -> text
    delivery: str = ""
    to: list[str] = Field(default_factory=list)  # who the line is said to (character ids); default: others in frame
    say: str = ""  # how it is spoken, for the voices (Javanese "naga" is said "nogo"); subtitles use `text`

    @property
    def speaker(self) -> str:
        return self.who.removeprefix("vo:")

    @property
    def spoken(self) -> str:
        """What the voices get: `say` when set, else the written text."""
        return self.say or self.text


# Camera grammar. Structured so lint can check coverage and the prompt says it the same way every time.
SIZES = {"ews": "extreme wide shot", "ws": "wide shot", "mws": "medium wide shot", "ms": "medium shot",
         "mcu": "medium close-up", "cu": "close-up", "ecu": "extreme close-up", "ots": "over-the-shoulder shot",
         "two": "two-shot", "insert": "insert shot", "pov": "point-of-view shot"}
ANGLES = {"eye": "eye level", "low": "low angle", "high": "high angle", "overhead": "overhead", "dutch": "dutch angle"}
MOVES = {"static": "locked-off camera", "push-in": "slow push-in", "pull-out": "slow pull-out", "pan": "pan",
         "tilt": "tilt", "track": "tracking shot", "follow": "follow cam, moving with the character",
         "handheld": "handheld", "orbit": "slow orbit around the subject", "crane": "crane move",
         "rack-focus": "rack focus", "whip-pan": "whip pan"}
# Added to MOVES above without changing existing wording (that would re-hash every rendered shot).
MOVES.update({"truck": "lateral truck, the camera slides sideways alongside the subject",
              "pedestal": "pedestal move, the camera rises or lowers vertically without tilting",
              "zoom": "slow optical zoom, the camera does not travel", "dolly-zoom": "dolly zoom (vertigo effect)",
              "gimbal": "smooth gimbal move, floating with the character"})
# Precise wording for moves video models confuse (pan vs truck, zoom vs push-in, tilt vs pedestal).
# Used when a shot says where its move ends (`move_to`): the newer, fully specified grammar.
PRECISE = {"push-in": "push-in, the camera physically travels toward the subject (not a zoom)",
           "pull-out": "pull-out, the camera physically travels back from the subject (not a zoom)",
           "pan": "pan, the camera pivots left or right on the spot without travelling",
           "tilt": "tilt, the camera pivots up or down on the spot without travelling",
           "track": "tracking shot, the camera travels with the subject",
           "orbit": "orbit, the camera circles the subject keeping it centred"}
LENSES = {"wide": "24mm wide lens, deep focus, the place around them visible",
          "normal": "35mm lens, natural perspective",
          "portrait": "50mm lens, shallow depth of field, flattering on faces",
          "tele": "85mm telephoto lens, compressed background, very shallow depth of field"}
SPEEDS = {"slow": "slow, almost imperceptible", "measured": "steady, measured", "fast": "fast, urgent"}
Lens = Literal["wide", "normal", "portrait", "tele"]
Speed = Literal["slow", "measured", "fast"]
Size = Literal["ews", "ws", "mws", "ms", "mcu", "cu", "ecu", "ots", "two", "insert", "pov"]
Angle = Literal["eye", "low", "high", "overhead", "dutch"]
Move = Literal["static", "push-in", "pull-out", "pan", "tilt", "track", "follow", "handheld", "orbit", "crane",
               "rack-focus", "whip-pan", "truck", "pedestal", "zoom", "dolly-zoom", "gimbal"]


class Palette(_Strict):
    """A colour budget for the scene: one dominant colour, one support, one small accent."""
    main: str
    secondary: str = ""
    accent: str = ""

    def text(self) -> str:
        return "; ".join(x for x in (f"dominant {self.main}", self.secondary and f"supporting {self.secondary}",
                                     self.accent and f"one small accent of {self.accent}") if x)


class Recipe(_Strict):
    """A cheat-sheet entry: the shot grammar for a feeling ("dread", "reveal"…)."""
    feeling: str
    size: Size | None = None
    angle: Angle | None = None
    move: Move | None = None
    lens: Lens | None = None
    speed: Speed | None = None
    note: str = ""  # added to the shot's camera notes
    beauty: bool = False  # a beauty recipe: counts as the lead's beauty shot (Series.beauty)


class Beauty(_Strict):
    """Audience service (showrunner, 2026-12-09): the leads the audience comes to look at. From
    `from_episode`, every episode a lead is on screen in gives them at least one shot made with a
    beauty recipe, without bending the story."""
    leads: list[str] = Field(default_factory=list)
    from_episode: int = 1
    # The leads the audience comes for most (in Rawa Pening: the female leads; episodes without her front and centre
    # were watched less). From `featured_from`, each of these on screen gets her best: two beauty shots, one keyframed.
    featured: list[str] = Field(default_factory=list)
    featured_from: int = 1


class Shot(_Strict):
    id: str
    seconds: float = Field(gt=0)
    size: Size | None = None
    angle: Angle | None = None
    move: Move | None = None
    camera: str = ""  # free composition notes on top of size/angle/move ("Arga's eye line to the car")
    lens: Lens | None = None
    speed: Speed | None = None  # how fast the move is
    move_to: str = ""  # where the move ends: the closing frame ("ends tight on Ayu's eyes")
    light: str = ""  # this shot's motivated light, when it differs from the clip's
    recipe: str = ""  # a series.yaml recipe id: fills size/angle/move/lens/speed this shot leaves empty
    action: str
    characters: list[str] = Field(default_factory=list)
    props: list[str] = Field(default_factory=list)  # prop ids whose sheets join this shot's keyframe references
    keyframe: bool = False  # render a Sunburst keyframe to anchor this shot
    keyframe_notes: str = ""
    keyframe_moment: str = ""  # the single instant the keyframe shows, when `action` spans several (default: action)
    lines: list[Line] = Field(default_factory=list)
    # The edit drops all sound under this shot (a beat carried by silence). The model's audio can't be
    # trusted to fall silent on cue; the window sits between this shot's neighbouring lines as heard.
    silence: bool = False


class Clip(_Strict):
    """One clip is one scene: a single video generation of up to 45 s. Inside it, `flow` says how
    the shots join: `cuts` (the model cuts between coverage, like an edited scene) or `oner` (one
    continuous camera move through all the shots: follow cam, no cuts). Between clips, `transition_in`
    says how this scene arrives from the previous one."""
    id: str
    location: str
    flow: Literal["cuts", "oner"] = "cuts"
    # cut: hard cut. continuous: same place and moment; opens on the previous clip's last frame.
    # match-cut: hard cut on a matching shape or motion (say what in the first shot's camera notes).
    # j-cut: this scene's sound starts under the end of the previous picture. dissolve / fade: through black.
    transition_in: Literal["cut", "continuous", "match-cut", "j-cut", "dissolve", "fade"] = "cut"
    time_of_day: str = "day"
    wardrobe: dict[str, str] = Field(default_factory=dict)  # character id -> wardrobe id
    sound: str = ""  # ambience / effects direction
    light: str = ""  # motivated light sources you could point at ("rain-grey window, one oil lamp, warm")
    palette: Palette | None = None
    shots: list[Shot]

    @property
    def seconds(self) -> float:
        return sum(s.seconds for s in self.shots)

    @property
    def characters(self) -> list[str]:
        seen: list[str] = []
        for s in self.shots:
            for c in s.characters:
                if c not in seen:
                    seen.append(c)
        return seen


class ThreadBeat(_Strict):
    thread: str  # id of a mystery thread in series.yaml
    beat: Literal["open", "advance", "twist", "reveal", "close"]
    note: str = ""
    early: str = ""  # who approved moving this beat ahead of the thread's act window, and when


class Episode(_Strict):
    number: int = Field(ge=1)
    title: str
    status: Literal["outline", "draft", "locked", "in-production", "approved", "published"] = "draft"
    locked_by: str = ""  # the showrunner who locked the script (set together with status: locked)
    language_review: str = ""  # the native speaker who checked every dialogue line (Javanese drafts until then)
    logline: str
    hook: str  # what grabs the viewer in the first seconds
    cliffhanger: str  # what makes them tap "next"; empty only for a finale
    threads: list[ThreadBeat] = Field(default_factory=list)
    music: str = ""  # path (relative to the series dir) of the music bed; empty for none
    # The showrunner's exception to the format's upper bound for this one episode (story before duration).
    # Record who allowed it and when in a comment beside it. Empty: the series format holds.
    max_seconds: float | None = None
    clips: list[Clip]

    @property
    def id(self) -> str:
        return f"ep{self.number:03d}"

    @property
    def seconds(self) -> float:
        return sum(c.seconds for c in self.clips)


class LyricCue(_Strict):
    """One sung line on screen: the written lyric on top, its subtitles under it."""
    start: float
    end: float
    text: str  # written form (the subtitles never use the sung respelling)
    subs: dict[str, str] = Field(default_factory=dict)  # language code -> subtitle, a lyric of its own


class MVCut(_Strict):
    clip: str
    at: float  # song time where this clip starts in the edit; it runs until the next cut (or the song's end)
    offset: float = 0.0  # seconds into the clip file where the edit picks it up


class MusicVideo(_Strict):
    """music/mv-<id>.yaml: a music video cut to an approved song. Its clips are rendered by the episode
    pipeline (keyframes, video, judges, re-rolls); clip sound is muted under the song in the edit."""
    id: str  # "mv-opening": also its state folder music/<id>/ and its ledger key
    title: str
    song: str  # music/<song>.yaml, which must have an approved take
    approved_by: str = ""  # the showrunner who approved the treatment: paid runs refuse until set
    budget_usd: float = 20.0
    subtitle_languages: list[str] = Field(default_factory=list)
    title_card: str = ""
    title_at: float = 0.0  # song time the title card appears (stays to the end)
    fade_in: float = 1.0
    fade_out: float = 2.0
    clips: list[Clip]
    cuts: list[MVCut]
    lyrics: list[LyricCue] = Field(default_factory=list)

    number: int = 0  # duck-types as an Episode for the pipeline
    music: str = ""

    @property
    def seconds(self) -> float:
        return sum(c.seconds for c in self.clips)


class TranslatedLine(_Strict):
    source: str  # the dialogue text this translates; if the script changes, the translation is stale
    text: str


class Translations(_Strict):
    """episodes/epNNN/translations.<lang>.yaml: one file per subtitle language, owned by its translator."""
    language: str
    status: Literal["machine-draft", "reviewed"] = "machine-draft"
    reviewer: str = ""
    lines: dict[str, TranslatedLine] = Field(default_factory=dict)  # "c01/s02/1" -> translation


def line_key(clip_id: str, shot_id: str, index: int) -> str:
    return f"{clip_id}/{shot_id}/{index + 1}"


# --- series ----------------------------------------------------------------------------

class Thread(_Strict):
    id: str
    question: str  # the question the audience is asking
    answer: str = ""  # writers' room only; never shown
    opens_act: int = 0  # the act (1-based) the bible opens it in; 0 = any
    pays_off_act: int = 0  # no reveal/close before this act; 0 = any
    every_episode: bool = False  # the series' signature: lint wants it in every script (the bell)
    cue: str = ""  # with every_episode: the word a script's action or sound must name


class Song(_Strict):
    """music/<id>.yaml: a song brief (opening MV, theme, insert song). Candidates until a person picks one."""
    id: str
    title: str
    use: str = ""  # where it plays: opening MV, end credits...
    style: str  # genre, era, tempo, instruments, arrangement; never a real artist's name (the model refuses)
    singers: dict[str, str] = Field(default_factory=dict)  # cast id -> vocal description
    lyrics: str = ""  # with [Section - singer] tags; empty for instrumental
    seconds: int = 105
    max_seconds: int = 119  # showrunner 2026-12-08: TV size, under 2 minutes
    approved: str = ""  # the chosen candidate file, set by a person


class Models(_Strict):
    # "openai:<model>" calls OpenAI directly; anything else is a fal endpoint.
    image: str = "openai:gpt-image-2.6-sunburst"
    video: str = "alibaba/happy-wan/reference-to-video"
    judge: str = "gemini-3.5-flash"
    tts: str = "gemini-3.8-flash-tts"
    music: str = "lyria-3.5"


class Format(_Strict):
    aspect_ratio: str = "9:16"
    episode_seconds: tuple[float, float] = (60, 90)
    clip_seconds: tuple[float, float] = (2, 45)
    hook_seconds: float = 5  # the first shot must land inside this window
    draft_resolution: Literal["480p", "720p", "1080p"] = "720p"
    final_resolution: Literal["480p", "720p", "1080p"] = "1080p"
    max_words_per_second: float = 2.6  # spoken-dialogue density ceiling per shot


class QC(_Strict):
    keyframe_min_score: float = 4.0  # judge scores are 1-5
    clip_min_score: float = 3.5
    line_min_similarity: float = 0.85  # heard vs scripted text, 0-1
    duration_tolerance: float = 0.6  # seconds
    loudness_lufs: float = -14
    loudness_tolerance: float = 1.0
    true_peak_max: float = -1.0
    max_black_seconds: float = 0.6  # inside a clip; cuts to black at the end are allowed
    max_freeze_seconds: float = 2.0
    share_max_mb: float = 10
    max_attempts: int = 3  # automatic re-rolls before a clip goes to a human


class Archive(_Strict):
    """Where renders/ is backed up (Cloudflare R2). The container's disk is temporary; this is not."""
    bucket: str = ""
    auto: bool = True  # archive an episode after every real `studio run`


class Delegate(_Strict):
    """A standing rule from the showrunner: production may accept held work on its own, within limits, so the
    line does not stop overnight. Accepted work is logged as the delegate's decision, never as the showrunner's."""
    who: str = "production (the agent)"
    set_by: str = ""  # the showrunner who set this rule, and when; the rule is off until set
    may_accept_held: bool = False  # after max takes, accept the best take when every limit below holds
    mean_margin: float = 0.5  # its judge mean may sit at most this far under the pass mark
    # nothing else may fail: no score at 2 or below (broken hands, panels, identity), no technical or dialogue fail
    you_review: str = "the final cut"  # where the showrunner's eyes and ears go instead


class Budget(_Strict):
    per_episode_usd: float = 6.0


class Series(_Strict):
    id: str
    title: str
    premise: str
    dialogue_language: str  # BCP-47-ish code, e.g. "jv", "id"
    subtitle_languages: list[str] = Field(default_factory=lambda: ["en"])
    style: str  # visual style sent with every image/video prompt
    cinematography: str = ""  # how the camera behaves, sent with every video prompt
    recipes: dict[str, Recipe] = Field(default_factory=dict)  # feeling -> shot grammar (the method's camera grammar)
    casting: str = ""  # how the cast should read on screen, sent with every character sheet
    end_card: tuple[str, str] = ("To be continued…", "")  # (main, small) text after each episode
    format: Format = Format()
    models: Models = Models()
    qc: QC = QC()
    budget: Budget = Budget()
    delegate: Delegate = Field(default_factory=Delegate)
    archive: Archive = Archive()
    threads: list[Thread] = Field(default_factory=list)
    beauty: Beauty = Field(default_factory=Beauty)

    @field_validator("subtitle_languages")
    @classmethod
    def _no_dupes(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("duplicate subtitle language")
        return v


# --- season outline (series/<id>/outline.yaml) --------------------------------------------------

class Act(_Strict):
    title: str
    episodes: tuple[int, int]
    ends: str  # the act's closing turn


class Beats(_Strict):
    """The five-beat sheet (the method's beat structure): what happens in each window of the episode."""
    hook: str = ""  # 0-4 s, works muted
    reorient: str = ""  # whose problem, where
    turn: str = ""  # the balance of power changes
    escalate: str = ""  # the consequence lands on someone we care about
    cliffhanger: str = ""  # cut on the question


class SceneTreatment(_Strict):
    """One scene (one clip) in prose, before it is broken into shots."""
    id: str  # becomes the clip id
    place: str  # location id
    transition_in: str = "cut"
    want: str  # who wants what in this scene
    turn: str  # what changes by the end of it
    value: str  # the emotional shift, "triumph → unease"
    reveal: str = ""  # what the audience learns that they didn't know
    signature: str = ""  # the one image from this scene that could be the thumbnail
    viewer_knows: str = ""  # what the viewer has seen or heard on screen that this scene's reveal rests on
    # The knowledge ledger (lint-checked). Fact ids are short kebab-case names, e.g. seno-bent-finger.
    shows: list[str] = Field(default_factory=list)  # facts this scene puts on screen: the viewer now knows them
    learns: dict[str, list[str]] = Field(default_factory=dict)  # character id -> facts they find out here
    relies_on: list[str] = Field(default_factory=list)  # facts the scene needs known: "fact" = the viewer,
    #                                                     "wulan:fact" = that character


class OutlineEpisode(_Strict):
    """What the writers' room has agreed an episode must do, before anyone scripts it.

    Development order: logline and threads (proposal) → beats, questions and scene treatment →
    notes rounds (`revisions`) → the showrunner approves → the script is written from it."""
    number: int = Field(ge=1)
    title: str = ""
    status: Literal["proposal", "approved"] = "proposal"  # only the showrunner sets approved
    logline: str
    threads: list[ThreadBeat] = Field(default_factory=list)
    cliffhanger: str = ""
    question_in: str = ""  # what the viewer is wondering as the episode starts
    question_out: str = ""  # the question they tap "next" to answer
    feeling: str = ""  # what the audience should feel at the cut to black
    beats: Beats = Beats()
    scenes: list[SceneTreatment] = Field(default_factory=list)
    revisions: list[str] = Field(default_factory=list)  # notes rounds: "r2 (showrunner): ..."
    notes: str = ""


class Outline(_Strict):
    acts: list[Act] = Field(default_factory=list)
    episodes: list[OutlineEpisode] = Field(default_factory=list)

    def get(self, number: int) -> OutlineEpisode | None:
        return next((e for e in self.episodes if e.number == number), None)
