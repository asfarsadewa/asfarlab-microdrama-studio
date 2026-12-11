from pathlib import Path

from studio import media, prompts
from studio.project import load
from studio.qc import checks as qc
from studio.schema import QC
from studio.state import Ledger, Manifest, content_hash


def test_hash_tracks_file_bytes_not_path(tmp_path):
    a = tmp_path / "a.bin"
    a.write_bytes(b"one")
    h1 = content_hash("x", a)
    a.write_bytes(b"two")
    assert content_hash("x", a) != h1


def test_manifest_freshness_needs_the_file_and_paths_are_repo_relative(tmp_path):
    m = Manifest(tmp_path / "s" / "manifest.json", tmp_path)
    f = tmp_path / "renders" / "c01.mp4"
    f.parent.mkdir()
    f.write_bytes(b"x")
    m.record("clip/c01", hash="h1", status="done", path=f)
    assert m.get("clip/c01")["path"] == "renders/c01.mp4"
    assert m.is_fresh("clip/c01", "h1") and not m.is_fresh("clip/c01", "h2")
    f.unlink()  # fresh clone or reclaimed container: the manifest says done but the media is gone
    assert not m.is_fresh("clip/c01", "h1")


def test_manifest_write_merges_with_changes_made_by_another_process(tmp_path):
    a = Manifest(tmp_path / "manifest.json", tmp_path)
    b = Manifest(tmp_path / "manifest.json", tmp_path)  # e.g. a run in progress, loaded earlier
    a.record("clip/c01", status="approved")
    b.record("clip/c02", status="done")
    fresh = Manifest(tmp_path / "manifest.json", tmp_path)
    assert fresh.get("clip/c01")["status"] == "approved" and fresh.get("clip/c02")["status"] == "done"


def test_ledger_totals(tmp_path):
    led = Ledger(tmp_path / "ledger.csv")
    led.add(series="s", episode="ep001", artifact="clip/c01", usd=0.5)
    led.add(series="s", episode="ep002", artifact="clip/c01", usd=0.25)
    assert led.spent("s", "ep001") == 0.5 and led.spent("s") == 0.75


def test_similarity_ignores_case_punctuation_and_keeps_diacritics():
    assert qc.similarity("Kowe wis bali.", "kowe  wis bali") == 1.0
    assert qc.similarity("Sampun dhahar, Bu?", "Sampun dahar bu") > 0.9
    assert qc.similarity("Aku ora kelingan", "Sugeng enjing") < 0.5


def test_dialogue_aligns_a_blind_transcription_and_flags_missing_and_wrong_lines():
    heard = {"segments": [{"start": 0.5, "end": 1.5, "speaker": "A", "heard": "kowe wis bali"},
                          {"start": 3.0, "end": 4.0, "speaker": "B", "heard": "sugeng enjing"}]}
    checks, timed = qc.dialogue(heard, ["Kowe wis bali.", "Lungaa!", "Aku ora kelingan."], QC(), "jv")
    fails = {c.name for c in checks if not c.ok and c.severity == "fail"}
    assert fails == {"line2", "line3"} and [t["idx"] for t in timed] == [0]
    assert any(c.name == "extra_dialogue" for c in checks)  # "sugeng enjing" is unscripted


def test_dialogue_line_split_across_two_segments_is_one_line():
    heard = {"segments": [{"start": 0.5, "end": 1.2, "speaker": "A", "heard": "Banyu iki berkah."},
                          {"start": 1.6, "end": 3.9, "speaker": "A", "heard": "Sopo sing njogo banyu, bakal dijogo banyu."}]}
    checks, timed = qc.dialogue(heard, ["Banyu iki berkah. Sapa sing njaga banyu, bakal dijaga banyu."], QC(), "jv")
    assert qc.passed(checks) and timed[0]["start"] == 0.5 and timed[0]["end"] == 3.9


