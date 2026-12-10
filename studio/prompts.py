"""Prompt composition: pure functions from the bible + script to model prompts.

Keeping this pure (no I/O) means a prompt change is visible in a diff, testable, and part of
each artifact's hash, so changing the house style re-renders exactly what it affects.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .project import Project
from .schema import ANGLES, LENSES, MOVES, PRECISE, SIZES, SPEEDS, Clip, Episode, Shot

from .languages import language_name, pack


def _tells_hint(code: str) -> str:
    p = pack(code)
    return f" (for {p.name}, {p.tells_language} words such as {p.tells_example})" if p.tells_example else ""


def _who(project: Project, cid: str, clip: Clip) -> str:
    c = project.cast[cid]
    wardrobe = c.wardrobe.get(clip.wardrobe.get(cid, ""), "")
    return f"{c.name.upper()} ({c.look}; wearing {wardrobe})"


def camera(shot: Shot) -> str:
    """'Medium close-up, low angle, slow push-in. Arga's eye line to the car.'"""
    full = bool(shot.move_to or shot.speed)  # the fully specified grammar: say exactly how the camera travels
    move = (PRECISE.get(shot.move, MOVES[shot.move]) if full else MOVES[shot.move]) if shot.move else ""
    if move and shot.speed:
        move = f"{move}, {SPEEDS[shot.speed]}"
    parts = [SIZES[shot.size] if shot.size else "", ANGLES[shot.angle] if shot.angle else "", move,
             LENSES[shot.lens] if shot.lens else ""]
    head = ", ".join(p for p in parts if p)
    head = head[:1].upper() + head[1:]
    # Fields added after ep001 only add text when set, so older shots keep their prompt (and hash).
    extra = [f"The move ends on: {shot.move_to.strip().rstrip('.')}" if shot.move_to else "",
             f"Light: {shot.light.strip().rstrip('.')}" if shot.light else ""]
    return ". ".join(x for x in (head, shot.camera.strip().rstrip("."), *extra) if x)


def _graded(clip: Clip, shot: Shot) -> bool:
    """A clip or shot written with the full camera grammar (lens, light, palette, move end, recipe). Older
    shots get none of the newer prompt text, so their prompts and render hashes stay as they were."""
    return bool(clip.palette or clip.light or shot.lens or shot.speed or shot.move_to or shot.light or shot.recipe)


def look(clip: Clip) -> str:
    """The scene's motivated light and colour budget; empty for clips that set neither."""
    parts = [f"Light (motivated, every source visible or implied in the place): {clip.light.strip().rstrip('.')}."
             if clip.light else "",
             f"Colour palette: {clip.palette.text()}." if clip.palette else ""]
    return " ".join(p for p in parts if p)


def keyframe_prompt(project: Project, ep: Episode, clip: Clip, shot: Shot, ref_labels: list[str]) -> str:
    s = project.series
    loc = project.locations[clip.location]
    who = "\n".join(f"- {_who(project, cid, clip)}" for cid in shot.characters) or "- nobody in frame"
    refs = "\n".join(f"Image {i + 1}: {label}" for i, label in enumerate(ref_labels))
    return (
        f"A single photorealistic vertical {s.format.aspect_ratio} film frame for the series '{s.title}'.\n"
        + ("One unbroken photograph of one moment: never a storyboard, grid, split screen or panels.\n"
           if _graded(clip, shot) else "")
        + f"Reference images (match faces, builds, costumes and places exactly):\n{refs}\n\n"
        f"Setting: {loc.name}: {loc.look}. Time: {clip.time_of_day}.\n"
        + (f"{look(clip)}\n" if look(clip) else "")
        + f"In frame:\n{who}\n"
        f"Camera: {camera(shot)}.\nMoment: {shot.keyframe_moment or shot.action}\n"
        + (f"Composition notes: {shot.keyframe_notes}\n" if shot.keyframe_notes else "")
        + f"\nStyle: {s.style}\nNo text, captions, subtitles, watermarks or logos."
    )


@dataclass
class VideoRefs:
    images: list[tuple[Path, str]]  # (file, label) in the order the prompt numbers them
    keyframe_index: dict[str, int]  # shot id -> 1-based image number
    audio: list[Path]
    previous_frame: int | None = None  # image number of the previous scene's last frame (continuous)


