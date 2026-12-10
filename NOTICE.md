# Notice

This toolkit calls third-party services with your own accounts. Each service has its own terms. Read them before you publish or sell a series.

| Service | Job | Key |
|---|---|---|
| HappyWan on fal | Video clips | `FAL_KEY` |
| Sunburst image model on OpenAI | Keyframes and reference sheets, with the default `models.image` | `OPENAI_API_KEY` |
| Sunburst image model on fal | Keyframes and reference sheets, if `models.image` names a fal endpoint | `FAL_KEY` |
| Google Gemini | The QC judge, the transcriber, TTS voices and subtitle drafts | `GEMINI_API_KEY` |
| Google Lyria | Songs, with `studio song` | `GEMINI_API_KEY` |
| Cloudflare R2 | Backup of `renders/`, if `archive.bucket` is set | `CLOUDFLARE_API_TOKEN` |

`series.yaml` names each model in `models:`. The defaults are in `studio/schema.py`.

## Your responsibilities

You are responsible for what you make and publish.

- Rights. Do not make a series from characters, stories, music or brands that other people own. If you have the rights, you can.
- Likeness. Do not generate a real person's face or voice without their consent.
- AI disclosure. Some platforms require a label on AI-generated video. Add the label where a platform requires it.
- Dialogue. The models can say a line wrong in a way that changes its meaning. A native speaker reviews each line before delivery.

## Not in this repo

- Rendered media. `renders/` is generated. Git ignores it.
- Reference sheets for the sample series. Generate your own with `studio sheet`.
- Fonts. The edit uses Inter, and WenQuanYi Zen Hei for Chinese, Japanese and Korean subtitles. Install them on your system.

ffmpeg and each Python package in `pyproject.toml` have their own licenses.

No warranty applies. The toolkit calls paid services, and you pay for what your agent spends. The prices in the code are listed-price estimates. Check each provider dashboard.
