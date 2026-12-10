"""The fuller camera grammar: lenses, moves that land, motivated light, palettes, feeling recipes."""
import copy

import pytest
import yaml
from conftest import EPISODE, write_series

from studio import lint, prompts
from studio.project import ProjectError, load
from studio.schema import Clip, Shot


def project_with(tmp_path, mutate_ep=None, recipes=None):
    ep = copy.deepcopy(EPISODE)
    if mutate_ep:
        mutate_ep(ep)
    root = write_series(tmp_path, ep)
    if recipes is not None:
        series = yaml.safe_load((root / "series.yaml").read_text())
        series["recipes"] = recipes
        (root / "series.yaml").write_text(yaml.safe_dump(series, allow_unicode=True))
    return load(root)


def test_plain_shot_prompt_is_unchanged_by_the_new_fields():
    """Shots written before the fuller grammar keep their exact prompt text, so nothing rendered goes stale."""
    sh = Shot(id="s1", seconds=3, size="mcu", angle="low", move="push-in", camera="Arga's eye line", action="x")
    assert prompts.camera(sh) == "Medium close-up, low angle, slow push-in. Arga's eye line"
    clip = Clip(id="c1", location="warung", shots=[sh])
    assert prompts.look(clip) == "" and not prompts._graded(clip, sh)


def test_full_shot_names_lens_speed_landing_and_light():
    sh = Shot(id="s1", seconds=3, size="cu", move="push-in", speed="slow", lens="tele",
              move_to="tight on Ayu's eyes", light="lamp from the left", action="x")
    text = prompts.camera(sh)
    assert "physically travels toward the subject (not a zoom)" in text
    assert "85mm telephoto" in text and "slow, almost imperceptible" in text
    assert "The move ends on: tight on Ayu's eyes" in text and "Light: lamp from the left" in text


def test_scene_light_and_palette_reach_both_prompts(tmp_path):
    def m(ep):
        ep["clips"][0]["light"] = "one oil lamp"
        ep["clips"][0]["palette"] = {"main": "slate blue", "secondary": "amber", "accent": "red string"}
    p = project_with(tmp_path, m)
    ep = p.episodes["ep001"]
    clip = ep.clips[0]
    kf = prompts.keyframe_prompt(p, ep, clip, clip.shots[0], ["ref"])
    assert "one oil lamp" in kf and "one small accent of red string" in kf
    assert "never a storyboard" in kf  # graded shots are told: one photograph, not panels


def test_recipe_fills_only_what_the_shot_leaves_empty(tmp_path):
    def m(ep):
        sh = ep["clips"][0]["shots"][0]
        sh["recipe"] = "dread"
        sh["size"] = "ws"
    p = project_with(tmp_path, m, recipes={"dread": {"feeling": "wrong", "size": "mcu", "move": "push-in",
                                                     "lens": "tele", "note": "low key"}})
    sh = p.episodes["ep001"].clips[0].shots[0]
    assert (sh.size, sh.move, sh.lens) == ("ws", "push-in", "tele")  # the shot's own size wins
    assert sh.camera.endswith("low key")


def test_unknown_recipe_is_a_load_error(tmp_path):
    def m(ep):
        ep["clips"][0]["shots"][0]["recipe"] = "nope"
    with pytest.raises(ProjectError, match="recipe 'nope'"):
        project_with(tmp_path, m, recipes={})


def test_lint_asks_drafts_for_light_palette_lens_and_landing(tmp_path):
    def m(ep):
        sh = ep["clips"][0]["shots"][1]
        sh.update(size="cu", lens="wide", move="push-in")
    warns = " | ".join(i.message for i in lint.lint_series(project_with(tmp_path, m)) if i.level == "warning")
    assert "no `light:`" in warns and "no `palette:`" in warns
    assert "wide lens on a cu" in warns and "push-in with no `move_to:`" in warns


def test_lint_leaves_locked_scripts_alone(tmp_path):
    def m(ep):
        ep["status"] = "locked"
        ep["locked_by"] = "test"
    warns = " | ".join(i.message for i in lint.lint_series(project_with(tmp_path, m)) if i.level == "warning")
    assert "no `palette:`" not in warns