def video_refs(project: Project, clip: Clip, sheets: dict[str, Path], location_sheet: Path,
               keyframes: dict[str, Path], dialogue_track: Path | None,
               previous_frame: Path | None = None) -> VideoRefs:
    """`sheets`: character id -> the approved sheet for the wardrobe they wear in this clip (every
    character in the clip must have one: a character without a reference drifts)."""
    images: list[tuple[Path, str]] = []
    for cid in clip.characters:
        c = project.cast[cid]
        images.append((sheets[cid], f"character sheet of {c.name.upper()}"))
    images.append((location_sheet, f"location reference: {project.locations[clip.location].name}"))
    prev = None
    if previous_frame:
        images.append((previous_frame, "last frame of the previous scene"))
        prev = len(images)
    kf_index = {}
    for sh in clip.shots:
        if sh.id in keyframes:
            images.append((keyframes[sh.id], f"keyframe for shot {sh.id}"))
            kf_index[sh.id] = len(images)
    return VideoRefs(images=images, keyframe_index=kf_index, audio=[dialogue_track] if dialogue_track else [],
                     previous_frame=prev)


def video_prompt(project: Project, ep: Episode, clip: Clip, refs: VideoRefs, head: float = 0.0) -> str:
    """`head`: seconds of lead-in rendered before Shot 1 (a handle the editor uses for J-cuts and
    dissolves): the opening framing held, atmosphere only, no dialogue."""
    s = project.series
    lang = language_name(s.dialogue_language)
    mv = getattr(ep, "song", None) is not None  # a MusicVideo: picture only, the song is laid on in the edit
    head_line = (f"A shot from the opening music video of '{s.title}', a vertical {s.format.aspect_ratio} "
                 f"live-action romance. Photorealistic, cinematic, poetic. {s.style}" if mv else
                 f"Episode {ep.number} of '{s.title}', a vertical {s.format.aspect_ratio} live-action family drama. "
                 f"Photorealistic, cinematic. {s.style}")
    lines = [head_line,
             f"Total length {clip.seconds + head:.0f} seconds. Location: {project.locations[clip.location].name}, "
             f"{project.locations[clip.location].look}. Time: {clip.time_of_day}."
             + (f" {look(clip)}" if look(clip) else ""),
             "Reference images: " + "; ".join(f"Image {i + 1} is the {label}" for i, (_, label) in enumerate(refs.images)) + ".",
             "Keep every character's face, build and costume exactly as in their character sheet. "
             f"Characters in this clip: " + "; ".join(_who(project, cid, clip) for cid in clip.characters) + "."]
    if s.cinematography:
        lines.append(f"Cinematography: {s.cinematography}")
    if clip.flow == "oner":
        lines.append("This scene is ONE continuous camera take with no cuts: the camera moves fluidly from each "
                     "framing to the next as described, following the characters.")
    else:
        lines.append("This scene is edited coverage: cut cleanly between the shots below, keeping eye lines and "
                     "screen direction consistent across cuts.")
    if refs.previous_frame:
        lines.append(f"The scene continues directly from the previous one: open on exactly the framing, light and "
                     f"positions of Image {refs.previous_frame}, then continue.")
    if mv:
        lines.append("Music video: nobody speaks or sings and mouths stay closed. Graceful, slow, deliberate "
                     "movement; slow motion where a shot asks for it. No text, no logos.")
    elif refs.audio:
        lines.append(f"Audio 1 is the complete dialogue track for this clip, in {lang}. Characters must speak exactly "
                     "the words in Audio 1, lip-synced, at the moments given below; do not add or change dialogue.")
    else:
        lines.append(f"All dialogue is spoken in {lang}, exactly as written, with natural emotion.")
    t = head
    if head:
        lines.append(f"\nLead-in (0-{head:.0f}s): the opening framing of Shot 1, held almost still; ambience only, "
                     "no dialogue, no new action yet.")
    for n, sh in enumerate(clip.shots, 1):
        start, end = t, t + sh.seconds
        anchor = f", starts from Image {refs.keyframe_index[sh.id]}" if sh.id in refs.keyframe_index else ""
        join = "" if n == 1 else (" The camera moves on without cutting." if clip.flow == "oner" else " Cut to:")
        lines.append(f"\nShot {n} ({start:.0f}-{end:.0f}s{anchor}).{join} Camera: {camera(sh)}. {sh.action}")
        for ln in sh.lines:
            speaker = project.cast[ln.speaker].name.upper()
            how = f" ({ln.delivery})" if ln.delivery else ""
            vo = " in voice-over" if ln.who.startswith("vo:") else ""
            to = ", ".join(project.cast[x].name.upper() if x in project.cast else x for x in ln.to)
            lines.append(f'{speaker}{vo} says{" to " + to if to else ""}{how}: "{ln.spoken}"')
        t = end
    if clip.sound:
        lines.append(f"\nSound: {clip.sound}")
    lines.append("No subtitles, captions or on-screen text. No background music under dialogue.")
    return "\n".join(lines)


