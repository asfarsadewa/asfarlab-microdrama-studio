"""End to end with offline providers: real media files, no network, no cost."""
import pytest
import yaml

from studio import review
from studio.cli import main
from studio.pipeline import BlockedError, BudgetError, Pipeline
from studio.project import load
from studio.providers.base import Providers
from studio.providers.fake import FakeImage, FakeJudge, FakeTTS, FakeVideo


def make(series_dir, judge=None, budget_override=False):
    project = load(series_dir)
    prov = Providers(FakeImage(), FakeVideo(), FakeTTS(), judge or FakeJudge())
    pipe = Pipeline(project, prov, allow_over_budget=budget_override, log=lambda *_: None)
    return project, prov, pipe


def test_full_run_then_rerun_is_free(series_dir):
    project, prov, pipe = make(series_dir)
    ep = project.episode("ep001")
    pipe.run(ep)
    m = pipe.manifest(ep)
    assert {k: v["status"] for k, v in m.artifacts.items() if not k.startswith("voice")} == {
        "dialogue/c01": "done", "keyframe/c01/s01": "done", "keyframe/c02/s01": "done",
        "clip/c01": "done", "clip/c02": "done", "episode": "done"}
    # c01 is voiced by TTS (Marni has a fixed voice); c02's speaker uses the video model's voice
    assert "dialogue/c02" not in m.artifacts
    rd = project.render_dir("ep001")
    for f in ("ep001_master.mp4", "ep001_share_en.mp4", "ep001_share_zh.mp4", "ep001.zh.srt", "ep001.jv.srt"):
        assert (rd / f).exists(), f
    assert "我什么都不记得了。" in (rd / "ep001.zh.srt").read_text()
    assert pipe.ledger.spent("mini", "ep001") == pytest.approx(2 * 0.30 + 10 * 0.025)

    calls = (prov.image.calls, prov.video.calls, prov.tts.calls)
    _, prov2, pipe2 = make(series_dir)
    pipe2.run(project.episode("ep001"))
    assert (prov2.image.calls, prov2.video.calls, prov2.tts.calls) == (0, 0, 0)
    assert calls == (2, 2, 1)


def test_editing_one_line_rerenders_only_its_clip(series_dir):
    project, _, pipe = make(series_dir)
    pipe.run(project.episode("ep001"))
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    ep["clips"][1]["shots"][0]["lines"][0]["text"] = "Aku kelingan siji."
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    project2, prov2, pipe2 = make(series_dir)
    pipe2.run(project2.episode("ep001"))
    assert (prov2.image.calls, prov2.video.calls) == (0, 1)


def test_failing_keyframe_is_rerolled_then_blocks_video_until_approved(series_dir):
    project, prov, pipe = make(series_dir, judge=FakeJudge({"keyframe_score": 2}))
    ep = project.episode("ep001")
    pipe.voice(ep)
    pipe.keyframes(ep)
    m = pipe.manifest(ep)
    assert m.get("keyframe/c01/s01")["status"] == "needs-review"
    assert prov.image.calls == 4  # 2 keyframes x max_attempts 2
    with pytest.raises(BlockedError):
        pipe.video(ep)
    pipe.keyframes(ep)  # waiting for a human: no new attempts
    assert prov.image.calls == 4
    for key in ("keyframe/c01/s01", "keyframe/c02/s01"):
        pipe.decide(ep, key, approve=True, note="face fine on closer look")
    pipe.video(ep)
    assert pipe.manifest(ep).get("clip/c01")["status"] == "done"


def test_rejection_grants_a_new_round(series_dir):
    project, prov, pipe = make(series_dir)
    ep = project.episode("ep001")
    pipe.keyframes(ep)
    pipe.decide(ep, "keyframe/c01/s01", approve=False, note="wrong scars")
    pipe.keyframes(ep)
    assert prov.image.calls == 3
    assert pipe.manifest(ep).get("keyframe/c01/s01")["status"] == "done"


def test_dropped_line_fails_dialogue_qc(series_dir):
    project, _, pipe = make(series_dir, judge=FakeJudge({"drop_line": 0}))
    ep = project.episode("ep001")
    pipe.run(ep, ("voice", "keyframes", "video"))
    rec = pipe.manifest(ep).get("clip/c02")
    assert rec["status"] == "needs-review"
    assert any(q["name"] == "line1" and not q["ok"] for q in rec["qc"])
    with pytest.raises(BlockedError):
        pipe.assemble(ep)


