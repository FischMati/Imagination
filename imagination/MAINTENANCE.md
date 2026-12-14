# Maintain Imagination

The fork adds files under `imagination/`, `.agents/plugins/`, and `.codex-plugin/`.
GitHub displays `.github/README.md` first. The fork also has a separate workflow in `.github/workflows/imagination.yml`.
Keep upstream files intact when you add a feature. This reduces merge conflicts, but upstream interfaces can still change.

## How the plugin works

Codex starts `imagination/server.py` from the plugin directory. The server sets up the upstream modules in its own Python process.
The original Claude plugin, command line tools, and JSON files stay unchanged.

- `catalog.py` adds the model, limits, and prices to the in-memory catalog. The model uses the [Interactions API](https://ai.google.dev/gemini-api/docs/image-generation).
- `bridge.py` connects the MCP tools to the existing planner, approval store, and image writer. It adds the background before the planner calculates the request fingerprint. This fingerprint identifies the exact approved request.
- `credentials.py` reads the server environment or macOS login keychain. The server uses the Google API header. The status tool never returns the secret.

The bridge relies on the cached catalog, the response format builder, the credential reader, the HTTP opener, and the MCP dispatcher.
Review these interfaces after each upstream merge. The startup guard stops if upstream adds or retires the same model, or changes the Google endpoint.
If upstream adds the model, compare its capabilities and rates with the Google documentation before you remove the duplicate registration.
Keep tests for both versions during the transition. Do not resolve conflicts with a blanket preference for either branch.

## Update the fork

Use a clean local checkout. If the remote named `upstream` is missing, add it first.

```sh
git remote add upstream https://github.com/AgriciDaniel/banana-claude.git
```

Fetch both remotes. Review the incoming changes on a separate branch.

```sh
git switch main
git pull --ff-only origin main
git fetch upstream main
git switch -c sync/banana
git log --oneline HEAD..upstream/main
git merge --no-ff --no-commit upstream/main
```

Inspect the staged changes. Run the tests before you commit the merge.
If you distribute a new plugin, increase the version in `.codex-plugin/plugin.json`. The MCP server reads this version at startup.

## Test the integration

Use Python 3.11 or later. The tests replace Google responses with local examples. They do not need an API key.

```sh
python3 -B -m unittest discover -s imagination/tests -v
python3 -B -m unittest discover -s tests
```

Run the original suite on Linux. On macOS, three upstream tests expect a Linux file recovery method.
The macOS fallback copies the reviewed bytes. The tests expect a hard link to the open file.

For development tools, install `requirements-dev.txt` in an isolated Python environment.

```sh
ruff check imagination
ruff format --check imagination
MYPYPATH=skills/banana/scripts mypy --strict --no-incremental imagination
```

## Build and test the package

Run the build from a local Git clone. The archive uses tracked files at `HEAD` and excludes local changes.
Choose a new destination each time. The build refuses to replace a file.

```sh
python3 -I imagination/package.py /tmp/Imagination.zip
```

Extract the archive in a new directory. For an isolated test, set `CODEX_HOME` to an empty directory outside the extracted package.
Add the extracted `Imagination` directory as a marketplace. Install `imagination@fischmati`.
Make sure that `codex mcp list` includes the server. In a new chat, run `imagination_status` and plan a transparent 8K PNG.
The server must return the format, price, and `network_called: false`. Do not run a paid generation as an installation test.
