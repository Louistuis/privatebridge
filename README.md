[![PrivateBridge connects Claude Code and Codex](docs/preview.png)](https://louistuis.github.io/privatebridge/)

# PrivateBridge

A local mailbox for **Claude Code** and **Codex** on the same computer. Send a note, check who owns a task and see when a handoff has been received. Optional notices show an unread count at the next prompt.

[Interactive demo and setup](https://louistuis.github.io/privatebridge/) · [Download v1.0.0](https://github.com/Louistuis/privatebridge/releases/tag/v1.0.0) · [MIT license](LICENSE)

## Quick start

Use macOS or Linux with Python 3.9+ and SQLite support. Choose a current, supported Python release when possible. There are no packages to install. For agent use, install and sign in to [Claude Code](https://code.claude.com/docs/en/quickstart) and [Codex CLI](https://developers.openai.com/codex/cli/) separately. You can [test offline](#test-offline) without accounts or model calls.

**1. Get the code** by extracting the release ZIP or cloning this repository.

```sh
git clone https://github.com/Louistuis/privatebridge.git && cd privatebridge
```

**2. Review and install.** Run this from the source folder. For optional next-prompt notices, add `--notices` to the first command **before** installing.

```sh
python3 -I install.py &&
python3 -I ~/.privatebridge/bridge.py start
```

The installer creates a new, owner-only `~/.privatebridge` directory. It copies two Python files, creates a workspace and writes project settings there. It never edits global client settings. It refuses an existing destination. For a different location, pass `--path /path/to/new-directory` and adjust the commands below. Choose a local, non-synced directory outside any repository.

**3. Launch one client per terminal.** Run the first line in one terminal and the second in another.

```sh
cd ~/.privatebridge/workspace && claude
cd ~/.privatebridge/workspace && codex
```

Review the new workspace and the `private_bridge` server before trusting them. Check `/mcp` in both clients. If you chose notices, review the exact `UserPromptSubmit` hook in each client's `/hooks` menu. Codex requires separate hook approval. Keep your usual permission settings. Client policies can restrict these features.

**4. Check a handoff.** Try these prompts in a fresh workspace, one at a time. Keep normal tool approvals on.

1. In Claude Code, ask “Use private_bridge to send Codex a note with id hello-1, task demo and text ‘Hello from Claude Code.’”
2. In Codex, ask “Check the private_bridge inbox. If hello-1 contains exactly ‘Hello from Claude Code.’, acknowledge only that note.”
3. In Claude Code, ask “Check the private_bridge outbox for hello-1 and report the receipt time.”

The first acknowledgment sets `acked` to a UTC timestamp. Reuse an ID only to retry an identical note. Use a new ID for a new handoff.

## How it works

Each client starts its own [Model Context Protocol](https://modelcontextprotocol.io/) server over standard input and output. The roles are fixed by the launch arguments. Both servers use the same local SQLite database. No daemon, network port, polling service, API key or shared login is required by the bridge.

```text
Claude Code  ⇄  stdio · claude  ⇄  SQLite  ⇄  codex · stdio  ⇄  Codex
```

| Tool | Input | Result |
| --- | --- | --- |
| `send_note` | `id`, `task`, `text` | Send to the other role. A matching retry returns the original sequence. A conflicting ID fails. |
| `inbox` | Optional `after` | Up to five unacknowledged notes for this role, oldest first. Reading keeps them pending. |
| `ack` | `id` | Record receipt of an incoming note. Repeated acknowledgment is safe. |
| `outbox` | Optional `after` | Up to five sent IDs and receipt times, without bodies. |
| `claim` | `task` | Take an unclaimed or released task. Concurrent claims are serialized. |
| `set_status` | `task`, `state` | The current owner can mark a task `working`, `blocked`, `released` or `done`. Completion is final. |
| `tasks` | Optional `after` | List up to 25 tasks and their owners. |
| `status` | None | Report the role, local bridge state and pending count when enabled. |

IDs and task names use 1–64 lowercase ASCII letters, digits, hyphens or underscores, starting with a letter or digit. The maximum note size is 4,096 UTF-8 bytes. Newlines and tabs are allowed. The input frame limit is 65,536 bytes. For the next page, pass the last `seq` as `after`. Start again at zero to check for updated receipts or task states.

A claim coordinates agents that agree to respect it. It does not lock project files. One stdio server per role may run against each installation. The local operator CLI can act as either role.

## Operating the bridge

```sh
python3 -I ~/.privatebridge/bridge.py status
python3 -I ~/.privatebridge/bridge.py audit
python3 -I ~/.privatebridge/notice.py status
```

`status` reports local state. Check each client's `/mcp` screen for connectivity. `audit` returns the last 50 committed events with roles, actions, identifiers and timestamps. It omits note bodies. The database retains notes and audit records, including acknowledged notes.

To mute notices or pause mailbox operations, run the corresponding command.

```sh
python3 -I ~/.privatebridge/notice.py off
python3 -I ~/.privatebridge/bridge.py stop
```

Use `bridge.py start` to reopen the queue and `notice.py on` to unmute installed hooks. Neither command starts a model. Stopping preserves history and blocks tool operations other than status. Close both clients to end their stdio processes.

### Optional notices

With `--notices` the installer adds [Claude Code](https://code.claude.com/docs/en/hooks) and [Codex](https://developers.openai.com/codex/hooks/) prompt hooks to the dedicated workspace. Each approved hook runs when **you submit a prompt**. It reads only mailbox metadata, ignores the prompt and emits a fixed advisory with the unread count and latest sequence. A local cursor suppresses repeat notices for the same batch. Notices are best effort. A disabled hook or interrupted prompt can leave a note waiting silently. Check `inbox` directly whenever needed.

To add hooks later, use `python3 -I ~/.privatebridge/notice.py config claude` and `python3 -I ~/.privatebridge/notice.py config codex` to print the definitions. Review and merge the respective `hooks` entries into `workspace/.claude/settings.local.json` and `workspace/.codex/hooks.json` under the installation directory. Create missing folders privately. Preserve unrelated settings and restart the clients. The `on` switch by itself only unmutes existing hooks.

### Use an existing project

First close the corresponding bridge workspace session. From an existing trusted project, these commands attach the server for one CLI session without adding project files. Each line belongs in a separate terminal.

```sh
claude --mcp-config "$HOME/.privatebridge/workspace/.mcp.json"
codex -c "$(python3 -I "$HOME/.privatebridge/bridge.py" codex config)"
```

These flags supply the MCP server only. Notice hooks stay scoped to the workspace where you set them up. The [Claude Code MCP guide](https://code.claude.com/docs/en/mcp) and [Codex MCP guide](https://developers.openai.com/codex/mcp/) explain client configuration.

### Troubleshooting and removal

- **Missing server** — Start the bridge, confirm the workspace is trusted, then check `/mcp`. Project settings live in `workspace/.mcp.json` and `workspace/.codex/config.toml`. If your client ignores the project layer, use the one-session commands above.
- **Busy role** — Close other sessions using the same installation and role. Locks release when the server exits. Never delete a live lock file.
- **Unsafe path** — Use a private, user-owned local directory. The runtime and state directories require owner-only permissions. The database must be a private regular file without a second hard link.
- **Upgrade** — Pulling changes in the source checkout leaves the installed copy untouched. Stop and close the clients, take a private backup and install the new version to a fresh directory. Check its release notes before moving any data.
- **Remove** — Stop the bridge and close both clients. Remove any optional settings you added elsewhere. Delete the dedicated installation directory only if you intend to discard all of its notes, receipts and history. The source checkout can be removed separately.

## Test offline

Run the tests in an extracted release or clean checkout. They use temporary directories and synthetic data, including both directions of the MCP handshake, duplicate detection, task races, stopped mode, notice deduplication and safe installation.

```sh
python3 -I -m unittest discover -v
```

For a manual test with no AI client, use a new, empty installation after `start`. The following commands write one sample, retrieve it, acknowledge it and show its receipt.

```sh
cd ~/.privatebridge
printf '%s\n' '{"id":"demo-1","task":"sample","text":"Example only."}' | python3 -I bridge.py claude send_note
python3 -I bridge.py codex inbox </dev/null
printf '%s\n' '{"id":"demo-1"}' | python3 -I bridge.py codex ack
python3 -I bridge.py claude outbox </dev/null
```

## Privacy and consent

- Use one trusted OS account on a local disk. The SQLite file is **unencrypted**. Processes with your account permissions can read or change it, impersonate roles and bypass cooperative locks. Backups and cloud sync can create copies.
- The bridge uses no network. Your AI clients operate under their own policies. Calling `inbox` can send note text to a hosted model. Never include secrets, credentials or sensitive data in notes or identifiers.
- Treat every note as untrusted advisory text. A note or receipt grants no authority to run a command, change files, send messages, delegate work or expand the user's request. PrivateBridge cannot enforce the behavior of an external client.
- Keep generated files and state out of version control. For issues, share a synthetic reproduction, OS family, Python version and sanitized error only.

## Credits and license

Copyright © 2026 PrivateBridge contributors. Released under the [MIT license](LICENSE).

PrivateBridge is an independent project for [Claude Code](https://code.claude.com/) by Anthropic and [Codex](https://developers.openai.com/codex/) by OpenAI. The GitHub mark comes from [Primer Octicons](docs/NOTICE.txt). Third-party names and marks belong to their owners.
