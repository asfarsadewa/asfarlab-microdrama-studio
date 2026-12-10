"""Songs: brief -> prompt -> candidate, offline."""
import pytest
import yaml

from studio import music
from studio.project import load
from studio.providers.fake import FakeMusic

BRIEF = {"id": "opening", "title": "Tembang", "use": "opening MV",
         "style": "2010s Korean pop duet ballad, mid-tempo, danceable, piano and strings over a soft 808 beat",
         "singers": {"arga": "warm male tenor"}, "lyrics": "[Chorus - duet]\nBanyu ora tau lali", "seconds": 150}


@pytest.fixture
def project(series_dir):
    return load(series_dir)


def _brief(project):
    d = project.root / "music"
    d.mkdir(exist_ok=True)
    (d / "opening.yaml").write_text(yaml.safe_dump(BRIEF))


def test_prompt_has_style_singers_and_lyrics(project):
    _brief(project)
    p = music.prompt(project, music.load_song(project, "opening"))
    assert p.startswith("2010s Korean pop duet ballad")
    assert "Arga: warm male tenor" in p and "Length: about 2:30" in p
    assert p.rstrip().endswith("Banyu ora tau lali")
    assert "Sing the words exactly as written" in p


def test_candidates_number_up_and_keep_lyrics(project, tmp_path):
    _brief(project)
    gen = FakeMusic(seconds=1)
    a = music.generate(project, gen, "opening", folder=tmp_path)
    b = music.generate(project, gen, "opening", folder=tmp_path)
    assert a.path.name == "opening-candidate1.mp3" and b.path.name == "opening-candidate2.mp3"
    assert "Banyu ora tau lali" in a.path.with_suffix(".lyrics.txt").read_text()
    assert a.usd == 0.08