def test_budget_guard_stops_spending(series_dir):
    path = series_dir / "series.yaml"
    s = yaml.safe_load(path.read_text())
    s["budget"]["per_episode_usd"] = 0.5
    path.write_text(yaml.safe_dump(s))
    project, prov, pipe = make(series_dir)
    ep = project.episode("ep001")
    with pytest.raises(BudgetError):
        pipe.run(ep)
    assert pipe.ledger.spent("mini", "ep001") <= 0.5
    _, _, pipe2 = make(series_dir, budget_override=True)
    pipe2.run(project.episode("ep001"))
    assert pipe2.manifest(ep).get("episode")["status"] == "done"


def test_review_page_and_cli(series_dir, capsys):
    project, _, pipe = make(series_dir)
    pipe.run(project.episode("ep001"))
    page = review.build(project, "ep001")
    text = page.read_text()
    assert "clip/c02" in text and "studio approve ep001 clip/c02" in text
    assert main(["--series", str(series_dir), "lint"]) == 0
    assert main(["--series", str(series_dir), "status", "ep001"]) == 0
    assert "episode" in capsys.readouterr().out
    assert main(["--series", str(series_dir), "--fake", "run", "ep001", "--stages", "bogus"]) == 2


def test_bad_tts_take_is_rerolled_then_blocks(series_dir):
    project, prov, pipe = make(series_dir, judge=FakeJudge({"voice_wrong": True}))
    ep = project.episode("ep001")
    with pytest.raises(BlockedError, match="voice line voice/c01/s02/1"):
        pipe.voice(ep)
    assert prov.tts.calls == 2  # max_attempts
    assert pipe.manifest(ep).get("voice/c01/s02/1")["status"] == "needs-review"


def test_untranslated_language_is_skipped_not_blocking(series_dir):
    (series_dir / "episodes/ep001/translations.zh.yaml").unlink()
    project, _, pipe = make(series_dir)
    ep = project.episode("ep001")
    pipe.run(ep)
    rec = pipe.manifest(ep).get("episode")
    assert rec["status"] == "done" and rec["languages"] == ["en"] and rec["skipped_languages"] == ["zh"]


def test_subs_directive_overrides_series_default_without_rerendering(series_dir):
    project, prov, pipe = make(series_dir)
    ep = project.episode("ep001")
    pipe.run(ep, languages=["en"])
    assert pipe.manifest(ep).get("episode")["languages"] == ["en"]
    videos = prov.video.calls
    pipe.run(ep, languages=["en", "zh"])  # adding a language later: only the cut is redone
    assert prov.video.calls == videos
    assert pipe.manifest(ep).get("episode")["languages"] == ["en", "zh"]


def test_translate_drafts_only_missing_lines_and_respects_review(series_dir):
    from studio import translate
    from studio.project import ProjectError
    project = load(series_dir)
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return {"lines": [{"key": "c01/s02/1", "text": "Kamu sudah pulang."}, {"key": "c02/s01/1", "text": "Aku tak ingat apa pun."}]}
    path, n = translate.translate_episode(project, "ep001", "id", ask)
    assert n == 2 and "status: machine-draft" in path.read_text()
    path2, n2 = translate.translate_episode(load(series_dir), "ep001", "id", ask)
    assert n2 == 0 and len(asked) == 1  # current lines are kept, not re-asked
    with pytest.raises(ProjectError, match="reviewed"):
        translate.translate_episode(load(series_dir), "ep001", "zh", ask)


# --- state & recovery (each of these was a reproduced failure) ----------------------------------

class FlakyImage(FakeImage):
    """Fails the first `n` calls before anything is paid for (a network error at submit)."""
    def __init__(self, n):
        super().__init__()
        self.n = n

    def generate(self, *a, **k):
        if self.n:
            self.n -= 1
            raise ConnectionError("network down")
        return super().generate(*a, **k)


class BrokenJudge(FakeJudge):
    def ask(self, task, *a, **k):
        if task == "keyframe":
            raise TimeoutError("judge unavailable")
        return super().ask(task, *a, **k)


