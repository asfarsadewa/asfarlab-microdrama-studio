import copy

from conftest import EPISODE, write_series

from studio import lint
from studio.project import load


def issues_for(tmp_path, mutate):
    ep = copy.deepcopy(EPISODE)
    mutate(ep)
    project = load(write_series(tmp_path, ep))
    return lint.lint_series(project)


def messages(issues, level="error"):
    return " | ".join(i.message for i in issues if i.level == level)


def test_fixture_is_clean(series_dir):
    issues = lint.lint_series(load(series_dir))
    assert not [i for i in issues if i.level == "error"], issues


def test_unknown_location_and_character(tmp_path):
    def m(ep):
        ep["clips"][0]["location"] = "nowhere"
        ep["clips"][1]["shots"][0]["characters"].append("ghost")
    msg = messages(issues_for(tmp_path, m))
    assert "unknown location 'nowhere'" in msg and "unknown character 'ghost'" in msg


def test_clip_too_long_for_the_video_model(tmp_path):
    def m(ep):
        ep["clips"][1]["shots"][0]["seconds"] = 50
    assert "the video model accepts" in messages(issues_for(tmp_path, m))


def test_missing_wardrobe(tmp_path):
    def m(ep):
        ep["clips"][1]["wardrobe"] = {}
    assert "no wardrobe chosen for arga" in messages(issues_for(tmp_path, m))


def test_translations_are_merged_from_their_own_file(series_dir):
    p = load(series_dir)
    assert p.episode("ep001").clips[1].shots[0].lines[0].translation == {"en": "I remember nothing.", "zh": "我什么都不记得了。"}
    assert not lint.lint_translations(p, p.episode("ep001"), ["en", "zh"])


def test_missing_and_stale_translations_block_only_their_language(tmp_path):
    def m(ep):
        ep["clips"][1]["shots"][0]["lines"][0]["text"] = "Aku kelingan siji."  # zh file now stale for this line
        ep["clips"][0]["shots"][1]["lines"][0]["translation"] = {}  # en missing
    p = load(write_series(tmp_path, _mut(m)))
    ep = p.episode("ep001")
    assert "stale translations" in messages(lint.lint_translations(p, ep, ["zh"]))
    assert "untranslated" in messages(lint.lint_translations(p, ep, ["en"]))
    assert p.episode("ep001").clips[1].shots[0].lines[0].translation.get("zh") is None  # stale text is not used
    # series-level lint reports them, but as warnings: they do not block production
    assert not [i for i in lint.lint_series(p) if i.level == "error"]


def _mut(fn):
    ep = copy.deepcopy(EPISODE)
    fn(ep)
    return ep


def test_speaker_must_be_on_screen_unless_voice_over(tmp_path):
    def m(ep):
        ep["clips"][1]["shots"][0]["lines"].append({"who": "marni", "text": "Sik.", "translation": {"en": "Wait."}})
    assert "marni speaks but is not in the shot" in messages(issues_for(tmp_path, m))

    def vo(ep):
        ep["clips"][1]["shots"][0]["lines"].append({"who": "vo:marni", "text": "Sik.", "translation": {"en": "Wait."}})
    assert "speaks but is not in the shot" not in messages(issues_for(tmp_path, vo))


def test_dense_dialogue_is_a_warning(tmp_path):
    def m(ep):
        ep["clips"][1]["shots"][0]["lines"][0]["text"] = " ".join(["tembung"] * 20)
    issues = issues_for(tmp_path, m)
    assert "too dense" in messages(issues, "warning")
    assert "too dense" not in messages(issues)


def test_thread_must_be_opened_before_it_advances(tmp_path):
    def m(ep):
        ep["threads"] = [{"thread": "lamp", "beat": "reveal"}]
    assert "before it is opened" in messages(issues_for(tmp_path, m))


def test_an_episode_may_run_past_the_format_only_by_its_own_exception(tmp_path):
    def long(ep):
        for sh in ep["clips"][0]["shots"]:
            sh["seconds"] = 15
    assert "the format is" in messages(issues_for(tmp_path, long))

    def allowed(ep):
        long(ep)
        ep["max_seconds"] = 600
    assert "the format is" not in messages(issues_for(tmp_path, allowed))


def test_episode_length_outside_format(tmp_path):
    def m(ep):
        ep["clips"] = ep["clips"][:1]
        ep["clips"][0]["shots"] = ep["clips"][0]["shots"][:1]
    assert "the format is" in messages(issues_for(tmp_path, m))


