# agent-bridge — Telegram ⇄ Claude Code

A pip-installable daemon that lets you talk to Claude Code from Telegram. Each
message spawns one `claude -p` turn on the host with **full tool access**;
continuity comes from `--resume <session_id>`. A `va-watch` CLI lets Claude
schedule its own wake-ups (pid exit, file appears, timer) so background work
actually gets reported back.

Stdlib only — no dependencies. Runs as a **launchd LaunchAgent on macOS** or a
**systemd user unit on Linux**; the same `agent-bridge` CLI manages both.

## ⚠️ Security first

Claude runs with `--dangerously-skip-permissions` — a Telegram message becomes
an unattended shell on this machine, as your user. That's the point (it's a
personal remote-control bot), but it means **the allowlist is the only gate.**

- Never run it with an empty `TELEGRAM_ALLOWED_USER_IDS` (empty = bootstrap
  mode: the bot only tells you your id and runs nothing).
- The bot only works in a private chat. Added to a group, it refuses and
  leaves — a group would show Claude's output and files to every member.
- Keep the bot token secret; anyone with it can impersonate the bot.

## Install

### Option A — the installer (no terminal needed to install)

Grab `agent-bridge-0.1.0.dmg`, open it, double-click **Install agent-bridge.pkg**.
It asks for your bot token, sets everything up, and starts the service.

> Unsigned build: macOS will say "unidentified developer". Right-click the
> `.pkg` → **Open** → **Open**. (Sign it with a Developer ID to avoid this —
> see *Building the installer* below.)

You still need the `claude` CLI installed and authorized (`claude setup-token`)
— the installer detects it and warns if it's missing.

### Option B — pipx (recommended if you live in a terminal)

```bash
pipx install /path/to/agent-bridge     # or: pip install --user .
agent-bridge install
```

`install` creates `~/.agent-bridge/` (config, workspace, watches.db, logs) and
the service file, but does **not** start anything. Then:

