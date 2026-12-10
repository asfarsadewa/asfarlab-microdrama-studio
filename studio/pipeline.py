"""The production pipeline for one episode.

    voice -> keyframes (+QC, auto re-roll) -> video (+QC, auto re-roll) -> assemble (+final QC)

Every artifact is cached by a hash of its inputs (see state.py). Each generation attempt is a
"take", recorded in the manifest the moment it is paid for and judged afterwards, so a crash or a
judge outage never pays twice for the same render. A take that fails QC is re-rolled up to
qc.max_attempts takes per round; the best take is kept and, if it still fails, the artifact is
"needs-review". Nothing downstream runs on it until a human approves it (studio approve) or
rejects it for another round (studio reject).

Every consumer re-derives the hash its inputs should have and refuses stale ones: a clip rendered
from an older script, or a keyframe approved before its shot changed, blocks with a message
instead of being cut into the episode.
"""
from __future__ import annotations

import re
import getpass
import os
import shutil
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import media, prompts
from .assemble import EDIT_VERSION, HANDLE, NEEDS_HANDLE, TimedLine, cut_episode
from .project import Project, ProjectError
from .providers.base import Providers, Result
from .qc import checks as qc
from .schema import Clip, Episode, Line, Shot
from .state import GOOD, Manifest, content_hash, file_sha

STAGES = ("voice", "keyframes", "video", "assemble")
KEYFRAME_SIZE = (1088, 1920)
EST_IMAGE_USD = 0.30
EST_VIDEO_USD_PER_S = 0.025


class BudgetError(Exception):
    pass


class BlockedError(Exception):
    """Upstream artifacts need a human decision, or a stage needs to run, before this one can."""


@dataclass
class KeyframeSpec:
    key: str
    h: str
    prompt: str
    refs: list[Path]


@dataclass
class ClipSpec:
    key: str
    h: str
    prompt: str
    refs: prompts.VideoRefs
    seconds: int
    resolution: str
    head: float = 0.0


def whoami() -> str:
    return os.environ.get("STUDIO_USER") or getpass.getuser()


def silence_windows(clip: Clip, timed: list[dict]) -> list[tuple[float, float]]:
    """Where the edit mutes a clip, in seconds from the clip file's start, for each `silence` shot.
    The script places the shot between two lines; the render stretches or squeezes that gap, so the shot's
    span is mapped linearly from the script gap onto the heard gap (lines as transcribed). Never over a line."""
    out = []
    by_idx = {t["idx"]: t for t in timed}
    t, n, spans = 0.0, 0, []  # (shot, script start, script end, lines before it)
    for sh in clip.shots:
        spans.append((sh, t, t + sh.seconds, n))
        t, n = t + sh.seconds, n + len(sh.lines)
    total = t
    line_at = {}  # line idx -> (script start, script end) of its shot
    for sh, a, b, before in spans:
        for k in range(len(sh.lines)):
            line_at[before + k] = (a, b)
    for sh, a, b, before in spans:
        if not sh.silence:
            continue
        prev, nxt = before - 1, before + len(sh.lines)
        s0 = line_at[prev][1] if prev in line_at else 0.0
        s1 = line_at[nxt][0] if nxt in line_at else total
        h0 = by_idx[prev]["end"] if prev in by_idx else s0
        h1 = by_idx[nxt]["start"] if nxt in by_idx else h0 + (s1 - s0)
        if h1 <= h0 or s1 <= s0:
            continue
        k = (h1 - h0) / (s1 - s0)
        w0, w1 = h0 + (a - s0) * k, h0 + (b - s0) * k
        out.append((round(max(w0, h0 + 0.2), 3), round(min(w1, h1 - 0.2), 3)))
    return [w for w in out if w[1] > w[0]]


def keyframe_score_keys(sh) -> list[str]:
    """What a keyframe is judged on. An insert or ECU of hands and an object shows no costume to check:
    ep005's ring close-up was held three times on "wardrobe not visible" (3.8 against 4.0)."""
    keys = ["identity", "wardrobe", "setting", "action", "artifacts", "single_frame"]
    if sh.size in ("insert", "ecu"):
        keys.remove("wardrobe")
    if not sh.characters:
        keys.remove("identity")
        if "wardrobe" in keys:
            keys.remove("wardrobe")
    return keys


