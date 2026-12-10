# Microdrama Studio

Microdrama Studio is a very opinionated workflow and toolkit for AI agents. A cold agent uses it to help its owner produce microdramas. A microdrama is a vertical drama series of 60 to 90 second episodes for phones. The agent writes the story with the owner, scripts each episode as YAML and drives the `studio` pipeline. The pipeline generates keyframes, video clips and voices, judges every take and cuts the episode with burned-in subtitles. People sign off at fixed gates. The studio checks everything that it can check for free.

`series/unclaimed/` is a complete sample series with one locked episode. Read it, lint it, then run it with fake providers.

## How an agent and its owner use it

1. Point your agent at this repo. `AGENTS.md` is the entry point. Claude Code also finds the `microdrama-studio` skill.
2. Tell the agent your premise. The agent writes the series bible as data in `series/<id>/` with you.
3. The agent follows `docs/PRODUCTION.md`, one episode at a time.

The agent proposes. The owner decides. The owner approves each outline entry, locks each script and approves each paid run. A native speaker reviews the dialogue. A translator reviews each subtitle language.

## Quick start

```bash
pip install -e '.[dev]'
pytest
studio lint
studio --fake run ep001 --resolution 720p
studio --fake status ep001
```

`pytest` runs the whole pipeline with offline fake providers. It costs nothing and needs no network.

The fake run makes placeholder media for the sample episode in `renders/fake/`. The fake run has its own manifest and ledger. It never touches the real ones.

To work on your own series, make `series/<id>/` with the same files as the sample. If `series/` holds more than one series, pass `--series series/<id>` or set `STUDIO_SERIES`. Global options come before the command: `studio --series series/<id> --fake run ep001`.

## The production flow

![How an episode is made: seven phases across three lanes (the owner's gates, the free studio, the paid providers), the take loop with its judge and retries, and what to do when review finds a problem](docs/media/production-flow.svg)

1. Story. Write the premise, the threads and the season outline. Develop each episode as a treatment. The owner approves it.
2. Library. Generate a reference sheet for each character costume, location and plot object. A person approves each sheet.
3. Script. Write the episode as clips and shots in `episode.yaml`. Run `studio lint` and a fake run. The owner locks the script.
4. Render. `studio plan` shows the cost. With the owner's go-ahead, `studio run` makes voices, keyframes and clips. A judge scores each take.
5. Edit. The assemble stage cuts the clips, mixes the sound and burns in subtitles for each language.
6. Release. People review the cut and sign off. `studio deliver` packages the episode with a record of each sign-off.

People sign at the gates. The studio checks the free steps offline. Each paid step is cached by a hash of its inputs, so a repeated run pays only for what changed.

## What you need

| Need | Used for | Notes |
|---|---|---|
| Python 3.11 or newer | All tools | Installs `pydantic` and `pyyaml` |
| ffmpeg and ffprobe | Measurements, the edit and QC | Must be on PATH, with libass for subtitles |
| Fonts | Titles and subtitles | Inter in `/usr/share/fonts/opentype/inter/`. WenQuanYi Zen Hei for Chinese, Japanese and Korean |
| `FAL_KEY` | Video on fal | Paid service. Also images, if `models.image` is a fal endpoint |
| `OPENAI_API_KEY` | Keyframes and reference sheets | Paid service. Needed with the default `models.image` |
| `GEMINI_API_KEY` | Judge, transcriber, TTS voices, subtitle drafts and songs | Paid service |
| `CLOUDFLARE_API_TOKEN` | Backup of `renders/` to R2 | Optional. Used only if `archive.bucket` is set |

`.env.example` lists each key. The studio reads keys from the environment and never stores them. A `--fake` run needs no keys.

## What is in this repo

| Path | Contents |
|---|---|
| `AGENTS.md` | The rules for an agent in this repo |
| `docs/PRODUCTION.md` | The complete method, with each trap that the studio has found |
| `docs/COPY.md` | The writing rules for docs and messages |
| `studio/` | The pipeline: schema, lint, stages, QC, providers, the edit and the gates |
| `studio/languages/` | Language packs. Javanese is the shipped example |
| `tests/` | The test suite. It drives the pipeline with fake providers |
| `series/unclaimed/` | The sample series: bible, outline, library and one locked episode |
| `.claude/` | A Claude Code skill and a story-reviewer agent |

## Status

The author made the episodes of one private series with this studio. The sample series ships without reference sheets or renders. Only a fake run works on it until you generate sheets. The author tested the studio on Linux. Please report what you find on macOS and Windows.

## License

The code and the docs are under the MIT license. See `LICENSE`. The sample series is under CC BY-NC 4.0. See `LICENSE-SERIES.md`. `NOTICE.md` covers third-party services and your own responsibilities.

@ashthepeasant created Microdrama Studio.