def with_feedback(prompt: str, notes: list[str]) -> str:
    """A re-roll is told what failed QC in this round's earlier takes. Not part of the artifact hash:
    the inputs are the same, this only steers the next attempt."""
    if not notes:
        return prompt
    return prompt + "\n\nEarlier attempts at this shot were rejected for these problems; avoid them:\n" + \
        "\n".join(f"- {n}" for n in notes[:8])


def scripted_lines(clip: Clip) -> list[str]:
    return [ln.spoken for sh in clip.shots for ln in sh.lines]


def dialogue_judge_prompt(project: Project, clip: Clip) -> str:
    """Blind: the judge is not shown the script, so it cannot 'hear' what it expects to hear.
    The pipeline aligns the transcription with the script itself (qc.checks.align)."""
    lang = language_name(project.series.dialogue_language)
    return (f"This video clip is a drama scene in {lang}. Transcribe every piece of speech you hear, in order, as "
            "separate segments (split at pauses and at every change of speaker). For each segment give start and "
            "end time in seconds, a speaker label (A, B, C... the same letter every time the same voice speaks), "
            "and exactly what was said, in the original language, not translated, spelled as you hear it. Also "
            f"list any words spoken in another language instead of {lang}{_tells_hint(project.series.dialogue_language)}. "
            "Return only JSON: "
            '{"segments":[{"start":1.2,"end":3.4,"speaker":"A","heard":"..."}],"other_language_words":[]}')


def voice_judge_prompt(language_code: str) -> str:
    return (f"Transcribe exactly what is spoken in this audio, in the original language ({language_name(language_code)}), "
            "not translated, spelled as you hear it. Count the distinct speaking voices. List any words that "
            f"belong to another language instead of {language_name(language_code)}{_tells_hint(language_code)}, and any sounds or words added that are not normal speech of a single line "
            "(ad-libs like 'lho', 'ah'). Return only JSON: "
            '{"heard":"...","speakers":1,"other_language_words":[],"ad_libs":[]}')


def keyframe_judge_prompt(project: Project, clip: Clip, shot: Shot, n_refs: int) -> str:
    return (f"You are a continuity supervisor. The first {n_refs} images are approved references (character sheets "
            "and locations). The last image is a newly generated film frame. Score the new frame 1-5 on each: "
            "identity (each person's face and build match their sheet), wardrobe (costumes match), setting "
            "(location matches), action (it shows the visible moment of: "
            + (shot.keyframe_moment or shot.action).replace('"', "'")
            + (" Composition: " + shot.keyframe_notes.replace('"', "'") if shot.keyframe_notes else "")
            + "; judge only what a still image can show, never sound or motion over time), artifacts (5 = no "
            "deformed hands, extra limbs, garbled text or watermarks), and single_frame (5 = one unbroken "
            "photograph; 1 = a storyboard, grid, split screen, collage or several panels). List concrete problems. "
            + " Setting means the frame plausibly belongs to the referenced place: it may show it at another hour, "
            "in close detail or from far away, and must not simply repeat the reference."
            + (" This shot has NO people: score identity and wardrobe 5 unless a person appears (that is a problem)."
               if not shot.characters else "")
            + ' Return only JSON: {"identity":5,"wardrobe":5,"setting":5,"action":5,"artifacts":5,"single_frame":5,'
            '"problems":["..."]}')


def clip_judge_prompt(project: Project, clip: Clip, refs: VideoRefs) -> str:
    """The judge sees the same references the video model was given, then the clip (the last item)."""
    labels = "; ".join(f"Image {i + 1} is the {label}" for i, (_, label) in enumerate(refs.images))
    shots = " ".join(f"Shot {i + 1}: {sh.action}" for i, sh in enumerate(clip.shots))
    who = "; ".join(f"{project.cast[cid].name} ({project.cast[cid].look}; wearing "
                    f"{project.cast[cid].wardrobe.get(clip.wardrobe.get(cid, ''), 'as in the sheet')})"
                    for cid in clip.characters)
    ids = ", ".join(f'"{cid}":5' for cid in clip.characters)
    return ("You are a continuity supervisor. The images are the approved references for this scene ("
            f"{labels}); the video is the newly generated clip. Score the clip 1-5 on each: identity, for each "
            "character separately (their face and build match their character sheet throughout, including "
            "profile and moving shots), wardrobe (costumes and props match the sheets and stay the same), "
            "continuity (setting matches the location reference; nothing morphs, appears or vanishes), "
            "follows_shots (it plays the shot list in order, starting from the keyframes), artifacts (5 = no "
            "glitches, warped hands or bodies, flicker, or on-screen text). List concrete problems with "
            "timestamps. Return only JSON: "
            '{"identity":{' + ids + '},"wardrobe":5,"continuity":5,"follows_shots":5,"artifacts":5,"problems":["..."]}'
            f"\n\nCharacters: {who}\nShot list: {shots}")
