# Microdrama Studio: notes for agents

This repo produces vertical microdrama series for phones. `docs/PRODUCTION.md` is the working method. Read it before any production work, and follow it step by step. `series/unclaimed/` is the reference series.

"The owner" in these notes is the person who runs the show. The owner has the showrunner role.

## First run

1. Run `pip install -e '.[dev]'`, then `pytest`. Report each failure to the owner.
2. Read `docs/PRODUCTION.md`, then `series/unclaimed/outline.yaml` and `series/unclaimed/episodes/ep001/episode.yaml`.
3. Run `studio lint` and `studio --fake run ep001 --resolution 720p`. Both are free.
4. Ask the owner for the premise, the dialogue language and the subtitle languages. Then make `series/<id>/`.

Ask the owner what the files do not answer. Ask in one message. If the owner says "just go", list your assumptions at the top of your reply.

## Studio rules

- Sign-off fields belong to people. Never set `status: locked`, `locked_by`, `language_review`, an outline entry's `status: approved` or a translation file's `status: reviewed`.
- Paid commands need the owner's go-ahead each time. The paid commands are `studio sheet`, `studio translate`, `studio song`, `studio mv run` and `studio run` without `--fake`. Quote the `studio plan` estimate when you ask.
- Make paid calls only through `studio`. The budget guard and `ledger.csv` see each call there. Do not write ad-hoc API scripts for production media.
- Dialogue is a draft until a native speaker reviews it.
- Write each line as the language is written. If the language has a pack in `studio/languages/`, give each line its spoken form in `say:`.
- Do not change the spelling of a line to match a transcript.
- Say every plot point aloud once. Put each plot clue on something big and simple.
- Write subtitles in `translations.<lang>.yaml`. Do not write them inline.

## Run

- Check the scripts: `studio lint`
- See the slate: `studio board`
- Scaffold an episode from its outline entry: `studio new 2`
- Make the dialogue review sheet: `studio lines ep002`
- Estimate the cost: `studio plan ep002`
- Dry run, free: `studio --fake run ep002`
- Real run, paid: `studio run ep002`
- Review page: `studio review ep002`
- Accept or send back a held take: `studio approve ep002 clip/c02 --by NAME --role director` or `studio reject ep002 clip/c02 --note "..."`
- Delivery checklist: `studio ready ep002`, then `studio deliver ep002 --by NAME`

Global options come before the command: `studio --series series/<id> --fake run ep002`.

## Repo rules

- Run `pytest` before each commit. The suite must stay free and offline.
- Put prompt changes in `studio/prompts.py` only. A prompt change changes the artifact hashes. Say in the commit which artifacts re-render.
- Send each ffmpeg call through `studio.media.ffmpeg`. It adds `-nostdin` and a timeout.
- A new provider implements `studio/providers/base.py`. Give it a fake twin in `studio/providers/fake.py` and tests.
- A `--fake` run lives in a sandbox in `renders/fake/`. Never point a test or a fake run at a real manifest.
- Never commit `renders/`. The manifests (`episodes/*/manifest.json`), `decisions.jsonl` and `ledger.csv` stay tracked.
- Never print or commit an API key. Never commit `.env`.
- Detach a long real run from your shell. See "Long renders" in `docs/PRODUCTION.md`.
- All docs, messages and credits follow `docs/COPY.md`. Dialogue and translations are exempt. Scan before a commit.
- Add each new trap to "Known traps" in `docs/PRODUCTION.md`.
- Say what you could not verify. You cannot hear the voices yourself.

## Rights

Do not make a series from characters, stories or brands that other people own. If you have the rights, you can. Do not generate a real person's face or voice without their consent. Read `NOTICE.md`.