def test_camera_grammar_flags_jump_cuts_and_bad_continuity(series_dir):
    import yaml
    from studio.lint import lint_episode
    from studio.project import load
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    ep["clips"][0]["transition_in"] = "continuous"
    for sh in ep["clips"][0]["shots"]:
        sh.update(size="ms", angle="eye", characters=["arga"])
    ep["clips"][0]["shots"][1]["lines"][0]["who"] = "vo:marni"
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    msgs = [i.message for i in lint_episode(load(series_dir), load(series_dir).episode("ep001"))]
    assert any("jump cut" in m for m in msgs)
    assert any("continuous on the first clip" in m for m in msgs)


def test_camera_grammar_flags_a_repeated_move_across_a_subject_change(series_dir):
    import yaml
    from studio.lint import lint_episode
    from studio.project import load
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    clip = ep["clips"][0]
    clip["flow"] = "cuts"
    a, b = clip["shots"][0], clip["shots"][1]
    a.update(size="insert", move="push-in", characters=[])
    a.pop("lines", None)
    b.update(size="cu", move="push-in", characters=["arga"])
    for ln in b.get("lines", []):
        ln["who"] = "arga"
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    msgs = [i.message for i in lint_episode(load(series_dir), load(series_dir).episode("ep001"))]
    assert any("restarts on a new subject" in m for m in msgs)


def test_outline_and_scaffold(series_dir):
    import yaml
    from studio import writers
    from studio.lint import lint_episode
    from studio.project import load
    (series_dir / "outline.yaml").write_text(yaml.safe_dump({"episodes": [
        {"number": 1, "status": "approved", "logline": "x", "threads": [{"thread": "lamp", "beat": "open"}]},
        {"number": 2, "title": "Next", "logline": "Arga returns.", "threads": [{"thread": "father", "beat": "advance"}]}]}))
    p = load(series_dir)
    msgs = [i.message for i in lint_episode(p, p.episode("ep001"))]
    assert any("outline beats not in the script" in m and "lamp" in m for m in msgs)
    path = writers.scaffold(p, 2)
    assert "thread: father, beat: advance" in path.read_text()
    p2 = load(series_dir)
    assert p2.episode("ep002").status == "draft"
    sheet = writers.lines_sheet(p2, "ep001", series_dir / "lines.md").read_text()
    assert "Nyai Marni → Arga | Kowe wis bali." in sheet


def test_board_lists_outline_episodes_not_yet_written(series_dir, capsys):
    import yaml
    from studio.cli import main
    (series_dir / "outline.yaml").write_text(yaml.safe_dump({"episodes": [
        {"number": 2, "title": "Next", "logline": "Arga returns."}]}))
    assert main(["--series", str(series_dir), "board"]) == 0
    out = capsys.readouterr().out
    assert "ep001" in out and "(not written)" in out and "Next" in out


def test_developed_outline_entry_is_checked_for_craft(series_dir):
    import yaml
    from studio.lint import lint_outline
    from studio.project import load
    (series_dir / "outline.yaml").write_text(yaml.safe_dump({"episodes": [{
        "number": 1, "logline": "x", "question_out": "Who is he.",
        "beats": {"hook": "a bell"},
        "scenes": [{"id": "c01", "place": "warung", "want": "w", "turn": "t", "value": "calm", "transition_in": "dissolve"}]}]}))
    msgs = [i.message for i in lint_outline(load(series_dir))]
    assert any("beat sheet incomplete" in m for m in msgs)
    assert any("question_out" in m for m in msgs)
    assert any("value should show a shift" in m for m in msgs)
    assert any("nothing to transition from" in m for m in msgs)
    assert any("thumbnail" in m for m in msgs)


def _outline(series_dir, episodes, acts=None):
    import yaml
    (series_dir / "outline.yaml").write_text(yaml.safe_dump(
        {"acts": acts or [{"title": "One", "episodes": [1, 10], "ends": "x"},
                          {"title": "Two", "episodes": [11, 20], "ends": "y"}],
         "episodes": episodes}, allow_unicode=True))


def _scene(sid, **kw):
    return {"id": sid, "place": "warung", "want": "w", "turn": "t", "value": "a → b", **kw}


def test_ledger_flags_a_reveal_resting_on_what_the_viewer_never_saw(series_dir):
    from studio.lint import lint_outline
    from studio.project import load
    _outline(series_dir, [
        {"number": 1, "logline": "x", "scenes": [_scene("c01", shows=["bell-sound"], learns={"marni": ["bell-sound"]})]},
        {"number": 2, "logline": "y", "scenes": [_scene("c01", relies_on=[
            "bell-sound",                 # the viewer saw it in ep001: fine
            "seno-bent-finger",          # never on screen: error
            "arga:bell-sound",            # Arga was never told: error
            "marni:bell-sound"])]},      # Marni learned it: fine
    ])
    msgs = [i.message for i in lint_outline(load(series_dir)) if i.level == "error"]
    assert any("'seno-bent-finger', which the viewer has never seen" in m for m in msgs)
    assert any("'bell-sound', which arga has never seen" in m for m in msgs)
    assert len(msgs) == 2