def test_dialogue_line_split_across_three_segments_is_one_line_and_keeps_its_negation():
    # the judge once split a three-sentence line at each full stop; with a two-segment limit the third
    # sentence read as unscripted speech and its "ora" as a dropped negation, on three good takes
    heard = {"segments": [{"start": 19.3, "end": 21.8, "speaker": "A", "heard": "Sawah iki wis kebak banyu."},
                          {"start": 22.0, "end": 23.7, "speaker": "A", "heard": "Telung dina,"},
                          {"start": 23.9, "end": 25.8, "speaker": "A", "heard": "aku ora isa mulih."},
                          {"start": 26.7, "end": 29.6, "speaker": "A", "heard": "Sing ning omahmu kuwi, sing anyar."}]}
    checks, timed = qc.dialogue(heard, ["Sawah iki wis kebak banyu. Telung dina. Aku ora iso mulih.",
                                        "Sing ning omahmu kuwi, sing anyar."], QC(), "jv")
    assert qc.passed(checks), [c for c in checks if not c.ok]
    assert not any(c.name == "extra_dialogue" for c in checks)
    assert (timed[0]["start"], timed[0]["end"]) == (19.3, 25.8) and timed[1]["start"] == 26.7
    # a real drop still fails: the third sentence never said
    bad, _ = qc.dialogue({"segments": heard["segments"][:2] + heard["segments"][3:]},
                         ["Sawah iki wis kebak banyu. Telung dina. Aku ora iso mulih.",
                          "Sing ning omahmu kuwi, sing anyar."], QC(), "jv")
    assert not qc.passed(bad)


def test_javanese_pronunciation_spelling_passes_and_dropped_negation_fails():
    # both were wrong before: 0.80 failed correct speech, 0.93 passed a reversed meaning
    ok = qc.check_line("l", "Krungu ora? Swara apa kuwi?", "Krungu oro? Sworo opo kuwi?", 0.85, "jv")
    assert qc.passed(ok)
    bad = qc.check_line("l", "Aku dudu naga. Aku mung nggoleki bapakku.", "Aku naga. Aku mung nggoleki bapakku.", 0.85, "jv")
    assert not qc.passed(bad) and any(c.name == "l_negation" for c in bad)
    slip = qc.check_line("l", "Sapa kowe?", "Siapa kowe?", 0.85, "jv")
    assert any(c.name == "l_indonesian" and c.severity == "warn" for c in slip)


def test_same_voice_for_two_characters_is_flagged():
    heard = {"segments": [{"start": 0, "end": 1, "speaker": "A", "heard": "Kowe wis bali."},
                          {"start": 2, "end": 3, "speaker": "A", "heard": "Aku ora kelingan."}]}
    checks, _ = qc.dialogue(heard, ["Kowe wis bali.", "Aku ora kelingan."], QC(), "jv", ["marni", "arga"])
    assert any(c.name == "line2_speaker" for c in checks)


def test_per_character_identity_is_not_averaged_away():
    res = {"identity": {"arga": 5, "marni": 2}, "wardrobe": 5, "continuity": 5, "follows_shots": 5, "artifacts": 5}
    checks = qc.scores(res, ["identity", "wardrobe", "continuity", "follows_shots", "artifacts"], 3.5, "clip")
    assert any(c.name == "clip_identity_marni" and not c.ok for c in checks)


def test_one_disastrous_score_sinks_a_good_mean():
    res = {"identity": 5, "continuity": 5, "follows_shots": 5, "artifacts": 1}
    checks = qc.scores(res, list(res), 3.5, "clip")
    assert not qc.passed(checks) and any(c.name == "clip_artifacts" for c in checks)


def test_video_prompt_numbers_references_and_times_shots(series_dir, tmp_path):
    p = load(series_dir)
    ep = p.episode("ep001")
    clip = ep.clips[0]
    kf = tmp_path / "kf.png"
    kf.write_bytes(b"x")
    sheets = {cid: p.root / p.cast[cid].sheet for cid in clip.characters}
    loc = p.root / p.locations["warung"].sheet
    refs = prompts.video_refs(p, clip, sheets, loc, {"s01": kf}, None)
    text = prompts.video_prompt(p, ep, clip, refs)
    # two character sheets, the location sheet, then the keyframe
    assert "Image 4 is the keyframe for shot s01" in text
    assert "Shot 1 (0-3s, starts from Image 4)" in text and "Shot 2 (3-6s)" in text
    assert 'NYAI MARNI says: "Kowe wis bali."' in text and "Javanese" in text
    with_audio = prompts.video_prompt(p, ep, clip, prompts.video_refs(p, clip, sheets, loc, {"s01": kf}, tmp_path / "d.wav"))
    assert "Audio 1 is the complete dialogue track" in with_audio


