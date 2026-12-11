"""Script checks that cost nothing and run before any paid call.

Errors block production; warnings are craft notes for the writers' room.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from .assemble import HANDLE, NEEDS_HANDLE
from . import languages
from .project import Project
from .schema import Episode

BEAT_ORDER = {"open": 0, "advance": 1, "twist": 1, "reveal": 2, "close": 3}


@dataclass
class Issue:
    level: Literal["error", "warning"]
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.level.upper():7} {self.where}: {self.message}"


def _words(text: str) -> int:
    return len([w for w in text.replace("…", " ").split() if any(ch.isalnum() for ch in w)])


def lint_episode(project: Project, ep: Episode) -> list[Issue]:
    s, fmt = project.series, project.series.format
    out: list[Issue] = []
    err = lambda where, msg: out.append(Issue("error", f"{ep.id}{where}", msg))  # noqa: E731
    warn = lambda where, msg: out.append(Issue("warning", f"{ep.id}{where}", msg))  # noqa: E731

    lo, hi = fmt.episode_seconds
    hi = ep.max_seconds or hi  # the showrunner's exception for this episode
    if not lo <= ep.seconds <= hi:
        err("", f"runs {ep.seconds:.1f}s; the format is {lo:.0f}-{hi:.0f}s"
                + (" (this episode's exception)" if ep.max_seconds else ""))
    if not ep.clips:
        err("", "has no clips")
        return out
    if not ep.cliffhanger.strip():
        warn("", "no cliffhanger (fine only for a season finale)")
    if ep.status in ("locked", "in-production", "approved", "published") and not ep.locked_by:
        warn("", f"status is {ep.status} but locked_by is empty: who signed off the script?")
    if project.inline_translations.get(ep.id):
        warn("", f"{len(project.inline_translations[ep.id])} line(s) carry inline `translation:`; move them to "
                 "translations.<lang>.yaml (inline subtitles have no reviewer and never go stale)")
    first = ep.clips[0].shots[0]
    if first.seconds > fmt.hook_seconds:
        warn(f"/{ep.clips[0].id}/{first.id}", f"opening shot lasts {first.seconds:.1f}s; the hook should land within {fmt.hook_seconds:.0f}s")

    seen_ids: set[str] = set()
    sheet_warned: set[str] = set()
    known_threads = {t.id for t in s.threads}
    for tb in ep.threads:
        if tb.thread not in known_threads:
            err("", f"thread {tb.thread!r} is not defined in series.yaml")

    planned = project.outline.get(ep.number)
    if project.outline.episodes and planned is None:
        warn("", "not in outline.yaml: the writers' room has not agreed what this episode must do")
    elif planned:
        want = {(t.thread, t.beat) for t in planned.threads}
        got = {(t.thread, t.beat) for t in ep.threads}
        if want - got:
            warn("", f"outline beats not in the script: {sorted(want - got)}")
        if planned.status != "approved":
            warn("", "its outline entry is still a proposal: the showrunner approves the outline before scripting")
        if planned.scenes:
            want_s = [(sc.id, sc.place) for sc in planned.scenes]
            got_s = [(c.id, c.location) for c in ep.clips]
            if want_s != got_s:
                warn("", f"scenes differ from the treatment: outline {want_s}, script {got_s}")
            for sc, c in zip(planned.scenes, ep.clips):
                if sc.id == c.id and sc.transition_in != c.transition_in:
                    warn(f"/{c.id}", f"transition_in is {c.transition_in}; the treatment says {sc.transition_in}")
    no_size = [f"{c.id}/{sh.id}" for c in ep.clips for sh in c.shots if not sh.size]
    if no_size:
        warn("", f"{len(no_size)} shot(s) without `size:` (e.g. {no_size[:3]}); give each a size, angle and move "
                 "so coverage can be checked (see the camera grammar in the method)")
    prev_clip = None
    for clip in ep.clips:
        cw = f"/{clip.id}"
        _grammar(clip, prev_clip, lambda m, cw=cw: err(cw, m), lambda m, cw=cw: warn(cw, m))
        if ep.status == "draft":  # craft notes for a script still being written; a locked one won't change
            _look(clip, lambda m, cw=cw: warn(cw, m))
        prev_clip = clip
        if clip.id in seen_ids:
            err(cw, "duplicate clip id")
        seen_ids.add(clip.id)
        cmin, cmax = fmt.clip_seconds
        if not cmin <= clip.seconds <= cmax:
            err(cw, f"clip runs {clip.seconds:.1f}s; the video model accepts {cmin:.0f}-{cmax:.0f}s")
        elif clip is not ep.clips[0] and clip.transition_in in NEEDS_HANDLE and clip.seconds + HANDLE > cmax:
            err(cw, f"a {clip.transition_in} renders a {HANDLE:.0f}s handle: {clip.seconds:.0f}s + {HANDLE:.0f}s is over "
                    f"{cmax:.0f}s; shorten the scene or use a cut")
        if clip.location not in project.locations:
            err(cw, f"unknown location {clip.location!r}")
        if clip.location in project.locations and not project.locations[clip.location].sheet \
                and clip.location not in sheet_warned:
            sheet_warned.add(clip.location)
            warn(cw, f"location {clip.location} has no approved sheet; needed before keyframes")
        kfs = [sh.id for sh in clip.shots if sh.keyframe]  # the method, "Keyframe placement"
        if not kfs and clip.transition_in != "continuous":  # continuous opens on the previous clip's last frame
            warn(cw, "no keyframe; the clip will rely on character sheets alone")
        if clip.transition_in == "continuous" and clip.shots and clip.shots[0].keyframe:
            warn(cw, f"{clip.shots[0].id} has a keyframe but the clip opens on the previous clip's last frame "
                     "(continuous): two openings fight; drop it")
        if len(kfs) > 3:
            warn(cw, f"{len(kfs)} keyframes ({', '.join(kfs)}); spend them where the model cannot do it alone: "
                     "the opener, a plot object, a designed image, a lead's beauty frame (the method, "
                     "'Keyframe placement')")
        for cid in clip.characters:
            if cid not in project.cast:
                err(cw, f"unknown character {cid!r}")
                continue
            wid = clip.wardrobe.get(cid)
            if wid is None:
                err(cw, f"no wardrobe chosen for {cid}")
            elif wid not in project.cast[cid].wardrobe:
                err(cw, f"{cid} has no wardrobe {wid!r} (has {sorted(project.cast[cid].wardrobe)})")
            elif not project.cast[cid].sheet_for(wid) and f"{cid}/{wid}" not in sheet_warned:
                sheet_warned.add(f"{cid}/{wid}")
                warn(cw, f"{cid} has no approved sheet for wardrobe {wid!r}; needed before keyframes "
                         f"(`studio sheet character {cid} --wardrobe {wid}`)")
        for cid in clip.wardrobe:
            if cid not in clip.characters:
                warn(cw, f"wardrobe set for {cid}, who is not in any shot")

        shot_ids: set[str] = set()
        for sh in clip.shots:
            sw = f"{cw}/{sh.id}"
            if sh.id in shot_ids:
                err(sw, "duplicate shot id")
            shot_ids.add(sh.id)
            words = sum(_words(l.text) for l in sh.lines)
            if words and words / sh.seconds > fmt.max_words_per_second:
                warn(sw, f"{words} words in {sh.seconds:.1f}s ({words / sh.seconds:.1f}/s) is too dense to land; trim or lengthen")
            for i, line in enumerate(sh.lines):
                lw = f"{sw}/line{i + 1}"
                lp = languages.pack(project.series.dialogue_language)
                if lp.needs_say and not line.say:
                    sug = lp.suggest_say(line.text)
                    if sug != line.text:
                        warn(lw, f"no `say:`: the voices will read {line.text!r} as written, not as {lp.name} is "
                                 f"spoken; suggested `say: {sug}` (a native speaker confirms it on the lines sheet)")
                for x in line.to:
                    if x not in project.cast and x not in ("crowd", "audience", "villagers"):
                        err(lw, f"`to: {x}` is not a character (or crowd/audience/villagers)")
                if line.speaker not in project.cast:
                    err(lw, f"unknown speaker {line.speaker!r}")
                elif not line.who.startswith("vo:") and line.speaker not in sh.characters:
                    err(lw, f"{line.speaker} speaks but is not in the shot (use 'vo:{line.speaker}' for voice-over)")
    _continuity(project, ep, warn)
    return out


# Transitions that tell the viewer time has passed; anything else reads as the same moment continuing.
TIME_JUMPS = {"dissolve", "fade"}


# Sound design that asks for a device's audio makes the video model invent speech (ep004 c01: "the gate clip's
# tinny audio from the phone" came out as made-up language). Voices come only from scripted lines.
DEVICE_AUDIO = re.compile(r"\b(phone|tv|television|radio|video|clip|speaker|recording|broadcast)\b[^.;,]*\b(audio|sound|voice|voices|"
                          r"speech|talk|talking|playing|plays|news)\b|\b(audio|voice|voices|speech)\b[^.;,]*\b(phone|tv|"
                          r"television|radio|video|speaker|recording)\b", re.I)


def _continuity(project: Project, ep: Episode, warn) -> None:
    """Continuity flow: costumes don't change inside one continuous stretch, and the series' signature
    (series.yaml threads with every_episode, e.g. the bell) is in every script."""
    for prev, clip in zip(ep.clips, ep.clips[1:]):
        if clip.transition_in in TIME_JUMPS or prev.time_of_day.strip().lower() != clip.time_of_day.strip().lower():
            continue
        for cid in sorted(set(prev.wardrobe) & set(clip.wardrobe)):
            if prev.wardrobe[cid] != clip.wardrobe[cid]:
                warn(f"/{clip.id}", f"{cid} changes from {prev.wardrobe[cid]!r} to {clip.wardrobe[cid]!r} with no "
                                    f"time jump from {prev.id}: a costume change needs a dissolve, a fade or a new time")
    for clip in ep.clips:
        if DEVICE_AUDIO.search(clip.sound or ""):
            warn(f"/{clip.id}", "sound asks for audio from a device (a phone, TV, radio): the video model fills it with "
                                "invented speech. Keep the device silent, or make its words a scripted line")
    _beauty(project, ep, warn)
    for clip in ep.clips:
        for sh in clip.shots:
            for pid in sh.props:
                if pid not in project.props:
                    warn(f"/{clip.id}/{sh.id}", f"prop {pid!r} is not in the library (series props/*.yaml)")
                elif not project.props[pid].sheet:
                    warn(f"/{clip.id}/{sh.id}", f"prop {pid!r} has no sheet; needed before keyframes")
                elif not sh.keyframe:
                    warn(f"/{clip.id}/{sh.id}", f"props only reach the keyframe; shot has keyframe: false, so {pid!r} is ignored")
    text = " ".join([ep.hook, ep.cliffhanger] + [f"{c.sound} {sh.action} {sh.camera}" for c in ep.clips for sh in c.shots]).lower()
    for t in project.series.threads:
        if t.every_episode and t.cue and t.cue.lower() not in text:
            warn("", f"no {t.cue!r} anywhere in the script: the series' signature ({t.id}) belongs in every episode")


def _beauty(project: Project, ep: Episode, warn) -> None:
    """Audience service: each lead on screen gets at least one shot made with a beauty recipe."""
    b, recipes = project.series.beauty, project.series.recipes
    if ep.number < b.from_episode:
        return
    pretty = {r for r, rec in recipes.items() if rec.beauty}
    shots = [sh for c in ep.clips for sh in c.shots]
    for lead in b.leads:
        if any(lead in sh.characters for sh in shots) and \
                not any(lead in sh.characters and sh.recipe in pretty for sh in shots):
            warn("", f"{lead} is on screen but has no beauty shot: give them one shot with a beauty recipe "
                     f"({', '.join(sorted(pretty)) or 'none defined in series.yaml'}); the method, 'Beauty shots'")
    if ep.number < b.featured_from:
        return
    for lead in b.featured:
        mine = [sh for sh in shots if lead in sh.characters and sh.recipe in pretty]
        if any(lead in sh.characters for sh in shots) and \
                (len(mine) < 2 or not any(sh.keyframe for sh in mine)):
            warn("", f"{lead} is a featured lead: she gets her best shots, at least two beauty shots and one of "
                     f"them keyframed (has {len(mine)}, {sum(sh.keyframe for sh in mine)} keyframed); "
                     f"the method, 'Beauty shots'")


CLOSE = {"cu", "mcu", "ecu", "ots"}


def _grammar(clip, prev, err, warn) -> None:
    """Camera grammar and scene continuity: the craft notes that stop a scene feeling abrupt."""
    if clip.transition_in == "continuous":
        if prev is None:
            err("transition_in: continuous on the first clip: there is no previous scene to continue")
        elif prev.location != clip.location:
            err(f"transition_in: continuous, but the previous clip is at {prev.location}, not {clip.location}")
    elif prev is not None and prev.location == clip.location and clip.transition_in == "cut" \
            and prev.time_of_day == clip.time_of_day:
        warn(f"same place and time as {prev.id} with a hard cut: if it is the same moment, use "
             f"transition_in: continuous so it opens on {prev.id}'s last frame")
    if clip.flow == "cuts":
        for a, b in zip(clip.shots, clip.shots[1:]):
            if a.size and a.size == b.size and a.angle == b.angle and set(a.characters) == set(b.characters):
                warn(f"{a.id} → {b.id}: same size, angle and characters: a jump cut. Change the size by at "
                     "least one step, or the angle, or merge the shots")
            elif a.move and a.move == b.move and a.move != "static" and set(a.characters) != set(b.characters):
                # showrunner note on ep003 c03 s04 -> s05 (clipping insert -> Arga's close-up, both push-ins)
                warn(f"{a.id} → {b.id}: the same move ({a.move}) restarts on a new subject: the cut reads as abrupt. "
                     "Bridge it (the method, 'Linking shots'): carry a foreground element across, cut on an "
                     "action or sound, or make it one move (rack focus / tilt from the object to the face)")
    else:
        if all(sh.move in (None, "static") for sh in clip.shots):
            warn("flow: oner with no camera movement: a continuous take needs a move (follow, track, push-in…)")
        late = [sh.id for sh in clip.shots[1:] if sh.keyframe]
        if late:  # each keyframe is a fixed picture the model must hit: mid-take, it forces a jump
            warn(f"flow: oner with keyframes after the first shot ({', '.join(late)}): the take would jump to them. "
                 "Keyframe only the opening frame (the method, 'Long takes')")
    speakers = {ln.speaker for sh in clip.shots for ln in sh.lines}
    if len(speakers) >= 2 and not any(sh.size in CLOSE for sh in clip.shots if sh.size):
        if any(sh.size for sh in clip.shots):
            warn(f"a dialogue between {sorted(speakers)} with no close-up or over-the-shoulder coverage: "
                 "audiences read the drama in faces")


FACES = {"cu", "mcu", "ecu", "ots", "two"}


def _look(clip, warn) -> None:
    """The fuller camera grammar (the method's camera grammar): motivated light, a colour budget, lenses that
    flatter faces, moves that say where they land."""
    if not clip.light and not all(sh.light for sh in clip.shots):
        warn("no `light:`: name the motivated sources (window, lamp, fire, screen) so the light has a reason")
    if clip.palette is None:
        warn("no `palette:` (main / secondary / accent): one colour budget per scene keeps it from looking generic")
    for sh in clip.shots:
        if sh.lens == "wide" and sh.size in FACES:
            warn(f"{sh.id}: wide lens on a {sh.size}: it bulges faces; use portrait or tele for faces")
        if sh.lines and sh.size in FACES and sh.lens is None:
            warn(f"{sh.id}: dialogue on a {sh.size} with no `lens:`: portrait (50mm) or tele (85mm) for faces")
        if sh.move and sh.move not in ("static", "handheld", "follow", "gimbal") and not sh.move_to:
            warn(f"{sh.id}: {sh.move} with no `move_to:`: say the frame it lands on, or the model wanders")
    if sum(sh.move == "dolly-zoom" for sh in clip.shots) > 1:
        warn("more than one dolly zoom in a scene: it is a once-an-episode effect")


def lint_outline(project: Project) -> list[Issue]:
    """Development checks: an entry headed for approval must be fully developed."""
    out: list[Issue] = []
    known = {t.id for t in project.series.threads}
    for e in project.outline.episodes:
        where = f"outline/ep{e.number:03d}"
        for tb in e.threads:
            if tb.thread not in known:
                out.append(Issue("error", where, f"thread {tb.thread!r} is not defined in series.yaml"))
        if e.question_out and not e.question_out.strip().endswith("?"):
            out.append(Issue("warning", where, "question_out should be the question the viewer is left with"))
        # Questions belong to the season spine (a proposal may carry them); a beat sheet or a scene starts development.
        developed = any([e.scenes, e.beats.hook])
        if not developed:
            continue  # a bare proposal is fine; development starts when someone fills it in
        missing = [k for k, v in e.beats.model_dump().items() if not v.strip()]
        if missing:
            out.append(Issue("warning", where, f"beat sheet incomplete: {missing}"))
        if not e.question_out.strip():
            out.append(Issue("warning", where, "question_out should be the question the viewer is left with"))
        if not e.scenes:
            out.append(Issue("warning", where, "no scene treatment yet"))
        for sc in e.scenes:
            if sc.place not in project.locations:
                out.append(Issue("error", f"{where}/{sc.id}", f"unknown location {sc.place!r}"))
            if "→" not in sc.value and "->" not in sc.value:
                out.append(Issue("warning", f"{where}/{sc.id}", "value should show a shift (\"hope → dread\"): "
                                                                 "a scene where nothing turns is a scene to cut"))
        if e.scenes and e.scenes[0].transition_in not in ("cut", "fade"):
            out.append(Issue("warning", f"{where}/{e.scenes[0].id}", "the first scene has nothing to transition from"))
        if not any(sc.signature for sc in e.scenes):
            out.append(Issue("warning", where, "no signature image: what is this episode's thumbnail?"))
        if e.status == "proposal":
            for sc in e.scenes:
                if sc.reveal and not sc.viewer_knows.strip():
                    out.append(Issue("warning", f"{where}/{sc.id}", "reveal without viewer_knows: run the "
                                     "viewer-knowledge pass (what has the viewer actually seen that this rests on?)"))
    return out + _ledger(project) + _plot(project)


DORMANT_EPISODES = 8  # an open thread untouched for longer than this has gone cold


def _ledger(project: Project) -> list[Issue]:
    """Point of view: a scene may only rely on what the viewer (or that character) has been shown on screen.

    Walks the outline in story order. `shows` adds to what the viewer knows, `learns` to what a character
    knows; `relies_on` ("fact" for the viewer, "who:fact" for a character) must already be known, or shown
    in the same scene. The writers know the bible; the viewer only knows the screen."""
    out: list[Issue] = []
    viewer: dict[str, str] = {}  # fact -> where the viewer saw it
    chars: dict[str, dict[str, str]] = {}
    shown_at: dict[str, str] = {}  # every fact anywhere in the outline -> first place
    for e in sorted(project.outline.episodes, key=lambda x: x.number):
        for sc in e.scenes:
            here = f"ep{e.number:03d}/{sc.id}"
            for f in sc.shows:
                shown_at.setdefault(f, here)
            for who, facts in sc.learns.items():
                for f in facts:
                    shown_at.setdefault(f"{who}:{f}", here)
    for e in sorted(project.outline.episodes, key=lambda x: x.number):
        for sc in e.scenes:
            here = f"ep{e.number:03d}/{sc.id}"
            where = f"outline/{here}"
            for who in sc.learns:
                if who not in project.cast:
                    out.append(Issue("error", where, f"learns: {who!r} is not a character"))
            for f in sc.shows:
                viewer.setdefault(f, here)
            for who, facts in sc.learns.items():
                for f in facts:
                    chars.setdefault(who, {}).setdefault(f, here)
            for need in sc.relies_on:
                who, _, fact = need.rpartition(":")
                known = chars.get(who, {}) if who else viewer
                if fact in known:
                    continue
                subject = f"{who} has" if who else "the viewer has"
                later = shown_at.get(need if who else fact)
                hint = f"; it is only shown later, in {later}" if later else (
                    f"; add it to `learns: {{{who}: [{fact}]}}` where {who} finds out, or show it" if who else
                    "; show it on screen first (an earlier scene's `shows:`), or cut the beat")
                out.append(Issue("error", where, f"relies on {fact!r}, which {subject} never seen{hint}"))
    return out


def _act_of(project: Project, number: int) -> int:
    for i, a in enumerate(project.outline.acts, 1):
        if a.episodes[0] <= number <= a.episodes[1]:
            return i
    return 0


def _plot(project: Project) -> list[Issue]:
    """Season shape: the question chain, act windows for each thread, and threads gone cold."""
    out: list[Issue] = []
    eps = sorted(project.outline.episodes, key=lambda x: x.number)
    threads = {t.id: t for t in project.series.threads}
    for prev, e in zip(eps, eps[1:]):
        if e.number != prev.number + 1 or not (prev.question_out and e.question_in):
            continue
        if _overlap(prev.question_out, e.question_in) < 0.3:
            out.append(Issue("warning", f"outline/ep{e.number:03d}", f"question_in does not pick up ep{prev.number:03d}'s "
                             f"question_out ({prev.question_out!r}): the viewer arrives with that question"))
    last_seen: dict[str, int] = {}
    closed: set[str] = set()
    for e in eps:
        act = _act_of(project, e.number)
        for tb in e.threads:
            t = threads.get(tb.thread)
            if t and act and not tb.early:
                if tb.beat == "open" and t.opens_act and act < t.opens_act:
                    out.append(Issue("warning", f"outline/ep{e.number:03d}", f"thread {t.id!r} opens in act {act}; "
                                     f"the bible opens it in act {t.opens_act}. If that is the plan, record who agreed "
                                     "in the beat's `early:`"))
                if tb.beat in ("reveal", "close") and t.pays_off_act and act < t.pays_off_act:
                    out.append(Issue("error", f"outline/ep{e.number:03d}", f"thread {t.id!r} gets a {tb.beat} in act "
                                     f"{act}; the bible pays it off in act {t.pays_off_act} (`early:` to override)"))
            if tb.thread in last_seen and e.number - last_seen[tb.thread] > DORMANT_EPISODES + 1:
                out.append(Issue("warning", f"outline/ep{e.number:03d}", f"thread {tb.thread!r} returns after "
                                 f"{e.number - last_seen[tb.thread] - 1} episodes away: remind the viewer what it was"))
            last_seen[tb.thread] = e.number
            if tb.beat == "close":
                closed.add(tb.thread)
    if eps:
        end = eps[-1].number
        for tid, n in last_seen.items():
            if tid not in closed and not getattr(threads.get(tid), "every_episode", False) and end - n > DORMANT_EPISODES:
                out.append(Issue("warning", "outline", f"thread {tid!r} untouched since ep{n:03d} "
                                 f"({end - n} episodes): it has gone cold"))
    return out


STOP = set("a an and are as at be but by did do does for from has have he her his how if in is it its of on or "
             "she so that the their them they this to was what when where which who why will with you your".split())


def _content(text: str) -> set[str]:
    words = "".join(ch if ch.isalnum() else " " for ch in text.lower()).split()
    return {w.rstrip("s") for w in words if w not in STOP and len(w) > 2}


def _overlap(asked: str, picked_up: str) -> float:
    """Share of the question's content words that the next episode's question_in carries (paraphrase-tolerant)."""
    want = _content(asked)
    return len(want & _content(picked_up)) / len(want) if want else 1.0


def lint_translations(project: Project, ep: Episode, languages: list[str]) -> list[Issue]:
    """Subtitles are a delivery choice: missing translations block only that language's output."""
    out: list[Issue] = []
    meta = project.translations.get(ep.id, {})
    for lang in languages:
        if lang == project.series.dialogue_language:
            continue
        info = meta.get(lang)
        missing = [f"{c.id}/{sh.id}/{i + 1}" for c in ep.clips for sh in c.shots
                   for i, ln in enumerate(sh.lines) if not ln.translation.get(lang, "").strip()]
        if missing:
            out.append(Issue("error", f"{ep.id}/{lang}", f"{len(missing)} line(s) untranslated (e.g. {missing[:3]}); "
                             f"run `studio translate {ep.id} --lang {lang}`"))
        if info and info["stale"]:
            out.append(Issue("error", f"{ep.id}/{lang}", f"stale translations (script changed since): {info['stale'][:5]}"))
        if info and info["orphaned"]:
            out.append(Issue("warning", f"{ep.id}/{lang}", f"translations for lines that no longer exist: {info['orphaned'][:5]}"))
        if info and info["status"] != "reviewed":
            out.append(Issue("warning", f"{ep.id}/{lang}", "machine draft; a human translator has not reviewed it"))
    return out


def lint_series(project: Project) -> list[Issue]:
    """Episode checks plus cross-episode continuity of the mystery threads."""
    out: list[Issue] = lint_outline(project)
    for ep in project.episodes.values():
        out += lint_episode(project, ep)
        out += [i if i.level == "warning" else Issue("warning", i.where, i.message + " (blocks only this language)")
                for i in lint_translations(project, ep, project.series.subtitle_languages)]

    state: dict[str, int] = {}  # thread -> furthest beat rank so far
    opened_in: dict[str, str] = {}
    for ep in sorted(project.episodes.values(), key=lambda e: e.number):
        for tb in ep.threads:
            rank = BEAT_ORDER[tb.beat]
            if tb.beat != "open" and tb.thread not in state:
                out.append(Issue("error", ep.id, f"thread {tb.thread!r} gets a {tb.beat!r} beat before it is opened"))
            if tb.beat == "open" and tb.thread in state:
                out.append(Issue("error", ep.id, f"thread {tb.thread!r} opened again (first opened in {opened_in[tb.thread]})"))
            if tb.thread in state and state[tb.thread] == 3:
                out.append(Issue("error", ep.id, f"thread {tb.thread!r} continues after it was closed"))
            state[tb.thread] = max(state.get(tb.thread, -1), rank)
            opened_in.setdefault(tb.thread, ep.id)
    eps = sorted(project.episodes.values(), key=lambda e: e.number)
    if eps:
        for ep in eps:
            if not ep.threads:
                out.append(Issue("warning", ep.id, "moves no mystery thread; every episode should open, advance or pay one off"))
    return out