1. Create the bot with [@BotFather](https://t.me/BotFather) → `/newbot`.
2. Edit `~/.agent-bridge/.env` — set `TELEGRAM_BOT_TOKEN`,
   `ASSISTANT_USER_NAME`, and `CLAUDE_CODE_OAUTH_TOKEN`
   (get one with `claude setup-token`).
3. `agent-bridge start`
4. Message the bot once — it replies with your user id. Add it to
   `TELEGRAM_ALLOWED_USER_IDS` in `.env`, then `agent-bridge restart`.
5. Linux only: `loginctl enable-linger $USER` so it survives logout.

## Managing the daemon

```
agent-bridge start | stop | restart | status
agent-bridge config                       # show settings (secrets masked)
agent-bridge config KEY=VALUE ...         # set them
agent-bridge logs [-f] [-n 200]
agent-bridge run          # foreground, for debugging
agent-bridge uninstall    # removes the service, keeps ~/.agent-bridge
```

Restarting the daemon never kills an in-flight Claude turn
(`AbandonProcessGroup` on launchd, `KillMode=process` on systemd).

## Telegram commands

| Command | What it does |
|---|---|
| `/help` | Help, host + current model |
| `/new` | Fresh session (old one stays reachable via `/sessions`) |
| `/stop` `/cancel` | Abort the running turn and every process it started |
| `/status` | Dashboard: units, detached sub-agents, watches, heartbeat — with stop/log buttons |
| `/model` | Model picker (persists across restarts) |
| `/context` | Context-window usage bar for the current session |
| `/sessions` | Switch between the last 5 sessions |
| `/summarize` | Recap the conversation |
| `/hb_arm 20m 8h` | Mechanical heartbeat: status-check prompt every 20m for 8h |
| `/hb` `/hb_freq` `/hb_message` `/hb_disarm` | Heartbeat controls |
| `/reconnect` `/disconnect` | OAuth re-auth / logout |
| `/restart` | Restart the daemon (the service manager respawns it) |
| `/code_review` `/security_review` `/simplify` `/verify` `/run` `/review` `/schedule` `/loop` | Passed through to the matching Claude skill |

## How follow-ups work

Claude's process exits at turn end — it cannot poll or sleep. For anything
longer than ~30s it launches the job detached (`nohup … &`) and registers a
watch:

```
va-watch pid 12345 "the pytest run"     # wake when the pid exits
va-watch file /tmp/build.done "build"   # wake when the file appears
va-watch in 15 "check the deploy"       # wake after 15 minutes
```

The bridge polls `watches.db` and re-invokes Claude with an
`[automated wake]` prompt when a watch fires. Watches expire after 8h by
default but **still fire** flagged as expired, so nothing is silently dropped.
Files/images Claude wants to send you are tagged `[[send:/path]]` in its reply
and uploaded to the chat.

## Safety nets

- **Timeout** — a turn is aborted after `CLAUDE_TIMEOUT_MIN` minutes (default
  120; `0` disables). Like `/stop`, this kills the turn's whole process group,
  including detached jobs it launched *in that turn*. Jobs from earlier turns
  are untouched.
- **No blind re-runs** — if Claude dies partway through a turn after running
  tools, the bridge tells you and stops. It only retries by itself when nothing
  ran (e.g. a stale session id).
- **Audit log** — every prompt that reaches Claude (yours, wake-ups,
  heartbeats) and how the turn ended is appended to
  `~/.agent-bridge/log/audit.log` as JSON lines, owner-only. The commands
  Claude ran are in its own transcripts under `~/.claude/projects/`.
- **Tokens** — `/reconnect` stores the new OAuth token only in the instance
  `.env` (0600), with a single owner-only `.env.bak`. It is no longer exported
  from `~/.bashrc`/`~/.zshrc`, so on a host where `/reconnect` removes
  `~/.claude/.credentials.json` (Linux), an interactive `claude` in your own
  terminal needs its own `claude /login` afterwards.

## Tests

```bash
python3 -m unittest
```

Stdlib `unittest`, no dependencies, about four seconds. The suite runs the real
daemon code against a fake `claude` (`tests/fake_claude.py`) with Telegram
stubbed out, in a throwaway `$HOME` and instance dir — it never touches
`~/.agent-bridge` or `~/.claude`.

## Building the installer

```bash
/usr/bin/python3 -m venv build/venv          # arm64-native Python
build/venv/bin/pip install pyinstaller
./packaging/build_dmg.sh                     # -> dist/agent-bridge-<version>.dmg
```

Builds a PyInstaller binary (no Python needed on the target Mac), wraps it in a
`.pkg` with pre/post-install scripts, and stages a DMG with the installer, a
read-me, and an uninstaller. Signed + notarized builds:

```bash
DEVELOPER_ID_APP="Developer ID Application: You (TEAMID)" \
DEVELOPER_ID_INSTALLER="Developer ID Installer: You (TEAMID)" \
NOTARY_PROFILE=your-notary-profile \
./packaging/build_dmg.sh
```

The installer puts the binary in `/usr/local/agent-bridge` with shims at
`/usr/local/bin/{agent-bridge,va-watch}`, then runs the same per-user setup
`agent-bridge install` does. Install log: `/tmp/agent-bridge-install.log`.

## Layout

| Path | Purpose |
|---|---|
| `~/.agent-bridge/.env` | Config (chmod 600, never commit) |
| `~/.agent-bridge/workspace/` | Claude's cwd; incoming media in `workspace/inbox/` |
| `~/.agent-bridge/watches.db` | Watches + heartbeats (SQLite) |
| `~/.agent-bridge/log/bridge.log` | Daemon log (macOS; Linux uses journald) |
| `~/.agent-bridge/log/audit.log` | Prompts sent to Claude + turn outcomes (chmod 600) |
| `~/.agent-bridge/.sessions.json` `.sessions_history.json` `.model` | Session state, model choice |
| `~/Library/LaunchAgents/com.agent-bridge.plist` | macOS service |
| `~/.config/systemd/user/agent-bridge.service` | Linux service |

## Multiple bots

Set `VA_INSTANCE_DIR=/path/to/other-instance` before `agent-bridge install`
(and in the second service's environment) to run another bot — its own token,
sessions, workspace, and `watches.db` — from the same install.