def test_technical_check_flags_black_in_the_middle_but_not_at_the_end(tmp_path):
    def clip(name, black_from, black_to):
        out = tmp_path / name
        media.ffmpeg("-f", "lavfi", "-i", "testsrc2=s=180x320:r=24:d=4", "-f", "lavfi", "-i", "sine=d=4",
                     "-vf", f"drawbox=c=black:t=fill:enable='between(t,{black_from},{black_to})'",
                     "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-shortest", str(out))
        return out
    mid = qc.technical_clip(clip("mid.mp4", 1.0, 2.5), 4, "480p", QC())
    end = qc.technical_clip(clip("end.mp4", 3.0, 4.0), 4, "480p", QC())
    assert not next(c for c in mid if c.name == "black_frames").ok
    assert next(c for c in end if c.name == "black_frames").ok


def test_fal_resumes_a_pending_job_instead_of_resubmitting(tmp_path, monkeypatch):
    from studio.providers import fal
    calls = []

    def fake_request(method, url, body=None, **kw):
        calls.append((method, url))
        if method == "POST":
            return {"request_id": "r1", "status_url": "s", "response_url": "r", "cancel_url": "c"}
        if url == "s":
            if sum(1 for c in calls if c[1] == "s") == 1:
                raise KeyboardInterrupt  # the process dies while the render is running
            return {"status": "COMPLETED"}
        return {"video": {"url": "u"}}

    monkeypatch.setattr(fal, "request", fake_request)
    client = fal.FalClient(tmp_path / "uploads.json", poll_seconds=0)
    import pytest
    with pytest.raises(KeyboardInterrupt):
        client.run("alibaba/happy-wan/reference-to-video", {"prompt": "x"})
    res, rid = fal.FalClient(tmp_path / "uploads.json", poll_seconds=0).run(
        "alibaba/happy-wan/reference-to-video", {"prompt": "x"})
    assert rid == "r1" and res["video"]["url"] == "u"
    assert sum(1 for c in calls if c[0] == "POST") == 1  # paid once


def test_fal_forgets_a_rejected_job_so_the_next_run_resubmits(tmp_path, monkeypatch):
    from studio.providers import fal
    from studio.providers.http import HTTPError
    calls = []

    def fake_request(method, url, body=None, **kw):
        calls.append((method, url))
        if method == "POST":
            return {"request_id": f"r{len(calls)}", "status_url": "s", "response_url": "r", "cancel_url": "c"}
        if url == "s":
            return {"status": "COMPLETED"}
        if sum(1 for c in calls if c[1] == "r") == 1:
            raise HTTPError(422, '{"detail":[{"type":"content_policy_violation"}]}', "r")
        return {"video": {"url": "u"}}

    monkeypatch.setattr(fal, "request", fake_request)
    import pytest
    with pytest.raises(HTTPError):
        fal.FalClient(tmp_path / "uploads.json", poll_seconds=0).run("alibaba/happy-wan/reference-to-video", {"p": 1})
    res, _ = fal.FalClient(tmp_path / "uploads.json", poll_seconds=0).run("alibaba/happy-wan/reference-to-video", {"p": 1})
    assert res["video"]["url"] == "u" and sum(1 for c in calls if c[0] == "POST") == 2

def test_drawtext_titles_take_any_characters(tmp_path):
    from studio.assemble import _normalise_clip
    src = tmp_path / "src.mp4"
    media.ffmpeg("-f", "lavfi", "-i", "testsrc2=s=180x320:r=24:d=1", "-f", "lavfi", "-i", "sine=d=1",
                 "-shortest", str(src))
    _normalise_clip(src, tmp_path / "out.mkv", ("100% SAH: 'Ki' \\ Karta", "EPS 1 · Tembang"))
    assert media.probe(tmp_path / "out.mkv").duration > 0.9


