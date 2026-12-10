"""studio: the command line for producing a series.

  studio lint                          check every script and the mystery-thread continuity (free)
  studio board                         the slate: every episode's status, renders, review queue, spend
  studio new 2                         scaffold episodes/ep002/episode.yaml from its outline entry
  studio lines ep001                   the native speaker's dialogue review sheet (markdown)
  studio plan ep001                    what a run would generate now, and its estimated cost (free)
  studio run ep001 [--stages ...]      produce: voice, keyframes, video, assemble (paid)
        [--subs en,zh]                 subtitle languages to deliver (default: series.yaml)
  studio translate ep001 --lang zh     draft missing/stale subtitle translations for review
  studio status ep001                  every artifact's state and QC result
  studio ready ep001                   the delivery checklist: sign-offs, current renders, subtitles
  studio deliver ep001 --by NAME       package the signed-off episode (refuses until ready)
  studio review ep001                  write the HTML review page
  studio approve ep001 clip/c02 --by NAME --role director
                                       accept an artifact as-is (also unblocks needs-review)
  studio reject ep001 clip/c02 --note  send it back for a new round of takes
                                       (every decision is logged in episodes/epNNN/decisions.jsonl)
  studio sheet character arga          generate a reference-sheet candidate (paid)
  studio song opening                  generate a song candidate from music/opening.yaml (paid)
  studio mv plan mv-opening            a music video's renders still to make, and their cost (free)
  studio mv run mv-opening [--stages keyframes]   render its keyframes / clips (paid)
  studio mv approve mv-opening keyframe/m01/s01 --by NAME   accept a held artifact (reject: new takes)
  studio mv cut mv-opening             cut the clips to the approved song, with lyrics and subtitles (free)
  studio costs [--episode ep001] [--by-stage]   spend from the ledger
  studio archive ep001                 back up the episode's renders to R2 (also automatic after a run)
  studio restore ep001                 download every file the manifest mentions that is missing here

Add --fake to use offline providers (no network, no cost). Fake runs live in a sandbox under
renders/fake/ (own manifest, ledger and placeholder sheets) and never touch the real ones. The series is the only folder
under series/; with several, pass --series or set STUDIO_SERIES.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from pathlib import Path

from . import archive, gates, lint, music, review, sheets, translate, writers
from .media import MediaError
from .pipeline import STAGES, BlockedError, BudgetError, Pipeline
from .project import Project, ProjectError, load


def _default_series() -> str:
    found = sorted(p for p in Path("series").glob("*") if (p / "series.yaml").exists())
    return str(found[0]) if len(found) == 1 else "series"
from .providers.base import Providers
from .providers.http import HTTPError


def providers(project: Project, fake: bool) -> Providers:
    if fake:
        from .providers.fake import FakeImage, FakeJudge, FakeTTS, FakeVideo
        return Providers(FakeImage(), FakeVideo(), FakeTTS(), FakeJudge())
    from .providers.fal import FalClient, FalImage, FalVideo
    from .providers.gemini import GeminiJudge, GeminiTTS
    m = project.series.models
    client = FalClient(project.renders / ".uploads.json")
    if m.image.startswith("openai:"):
        from .providers.openai import OpenAIImage
        image = OpenAIImage(m.image.removeprefix("openai:"))
    else:
        image = FalImage(client, m.image)
    return Providers(image, FalVideo(client, m.video), GeminiTTS(m.tts), GeminiJudge(m.judge))


def music_video(project: Project, a: argparse.Namespace) -> int:
    from . import mv as mvmod
    mv = project.music_video(a.id)
    if a.action == "cut":
        r = mvmod.cut(project, mv)
        print(f"{mv.id}: {r.seconds:.1f}s\n  film:  {r.film}\n  clean: {r.clean}")
        if not a.fake and project.series.archive.bucket and project.series.archive.auto:  # the cut is the deliverable
            up, _ = archive.archive(project, mv.id)
            print(f"archived {up} new file(s) to r2://{project.series.archive.bucket}")
        return 0
    if a.action in ("approve", "reject"):
        if not a.artifact:
            print("name the artifact, e.g. keyframe/m01/s01")
            return 2
        rec = Pipeline(project, None, project.ledger()).decide(mv, a.artifact, a.action == "approve", a.note,
                                                               by=a.by, role=a.role)
        print(f"{a.artifact}: {rec['status']}")
        return 0
    errs = mvmod.check(project, mv, media_seconds(mvmod.song_path(project, mv)))
    for e in errs:
        print(f"ERROR {e}")
    pipe = Pipeline(project, providers(project, a.fake) if a.action == "run" else None, project.ledger())
    if a.action == "plan":
        total = 0.0
        for key, status, usd in pipe.plan(mv, a.resolution or project.series.format.final_resolution):
            total += usd
            print(f"{key:28} {status:13} ${usd:.2f}")
        print(f"estimated ${total:.2f} for first attempts (re-rolls cost more); spent so far "
              f"${project.ledger().spent(project.series.id, mv.id):.2f} of ${mv.budget_usd:.2f} budget")
        return 1 if errs else 0
    if errs:
        print("fix these before rendering")
        return 1
    if not a.fake and not mv.approved_by:
        print(f"{mv.id}: the treatment is not approved (`approved_by:` is empty); paid runs wait for the showrunner")
        return 1
    stages = tuple(x.strip() for x in a.stages.split(",") if x.strip())
    if bad := [x for x in stages if x not in ("keyframes", "video")]:
        print(f"unknown stage(s) for a music video: {bad}")
        return 2
    pipe.rejudge = a.rejudge
    if a.clips:  # every cut is a hard cut, so a clip never depends on its neighbour: subsets are independent
        want = {c.strip() for c in a.clips.split(",")}
        if unknown := want - {c.id for c in mv.clips}:
            print(f"unknown clip(s): {sorted(unknown)}")
            return 2
        mv = mv.model_copy(update={"clips": [c for c in mv.clips if c.id in want]})
    try:
        pipe.run(mv, stages, a.resolution or project.series.format.final_resolution)
    finally:
        if not a.fake and project.series.archive.bucket and project.series.archive.auto:
            up, _ = archive.archive(project, mv.id)
            print(f"archived {up} new file(s) to r2://{project.series.archive.bucket}")
    return 0


def media_seconds(path: Path) -> float:
    from . import media
    return media.probe(path).duration


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="studio", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--series", default=os.environ.get("STUDIO_SERIES") or _default_series())
    ap.add_argument("--fake", action="store_true", help="offline providers: no network, no cost")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("lint")
    sub.add_parser("board")
    sub.add_parser("new").add_argument("number", type=int)
    sub.add_parser("lines").add_argument("episode")
    for name in ("plan", "status", "review", "ready", "archive", "restore"):
        sub.add_parser(name).add_argument("episode")
    dl = sub.add_parser("deliver")
    dl.add_argument("episode")
    dl.add_argument("--by", default="")
    dl.add_argument("--role", default="producer")
    dl.add_argument("--subs", help="comma list of subtitle languages (default: series.yaml)")
    r = sub.add_parser("run")
    r.add_argument("episode")
    r.add_argument("--stages", default=",".join(STAGES), help=f"comma list from {','.join(STAGES)}")
    r.add_argument("--resolution", choices=["480p", "720p", "1080p"], help="video resolution (default: draft)")
    r.add_argument("--allow-over-budget", action="store_true")
    r.add_argument("--subs", help="comma list of subtitle languages to deliver; overrides series.yaml")
    r.add_argument("--unlocked", action="store_true", help="allow a paid test render of a script that is not locked")
    r.add_argument("--rejudge", action="store_true",
                   help="re-score held artifacts' existing takes with the current judge; renders nothing new")
    t = sub.add_parser("translate")
    t.add_argument("episode")
    t.add_argument("--lang", required=True)
    t.add_argument("--force", action="store_true", help="draft into a reviewed file (only missing/stale lines)")
    for name in ("approve", "reject"):
        d = sub.add_parser(name)
        d.add_argument("episode")
        d.add_argument("artifact", help="e.g. clip/c02 or keyframe/c01/s01")
        d.add_argument("--note", default="")
        d.add_argument("--by", default="", help="who decides (default: $STUDIO_USER or the login name)")
        d.add_argument("--role", default="", help="e.g. director, producer, language-reviewer")
    sh = sub.add_parser("sheet")
    sh.add_argument("kind", choices=["character", "location"])
    sh.add_argument("id")
    sh.add_argument("--wardrobe")
    sh.add_argument("--like", help="identity reference sheet (default: an approved sheet of the same character)")
    sub.add_parser("song").add_argument("id")
    mvp = sub.add_parser("mv")
    mvp.add_argument("action", choices=["plan", "run", "cut", "approve", "reject"])
    mvp.add_argument("id")
    mvp.add_argument("artifact", nargs="?", help="for approve/reject: e.g. keyframe/m01/s01")
    mvp.add_argument("--clips", help="run: only these clips (comma list), e.g. to render in parallel processes")
    mvp.add_argument("--rejudge", action="store_true",
                     help="run: re-score held artifacts' existing takes with the current judge; renders nothing new")
    mvp.add_argument("--note", default="")
    mvp.add_argument("--by", default="")
    mvp.add_argument("--role", default="")
    mvp.add_argument("--stages", default="keyframes,video", help="comma list from keyframes,video")
    mvp.add_argument("--resolution", choices=["480p", "720p", "1080p"])
    c = sub.add_parser("costs")
    c.add_argument("--episode")
    c.add_argument("--by-stage", action="store_true", help="split by stage (keyframe, clip, voice, sheet)")
    a = ap.parse_args(argv)

    try:
        project = load(Path(a.series), fake=a.fake)
        if a.cmd == "lint":
            issues = lint.lint_series(project)
            for i in issues:
                print(i)
            errors = sum(1 for i in issues if i.level == "error")
            print(f"{len(project.episodes)} episode(s): {errors} error(s), {len(issues) - errors} warning(s)")
            return 1 if errors else 0

        if a.cmd == "costs":
            totals: dict[str, float] = defaultdict(float)
            for row in project.ledger().rows():
                if not a.episode or row["episode"] == a.episode:
                    key = row["episode"] + (f"  {row['artifact'].split('/')[0]}" if a.by_stage else "")
                    totals[key] += float(row["usd"] or 0)
            for ep_id, usd in sorted(totals.items()):
                print(f"{ep_id}  ${usd:.2f}")
            print(f"total  ${sum(totals.values()):.2f}  (listed-price estimates; check the provider dashboards)")
            return 0

        if a.cmd == "board":
            print(board(project))
            return 0
        if a.cmd == "new":
            path = writers.scaffold(project, a.number)
            print(f"scaffolded {path}\nNext: write it to the method ('Writing it'), then `studio lint`.")
            return 0

        if a.cmd == "sheet":
            like = None
            if a.kind == "character":
                like = Path(a.like) if a.like else sheets.identity_anchor(project, a.id, a.wardrobe)
                if like:
                    print(f"identity from {like}")
            res = sheets.generate(project, providers(project, a.fake).image, a.kind, a.id, a.wardrobe,
                                  style_refs=[like] if like else None,
                                  folder=project.renders / "sheets" if a.fake else None)
            project.ledger().add(series=project.series.id, episode="library", artifact=f"sheet/{a.kind}/{a.id}",
                                    model=res.model, units=res.units, unit=res.unit, usd=res.usd, request_id=res.request_id)
            rel = res.path.relative_to(project.root) if res.path.is_relative_to(project.root) else res.path
            how = (f"`sheets: {{{a.wardrobe}: {rel}}}`" if a.kind == "character" and a.wardrobe else f"`sheet: {rel}`")
            print(f"candidate written: {res.path}\nApprove it by setting {how} in the {a.kind} YAML.")
            return 0

        if a.cmd == "song":
            if a.fake:
                from .providers.fake import FakeMusic
                gen = FakeMusic()
            else:
                from .providers.gemini import LyriaMusic
                gen = LyriaMusic(project.series.models.music)
            res = music.generate(project, gen, a.id, folder=project.renders / "music" if a.fake else None)
            project.ledger().add(series=project.series.id, episode="library", artifact=f"song/{a.id}",
                                 model=res.model, units=res.units, unit=res.unit, usd=res.usd, request_id=res.request_id)
            print(f"candidate written: {res.path}  ({res.meta['seconds']:.0f}s, ${res.usd:.2f})")
            if res.meta["too_long"]:
                print(f"over the brief's max_seconds: trim it or take another")
            if res.meta.get("lyrics"):
                print(f"lyrics as sung: {res.path.with_suffix('.lyrics.txt')}")
            print(f"Pick one by setting `approved:` in music/{a.id}.yaml.")
            return 0

        if a.cmd == "mv":
            return music_video(project, a)

        ep = project.episode(a.episode)
        if a.cmd == "archive":
            up, skip = archive.archive(project, ep.id)
            print(f"{ep.id}: {up} file(s) uploaded to r2://{project.series.archive.bucket}, {skip} already there")
            return 0
        if a.cmd == "restore":
            got, missing = archive.restore(project, ep.id)
            print(f"{ep.id}: {got} file(s) restored" + (f"; not in the archive: {missing}" if missing else ""))
            return 1 if missing else 0
        if a.cmd == "lines":
            print(writers.lines_sheet(project, ep.id, project.render_dir(ep.id) / f"{ep.id}-dialogue-review.md"))
            return 0
        if a.cmd == "translate":
            ask = translate.fake_ask(a.lang) if a.fake else translate.gemini_ask(project.series.models.judge)
            path, n = translate.translate_episode(project, ep.id, a.lang, ask, a.force,
                                                  out_dir=project.render_dir(ep.id) if a.fake else None)
            print(f"{n} line(s) drafted into {path}" if n else f"{path.name} is already current")
            if n:
                print("Machine draft: have a translator review it, then set `status: reviewed` and `reviewer:`.")
            return 0
        if a.cmd == "run" and not a.fake and not a.unlocked and (why := gates.can_spend(ep)):
            print(why)
            return 1
        if a.cmd in ("run", "plan", "status", "approve", "reject"):
            issues = [i for i in lint.lint_episode(project, ep) if i.level == "error"]
            if issues and a.cmd == "run":
                for i in issues:
                    print(i)
                print("fix the script errors before producing (studio lint)")
                return 1
        pipe = Pipeline(project, providers(project, a.fake) if a.cmd == "run" else None, project.ledger(),
                        allow_over_budget=getattr(a, "allow_over_budget", False))
        pipe.rejudge = getattr(a, "rejudge", False)

        if a.cmd == "run":
            stages = tuple(s.strip() for s in a.stages.split(",") if s.strip())
            bad = [s for s in stages if s not in STAGES]
            if bad:
                print(f"unknown stage(s): {bad}")
                return 2
            subs = [x.strip() for x in a.subs.split(",") if x.strip()] if a.subs else None
            try:
                pipe.run(ep, stages, a.resolution, subs)
            finally:  # whatever happened, paid renders leave this temporary disk
                if not a.fake and project.series.archive.bucket and project.series.archive.auto:
                    up, _ = archive.archive(project, ep.id)
                    print(f"archived {up} new file(s) to r2://{project.series.archive.bucket}")
            print(f"review page: {review.build(project, ep.id)}")
            return 0
        if a.cmd == "plan":
            total = 0.0
            for key, status, usd in pipe.plan(ep):
                total += usd
                print(f"{key:28} {status:13} ${usd:.2f}")
            spent = pipe.ledger.spent(project.series.id, ep.id)
            print(f"estimated ${total:.2f} for first attempts (re-rolls cost more); spent so far ${spent:.2f} of "
                  f"${project.series.budget.per_episode_usd:.2f} budget")
            return 0
        if a.cmd == "status":
            m = pipe.manifest(ep)
            for key, rec in m.artifacts.items():
                fails = [q["name"] for q in rec.get("qc", []) if not q["ok"] and q["severity"] == "fail"]
                state = pipe._state(m, key, pipe.current_hash(ep, key))
                who = f"  by {rec['approved_by']}" if state == "approved" and rec.get("approved_by") else ""
                print(f"{key:28} {state:13} takes {len(rec.get('takes', []))}{who}"
                      + (f"  failing: {', '.join(fails)}" if fails else ""))
            return 0
        if a.cmd in ("ready", "deliver"):
            subs = [x.strip() for x in a.subs.split(",") if x.strip()] if getattr(a, "subs", None) else None
            if a.cmd == "deliver":
                from .pipeline import whoami
                print(f"delivered: {gates.deliver(project, pipe, ep, a.by or whoami(), a.role, subs)}")
                return 0
            items = gates.readiness(project, pipe, ep, subs)
            for i in items:
                print(f"{'✓' if i.ok else '✗'} {i.name}: {i.detail}")
            ready = all(i.ok for i in items)
            print("ready to deliver" if ready else f"{sum(not i.ok for i in items)} item(s) outstanding")
            return 0 if ready else 1
        if a.cmd == "review":
            print(review.build(project, ep.id))
            return 0
        if a.cmd in ("approve", "reject"):
            rec = pipe.decide(ep, a.artifact, a.cmd == "approve", a.note, by=a.by, role=a.role)
            print(f"{a.artifact}: {rec['status']}")
            return 0
    except (ProjectError, BudgetError, BlockedError, MediaError, HTTPError, TimeoutError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def board(project: Project) -> str:
    """One line per episode: where it is, what is waiting on a person, and what it has cost."""
    pipe = Pipeline(project, None, log=lambda *_: None)
    rows = [f"{'ep':6} {'status':13} {'outline':9} {'renders':8} {'review':7} {'ready':6} {'spent':>7}  title"]
    numbers = sorted({e.number for e in project.episodes.values()} | {e.number for e in project.outline.episodes})
    for n in numbers:
        ep = project.episodes.get(f"ep{n:03d}")
        planned = project.outline.get(n)
        if ep is None:
            rows.append(f"ep{n:03d}  {'(not written)':13} {planned.status if planned else '-':9} {'':8} {'':7} {'':6} "
                        f"{'':>7}  {planned.title if planned else ''}")
            continue
        plan = pipe.plan(ep)
        done = sum(1 for _, st, _ in plan if st in ("done", "approved"))
        m = pipe.manifest(ep)
        waiting = sum(1 for r in m.artifacts.values() if r.get("status") == "needs-review")
        items = gates.readiness(project, pipe, ep)
        spent = pipe.ledger.spent(project.series.id, ep.id)
        rows.append(f"{ep.id:6} {ep.status:13} {planned.status if planned else '-':9} {f'{done}/{len(plan)}':8} "
                    f"{waiting:<7} {f'{sum(i.ok for i in items)}/{len(items)}':6} ${spent:>6.2f}  {ep.title}")
    return "\n".join(rows)


if __name__ == "__main__":
    sys.exit(main())
