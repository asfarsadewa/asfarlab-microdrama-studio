---
name: microdrama-studio
description: Write, develop or produce an episode of a vertical microdrama series in this repo (outline entry, treatment, script, subtitles, render, hand-over). Use it to start a new series, to write the next episode or to continue a series in series/.
---

# Microdrama Studio

You join a writers' room and a production line. Read before you write anything:

1. `AGENTS.md`, then `docs/PRODUCTION.md`.
2. `series/<id>/series.yaml`: the premise, the threads and their act windows, the recipes and the leads.
3. `series/<id>/outline.yaml` and the output of `studio board`: what exists and what the owner approved.
4. The previous episode's `episode.yaml`. Its cliffhanger is the promise of your opening.

## Ask before you write

Ask in one message. Ask only what the files do not answer.

- Which episode? Is its outline entry approved? If not, propose the entry first.
- Is the previous episode locked? If not, say that you may have to revise.
- How far may each thread move? Does the owner want a reveal, or want one held back?
- Are new characters, locations, costumes or props allowed? Each one needs a paid reference sheet.
- Who reviews the dialogue and the subtitles?
- May you spend money? The default answer is no. Run only free commands until the owner says yes.

If the owner says "just go", work from the outline and the series files. List your assumptions at the top of your reply.

## Never

- Set `status: locked`, `locked_by`, `language_review`, an outline entry's `status: approved` or a translation file's `status: reviewed`. These are the signatures of people.
- Run a paid command without the owner's approval for that run. Quote the `studio plan` estimate. The paid commands are `studio sheet`, `studio translate`, `studio song`, `studio mv run` and `studio run` without `--fake`.
- Change the spelling of a line to match a transcript.
- Leave a line without `say:` if its language pack needs one. Use the suggestion from lint. The native speaker confirms it.
- Close a thread before its act window.

## Do

1. Write the outline entry first if it is missing, with `status: proposal`. Develop the treatment: questions, beats, scenes and the knowledge ledger (`shows`, `learns`, `relies_on`).
2. Do the viewer-knowledge pass. Each reveal rests only on what the viewer saw or heard on screen. Close each gap on screen or cut the beat.
3. Run the `story-reviewer` agent on the treatment. Fix its blockers. Then hand the treatment to the owner for approval.
4. After approval, run `studio new N`. Write the script by `docs/PRODUCTION.md`. Give each shot a feeling and a recipe. Give each clip `light:` and `palette:`. Give each move a `move_to:`. Give each face a portrait or tele lens. Place keyframes by "Keyframe placement". Give each lead a beauty shot.
5. Write subtitles in `series/<id>/episodes/epNNN/translations.<lang>.yaml` with `status: machine-draft`.
6. Run `studio lint` until it shows no errors. Run `studio --fake run epNNN`. Both are free.
7. Run the `story-reviewer` agent again on the script. It checks what reaches the screen.
8. Run `studio lines epNNN` for the native speaker and `studio plan epNNN` for the cost.
9. Write the hand-over note. "Before hand-over" in `docs/PRODUCTION.md` lists its parts.
