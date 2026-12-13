# agy-rex-resume

![Auto-Resume for Antigravity CLI (agy) in Rex](assets/hero.png)

Zero-daemon [Program Resume Protocol (OSC 7577)](https://www.superlogical.com/rex/docs/build/program-resume) plugin for **Google Antigravity CLI (`agy`)** in [**Rex**](https://www.superlogical.com/rex/docs/what-is-rex) — giving `agy` the same automatic server-restart recovery that `pi` and Claude Code have out of the box.

## Why

When a Rex server restarts (`systemctl --user restart rex` or machine reboot):
- `pi` natively emits signed `OSC 7577` reports (`pi --session <uuid>`) and matches Rex's built-in `pi` trust rule.
- `agy` does not emit `OSC 7577` natively and has no built-in Rex trust rule, so `agy` panes fall back to an empty shell.

`agy-rex-resume` bridges both sides without background daemons, state files, or patching `agy`.

## Architecture

1. **Self-contained `agy` plugin** (`plugin.json` + `hooks.json` + `rex-resume.py`, ~195 lines of stdlib Python):
   - Runs on `SessionStart` and turn-0 `PreInvocation` (`invocationNum == 0` -> completely stateless, no disk cache).
   - Reads the owning `agy` process's `OSC7577_TOKEN` and writes a SHA-256 signed `OSC 7577` sequence (`agy --resume <conversationId>` + `cwd`) atomically to the PTY (`/proc/<pid>/fd/*` on Linux, `ps -o tty=` / `/dev/tty` on macOS).
   - **Subagent guard**: cross-checks open `presence/<uuid>.lock` descriptors (Linux) and read-only queries `conversation_summaries.db` (`parent_conversation_id`, `nesting_depth`) so subagents never overwrite the parent TUI's conversation ID.
2. **Two Rex trust + detection rules** (`rex/init.lua`):
   - `resume.trust.agy`: trusts `OSC 7577` `agy --resume <uuid>` reports, keeps interactive flags (`--dangerously-skip-permissions`, `--model`, `--effort`, `--mode`, `--agent`, `--sandbox`, `--add-dir`, etc.), drops one-shot/picker flags, and sets `detect = true` so repeated restarts preserve `--resume <uuid>` even before your next prompt.
   - `resume.trust.agy_new`: catches fresh interactive `agy` (and `-c`/`--continue`) panes sitting at the welcome screen before a conversation starts.

## Installation

### 1. Install the `agy` plugin

```bash
agy plugin install https://github.com/night-snack/agy-rex-resume
```

Verify with:

```bash
agy plugin list
```

### 2. Add the Rex resume rules

Copy [`rex/init.lua`](rex/init.lua) to `~/.config/rex/init.lua` (or append its `rex.set(...)` blocks if you already have an `init.lua`), then validate and hot-reload Rex:

```bash
mkdir -p ~/.config/rex
cp rex/init.lua ~/.config/rex/init.lua
rex config check
rex config reload
```

`rex config check` should show 10 resume rules (8 built-in + `agy` + `agy_new`) with zero warnings.

## Verification

From inside an active `agy` pane in Rex:

```bash
rex block call -b "$REX_BLOCK" program_resume_records
```

Once a conversation has started (`SessionStart` / `PreInvocation`), `chosen: true`, `trusted: true`, `rule: "agy"`, and `command: ["agy", "--resume", "<uuid>", ...]` appear.

## Rollback

```bash
agy plugin uninstall rex-resume
rm -f ~/.config/rex/init.lua
rex config reload
```