def test_ledger_names_a_fact_shown_too_late(series_dir):
    from studio.lint import lint_outline
    from studio.project import load
    _outline(series_dir, [
        {"number": 1, "logline": "x", "scenes": [_scene("c01", relies_on=["the-wedding-year"])]},
        {"number": 2, "logline": "y", "scenes": [_scene("c01", shows=["the-wedding-year"])]},
    ])
    msgs = [i.message for i in lint_outline(load(series_dir))]
    assert any("only shown later, in ep002/c01" in m for m in msgs)


def test_plot_checks_question_chain_act_windows_and_cold_threads(series_dir):
    import yaml
    from studio.lint import lint_outline
    from studio.project import load
    sy = series_dir / "series.yaml"
    s = yaml.safe_load(sy.read_text())
    s["threads"] = [{"id": "father", "question": "q", "opens_act": 1, "pays_off_act": 2},
                    {"id": "lamp", "question": "q", "opens_act": 2}]
    sy.write_text(yaml.safe_dump(s))
    _outline(series_dir, [
        {"number": 1, "logline": "x", "question_out": "Why does the widow know his mother's name?",
         "threads": [{"thread": "father", "beat": "open"}, {"thread": "lamp", "beat": "open"}]},
        {"number": 2, "logline": "y", "question_in": "Will the lake rise tonight?",
         "threads": [{"thread": "father", "beat": "reveal"}]},
        {"number": 3, "logline": "z", "question_in": "x",
         "threads": [{"thread": "lamp", "beat": "open", "early": "showrunner"}]},
        {"number": 12, "logline": "w", "threads": [{"thread": "lamp", "beat": "advance"}]},
    ])
    issues = lint_outline(load(series_dir))
    text = [f"{i.level} {i.where} {i.message}" for i in issues]
    assert any("ep002" in t and "question_in does not pick up" in t for t in text)
    assert any("warning outline/ep001" in t and "'lamp' opens in act 1" in t for t in text)
    assert not any("ep003" in t and "opens in act" in t for t in text)  # `early:` records the agreement
    assert any("error outline/ep002" in t and "'father' gets a reveal in act 1" in t for t in text)
    assert any("'father' untouched since ep002" in t for t in text)


def test_question_chain_tolerates_a_paraphrase():
    from studio.lint import _overlap
    out = "If the old well never ran dry, where did the water in the jar come from, and who carried it?"
    assert _overlap(out, "The old well never ran dry, so where did the water in the jar come from?") >= 0.3
    assert _overlap(out, "Will the lake rise tonight?") < 0.3


def test_continuity_flags_a_costume_change_without_a_time_jump_and_a_missing_signature(series_dir):
    import yaml
    from studio.lint import lint_episode
    from studio.project import load
    sy = series_dir / "series.yaml"
    s = yaml.safe_load(sy.read_text())
    s["threads"].append({"id": "bell", "question": "q", "every_episode": True, "cue": "bell"})
    sy.write_text(yaml.safe_dump(s))
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    ep["clips"][1]["wardrobe"] = {"arga": "formal"}
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    msgs = [i.message for i in lint_episode(load(series_dir), load(series_dir).episode("ep001"))]
    assert any("arga changes from 'work' to 'formal' with no time jump" in m for m in msgs)
    assert any("no 'bell' anywhere in the script" in m for m in msgs)
    ep["clips"][1]["transition_in"] = "dissolve"
    ep["clips"][1]["shots"][0]["action"] = "Arga sits; the bell on his wrist rings."
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    msgs = [i.message for i in lint_episode(load(series_dir), load(series_dir).episode("ep001"))]
    assert not any("time jump" in m or "anywhere in the script" in m for m in msgs)


def test_lint_warns_when_sound_asks_a_device_to_talk(series_dir):
    import yaml
    from studio.lint import lint_episode
    from studio.project import load
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    ep["clips"][0]["sound"] = "dawn birds; the gate clip's tinny audio from the phone"
    ep["clips"][1]["sound"] = "frogs, water lapping, a phone screen glowing"  # a device, but silent: fine
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    msgs = [(i.where, i.message) for i in lint_episode(load(series_dir), load(series_dir).episode("ep001"))]
    flagged = [w for w, m in msgs if "invented speech" in m]
    assert flagged == ["ep001/c01"]