def test_provider_error_spends_no_attempt_allowance(series_dir):
    project = load(series_dir)
    pipe = Pipeline(project, Providers(FlakyImage(3), FakeVideo(), FakeTTS(), FakeJudge()), log=lambda *_: None)
    ep = project.episode("ep001")
    for _ in range(3):
        with pytest.raises(ConnectionError):
            pipe.keyframes(ep)
    pipe.keyframes(ep)  # recovers with the full allowance, no crash on a record without a path
    assert pipe.manifest(ep).get("keyframe/c01/s01")["status"] == "done"


def test_judge_outage_after_a_paid_render_does_not_pay_again(series_dir):
    project = load(series_dir)
    img = FakeImage()
    pipe = Pipeline(project, Providers(img, FakeVideo(), FakeTTS(), BrokenJudge()), log=lambda *_: None)
    ep = project.episode("ep001")
    with pytest.raises(TimeoutError):
        pipe.keyframes(ep)
    assert img.calls == 1 and pipe.ledger.spent("mini", "ep001") == pytest.approx(0.30)
    pipe2 = Pipeline(load(series_dir), Providers(img, FakeVideo(), FakeTTS(), FakeJudge()), log=lambda *_: None)
    pipe2.keyframes(ep)
    assert img.calls == 2  # the first take was judged from disk; only the second keyframe was generated
    assert pipe2.manifest(ep).get("keyframe/c01/s01")["take"] == 1


def test_missing_media_is_regenerated_not_trusted(series_dir):
    project, prov, pipe = make(series_dir)
    ep = project.episode("ep001")
    pipe.voice(ep)
    pipe.keyframes(ep)
    m = pipe.manifest(ep)
    m.abs(m.get("keyframe/c01/s01")["path"]).unlink()  # e.g. a fresh clone: manifest says done, no media
    assert dict((k, s) for k, s, _ in pipe.plan(ep))["keyframe/c01/s01"] == "missing"
    pipe.keyframes(ep)
    assert prov.image.calls == 3


def test_stale_clip_blocks_assembly_instead_of_shipping_old_dialogue(series_dir):
    project, _, pipe = make(series_dir)
    pipe.run(project.episode("ep001"))
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    ep["clips"][1]["shots"][0]["lines"].append({"who": "arga", "text": "Sapa kowe?"})
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    project2, _, pipe2 = make(series_dir)
    ep2 = project2.episode("ep001")
    assert dict((k, s) for k, s, _ in pipe2.plan(ep2))["clip/c02"] == "stale"
    with pytest.raises(BlockedError, match="stale"):
        pipe2.assemble(ep2)
    with pytest.raises(Exception, match="older script"):
        pipe2.decide(ep2, "clip/c02", approve=True)


def test_rerolls_never_overwrite_and_decisions_are_logged(series_dir):
    project, _, pipe = make(series_dir)
    ep = project.episode("ep001")
    pipe.keyframes(ep)
    first = pipe.manifest(ep).get("keyframe/c01/s01")["path"]
    pipe.decide(ep, "keyframe/c01/s01", approve=False, note="wrong scars", by="dita", role="director")
    pipe.keyframes(ep)
    m = pipe.manifest(ep)
    second = m.get("keyframe/c01/s01")["path"]
    assert first != second and m.abs(first).exists()
    rec = pipe.decide(ep, "keyframe/c01/s01", approve=True, by="dita", role="director")
    assert rec["approved_by"] == "dita" and rec["approved_sha"]
    log = project.decisions("ep001").rows()
    assert [(r["decision"], r["by"], r["role"]) for r in log] == [("reject", "dita", "director"),
                                                                    ("approve", "dita", "director")]
    m.abs(second).write_bytes(b"swapped")  # someone replaces the approved file
    pipe.voice(ep)
    with pytest.raises(BlockedError, match="changed on disk after it was approved"):
        pipe.video(ep)


