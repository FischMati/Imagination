# Imagination

Create and edit images in Codex with [Nano Banana 3](https://ai.google.dev/gemini-api/docs/models/gemini-nano-banana-3).
The plugin includes a skill and a local MCP server. MCP connects Codex to the tools that plan and run each request.

Imagination uses the Gemini API directly. You can plan offline, compare models, edit a portrait from several views, or create a transparent PNG. The server shows the estimated image cost before you approve a request.

## Install in Codex

Use macOS or Linux with Python 3.11 or later on your path. The server uses the Python standard library.
Run these commands in the Codex profile where you want the plugin.

```sh
codex plugin marketplace add FischMati/Imagination --ref main
codex plugin add imagination@fischmati
```

If you use a local copy, replace the first command with `codex plugin marketplace add /absolute/path/to/Imagination`.
Use the directory that contains `.agents` and `.codex-plugin`. Start a new Codex session after installation.

Ask Codex to use Imagination to plan a 3:4 portrait in 2K without sending it to Google.
The default model is `gemini-nano-banana-3`. You can plan without an API key.

## Connect Google

Never put a key in a chat, command argument, plugin manifest, or repository.
For paid generation, use a [Gemini API key](https://aistudio.google.com/api-keys) for a project with billing.
[Google lists Nano Banana 3 in the paid tier](https://ai.google.dev/gemini-api/docs/pricing#gemini-nano-banana-3).
If you have Google AI Ultra, [review the developer credits](https://developers.google.com/profile/help/benefits) for your billing account.

On macOS, run the following command from a local copy. The prompt hides the key.
The command creates a login keychain entry for service `io.github.FischMati.Imagination` and account `gemini`.
It refuses to replace an existing key.

```sh
python3 -I imagination/credentials.py
```

On Linux, supply `GEMINI_API_KEY` through your secret manager to the Codex process.
This variable takes priority over the macOS keychain. Imagination ignores `GOOGLE_API_KEY`.
Restart Codex if you change its environment.

Use `imagination_status` to inspect the local configuration.
Set `probe` to true to request model metadata from Google. This lookup does not generate an image or test billing.
From a local copy, you can also run `python3 -I imagination/server.py --probe`.

## Use the tools

| Task | Tool |
| --- | --- |
| Inspect credentials or request model metadata | `imagination_status` |
| Read the offline catalog and prices | `imagination_models` |
| Preview an image request | `imagination_plan` |
| Generate or continue an image | `imagination_generate` |
| Change an image with references | `imagination_edit` |
| Plan a comparison | `imagination_portfolio_plan` |
| Run an approved comparison | `imagination_portfolio_generate` |
| Add text or layers locally | `imagination_typeset` |

Nano Banana 3 supports 1K, 2K, 4K, and 8K. For a single transparent image, use `background: transparent` and `mime_type: image/png`.
The plugin accepts up to 10 object references and 4 character references.
The [skill](../imagination/skills/imagination/SKILL.md) explains how to describe each image.
MCP clients can read three guides at `imagination://guides/workflow`, `imagination://guides/visual-brief`, and `imagination://guides/review`.

Each paid request needs its own approval. A change to the prompt, model, image, or background invalidates the previous plan.
The estimate covers image output. Input, text, thinking, and search can add charges.
Google receives the prompt and references on execution. Search and stored conversations are off by default.

Imagination saves images and metadata in `~/Documents/Imagination` by default.
Set `IMAGINATION_OUTPUT_DIR` to choose a different directory. The server keeps approvals and cost records in `~/.imagination`.
Raw prompts stay out of metadata unless you enable `record_prompt`.

## Maintain the fork

Imagination builds on [Banana Claude](https://github.com/AgriciDaniel/banana-claude) under the [MIT license](../LICENSE).
The original Claude plugin and scripts keep their original names and defaults.
Use the [maintenance guide](../imagination/MAINTENANCE.md) to update the fork, test it, or build a local package.
