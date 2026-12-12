"""Install PrivateBridge into one new directory. No downloads or global settings."""

import argparse
import json
import os
import shlex
import shutil
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
ROLES = ("claude", "codex")


def write(path, text):
    with path.open("x", encoding="utf-8") as output:
        output.write(text + "\n")


def hook(directory, role):
    command = shlex.join([sys.executable, "-I", str(directory / "notice.py"), "hook", role])
    handler = {"type": "command", "command": command, "timeout": 3}
    return json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [handler]}]}}, indent=2)


def install(directory, notices):
    # Paths become JSON, TOML and a shell-quoted command. Some clients expand
    # variable references themselves, before any shell performs quote handling.
    for value in (sys.executable, str(directory)):
        if not value.isprintable() or "$" in value or "`" in value:
            raise ValueError(
                "Choose Python and installation paths without control characters, dollars or backticks."
            )
    directory.mkdir(mode=0o700, exist_ok=False)
    try:
        workspace = directory / "workspace"
        (directory / "state").mkdir(0o700)
        workspace.mkdir(0o700)
        (workspace / ".codex").mkdir(0o700)
        write(directory / ".gitignore", "*")
        write(workspace / ".gitignore", "*")
        for name in ("bridge.py", "notice.py"):
            with (SOURCE / name).open("rb") as src, (directory / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)

        for role in ROLES:
            args = ["-I", str(directory / "bridge.py"), role, "stdio"]
            if role == "claude":
                server = {"command": sys.executable, "args": args}
                write(
                    workspace / ".mcp.json",
                    json.dumps({"mcpServers": {"private_bridge": server}}, indent=2),
                )
                if notices:
                    (workspace / ".claude").mkdir(0o700)
                    write(workspace / ".claude" / "settings.local.json", hook(directory, role))
            else:
                # JSON strings and arrays of strings are also TOML in this subset.
                config = (
                    "[mcp_servers.private_bridge]\n"
                    + "command = "
                    + json.dumps(sys.executable, ensure_ascii=False)
                    + "\n"
                    + "args = "
                    + json.dumps(args, ensure_ascii=False)
                )
                write(workspace / ".codex" / "config.toml", config)
                if notices:
                    write(workspace / ".codex" / "hooks.json", hook(directory, role))
    except BaseException:
        # Only remove the incomplete directory successfully created above.
        shutil.rmtree(directory, ignore_errors=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--notices", action="store_true", help="include optional next-prompt unread counts"
    )
    parser.add_argument(
        "--path",
        type=Path,
        default=Path.home() / ".privatebridge",
        help="new installation directory (default ~/.privatebridge)",
    )
    args = parser.parse_args()
    if sys.version_info < (3, 9) or os.name != "posix":
        parser.error("Use Python 3.9+ on macOS or Linux.")
    os.umask(0o077)
    requested = args.path.expanduser()
    try:
        directory = requested.parent.resolve(strict=True) / requested.name
        install(directory, args.notices)
    except FileExistsError:
        parser.error(
            "Destination already exists. Nothing overwritten. Choose a new directory with --path."
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print("PrivateBridge installed and stopped. No global client settings changed.")
    print("Start with", shlex.join([sys.executable, "-I", str(directory / "bridge.py"), "start"]))
    print("Open two terminals in", shlex.quote(str(directory / "workspace")))
    print(
        "Run claude in one and codex in the other. Review the project and private_bridge server in both."
    )
    if args.notices:
        print("Review the UserPromptSubmit commands in /hooks before enabling next-prompt notices.")


if __name__ == "__main__":
    main()