def test_lint_asks_for_a_beauty_shot_of_each_lead_on_screen(series_dir):
    import yaml
    from studio.lint import lint_episode
    from studio.project import load
    sy = series_dir / "series.yaml"
    s = yaml.safe_load(sy.read_text())
    s.setdefault("recipes", {})["glow"] = {"feeling": "lovely", "size": "mcu", "beauty": True}
    s["beauty"] = {"leads": ["arga"], "from_episode": 1}
    sy.write_text(yaml.safe_dump(s))
    msgs = [i.message for i in lint_episode(load(series_dir), load(series_dir).episode("ep001"))]
    assert any("arga is on screen but has no beauty shot" in m and "glow" in m for m in msgs)
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    shot = next(sh for c in ep["clips"] for sh in c["shots"] if "arga" in sh.get("characters", []))
    shot["recipe"] = "glow"
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    msgs = [i.message for i in lint_episode(load(series_dir), load(series_dir).episode("ep001"))]
    assert not any("beauty shot" in m for m in msgs)
    s["beauty"]["from_episode"] = 2  # older episodes are left alone
    sy.write_text(yaml.safe_dump(s))
    shot["recipe"] = ""
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    msgs = [i.message for i in lint_episode(load(series_dir), load(series_dir).episode("ep001"))]
    assert not any("beauty shot" in m for m in msgs)


def test_lint_gives_a_featured_lead_her_best_two_beauty_shots_one_keyframed(series_dir):
    import yaml
    from studio.lint import lint_episode
    from studio.project import load
    sy = series_dir / "series.yaml"
    s = yaml.safe_load(sy.read_text())
    s.setdefault("recipes", {})["glow"] = {"feeling": "lovely", "size": "mcu", "beauty": True}
    s["beauty"] = {"leads": ["arga"], "from_episode": 1, "featured": ["arga"], "featured_from": 1}
    sy.write_text(yaml.safe_dump(s))
    path = series_dir / "episodes/ep001/episode.yaml"
    ep = yaml.safe_load(path.read_text())
    hers = [sh for c in ep["clips"] for sh in c["shots"] if "arga" in sh.get("characters", [])]
    hers[0]["recipe"] = "glow"
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))

    def featured():
        return [i.message for i in lint_episode(load(series_dir), load(series_dir).episode("ep001"))
                if "featured lead" in i.message]
    assert featured() and "has 1" in featured()[0]  # one beauty shot is not her best
    if len(hers) < 2:  # the fixture may give her only one shot: add a second
        clip = next(c for c in ep["clips"] if hers[0] in c["shots"])
        clip["shots"].append({**hers[0], "id": "s99"})
    else:
        hers[1]["recipe"] = "glow"
    for sh in [sh for c in ep["clips"] for sh in c["shots"] if "arga" in sh.get("characters", [])]:
        sh["keyframe"] = False
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    assert featured() and "0 keyframed" in featured()[0]  # two, but none designed
    for sh in [sh for c in ep["clips"] for sh in c["shots"] if sh.get("recipe") == "glow"][:1]:
        sh["keyframe"], sh["keyframe_moment"] = True, "her face in the best light"
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    assert not featured()
    s["beauty"]["featured_from"] = 2  # older episodes are left alone
    sy.write_text(yaml.safe_dump(s))
    for sh in [sh for c in ep["clips"] for sh in c["shots"]]:
        sh["keyframe"] = False
    path.write_text(yaml.safe_dump(ep, allow_unicode=True))
    assert not featured()


def test_a_oner_keyframes_only_its_opening_frame(tmp_path):
    def oner(ep):
        c = ep["clips"][0]
        c["flow"] = "oner"
        for sh in c["shots"]:
            sh["move"] = "track"
    def mid_keyframe(ep):
        oner(ep)
        ep["clips"][0]["shots"][1]["keyframe"] = True
    assert "keyframes after the first shot" not in messages(issues_for(tmp_path, oner), "warning")
    assert "keyframes after the first shot (s02)" in messages(issues_for(tmp_path, mid_keyframe), "warning")


def test_keyframe_placement_warnings(tmp_path):
    def continuous_with_opener(ep):
        ep["clips"][1]["transition_in"] = "continuous"
    assert "two openings fight" in messages(issues_for(tmp_path, continuous_with_opener), "warning")

    def continuous_bare(ep):
        ep["clips"][1]["transition_in"] = "continuous"
        ep["clips"][1]["shots"][0]["keyframe"] = False
    w = messages(issues_for(tmp_path, continuous_bare), "warning")
    assert "two openings fight" not in w and "rely on character sheets alone" not in w

    def crowded(ep):
        shots = ep["clips"][0]["shots"]
        shots.append({**shots[1], "id": "s03", "keyframe": True, "size": "cu"})
        shots.append({**shots[1], "id": "s04", "keyframe": True, "size": "ms"})
        shots[1]["keyframe"] = True
    assert "4 keyframes (s01, s02, s03, s04)" in messages(issues_for(tmp_path, crowded), "warning")
