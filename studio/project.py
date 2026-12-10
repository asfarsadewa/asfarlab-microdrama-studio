"""Load a series directory from disk.

Layout:
    series/<id>/series.yaml
    series/<id>/cast/<character>.yaml           (+ sheets/<character>*.png once approved)
    series/<id>/locations/<location>.yaml
    series/<id>/episodes/epNNN/episode.yaml
    series/<id>/episodes/epNNN/manifest.json    (written by the pipeline; tracked in git)
Rendered media goes to renders/<series>/<episode>/ (git-ignored).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .schema import Character, Episode, Location, MusicVideo, Prop, Outline, Series, Translations, line_key
from .state import DecisionLog, Ledger, Manifest


class ProjectError(Exception):
    pass


def _load_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ProjectError(f"{path}: invalid YAML: {e}") from e
    if not isinstance(data, dict):
        raise ProjectError(f"{path}: expected a mapping at the top level")
    return data


def _parse(model, path: Path):
    try:
        return model.model_validate(_load_yaml(path))
    except ProjectError:
        raise
    except Exception as e:  # pydantic.ValidationError, with the file name attached
        raise ProjectError(f"{path}: {e}") from e


@dataclass
class Project:
    root: Path  # series/<id>
    series: Series
    cast: dict[str, Character]
    locations: dict[str, Location]
    episodes: dict[str, Episode] = field(default_factory=dict)
    props: dict[str, Prop] = field(default_factory=dict)
    translations: dict[str, dict[str, dict]] = field(default_factory=dict)  # episode -> language -> status/stale info
    # --fake: offline providers write to a sandbox under renders/fake/ (own manifest, ledger, decisions,
    # sheets), so a dry run can never leave fake media in the real cache or spend in the real ledger.
    fake: bool = False
    outline: Outline = field(default_factory=Outline)
    inline_translations: dict[str, list[str]] = field(default_factory=dict)  # episode -> line keys (deprecated)

    @property
    def repo_root(self) -> Path:
        return self.root.parent.parent

    @property
    def renders(self) -> Path:
        return self.repo_root / "renders" / ("fake" if self.fake else "")

    def state_dir(self, ep_id: str) -> Path:
        """Where the episode's manifest and decision log live: tracked in git, or the fake sandbox."""
        return self.render_dir(ep_id) if self.fake else self.episode_dir(ep_id)

    def manifest(self, ep_id: str) -> Manifest:
        return Manifest(self.state_dir(ep_id) / "manifest.json", self.repo_root)

    def decisions(self, ep_id: str) -> DecisionLog:
        return DecisionLog(self.state_dir(ep_id) / "decisions.jsonl")

    def ledger(self) -> Ledger:
        return Ledger((self.renders if self.fake else self.root) / "ledger.csv")

    def episode_dir(self, ep_id: str) -> Path:
        if ep_id.startswith("mv-"):  # music videos keep their manifest beside their brief
            return self.root / "music" / ep_id
        return self.root / "episodes" / ep_id

    def music_video(self, mv_id: str) -> MusicVideo:
        path = self.root / "music" / f"{mv_id}.yaml"
        if not path.exists():
            raise ProjectError(f"no music video at {path}")
        mv = _parse(MusicVideo, path)
        if mv.id != mv_id:
            raise ProjectError(f"{path}: id {mv.id!r} does not match the file name")
        _apply_recipes(self.series, mv, path)
        return mv

    def render_dir(self, ep_id: str) -> Path:
        d = self.renders / self.series.id / ep_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def episode(self, ep_id: str) -> Episode:
        if ep_id not in self.episodes:
            raise ProjectError(f"no episode {ep_id!r}; have {sorted(self.episodes)}")
        return self.episodes[ep_id]

    def sheet_path(self, rel: str | None) -> Path | None:
        return (self.root / rel) if rel else None


def load(root: str | Path, fake: bool = False) -> Project:
    root = Path(root).resolve()
    series = _parse(Series, root / "series.yaml")
    cast = {}
    for p in sorted((root / "cast").glob("*.yaml")):
        c = _parse(Character, p)
        if c.id in cast:
            raise ProjectError(f"{p}: duplicate character id {c.id!r}")
        cast[c.id] = c
    locations = {}
    for p in sorted((root / "locations").glob("*.yaml")):
        loc = _parse(Location, p)
        if loc.id in locations:
            raise ProjectError(f"{p}: duplicate location id {loc.id!r}")
        locations[loc.id] = loc
    props = {}
    for p in sorted((root / "props").glob("*.yaml")):
        pr = _parse(Prop, p)
        if pr.id in props:
            raise ProjectError(f"{p}: duplicate prop id {pr.id!r}")
        props[pr.id] = pr
    episodes, translations, inline = {}, {}, {}
    for p in sorted((root / "episodes").glob("ep*/episode.yaml")):
        ep = _parse(Episode, p)
        if p.parent.name != ep.id:
            raise ProjectError(f"{p}: number {ep.number} does not match folder {p.parent.name}")
        _apply_recipes(series, ep, p)
        episodes[ep.id] = ep
        inline[ep.id] = [line_key(c.id, sh.id, i) for c in ep.clips for sh in c.shots
                         for i, ln in enumerate(sh.lines) if ln.translation]
        translations[ep.id] = _merge_translations(ep, p.parent)
    outline = _parse(Outline, root / "outline.yaml") if (root / "outline.yaml").exists() else Outline()
    return Project(root=root, series=series, cast=cast, locations=locations, episodes=episodes, props=props,
                   translations=translations, fake=fake, inline_translations=inline, outline=outline)


def _apply_recipes(series: Series, ep: Episode, path: Path) -> None:
    """A shot naming a recipe takes the recipe's size/angle/move/lens/speed wherever it leaves them empty;
    the recipe's note joins the shot's camera notes. What the shot sets itself always wins."""
    for clip in ep.clips:
        for sh in clip.shots:
            if not sh.recipe:
                continue
            r = series.recipes.get(sh.recipe)
            if r is None:
                raise ProjectError(f"{path}: {clip.id}/{sh.id} names recipe {sh.recipe!r}; series.yaml has "
                                   f"{sorted(series.recipes)}")
            for f in ("size", "angle", "move", "lens", "speed"):
                if getattr(sh, f) is None and getattr(r, f) is not None:
                    setattr(sh, f, getattr(r, f))
            if r.note:
                sh.camera = ". ".join(x for x in (sh.camera.strip().rstrip("."), r.note.strip().rstrip(".")) if x)


def _merge_translations(ep: Episode, folder: Path) -> dict[str, dict]:
    """Fold translations.<lang>.yaml into each line's `translation`, noting stale and orphaned entries."""
    lines = {line_key(c.id, s.id, i): ln for c in ep.clips for s in c.shots for i, ln in enumerate(s.lines)}
    meta = {}
    for p in sorted(folder.glob("translations.*.yaml")):
        tr = _parse(Translations, p)
        if p.name != f"translations.{tr.language}.yaml":
            raise ProjectError(f"{p}: language {tr.language!r} does not match the file name")
        stale, orphaned = [], []
        for key, t in tr.lines.items():
            ln = lines.get(key)
            if ln is None:
                orphaned.append(key)
            elif t.source.strip() != ln.text.strip():
                stale.append(key)  # the script changed after this was translated: don't use it
            else:
                ln.translation[tr.language] = t.text  # the language file is the source of truth
        meta[tr.language] = {"status": tr.status, "reviewer": tr.reviewer, "stale": stale, "orphaned": orphaned,
                             "file": str(p)}
    return meta
