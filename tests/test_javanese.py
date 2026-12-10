"""Written Javanese vs spoken: subtitles keep the writing, voices get `say:`."""
import copy

from conftest import EPISODE, write_series

from studio import lint, prompts
from studio.languages.jv import suggest_say
from studio.project import load
from studio.schema import Line


def test_suggest_say_rounds_open_final_a():
    assert suggest_say("Aku dudu naga.") == "Aku dudu nogo."
    assert suggest_say("Sapa sing njaga banyu, bakal dijaga banyu.") == "Sopo sing njogo banyu, bakal dijogo banyu."
    assert suggest_say("Kaya klinthingan…") == "Koyo klinthingan…"
    assert suggest_say("Banyu iki berkah.") == "Banyu iki berkah."  # nothing to change
    assert suggest_say("Aku ora duwe anak kaya kowe.") == "Aku ora duwe anak koyo kowe."  # ora is said as written


def test_voices_get_say_and_subtitles_keep_text(tmp_path):
    ep = copy.deepcopy(EPISODE)
    ln = ep["clips"][0]["shots"][1]["lines"][0]
    ln["text"], ln["say"] = "Sapa kowe?", "Sopo kowe?"
    p = load(write_series(tmp_path, ep))
    clip = p.episodes["ep001"].clips[0]
    assert prompts.scripted_lines(clip) == ["Sopo kowe?"]
    assert clip.shots[1].lines[0].text == "Sapa kowe?"
    assert Line(who="x", text="Iki").spoken == "Iki"


def test_lint_suggests_say_for_javanese(tmp_path):
    ep = copy.deepcopy(EPISODE)
    ep["clips"][0]["shots"][1]["lines"][0]["text"] = "Sapa kowe?"
    issues = lint.lint_series(load(write_series(tmp_path, ep)))
    assert any("suggested `say: Sopo kowe?`" in i.message for i in issues)


def test_a_spoken_form_the_native_speaker_gave_is_suggested_as_given():
    from studio.languages.jv import suggest_say
    assert suggest_say("Mengko.") == "Mêngko."
    assert suggest_say("mengko wae") == "mêngko wae"
