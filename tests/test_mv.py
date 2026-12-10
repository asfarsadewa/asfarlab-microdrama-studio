"""Music videos: offline, end to end. Keyframes and clips through the episode pipeline, then the edit."""
import json

import yaml

from studio import media
from studio.cli import main
from studio.project import load

MV = {
    "id": "mv-test", "title": "Test MV", "song": "theme", "approved_by": "test", "budget_usd": 5,
    "subtitle_languages": ["id", "zh"], "title_card": "MINI SERIES", "title_at": 4.0,
    "fade_in": 0.5, "fade_out": 0.5,
    "clips": [
        {"id": "m01", "location": "warung", "time_of_day": "dawn",
         "shots": [{"id": "s01", "seconds": 3, "size": "ews", "action": "Mist on the lake.", "keyframe": True}]},
        {"id": "m02", "location": "warung", "wardrobe": {"arga": "work"},
         "shots": [{"id": "s01", "seconds": 4, "size": "cu", "action": "Arga looks up.", "characters": ["arga"],
                    "keyframe": True}]},
    ],
    "cuts": [{"clip": "m01", "at": 0}, {"clip": "m02", "at": 2.5, "offset": 0.2}],
    "lyrics": [{"start": 1.0, "end": 3.0, "text": "Banyu ora tau lali",
                "subs": {"id": "Air tak pernah lupa", "zh": "湖水从不忘记"}}],
}


def _setup(series_dir, tmp_path, **over):
    song = tmp_path / "theme.mp3"
    media.ffmpeg("-f", "lavfi", "-i", "sine=f=330:d=6", "-c:a", "libmp3lame", str(song))
    music = series_dir / "music"
    music.mkdir(exist_ok=True)
    (music / "theme.yaml").write_text(yaml.safe_dump({"id": "theme", "title": "Theme", "style": "a song",
                                                      "approved": str(song)}))
    (music / "mv-test.yaml").write_text(yaml.safe_dump({**MV, **over}, allow_unicode=True))
    return song


def test_mv_renders_and_cuts_to_the_song(series_dir, tmp_path):
    _setup(series_dir, tmp_path)
    args = ["--series", str(series_dir), "--fake", "mv"]
    assert main(args + ["plan", "mv-test"]) == 0
    assert main(args + ["run", "mv-test"]) == 0
    assert main(args + ["approve", "mv-test", "keyframe/m01/s01", "--by", "test"]) == 0
    assert main(args + ["cut", "mv-test"]) == 0
    p = load(series_dir, fake=True)
    out = p.render_dir("mv-test")
    film = media.probe(out / "mv-test.mp4")
    assert abs(film.duration - 6.0) < 0.2 and (film.width, film.height) == (720, 1280) and film.has_audio
    assert "湖水从不忘记" in (out / "mv-test.zh.srt").read_text()
    assert "Banyu ora tau lali" in (out / "mv-test.sung.srt").read_text()
    # its state lives in its own fake folder, never in an episode's
    assert json.loads((out / "manifest.json").read_text())["artifacts"]["clip/m02"]["status"] == "done"


def test_mv_video_prompt_asks_for_no_speech(series_dir, tmp_path):
    _setup(series_dir, tmp_path)
    p = load(series_dir, fake=True)
    mv = p.music_video("mv-test")
    from studio import prompts
    text = prompts.video_prompt(p, mv, mv.clips[1], prompts.VideoRefs(images=[], audio=[], keyframe_index={}))
    assert "music video" in text and "nobody speaks or sings" in text
    assert "Episode" not in text.split("\n")[0]


def test_mv_check_catches_short_clips_and_missing_subs(series_dir, tmp_path):
    _setup(series_dir, tmp_path, cuts=[{"clip": "m01", "at": 0}, {"clip": "m02", "at": 1.0}],
           lyrics=[{"start": 0, "end": 1, "text": "x", "subs": {"id": "y"}}])
    from studio import mv as mvmod
    p = load(series_dir, fake=True)
    errs = mvmod.check(p, p.music_video("mv-test"), 6.0)
    assert any("m02" in e and "needs 5.0s" in e for e in errs)
    assert any("no zh subtitle" in e for e in errs)


def test_unapproved_mv_refuses_a_paid_run(series_dir, tmp_path):
    _setup(series_dir, tmp_path, approved_by="")
    assert main(["--series", str(series_dir), "mv", "run", "mv-test"]) == 1


def test_a_judge_verdict_wrapped_in_a_list_is_read():
    from studio.qc.checks import flatten_scores
    assert flatten_scores([{"identity": 4, "setting": 5}], ["identity", "setting"]) == {"identity": 4.0, "setting": 5.0}


def test_an_empty_shot_is_not_scored_on_identity():
    from studio.qc.checks import flatten_scores
    assert flatten_scores({"identity": {}, "continuity": 5}, ["identity", "continuity"]) == {"continuity": 5.0}
