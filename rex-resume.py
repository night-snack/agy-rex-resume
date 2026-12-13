#!/usr/bin/env python3
"""Stateless, cross-platform OSC 7577 Program Resume hook for agy."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import time

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
LOCK_RE = re.compile(r".*/presence/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.lock$", re.I)
CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def find_agy_pid() -> int | None:
    """Walk parent PIDs to locate the owning agy process (Linux /proc, macOS ps)."""
    pid = os.getppid()
    has_proc = os.path.isdir("/proc")
    for _ in range(16):
        if pid <= 1:
            break
        if has_proc:
            try:
                raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace").strip()
                comm = raw[raw.find("(") + 1 : raw.rfind(")")]
                ppid = int(raw[raw.rfind(")") + 2 :].split()[1])
            except (OSError, ValueError, IndexError):
                break
            try:
                exe = os.path.basename(os.readlink(f"/proc/{pid}/exe"))
            except OSError:
                exe = ""
            if exe == "agy" or comm == "agy":
                return pid
            pid = ppid
        else:
            try:
                out = subprocess.check_output(["ps", "-o", "ppid=,comm=", "-p", str(pid)], text=True).strip()
                parts = out.split(None, 1)
                if len(parts) < 2:
                    break
                ppid, comm = int(parts[0]), os.path.basename(parts[1].strip())
            except (OSError, ValueError, subprocess.SubprocessError):
                break
            if comm == "agy":
                return pid
            pid = ppid
    return None


def read_token(agy_pid: int) -> str | None:
    if os.path.isdir("/proc"):
        try:
            for entry in Path(f"/proc/{agy_pid}/environ").read_bytes().split(b"\x00"):
                if entry.startswith(b"OSC7577_TOKEN="):
                    val = entry[14:].decode("utf-8", errors="replace")
                    if val:
                        return val
        except OSError:
            pass
    return os.environ.get("OSC7577_TOKEN") or None


def is_subagent(agy_pid: int, conv_id: str, payload: dict) -> bool:
    if os.path.isdir(f"/proc/{agy_pid}/fd"):
        locks: set[str] = set()
        try:
            for name in os.listdir(f"/proc/{agy_pid}/fd"):
                try:
                    m = LOCK_RE.match(os.readlink(f"/proc/{agy_pid}/fd/{name}"))
                    if m:
                        locks.add(m.group(1).lower())
                except OSError:
                    pass
        except OSError:
            pass
        if locks and conv_id not in locks:
            return True

    art = payload.get("artifactDirectoryPath")
    app_dir = (
        Path(art).parent.parent
        if isinstance(art, str) and Path(art).parent.name == "brain"
        else Path.home() / ".gemini" / "antigravity-cli"
    )
    db = app_dir / "conversation_summaries.db"
    if db.exists():
        try:
            with sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=0.5) as con:
                row = con.execute(
                    "SELECT parent_conversation_id, nesting_depth FROM conversation_summaries WHERE conversation_id = ?",
                    (conv_id,),
                ).fetchone()
                if row and (row[0] or int(row[1] or 0) > 0):
                    return True
        except (sqlite3.Error, ValueError, TypeError):
            pass
    return False


def find_pty(agy_pid: int) -> str | None:
    def is_chr(path: str) -> bool:
        try:
            return stat.S_ISCHR(os.stat(path).st_mode)
        except OSError:
            return False

    if os.path.isdir(f"/proc/{agy_pid}/fd"):
        for name in ["0"] + sorted(os.listdir(f"/proc/{agy_pid}/fd"), key=lambda s: (len(s), s)):
            try:
                target = os.readlink(f"/proc/{agy_pid}/fd/{name}")
                if target.startswith("/dev/pts/") and is_chr(target):
                    return target
            except OSError:
                pass
    else:
        try:
            tty = subprocess.check_output(["ps", "-o", "tty=", "-p", str(agy_pid)], text=True).strip()
            if tty not in ("", "?", "??"):
                path = tty if tty.startswith("/dev/") else f"/dev/{tty}"
                if is_chr(path):
                    return path
        except (OSError, subprocess.SubprocessError):
            pass
    return "/dev/tty" if is_chr("/dev/tty") else None


def resolve_cwd(agy_pid: int, candidate: object) -> str | None:
    for path in (candidate, None):
        if path is None and os.path.isdir("/proc"):
            try:
                path = os.readlink(f"/proc/{agy_pid}/cwd")
            except OSError:
                path = None
        if isinstance(path, str) and os.path.isabs(path) and os.path.isdir(path) and not CTRL_RE.search(path):
            return path
    return None


def emit_osc7577(payload: dict) -> None:
    if payload.get("hookEventName") == "PreInvocation" and payload.get("invocationNum", 0) != 0:
        return
    conv_id = str(payload.get("conversationId", "")).lower()
    if not UUID_RE.match(conv_id):
        return
    agy_pid = find_agy_pid()
    if agy_pid is None:
        return
    token = read_token(agy_pid)
    if not token or is_subagent(agy_pid, conv_id, payload):
        return
    tty_path = find_pty(agy_pid)
    if not tty_path:
        return

    b64 = lambda s: base64.b64encode(s.encode("utf-8")).decode("ascii")
    argv_b64 = ",".join(b64(a) for a in ("agy", "--resume", conv_id))
    parts = [f"pid={agy_pid}", f"time={int(time.time())}", f"argv={argv_b64}"]
    cwd = resolve_cwd(agy_pid, payload.get("cwd"))
    if cwd:
        parts.append(f"cwd={b64(cwd)}")
    body = ":".join(parts)
    mac = hashlib.sha256(f"{body}:{token}".encode("utf-8")).hexdigest()
    seq = f"\x1b]7577;{body}:mac={mac}\x1b\\".encode("ascii")
    if len(seq) <= 2048:
        fd = os.open(tty_path, os.O_WRONLY | os.O_NOCTTY)
        try:
            os.write(fd, seq)
        finally:
            os.close(fd)


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if isinstance(payload, dict):
            emit_osc7577(payload)
    except Exception:
        pass
    sys.stdout.write("{}\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
