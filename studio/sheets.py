"""Reference sheets for the cast and location library.

Sheets are candidates until a human approves one by setting `sheet:` in the character or
location YAML. Approved sheets are versioned in git with the bible: they are what keeps a
face the same for hundreds of episodes, so they never live only in renders/.
"""
from __future__ import annotations

from pathlib import Path

from .project import Project, ProjectError
from .providers.base import ImageGen, Result

SHEET_SIZE = (1920, 1088)


def character_prompt(project: Project, cid: str, wardrobe: str | None, anchored: bool = False) -> str:
    c = project.cast[cid]
    wid = wardrobe or next(iter(c.wardrobe))
    if wid not in c.wardrobe:
        raise ProjectError(f"{cid} has no wardrobe {wid!r}")
    same = ("Image 1 is an approved reference sheet of this exact person: keep the face, bone structure, skin, "
            "hair, age and build identical to Image 1. Only the costume changes.\n" if anchored else "")
    return (same + f"Cinematic character reference sheet for the series '{project.series.title}'. Photorealistic. Plain "
            "light-grey studio background, soft even key light. One person only, shown as: a full-body front view, a "
            "full-body three-quarter view, and head-and-shoulders close-ups (front, profile, and one with the "
            "character's signature expression). Consistent face, build and costume in every view. A small clean "
            f"caption '{c.name.upper()}'.\n\nCharacter: {c.name}, {c.role}" + (f", age {c.age}" if c.age else "") +
            f".\nLook: {c.look}\nCostume ({wid}): {c.wardrobe[wid]}\n"
            + (f"Casting: {project.series.casting}\n" if project.series.casting else "")
            + f"Style: {project.series.style}")


def location_prompt(project: Project, lid: str) -> str:
    loc = project.locations[lid]
    return (f"Location reference board for the series '{project.series.title}'. Photorealistic, no people. Four "
            "panels of the same place: a wide establishing view, a reverse angle, a detail of its textures and "
            f"props, and the same wide view at night. Location: {loc.name}. {loc.look}\nStyle: {project.series.style}")


def identity_anchor(project: Project, cid: str, wardrobe: str | None) -> Path | None:
    """An approved sheet of the same character in another costume: every new costume is derived
    from it, so the face stays one person across wardrobes (generated independently, it drifts)."""
    c = project.cast[cid]
    for w, rel in c.sheets.items():
        if w != wardrobe and (project.root / rel).exists():
            return project.root / rel
    return project.root / c.sheet if c.sheet and (project.root / c.sheet).exists() else None


def generate(project: Project, image: ImageGen, kind: str, item_id: str, wardrobe: str | None = None,
             style_refs: list[Path] | None = None, folder: Path | None = None) -> Result:
    folder_arg = folder
    if kind == "character":
        if item_id not in project.cast:
            raise ProjectError(f"no character {item_id!r}")
        prompt = character_prompt(project, item_id, wardrobe, anchored=bool(style_refs))
        folder = project.root / "cast" / "sheets"
        stem = f"{item_id}-{wardrobe or next(iter(project.cast[item_id].wardrobe))}"
    elif kind == "location":
        if item_id not in project.locations:
            raise ProjectError(f"no location {item_id!r}")
        prompt, folder, stem = location_prompt(project, item_id), project.root / "locations" / "sheets", item_id
    else:
        raise ProjectError(f"kind must be character or location, not {kind!r}")
    folder = folder_arg or folder
    folder.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:  # reserve the name atomically: parallel `studio sheet` runs must not overwrite each other's paid candidate
        try:
            (folder / f"{stem}-candidate{n}.png").open("x").close()
            break
        except FileExistsError:
            n += 1
    out = folder / f"{stem}-candidate{n}.png"
    try:
        return image.generate(prompt, style_refs or [], SHEET_SIZE, out)
    except BaseException:
        if out.exists() and out.stat().st_size == 0:
            out.unlink()
        raise
