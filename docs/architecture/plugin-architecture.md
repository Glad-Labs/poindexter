# Plugins

**Last Updated:** 2026-12-26

A plugin is one swappable piece, such as a model provider, an image generator or
a source of topic ideas. This page explains how plugins are found and switched on, and which
kinds you can add today. For steps and examples, use
[Extending Poindexter](../operations/extending-poindexter.md).

## How a plugin is found

Each kind has an interface in `src/cofounder_agent/poindexter/plugins/` and a
named group of Python entry points. The plugins that ship with Poindexter are listed in
`plugins/registry.py`. To add your own without changing Poindexter, publish a
package that declares one:

```toml
[project.entry-points."poindexter.taps"]
slack = "my_package.slack_tap:SlackTap"
```

Install it in the same Python environment as the worker and restart. In Docker that
means building it into the image: `docker exec … pip install` is lost when the container
is recreated.

If your package and a built-in plugin share a name, yours is used.

## Which kinds you can add

`plugins/registry.py` declares 18 groups. Eight are loaded from outside
packages:

| Kind            | Entry-point group                | What it does                       |
| --------------- | -------------------------------- | ---------------------------------- |
| Tap             | `poindexter.taps`                | Adds text to searchable memory     |
| Topic source    | `poindexter.topic_sources`       | Suggests topics                    |
| Job             | `poindexter.jobs`                | Runs on a schedule                 |
| Stage           | `poindexter.stages`              | An older form of pipeline step     |
| LLM provider    | `poindexter.llm_providers`       | Talks to a model server or service |
| Image provider  | `poindexter.image_providers`     | Finds or makes images              |
| Audio generator | `poindexter.audio_gen_providers` | Makes music and ambient sound      |
| Module          | `poindexter.modules`             | A whole business function          |

The other ten are declared, but nothing loads them from outside packages yet:

- `video_providers`, `tts_providers`, `caption_providers`, `media_compositors`:
  Poindexter uses its own built-in ones, imported by name. Adding one means changing the code that calls it.
- `probes`, `reviewers`, `adapters`, `providers`, `packs`, `publish_adapters`: no
  effect. To check drafts, write a pipeline step. To publish somewhere new, write a
  publishing handler.

New pipeline steps ("atoms") are not entry points. Put a file in
`modules/<module>/atoms/` and it is found by itself.

## Settings

A plugin's settings are one row in `app_settings`, named
`plugin.<kind>.<name>`:

```json
{
  "enabled": true,
  "interval_seconds": 3600,
  "config": { "channel": "general" }
}
```

`enabled` switches it on or off, and `config` holds whatever the plugin needs. Keep API keys
in their own secret rows (`poindexter settings set <key> <value> --secret`), not in this row.

Some kinds need more than this row. A topic source also needs a row in
`external_taps` for each niche, or it never runs.

## Why it works this way

Poindexter uses existing standards rather than its own: Python entry points for
finding plugins, APScheduler for jobs, Prometheus for metrics, Singer for data
imports, and LiteLLM for reaching model providers.

Plugins and [modules](./module-v1.md) are different things. A plugin is one
capability. A module is a business function that uses many of them.

The original plan from April 2026 is
[poindexter#64](https://github.com/Glad-Labs/poindexter/issues/64).