def test_subtitle_cues_never_overlap_and_fast_cues_are_flagged():
    from studio.assemble import TimedLine, clamp_cues
    cues = clamp_cues([TimedLine(0.0, 0.4, "a", {"zh": "你回来了你回来了你回来了"}), TimedLine(0.9, 3.0, "b", {"zh": "好"})])
    assert cues[0].end <= cues[1].start - 0.05
    assert any(c.name == "subs_zh_reading_speed" for c in qc.subtitles(cues, ["zh"]))


def test_openai_image_sends_every_reference_and_writes_the_png(tmp_path, monkeypatch):
    import base64
    from studio.providers import openai as oa
    sent = {}

    def fake_request(method, url, body=None, raw=None, headers=None, **kw):
        sent.update(url=url, raw=raw, headers=headers, kw=kw)
        return {"created": 1, "data": [{"b64_json": base64.b64encode(b"PNGDATA").decode()}], "usage": {"total_tokens": 9}}

    monkeypatch.setattr(oa, "request", fake_request)
    refs = [tmp_path / "a.png", tmp_path / "b.png"]
    for r in refs:
        r.write_bytes(b"x")
    res = oa.OpenAIImage("gpt-image-2.6-sunburst").generate("p", refs, (1088, 1920), tmp_path / "out.png")
    assert sent["url"].endswith("/edits") and sent["raw"].count(b'name="image[]"') == 2
    assert b'name="size"\r\n\r\n1088x1920' in sent["raw"]
    assert sent["kw"]["retry_network"] is False  # a paid call is never blindly re-sent
    assert (tmp_path / "out.png").read_bytes() == b"PNGDATA" and res.meta["usage"]["total_tokens"] == 9
    assert oa._size((5000, 3000)) == "3840x2304"


def test_second_costume_sheet_is_anchored_to_the_approved_face(series_dir):
    import yaml
    from studio import sheets
    from studio.providers.fake import FakeImage
    path = series_dir / "cast/arga.yaml"
    c = yaml.safe_load(path.read_text())
    c["sheets"] = {"work": "cast/sheets/arga.png"}
    path.write_text(yaml.safe_dump(c))
    p = load(series_dir)
    anchor = sheets.identity_anchor(p, "arga", "formal")
    assert anchor == p.root / "cast/sheets/arga.png"
    assert "identical to Image 1" in sheets.character_prompt(p, "arga", "formal", anchored=True)
    res = sheets.generate(p, FakeImage(), "character", "arga", "formal", style_refs=[anchor])
    assert res.path.name == "arga-formal-candidate1.png"


def test_parallel_sheet_runs_get_distinct_candidates(series_dir):
    """Two `studio sheet` runs at once once wrote the same candidate name, losing a paid image."""
    from concurrent.futures import ThreadPoolExecutor
    from studio import sheets
    from studio.providers.fake import FakeImage
    p = load(series_dir)
    lid = next(iter(p.locations))
    with ThreadPoolExecutor(4) as pool:
        names = list(pool.map(lambda _: sheets.generate(p, FakeImage(), "location", lid).path.name, range(4)))
    assert len(set(names)) == 4


def test_a_sentence_of_unscripted_speech_fails_the_take():
    from studio.qc.checks import dialogue
    from studio.schema import QC
    heard = {"segments": [{"start": 0.0, "end": 4.0, "speaker": "A",
                           "heard": "Nalika dina iku seorang dwipantara iki soko kababar"},
                          {"start": 5.0, "end": 7.0, "speaker": "B", "heard": "Tembang kuwi"}]}
    checks, _ = dialogue(heard, ["Tembang kuwi…"], QC(), "jv")
    extra = next(c for c in checks if c.name == "extra_dialogue")
    assert extra.severity == "fail"