class Pipeline:
    def __init__(self, project: Project, providers: Providers | None, ledger=None,
                 allow_over_budget: bool = False, log: Callable[[str], None] = print):
        self.p, self.prov = project, providers
        self.ledger = ledger or project.ledger()
        self.allow_over_budget, self.log = allow_over_budget, log
        # Re-judge held artifacts' existing takes with the current judge (after a judge fix): QC decides again,
        # nothing new is rendered, and nothing is approved on anyone's behalf.
        self.rejudge = False

    # --- helpers ---------------------------------------------------------------------

    def manifest(self, ep: Episode) -> Manifest:
        return self.p.manifest(ep.id)

    def _charge(self, ep: Episode, artifact: str, r: Result, note: str = "") -> None:
        self.ledger.add(series=self.p.series.id, episode=ep.id, artifact=artifact, model=r.model, units=r.units,
                        unit=r.unit, usd=r.usd, request_id=r.request_id, note=note)

    def _guard(self, ep: Episode, estimate: float, what: str) -> None:
        spent = self.ledger.spent(self.p.series.id, ep.id)
        cap = getattr(ep, "budget_usd", None) or self.p.series.budget.per_episode_usd
        if spent + estimate > cap and not self.allow_over_budget:
            raise BudgetError(f"{ep.id}: {what} would bring spend to ${spent + estimate:.2f}, over the "
                              f"${cap:.2f} episode budget (spent ${spent:.2f}). Re-run with --allow-over-budget to proceed.")

    def _sheet(self, rel: str | None, what: str) -> Path:
        if self.p.fake:  # dry runs work before any sheet is approved
            path = self.p.renders / "sheets" / f"{what.replace(' ', '-')}.png"
            if not path.exists():
                from .providers.fake import _png
                _png(path, 16, 16, (90, 90, 90))
            return path
        if not rel:
            raise ProjectError(f"{what} has no approved reference sheet yet; generate one with `studio sheet` and "
                               "set `sheet:` in its YAML once approved")
        path = self.p.root / rel
        if not path.exists():
            raise ProjectError(f"{what}: sheet {path} does not exist")
        return path

    def _char_sheet(self, cid: str, clip: Clip) -> Path:
        w = clip.wardrobe.get(cid)
        return self._sheet(self.p.cast[cid].sheet_for(w), f"character {cid}" + (f" ({w})" if w else ""))

    def _scored(self, task: str, prompt: str, media_: list[Path], expected: dict, keys: list[str],
                minimum: float, label: str) -> list[qc.Check]:
        """Judge scores are noisy near the threshold: a borderline verdict is asked twice more and
        each score is the median of the three, so a take is neither re-rolled nor passed on one coin-flip."""
        def ask() -> dict:  # the judge sometimes wraps its one JSON object in a list
            r = self.prov.judge.ask(task, prompt, media_, expected)
            return next((x for x in r if isinstance(x, dict)), {}) if isinstance(r, list) else r

        verdicts = [ask()]
        vals = qc.flatten_scores(verdicts[0], keys)
        if abs(sum(vals.values()) / len(vals) - minimum) < 0.5 or min(vals.values()) in (2.0, 3.0):
            verdicts += [ask() for _ in range(2)]
        if len(verdicts) == 1:
            return qc.scores(verdicts[0], keys, minimum, label)
        flat = [qc.flatten_scores(v, keys) for v in verdicts]
        median = {k: sorted(f.get(k, 0.0) for f in flat)[1] for k in flat[0]}
        problems = sorted({p for v in verdicts for p in v.get("problems", [])})
        checks = qc.scores({**median, "problems": problems}, list(median), minimum, label)
        return checks + [qc.Check(f"{label}_rejudged", True, "borderline: median of 3 verdicts", severity="warn")]

    def _use(self, m: Manifest, key: str, h: str | None, what: str) -> dict:
        """The record a downstream stage is about to consume: good, current, on disk, and untampered."""
        rec = m.get(key)
        if not rec or rec.get("status") not in GOOD:
            raise BlockedError(f"{what} is {rec.get('status') if rec else 'not generated'}; run its stage or "
                               f"`studio approve` it first")
        if h is not None and rec.get("hash") != h:
            raise BlockedError(f"{what} is stale: its script or references changed since it was made; re-run its stage")
        if not m.files_exist(rec):
            raise BlockedError(f"{what}: {rec.get('path')} is missing on disk (fresh clone or cleaned renders/); "
                               "re-run its stage")
        if rec.get("approved_sha") and file_sha(m.abs(rec["path"])) != rec["approved_sha"]:
            raise BlockedError(f"{what}: {rec['path']} changed on disk after it was approved; re-review it")
        return rec

    def _produce(self, ep: Episode, m: Manifest, key: str, h: str, est_usd: float, out_stem: Path, suffix: str,
                 generate: Callable[[Path, list[str]], Result],
                 judge: Callable[[Path], tuple[list[qc.Check], dict]]) -> dict:
        """Generate, judge, re-roll; keep the best take. Returns the manifest record.

        A take is recorded right after it is paid for, so: a provider error spends no allowance; a judge
        error loses no render (the next run judges the take on disk); and a re-roll never overwrites a take.
        """
        max_attempts = self.p.series.qc.max_attempts

        def judge_take(t: dict) -> None:
            checks, extra = judge(m.abs(t["path"]))
            m.judge_take(key, t["n"], qc=[c.as_dict() for c in checks], passed=qc.passed(checks),
                         fails=sum(1 for c in checks if not c.ok and c.severity == "fail"), extra=extra)
            fails = [f"{c.name} ({c.detail})" for c in checks if not c.ok and c.severity == "fail"]
            self.log(f"  {key} take {t['n']}: " + ("ok" if not fails else "failed QC: " + "; ".join(fails)))

        for t in m.takes(key, h):  # paid for in an earlier, interrupted run; or held, and the judge has changed
            if ("qc" not in t or self.rejudge) and m.abs(t["path"]).exists():
                judge_take(t)
        while True:
            takes = [t for t in m.takes(key, h) if m.abs(t["path"]).exists()]
            if any(t.get("passed") for t in takes) or len(takes) >= max_attempts:
                break
            self._guard(ep, est_usd, key)
            n = m.next_take(key)
            out = out_stem.with_name(f"{out_stem.name}-{h[:8]}-t{n}{suffix}")
            out.parent.mkdir(parents=True, exist_ok=True)
            # tell the next take what went wrong with this round's earlier ones
            notes = sorted({q["detail"] for t in takes for q in t.get("qc", []) if not q["ok"] and q["severity"] == "fail"})
            r = generate(out, notes)
            self._charge(ep, key, r, note=f"take {n}")
            m.add_take(key, {"n": n, "hash": h, "path": out, "url": r.url, "request_id": r.request_id, "usd": r.usd})
            judge_take(next(t for t in m.takes(key, h) if t["n"] == n))
        takes = [t for t in m.takes(key, h) if "qc" in t and m.abs(t["path"]).exists()]
        best = min(takes, key=lambda t: (not t["passed"], t["fails"], -t["n"]))
        rec = m.record(key, hash=h, status="done" if best["passed"] else "needs-review", path=m.abs(best["path"]),
                       take=best["n"], url=best.get("url", ""), request_id=best.get("request_id", ""),
                       qc=best["qc"], attempts=len(takes), **best.get("extra", {}))
        return self._delegate(ep, m, key, rec) or rec

    def _delegate(self, ep: Episode, m: Manifest, key: str, rec: dict) -> dict | None:
        """Under the showrunner's standing rule (series.yaml `delegate:`), accept a held take whose only failure
        is a judge mean just under the pass mark. Logged as the delegate's decision. None if the rule says no."""
        d = self.p.series.delegate
        if not (d.may_accept_held and d.set_by) or rec.get("status") != "needs-review" or not m.files_exist(rec):
            return None
        fails = [c for c in rec.get("qc", []) if not c["ok"] and c.get("severity", "fail") == "fail"]
        if not fails or any(not c["name"].endswith("_score") for c in fails):
            return None  # something other than the overall judge mean failed: a person decides
        minimum = {"keyframe": self.p.series.qc.keyframe_min_score, "clip": self.p.series.qc.clip_min_score}
        for c in fails:
            mean = re.match(r"mean ([\d.]+)", c.get("detail", ""))
            floor = minimum.get(c["name"].removesuffix("_score"))
            if not mean or floor is None or float(mean.group(1)) < floor - d.mean_margin:
                return None
        note = (f"accepted under the showrunner's standing rule ({d.set_by}); held only on judge mean: "
                + "; ".join(c["detail"][:80] for c in fails))
        self.log(f"  {key}: accepted by {d.who} under the standing rule")
        return self.decide(ep, key, True, note, by=d.who, role="delegate")

    def _waiting(self, m: Manifest, key: str, h: str, ep: Episode | None = None) -> bool:
        """A human has to decide on this artifact before anything is generated for it again."""
        rec = m.get(key) or {}
        if self.rejudge:  # re-score its existing takes with the current judge instead (no new renders)
            return False
        held = rec.get("hash") == h and rec.get("status") == "needs-review" and m.files_exist(rec)
        return held and not (ep is not None and self._delegate(ep, m, key, rec))

    # --- input specs (shared by the stages, plan, assemble and decide) -----------------

    def _tts_voiced(self, clip: Clip) -> bool:
        speakers = {ln.speaker for sh in clip.shots for ln in sh.lines}
        return bool(speakers) and all(self.p.cast[s].voice.provider == "gemini-tts" for s in speakers)

    def _voice_spec(self, clip: Clip, sh: Shot, i: int, ln: Line) -> tuple[str, str]:
        c = self.p.cast[ln.speaker]
        return (f"voice/{clip.id}/{sh.id}/{i + 1}",
                content_hash(ln.spoken, ln.delivery, c.voice, self.p.series.models.tts, self.p.series.dialogue_language))

    def _dialogue_source(self, clip: Clip) -> str:
        return content_hash([self._voice_spec(clip, sh, i, ln) for sh in clip.shots for i, ln in enumerate(sh.lines)],
                            [sh.seconds for sh in clip.shots])

    def _keyframe_spec(self, ep: Episode, clip: Clip, sh: Shot) -> KeyframeSpec:
        refs, labels = [], []
        for cid in sh.characters:
            refs.append(self._char_sheet(cid, clip))
            labels.append(f"character sheet of {self.p.cast[cid].name.upper()}")
        loc = self.p.locations[clip.location]
        refs.append(self._sheet(loc.sheet, f"location {loc.id}"))
        labels.append(f"location reference: {loc.name}")
        for pid in sh.props:  # plot objects: the same ring, the same cloth, in every shot
            pr = self.p.props[pid]
            refs.append(self._sheet(pr.sheet, f"prop {pr.id}"))
            labels.append(f"prop reference: {pr.name} ({pr.look}); match its shape, colour and pattern exactly")
        prompt = prompts.keyframe_prompt(self.p, ep, clip, sh, labels)
        return KeyframeSpec(f"keyframe/{clip.id}/{sh.id}", content_hash(prompt, refs, self.p.series.models.image),
                            prompt, refs)

    def _clip_spec(self, ep: Episode, m: Manifest, clip: Clip, resolution: str) -> ClipSpec:
        """Needs current, good keyframes (and dialogue track, for TTS-voiced clips): blocks otherwise."""
        kfs = {}
        for sh in clip.shots:
            if sh.keyframe:
                spec = self._keyframe_spec(ep, clip, sh)
                kfs[sh.id] = m.abs(self._use(m, spec.key, spec.h, f"keyframe {clip.id}/{sh.id}")["path"])
        track = None
        if self._tts_voiced(clip):
            if not m.get(f"dialogue/{clip.id}"):
                raise BlockedError(f"{clip.id} is voiced by TTS but has no dialogue track yet; run the voice stage first")
            rec = self._use(m, f"dialogue/{clip.id}", None, f"dialogue track for {clip.id}")
            if rec.get("source") != self._dialogue_source(clip):
                raise BlockedError(f"dialogue track for {clip.id} is stale (lines changed); run the voice stage")
            track = m.abs(rec["path"])
        sheets = {cid: self._char_sheet(cid, clip) for cid in clip.characters}
        loc = self.p.locations[clip.location]
        idx = ep.clips.index(clip)
        prev_frame = None
        if clip.transition_in == "continuous" and idx:
            prev = ep.clips[idx - 1]
            pspec = self._clip_spec(ep, m, prev, (m.get(f"clip/{prev.id}") or {}).get("resolution") or resolution)
            prev_frame = self._last_frame(ep, m.abs(self._use(m, pspec.key, pspec.h, f"clip {prev.id}")["path"]))
        head = HANDLE if idx and clip.transition_in in NEEDS_HANDLE else 0.0
        refs = prompts.video_refs(self.p, clip, sheets, self._sheet(loc.sheet, f"location {loc.id}"), kfs, track,
                                  prev_frame)
        prompt = prompts.video_prompt(self.p, ep, clip, refs, head)
        seconds = max(2, round(clip.seconds + head))
        if seconds > self.p.series.format.clip_seconds[1]:
            raise ProjectError(f"clip {clip.id}: {clip.seconds:.0f}s plus a {head:.0f}s handle for its "
                               f"{clip.transition_in} is over the {self.p.series.format.clip_seconds[1]:.0f}s limit")
        s = self.p.series
        h = content_hash(prompt, [p for p, _ in refs.images], refs.audio, s.models.video, resolution, seconds)
        return ClipSpec(f"clip/{clip.id}", h, prompt, refs, seconds, resolution, head)

    def _last_frame(self, ep: Episode, clip_file: Path) -> Path:
        """The previous scene's final frame, for a continuous scene to open on."""
        out = self.p.render_dir(ep.id) / "frames" / f"last-{clip_file.stem}.png"
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            media.ffmpeg("-sseof", "-0.1", "-i", str(clip_file), "-frames:v", "1", "-update", "1", str(out))
        return out

    # --- stages ----------------------------------------------------------------------

    def voice(self, ep: Episode) -> None:
        """Per-line TTS for characters with a fixed voice, then one dialogue track per clip."""
        m, out, s = self.manifest(ep), self.p.render_dir(ep.id) / "voice", self.p.series
        for clip in ep.clips:
            if not self._tts_voiced(clip):
                continue  # the video model voices this clip
            placed, t0 = [], 0.0
            for sh in clip.shots:
                cursor = t0 + 0.3
                for i, ln in enumerate(sh.lines):
                    c = self.p.cast[ln.speaker]
                    key, h = self._voice_spec(clip, sh, i, ln)
                    if not m.is_fresh(key, h):
                        if self._waiting(m, key, h, ep):
                            raise BlockedError(f"voice line {key} needs review: "
                                               f"{[q for q in m.get(key)['qc'] if not q['ok']]}")
                        style = ", ".join(x for x in (c.voice.style, ln.delivery) if x)

                        def gen(path: Path, notes: list[str], ln=ln, c=c, style=style) -> Result:
                            return self.prov.tts.speak(ln.spoken, c.voice.voice or "", style,
                                                       prompts.language_name(s.dialogue_language), path)

                        def judge(path: Path, ln=ln) -> tuple[list[qc.Check], dict]:
                            heard = self.prov.judge.ask("voice", prompts.voice_judge_prompt(s.dialogue_language),
                                                        [path], {"text": ln.spoken})
                            return qc.voice_line(heard, ln.spoken, _wav_seconds(path), s.qc, s.dialogue_language), {}

                        rec = self._produce(ep, m, key, h, 0.0, out / key.replace("/", "-"), ".wav", gen, judge)
                        if rec["status"] not in GOOD:
                            raise BlockedError(f"voice line {key} failed QC after {rec.get('attempts')} takes; "
                                               f"approve or rewrite it: {[q for q in rec['qc'] if not q['ok']]}")
                    path = m.abs(m.get(key)["path"])
                    placed.append((path, cursor))
                    cursor += _wav_seconds(path) + 0.35
                t0 += sh.seconds
            key = f"dialogue/{clip.id}"
            h = content_hash([(p, round(t, 2)) for p, t in placed], clip.seconds)
            if m.is_fresh(key, h):
                continue
            track = out / f"{clip.id}-dialogue-{h[:8]}.wav"
            ins = sum((["-i", str(p)] for p, _ in placed), [])
            delays = ";".join(f"[{i}:a]adelay={int(t * 1000)}:all=1[d{i}]" for i, (_, t) in enumerate(placed))
            mix = "".join(f"[d{i}]" for i in range(len(placed)))
            media.ffmpeg(*ins, "-filter_complex", f"{delays};{mix}amix=inputs={len(placed)}:normalize=0,"
                         f"apad=whole_dur={clip.seconds}[a]", "-map", "[a]", "-ar", "48000", str(track))
            m.record(key, hash=h, status="done", path=track, source=self._dialogue_source(clip))
            self.log(f"  {key}: built")

    def keyframes(self, ep: Episode) -> None:
        m, s = self.manifest(ep), self.p.series
        for clip in ep.clips:
            for sh in clip.shots:
                if not sh.keyframe:
                    continue
                spec = self._keyframe_spec(ep, clip, sh)
                if m.is_fresh(spec.key, spec.h) or self._waiting(m, spec.key, spec.h, ep):
                    continue
                judge_prompt = prompts.keyframe_judge_prompt(self.p, clip, sh, len(spec.refs))

                def gen(out: Path, notes: list[str], spec=spec) -> Result:
                    return self.prov.image.generate(prompts.with_feedback(spec.prompt, notes), spec.refs,
                                                    KEYFRAME_SIZE, out)

                def judge(out: Path, spec=spec, sh=sh, judge_prompt=judge_prompt) -> tuple[list[qc.Check], dict]:
                    return (self._scored("keyframe", judge_prompt, [*spec.refs, out], {"action": sh.keyframe_moment or sh.action},
                                         keyframe_score_keys(sh), s.qc.keyframe_min_score, "keyframe"),
                            {"prompt": spec.prompt})

                self._produce(ep, m, spec.key, spec.h, EST_IMAGE_USD,
                              self.p.render_dir(ep.id) / "keyframes" / f"{clip.id}-{sh.id}", ".png", gen, judge)

    def video(self, ep: Episode, resolution: str | None = None) -> None:
        m, s = self.manifest(ep), self.p.series
        res = resolution or s.format.draft_resolution
        for clip in ep.clips:
            spec = self._clip_spec(ep, m, clip, res)
            if m.is_fresh(spec.key, spec.h) or self._waiting(m, spec.key, spec.h, ep):
                continue
            scripted = prompts.scripted_lines(clip)

            def gen(out: Path, notes: list[str], spec=spec) -> Result:
                return self.prov.video.generate(prompts.with_feedback(spec.prompt, notes),
                                                [p for p, _ in spec.refs.images], spec.refs.audio,
                                                spec.seconds, spec.resolution, s.format.aspect_ratio, out)

            def judge(out: Path, clip=clip, spec=spec, scripted=scripted) -> tuple[list[qc.Check], dict]:
                checks = qc.technical_clip(out, spec.seconds, spec.resolution, s.qc)
                timed: list[dict] = []
                if scripted:
                    speakers = [ln.speaker for sh in clip.shots for ln in sh.lines]
                    heard = self.prov.judge.ask("dialogue", prompts.dialogue_judge_prompt(self.p, clip), [out],
                                                {"lines": scripted, "speakers": speakers})
                    dchecks, timed = qc.dialogue(heard, scripted, s.qc, s.dialogue_language, speakers)
                    checks += dchecks
                people = ["identity", "wardrobe"] if clip.characters else []  # an empty shot has no one to match
                checks += self._scored("clip", prompts.clip_judge_prompt(self.p, clip, spec.refs),
                                       [*(p for p, _ in spec.refs.images), out], {"characters": clip.characters},
                                       [*people, "continuity", "follows_shots", "artifacts"],
                                       s.qc.clip_min_score, "clip")
                return checks, {"timed": timed, "resolution": spec.resolution, "prompt": spec.prompt, "head": spec.head}

            self._produce(ep, m, spec.key, spec.h, spec.seconds * EST_VIDEO_USD_PER_S,
                          self.p.render_dir(ep.id) / "clips" / clip.id, ".mp4", gen, judge)

    def assemble(self, ep: Episode, languages: list[str] | None = None) -> dict:
        """Cut the episode. `languages` is the delivery directive (default: series.yaml); a language whose
        translations are missing or stale is skipped with a message, never blocking the others."""
        from .lint import lint_translations

        m, s = self.manifest(ep), self.p.series
        wanted = [l for l in (languages if languages is not None else s.subtitle_languages) if l != s.dialogue_language]
        ready = []
        for lang in wanted:
            blockers = [i for i in lint_translations(self.p, ep, [lang]) if i.level == "error"]
            if blockers:
                self.log(f"  subtitles {lang}: skipped: " + "; ".join(i.message for i in blockers))
            else:
                ready.append(lang)
        clips, timed, heads, mutes = [], [], [], []
        for clip in ep.clips:
            prev = m.get(f"clip/{clip.id}") or {}
            spec = self._clip_spec(ep, m, clip, prev.get("resolution") or s.format.draft_resolution)
            rec = self._use(m, spec.key, spec.h, f"clip {clip.id}")
            clips.append(m.abs(rec["path"]))
            heads.append(spec.head)
            lines = [ln for sh in clip.shots for ln in sh.lines]
            timed.append([TimedLine(t["start"], t["end"], lines[t["idx"]].text,
                                    {l: lines[t["idx"]].translation.get(l, "") for l in ready})
                          for t in rec.get("timed", [])])
            mutes.append(silence_windows(clip, rec.get("timed", [])))
        music = (self.p.root / ep.music) if ep.music else None
        key = "episode"
        transitions = [c.transition_in for c in ep.clips]
        h = content_hash(clips, [[(t.start, t.end, t.text, t.translations) for t in c] for c in timed], music,
                         s.title, ep.title, s.end_card, ready, transitions, heads, EDIT_VERSION,
                         *([ep.max_seconds] if ep.max_seconds else []),  # an exception re-cuts; others keep their hash
                         *([mutes] if any(mutes) else []))
        cap = qc.share_cap_mb(s.format, s.qc, ep.max_seconds)
        if m.is_fresh(key, h):
            return m.get(key)
        rd = self.p.render_dir(ep.id)
        cut = cut_episode(s, ep, clips, timed, music, ready, rd / "cut", rd, cap, transitions, heads, mutes)
        checks = qc.episode_final(cut.master, s.format, s.qc, share=False, max_seconds=ep.max_seconds) + qc.subtitles(cut.lines, ready)
        for lang, share in cut.shares.items():
            checks += [qc.Check(f"{c.name}_{lang}", c.ok, c.detail, c.severity)
                       for c in qc.episode_final(share, s.format, s.qc, share=True, max_seconds=ep.max_seconds) if c.name in ("share_size", "loudness")]
        shutil.rmtree(rd / "cut", ignore_errors=True)
        status = "done" if qc.passed(checks) else "needs-review"
        self.log(f"  episode: {status}; master + shares for {ready or 'no subtitle languages'}")
        return m.record(key, hash=h, status=status, path=cut.master, clips=[m.rel(c) for c in clips],
                        shares=dict(cut.shares), srts=dict(cut.srts),
                        languages=ready, skipped_languages=[l for l in wanted if l not in ready],
                        qc=[c.as_dict() for c in checks])

    def run(self, ep: Episode, stages: tuple[str, ...] = STAGES, resolution: str | None = None,
            languages: list[str] | None = None) -> None:
        for stage in STAGES:  # always in pipeline order, whatever order they were asked in
            if stage not in stages:
                continue
            self.log(f"[{ep.id}] {stage}")
            if stage == "video":
                self.video(ep, resolution)
            elif stage == "assemble":
                self.assemble(ep, languages)
            else:
                getattr(self, stage)(ep)

    # --- planning & human decisions ----------------------------------------------------

    def _state(self, m: Manifest, key: str, h: str | None) -> str:
        rec = m.get(key)
        if not rec:
            return "new"
        if h is not None and rec.get("hash") != h:
            return "stale"
        if rec.get("path") and not m.files_exist(rec):
            return "missing"
        return rec.get("status", "?")

    def plan(self, ep: Episode, resolution: str | None = None) -> list[tuple[str, str, float]]:
        """What a full run would generate now, with estimated cost. Makes no paid calls.

        States: new, stale (inputs changed), missing (file gone), needs-review, rejected, done, approved,
        or "after <upstream>" when the hash cannot be known until an upstream artifact exists.
        """
        m, out = self.manifest(ep), []
        res = resolution or self.p.series.format.draft_resolution
        for clip in ep.clips:
            for sh in clip.shots:
                if sh.keyframe:
                    try:
                        spec = self._keyframe_spec(ep, clip, sh)
                        st = self._state(m, spec.key, spec.h)
                    except ProjectError as e:
                        st = "no sheet" if "sheet" in str(e) else "error"
                    out.append((f"keyframe/{clip.id}/{sh.id}", st,
                                0.0 if st in GOOD or st == "needs-review" else EST_IMAGE_USD))
            head = HANDLE if ep.clips.index(clip) and clip.transition_in in NEEDS_HANDLE else 0.0
            key, est = f"clip/{clip.id}", round(clip.seconds + head) * EST_VIDEO_USD_PER_S
            try:
                st = self._state(m, key, self._clip_spec(ep, m, clip, res).h)
            except (BlockedError, ProjectError):
                st = "after upstream"
            out.append((key, st, 0.0 if st in GOOD or st == "needs-review" else est))
        return out

    def current_hash(self, ep: Episode, key: str) -> str | None:
        """The hash an artifact should have for the script as it is now (None if it can't be known)."""
        m = self.manifest(ep)
        try:
            kind, *rest = key.split("/")
            clip = next(c for c in ep.clips if c.id == rest[0]) if rest else None
            if kind == "keyframe":
                return self._keyframe_spec(ep, clip, next(sh for sh in clip.shots if sh.id == rest[1])).h
            if kind == "clip":
                rec = m.get(key) or {}
                return self._clip_spec(ep, m, clip, rec.get("resolution") or self.p.series.format.draft_resolution).h
            if kind == "voice":
                sh = next(sh for sh in clip.shots if sh.id == rest[1])
                i = int(rest[2]) - 1
                return self._voice_spec(clip, sh, i, sh.lines[i])[1]
        except (StopIteration, IndexError, BlockedError, ProjectError):
            return None
        return None

    def decide(self, ep: Episode, key: str, approve: bool, note: str = "", by: str = "", role: str = "") -> dict:
        m = self.manifest(ep)
        rec = m.get(key)
        if not rec:
            raise ProjectError(f"{ep.id} has no artifact {key!r}; see `studio status {ep.id}`")
        by = by or whoami()
        h = rec.get("hash", "")
        if approve:
            path = m.abs(rec.get("path"))
            if not path or not path.exists():
                raise ProjectError(f"{key}: nothing on disk to approve ({rec.get('path') or 'no take'})")
            cur = self.current_hash(ep, key)
            if cur is not None and cur != h:
                raise ProjectError(f"{key} was made from an older script or references; re-run its stage "
                                   "and review the new take instead")
            sha = file_sha(path)
            self.p.decisions(ep.id).add(episode=ep.id, artifact=key, decision="approve", by=by, role=role,
                                        note=note, hash=h, file=rec["path"], file_sha=sha, take=rec.get("take"))
            return m.record(key, status="approved", note=note, approved_by=by, approved_role=role, approved_sha=sha)
        self.p.decisions(ep.id).add(episode=ep.id, artifact=key, decision="reject", by=by, role=role, note=note,
                                    hash=h, file=rec.get("path"), take=rec.get("take"))

        def reject(r: dict) -> None:
            for t in r.get("takes", []):
                if t.get("hash") == h:
                    t["rejected"] = True  # a new round of takes; the rejected ones stay on disk and on record
            r.update(status="rejected", note=note, hash="", approved_sha="")
        return m.update(key, reject)


def _wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()