def test_fake_cli_run_is_sandboxed_and_needs_no_sheets(series_dir, capsys):
    for f in (series_dir / "cast/sheets").glob("*.png"):
        f.unlink()
    assert main(["--series", str(series_dir), "--fake", "run", "ep001"]) == 0
    assert not (series_dir / "episodes/ep001/manifest.json").exists()
    assert not (series_dir / "ledger.csv").exists()
    fake = series_dir.parent.parent / "renders" / "fake" / "mini" / "ep001"
    assert (fake / "manifest.json").exists() and (fake / "ep001_master.mp4").exists()
    assert main(["--series", str(series_dir), "--fake", "translate", "ep001", "--lang", "id"]) == 0
    assert "[id] Kowe wis bali." in (fake / "translations.id.yaml").read_text()
    assert not (series_dir / "episodes/ep001/translations.id.yaml").exists()


# --- gates -------------------------------------------------------------------------------------

def test_paid_run_refuses_an_unlocked_script(series_dir, capsys):
    assert main(["--series", str(series_dir), "run", "ep001"]) == 1
    assert "locked script" in capsys.readouterr().out


def test_ready_and_deliver_need_every_sign_off(series_dir, capsys):
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    for c in ep["clips"]:
        for sh in c["shots"]:
            for ln in sh.get("lines", []):
                ln.pop("translation", None)
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    en = {"language": "en", "status": "machine-draft", "lines": {
        "c01/s02/1": {"source": "Kowe wis bali.", "text": "You came back."},
        "c02/s01/1": {"source": "Aku ora kelingan apa-apa.", "text": "I remember nothing."}}}
    (series_dir / "episodes/ep001/translations.en.yaml").write_text(yaml.safe_dump(en))
    project, _, pipe = make(series_dir)
    pipe.run(project.episode("ep001"), resolution=project.series.format.final_resolution)
    from studio import gates
    from studio.project import ProjectError
    with pytest.raises(ProjectError, match="not ready"):
        gates.deliver(project, pipe, project.episode("ep001"), "ari", "producer")
    outstanding = {i.name for i in gates.readiness(project, pipe, project.episode("ep001")) if not i.ok}
    assert outstanding == {"script locked", "jv lines reviewed by a native speaker", "final cut signed off",
                           "subtitles en"}

    ep.update(status="locked", locked_by="showrunner", language_review="native reviewer")
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    (series_dir / "episodes/ep001/translations.en.yaml").write_text(yaml.safe_dump(dict(en, status="reviewed", reviewer="sub")))
    project, _, pipe = make(series_dir)
    epo = project.episode("ep001")
    pipe.decide(epo, "episode", approve=True, by="showrunner", role="showrunner")
    out = gates.deliver(project, pipe, epo, "ari", "producer")
    doc = __import__("json").loads((out / "delivery.json").read_text())
    assert doc["final_cut_approved_by"] == "showrunner" and doc["subtitles"] == ["en", "zh"]
    assert (out / "ep001_share_zh.mp4").exists()
    assert project.decisions("ep001").rows()[-1]["decision"] == "deliver"


# --- scene transitions ---------------------------------------------------------------------------

def _with_transition(series_dir, kind):
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    ep["clips"][1]["transition_in"] = kind
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))


def test_continuous_scene_opens_on_the_previous_clips_last_frame(series_dir):
    _with_transition(series_dir, "continuous")
    project, prov, pipe = make(series_dir)
    ep = project.episode("ep001")
    pipe.run(ep)
    m = pipe.manifest(ep)
    assert "last frame of the previous scene" in m.get("clip/c02")["prompt"]
    assert m.get("episode")["status"] == "done"
    # re-rendering the earlier scene invalidates the continuous one, not the other way round
    pipe.decide(ep, "clip/c01", approve=False, note="redo")
    pipe.video(ep)
    assert prov.video.calls == 4


def test_j_cut_renders_a_handle_and_keeps_the_episode_length(series_dir):
    project, _, pipe = make(series_dir)
    pipe.run(project.episode("ep001"))
    plain = __import__("studio.media", fromlist=["probe"]).probe(
        pipe.manifest(project.episode("ep001")).abs(pipe.manifest(project.episode("ep001")).get("episode")["path"])).duration
    _with_transition(series_dir, "j-cut")
    project, prov, pipe = make(series_dir)
    ep = project.episode("ep001")
    pipe.run(ep)
    m = pipe.manifest(ep)
    assert m.get("clip/c02")["head"] == 1.0 and "Lead-in (0-1s)" in m.get("clip/c02")["prompt"]
    from studio import media
    assert abs(media.probe(m.abs(m.get("episode")["path"])).duration - plain) < 0.15


