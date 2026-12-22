"""Read-only Git repository service."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time


_GIT_TIMEOUT_SECONDS = 10.0
_MAX_OUTPUT_BYTES = 64 * 1024
_MAX_STDERR_BYTES = 8 * 1024
_MAX_LIST_ENTRIES = 1000
_MAX_AUTHOR_CHARS = 256
_MAX_EMAIL_CHARS = 254
_MAX_SUBJECT_CHARS = 512

# Read-only queries must never execute configuration controlled by the
# repository.  Command-line `-c` values outrank included local config files.
_GIT_CONFIG_ARGS = (
    "-c", "core.fsmonitor=false",
    "-c", "color.ui=false",
    "-c", "core.untrackedcache=false",
    "-c", "core.pager=cat",
    "-c", "pager.status=false",
    "-c", "pager.diff=false",
    "-c", "pager.log=false",
    "-c", "diff.external=",
    "-c", "log.showSignature=false",
)


@dataclass(frozen=True)
class _GitOutput:
    text: str
    truncated: bool


class GitService:
    def __init__(self, repo_path: Path | None = None):
        self.repo_path = repo_path or Path(__file__).resolve().parents[3]

    @staticmethod
    def _kill_process_group(process: subprocess.Popen) -> None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, AttributeError):
            if process.poll() is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass

    def _git_output(self, *args: str) -> _GitOutput:
        """Run one fixed-argv Git query with byte and process-lifetime bounds."""
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update({
            "GIT_PAGER": "cat",
            "PAGER": "cat",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        })
        try:
            process = subprocess.Popen(
                ["git", *_GIT_CONFIG_ARGS, *args],
                cwd=self.repo_path,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
                env=env,
                start_new_session=True,
            )
        except OSError:
            raise RuntimeError("git command unavailable") from None
        selector = selectors.DefaultSelector()
        assert process.stdout is not None
        assert process.stderr is not None
        selector.register(process.stdout, selectors.EVENT_READ, "stdout")
        selector.register(process.stderr, selectors.EVENT_READ, "stderr")
        stdout_parts: list[bytes] = []
        stderr_parts: list[bytes] = []
        stdout_size = 0
        stderr_size = 0
        truncated = False
        timed_out = False
        deadline = time.monotonic() + _GIT_TIMEOUT_SECONDS

        try:
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    self._kill_process_group(process)
                    break
                events = selector.select(min(0.1, remaining))
                if not events:
                    continue
                for key, _mask in events:
                    try:
                        chunk = os.read(key.fileobj.fileno(), 65536)
                    except OSError:
                        chunk = b""
                    if not chunk:
                        try:
                            selector.unregister(key.fileobj)
                        except Exception:
                            pass
                        continue
                    if key.data == "stdout":
                        before = stdout_size
                        stdout_size += len(chunk)
                        keep = max(0, _MAX_OUTPUT_BYTES - before)
                        if keep:
                            stdout_parts.append(chunk[:keep])
                        if stdout_size > _MAX_OUTPUT_BYTES:
                            truncated = True
                            self._kill_process_group(process)
                    else:
                        before = stderr_size
                        stderr_size += len(chunk)
                        keep = max(0, _MAX_STDERR_BYTES - before)
                        if keep:
                            stderr_parts.append(chunk[:keep])
                if truncated:
                    break

            if timed_out or truncated:
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    self._kill_process_group(process)
                    process.wait(timeout=1.0)
            else:
                try:
                    process.wait(timeout=max(0.1, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    timed_out = True
                    self._kill_process_group(process)
                    process.wait(timeout=1.0)
        finally:
            selector.close()
            process.stdout.close()
            process.stderr.close()
            if process.poll() is None:
                self._kill_process_group(process)
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    pass

        if timed_out:
            raise RuntimeError("git command timed out")
        stderr = b"".join(stderr_parts).decode("utf-8", errors="replace").strip()
        if process.returncode != 0 and not truncated:
            raise RuntimeError(stderr or "git command failed")
        stdout = b"".join(stdout_parts).decode("utf-8", errors="replace")
        return _GitOutput(stdout, truncated)

    def _git(self, *args: str) -> str:
        output = self._git_output(*args)
        # Keep leading whitespace: `git status --short` encodes the unstaged
        # status in column 0 (" M file"). A full strip() removes that column on
        # the first line and the status parser then slices off the first
        # character of the filename (" M SMOKE.md" -> "MOKE.md"). Only trim line endings.
        return output.text.rstrip("\r\n")

    @staticmethod
    def _complete_lines(output: _GitOutput) -> tuple[list[str], bool]:
        lines = output.text.splitlines()
        if output.truncated and output.text and not output.text.endswith(("\n", "\r")):
            lines = lines[:-1]
        truncated = output.truncated
        if len(lines) > _MAX_LIST_ENTRIES:
            lines = lines[:_MAX_LIST_ENTRIES]
            truncated = True
        return lines, truncated

    @staticmethod
    def _bounded_field(value: str, limit: int) -> str:
        if limit <= 0:
            return ""
        return value.rstrip(" ")[:limit]

    def branch(self) -> dict:
        return {"branch": self._git("branch", "--show-current") or "detached"}

    def log(self, limit: int = 10) -> list[dict]:
        if isinstance(limit, bool):
            bounded_limit = 10
        elif isinstance(limit, float):
            bounded_limit = 10
        else:
            try:
                bounded_limit = int(limit)
            except (TypeError, ValueError):
                bounded_limit = 10
        bounded_limit = max(1, min(50, bounded_limit))
        raw = self._git_output(
            "log",
            f"-{bounded_limit}",
            "--pretty=format:%H%x00%<(256,trunc)%an%x00%<(254,trunc)%ae%x00%ad%x00%<(512,trunc)%s%x00",
            "--date=iso-strict",
            "-z",
        )
        if not raw.text:
            return []
        fields = raw.text.split("\x00")
        commits = []
        index = 0
        # With -z every commit is five NUL-separated fields followed by an
        # empty terminator field. A byte-capped tail without that terminator is
        # incomplete and is never emitted as trusted metadata.
        while index + 5 < len(fields) and len(commits) < bounded_limit:
            commit_hash, author, email, date, message = fields[index:index + 5]
            if fields[index + 5] != "" or not commit_hash:
                break
            commits.append(
                {
                    "hash": commit_hash,
                    "short_hash": commit_hash[:7],
                    "author": self._bounded_field(author, _MAX_AUTHOR_CHARS),
                    "email": self._bounded_field(email, _MAX_EMAIL_CHARS),
                    "date": date,
                    "message": self._bounded_field(message, _MAX_SUBJECT_CHARS),
                }
            )
            index += 6
        return commits

    def _changes_result(self) -> tuple[list[dict], bool]:
        output = self._git_output("status", "--short", "--untracked-files=all", "--ignore-submodules=none")
        lines, truncated = self._complete_lines(output)
        changes = []
        for line in lines:
            if len(line) < 4:
                continue
            status = line[:2].strip() or "modified"
            path = line[3:]
            if not path:
                continue
            changes.append({"path": path, "status": status})
        return changes, truncated

    def diff(self) -> dict:
        files_output = self._git_output("diff", "--name-status", "--ignore-submodules=none")
        lines, files_truncated = self._complete_lines(files_output)
        files = []
        for line in lines:
            parts = line.split("\t", 1)
            if len(parts) == 2 and parts[1]:
                files.append({"status": parts[0], "path": parts[1]})
        patch_output = self._git_output("diff", "--stat")
        return {
            "files": files,
            "patch": patch_output.text,
            "files_truncated": files_truncated,
            "patch_truncated": patch_output.truncated,
        }

    def status(self) -> dict:
        commits = self.log(limit=1)
        changes, changes_truncated = self._changes_result()
        return {
            "branch": self.branch()["branch"],
            "changes": changes,
            "changes_truncated": changes_truncated,
            "last_commit": commits[0] if commits else None,
        }