def test_cjk_subtitles_wrap_inside_the_frame_at_punctuation():
    from studio.assemble import CJK_LINE_CHARS, wrap_cjk
    text = "稻田里的水已经漫过了路边。三天了。我回不了家。"
    lines = wrap_cjk(text).split(r"\N")
    assert "".join(lines) == text and all(len(x) <= CJK_LINE_CHARS for x in lines)
    assert lines[0].endswith("。")  # broke at the full stop, not mid-word
    assert wrap_cjk("收起来。") == "收起来。"


def test_subtitle_original_and_translation_are_one_event_original_first(tmp_path):
    from studio.assemble import TimedLine, write_ass
    out = write_ass([TimedLine(1.0, 3.0, "Emas ora bisa ijo.", {"zh": "金子不会变绿。"}),
                     TimedLine(4.0, 5.0, "Mengko.", {})], "zh", tmp_path / "zh.ass").read_text(encoding="utf-8")
    ev = [x for x in out.splitlines() if x.startswith("Dialogue:")]
    assert len(ev) == 2
    assert ev[0].endswith(r"{\rOR}Emas ora bisa ijo.\N{\rTR}金子不会变绿。")
    assert ev[1].split(",", 9)[3] == "OR" and ev[1].endswith(r"{\rOR}Mengko.")


def test_share_cap_scales_only_with_an_episode_length_exception():
    from studio.qc.checks import share_cap_mb
    from studio.schema import QC, Format
    fmt, q = Format(episode_seconds=(60, 90)), QC(share_max_mb=10)
    assert share_cap_mb(fmt, q, None) == 10
    assert share_cap_mb(fmt, q, 80) == 10  # never tighter than the series cap
    assert round(share_cap_mb(fmt, q, 150), 2) == 16.67


def test_a_hands_and_object_keyframe_is_not_judged_on_wardrobe():
    from studio.pipeline import keyframe_score_keys
    from studio.schema import Shot
    ecu = Shot(id="s04", seconds=3, size="ecu", action="fingers set a ring by the hilt", characters=["joyo"])
    ms = Shot(id="s01", seconds=3, size="ms", action="Joyo steps out", characters=["joyo"])
    empty = Shot(id="s01", seconds=3, size="insert", action="the lamp on its hook")
    assert "wardrobe" not in keyframe_score_keys(ecu) and "identity" in keyframe_score_keys(ecu)
    assert "wardrobe" in keyframe_score_keys(ms)
    assert not {"identity", "wardrobe"} & set(keyframe_score_keys(empty))


def test_silence_window_maps_between_heard_lines():
    from studio.pipeline import silence_windows
    from studio.schema import Clip, Line, Shot

    def shot(i, sec, line=None, silence=False):
        return Shot(id=f"s{i}", seconds=sec, action="x", silence=silence,
                    lines=[Line(who="a", text=line)] if line else [])
    clip = Clip(id="c", location="l", shots=[shot(1, 4, "one"), shot(2, 3), shot(3, 3, silence=True),
                                            shot(4, 3), shot(5, 4, "two")])
    # script gap 4..13 (9 s); the silent shot is 7..10, the middle third. Heard gap 5..14 (also 9 s, shifted).
    w = silence_windows(clip, [{"idx": 0, "start": 1.0, "end": 5.0}, {"idx": 1, "start": 14.0, "end": 15.0}])
    assert w == [(8.0, 11.0)]
    # a squeezed render: heard gap 5..8 -> the middle third is 6..7
    assert silence_windows(clip, [{"idx": 0, "start": 1.0, "end": 5.0}, {"idx": 1, "start": 8.0, "end": 9.0}]) == [(6.0, 7.0)]
    # never over a line: a silent shot right after a line keeps 0.2 s clear
    clip2 = Clip(id="c", location="l", shots=[shot(1, 4, "one"), shot(2, 3, silence=True), shot(3, 4, "two")])
    assert silence_windows(clip2, [{"idx": 0, "start": 0.0, "end": 4.0}, {"idx": 1, "start": 7.0, "end": 8.0}]) == [(4.2, 6.8)]
    assert silence_windows(Clip(id="c", location="l", shots=[shot(1, 4, "one")]), []) == []
