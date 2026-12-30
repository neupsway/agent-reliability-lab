# Agent Reliability Lab

**An agentic game-development benchmark for Roblox and Luau.**

In progress. This step provides the sandbox and the pinned tools. **There are no live results and no way to run a real model.**

This is an independent project, not affiliated with or endorsed by Roblox, xAI, Anthropic, OpenAI, GitHub or NVIDIA.

## Setup

You need Linux x86_64 or WSL2, Python 3.10+ and [bubblewrap](https://github.com/containers/bubblewrap). No Python packages.

```sh
sudo apt install bubblewrap
python3 -m reliability_lab.tools install   # pinned Luau, Rojo, luau-lsp and Roblox type definitions
```

The installer downloads from the official releases, checks every SHA-256 and installs nothing if one is wrong. The lab checks them again before use. They go to `~/.agent-reliability-lab/tools/pinned-1`, or `ARL_TOOLS_DIR`.

## Tests

```sh
python3 -m unittest discover -s tests
```