def test_archive_then_restore_brings_back_what_the_manifest_needs(series_dir):
    from studio import archive

    class MemoryR2:
        def __init__(self):
            self.objects = {}

        def put(self, key, path):
            self.objects[key] = path.read_bytes()

        def get(self, key, out):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(self.objects[key])

    project, _, pipe = make(series_dir)
    ep = project.episode("ep001")
    pipe.run(ep)
    store = MemoryR2()
    up, _ = archive.archive(project, "ep001", store)
    assert up > 0 and archive.archive(project, "ep001", store) == (0, up)  # nothing re-uploaded
    import shutil
    shutil.rmtree(project.render_dir("ep001"))  # the container is reclaimed
    got, missing = archive.restore(project, "ep001", store)
    assert got > 0 and not missing
    m = pipe.manifest(ep)
    assert m.is_fresh("episode", m.get("episode")["hash"])


def test_rejudge_rescores_held_takes_without_rendering(series_dir):
    project, prov, pipe = make(series_dir, judge=FakeJudge({"keyframe_score": 2}))
    ep = project.episode("ep001")
    pipe.keyframes(ep)
    m = project.manifest(ep.id)
    assert m.get("keyframe/c01/s01")["status"] == "needs-review"
    renders = prov.image.calls
    fixed = Pipeline(project, Providers(prov.image, prov.video, prov.tts, FakeJudge()), log=lambda *_: None)
    fixed.rejudge = True
    fixed.keyframes(ep)
    assert project.manifest(ep.id).get("keyframe/c01/s01")["status"] == "done"
    assert prov.image.calls == renders  # nothing new was rendered


def _with_delegate(series_dir, **rule):
    path = series_dir / "series.yaml"
    data = yaml.safe_load(path.read_text())
    data["delegate"] = {"set_by": "showrunner, test", "may_accept_held": True, **rule}
    path.write_text(yaml.safe_dump(data))


def test_delegate_accepts_a_near_miss_and_logs_it_as_the_delegate(series_dir):
    _with_delegate(series_dir)
    project, _, pipe = make(series_dir, judge=FakeJudge({"keyframe_score": 3.6}))
    ep = project.episode("ep001")
    pipe.keyframes(ep)
    rec = project.manifest(ep.id).get("keyframe/c01/s01")
    assert rec["status"] == "approved" and rec["approved_by"] == "production (the agent)"
    assert rec["approved_role"] == "delegate" and "standing rule" in rec["note"]


def test_delegate_never_accepts_a_broken_or_far_off_take(series_dir):
    _with_delegate(series_dir)
    project, _, pipe = make(series_dir, judge=FakeJudge({"keyframe_score": 2}))
    ep = project.episode("ep001")
    pipe.keyframes(ep)
    assert project.manifest(ep.id).get("keyframe/c01/s01")["status"] == "needs-review"


def test_no_rule_no_delegation(series_dir):
    project, _, pipe = make(series_dir, judge=FakeJudge({"keyframe_score": 3.6}))
    ep = project.episode("ep001")
    pipe.keyframes(ep)
    assert project.manifest(ep.id).get("keyframe/c01/s01")["status"] == "needs-review"


def test_a_prop_sheet_joins_the_keyframe_references_and_only_when_named(series_dir):
    from PIL import Image
    (series_dir / "props").mkdir()
    Image.new("RGB", (8, 8), (200, 160, 40)).save(series_dir / "props/lamp.png")
    (series_dir / "props/lamp.yaml").write_text("id: lamp\nname: The brass lamp\nlook: dented brass\nsheet: props/lamp.png\n")
    project, _, pipe = make(series_dir)
    ep = project.episode("ep001")
    clip = ep.clips[0]
    sh = next(s for s in clip.shots if s.keyframe)
    before = pipe._keyframe_spec(ep, clip, sh)
    assert "prop reference" not in before.prompt  # unchanged prompt (and hash) for shots without props
    sh.props = ["lamp"]
    spec = pipe._keyframe_spec(ep, clip, sh)
    assert spec.refs[-1] == series_dir / "props/lamp.png"
    assert "prop reference: The brass lamp (dented brass)" in spec.prompt and spec.h != before.h
