"""Probe the production reader once before the first uncached model call."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from evidence_audit import write_atomic
from reader_audit import error_category, event_usage, reader_settings

# The parent allocates one fresh directory per run, shared by spawned workers.
_session = ContextVar("reader_session", default=(None, False))


@contextmanager
def reader_session(directory, test_adapter=False):
    token = _session.set((directory, test_adapter))
    try:
        yield
    finally:
        _session.reset(token)


class ReaderError(RuntimeError):
    def __init__(self, code, stage):
        self.code = code
        self.stage = stage
        super().__init__(f"Reader blocked [{code}] at {stage}. {HINTS.get(code, 'Stop and check the CLI. Do not substitute a reader.')}")


HINTS = {
    "permission_required": "Host: request scoped approval to retry this command with access to Codex runtime files. Keep the child read-only.",
    "login_required": "Check the CLI sign-in and retry.",
    "login_unavailable": "Sign-in may be hidden by the sandbox. Host: request a scoped login-status check first.",
    "cli_missing": "Install or locate the signed-in Codex CLI.",
    "reader_override": "Production requires Codex. Remove DISTILL_PDF_READER from this invocation with permission.",
    "network_error": "Check connectivity and retry later.",
    "service_denied": "Check account or service access. Local elevation cannot grant service access.",
    "usage_incomplete": "Missing execution evidence. Check CLI compatibility.",
    "provider_override": "Check the OpenAI endpoint before sending primary papers.",
}


def check_mode(test_adapter=False):
    if bool(os.environ.get("DISTILL_PDF_READER")) != test_adapter:
        raise ReaderError("reader_override", "reader selection")
    if not test_adapter and os.environ.get("OPENAI_BASE_URL", "").rstrip("/") not in ("", "https://api.openai.com/v1"):
        raise ReaderError("provider_override", "reader selection")


def check_active_mode():
    check_mode(_session.get()[1])


def codex_command(binary, output):
    command = [binary, "-a", "never", "exec", "--ignore-user-config",
               "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only",
               "-c", 'web_search="disabled"', "-c", "project_doc_max_bytes=0",
               "-c", "mcp_servers={}", "--enable", "skip_host_skill_discovery"]
    for feature in ("shell_tool", "unified_exec", "apps", "plugins", "hooks", "browser_use",
                    "computer_use", "view_image", "image_generation", "multi_agent", "multi_agent_v2"):
        command.extend(["--disable", feature])
    command.extend(["--json", "--color", "never", "--output-last-message", str(output)])
    settings = reader_settings()
    if settings["model"]:
        command.extend(["--model", settings["model"]])
    if settings["effort"]:
        command.extend(["-c", "model_reasoning_effort=" + json.dumps(settings["effort"])])
    return command


def failure_code(category):
    if category in ("401", "not logged in", "unauthorized"):
        return "login_required"
    if category == "403":
        return "service_denied"
    if category in ("429", "rate limit", "too many requests"):
        return "rate_limited"
    if category in ("disconnected", "connection reset", "502", "503", "504", "network_error"):
        return "network_error"
    if category in ("unknown feature", "unrecognized"):
        return "cli_incompatible"
    return "permission_required" if category == "permission_required" else "cli_failed"


def _invoke(cmd, cwd, stage, prompt=""):
    try:
        result = subprocess.run(cmd, cwd=cwd, input=prompt, encoding="utf-8", errors="replace",
                                capture_output=True, timeout=180 if prompt else 20, check=False)
    except PermissionError:
        raise ReaderError("permission_required", stage) from None
    except FileNotFoundError:
        raise ReaderError("cli_missing", stage) from None
    except subprocess.TimeoutExpired:
        raise ReaderError("network_error" if prompt else "cli_timeout", stage) from None
    except OSError:
        raise ReaderError("cli_failed", stage) from None
    if result.returncode:
        category = error_category(result.stderr + "\n" + result.stdout)
        if stage == "login" and category == "not logged in":
            raise ReaderError("login_unavailable", stage)
        raise ReaderError(failure_code(category), stage)
    return result.stdout


def probe(binary):
    # No project path, PDF, instructions from the paper or adapter in this call.
    with TemporaryDirectory(prefix="reader-probe-") as tmp:
        directory = Path(tmp)
        version = _invoke([binary, "--version"], directory, "version")
        match = re.search(r"\bcodex(?:-cli)?\s+(\d+\.\d+\.\d+[-+.\w]*)", version)
        if not match:
            raise ReaderError("cli_incompatible", "version")
        _invoke([binary, "login", "status"], directory, "login")
        output = directory / "answer.txt"
        cmd = [*codex_command(binary, output), "-"]
        for attempt in range(2):
            try:
                output.unlink(missing_ok=True)
                events = _invoke(cmd, directory, "smoke", "Reply only OK. Do not use tools.")
                break
            except ReaderError as exc:
                if attempt or exc.code != "network_error":
                    raise
                sleep(2)
        usage = event_usage(events)
        if not usage["completed"] or not output.is_file() or output.read_text(encoding="utf-8-sig").strip() != "OK":
            raise ReaderError("smoke_failed", "smoke")
        return {"status": "passed", "cli_version": match[1], "login": "ok",
                "probe_tokens": usage["tokens"], "attempts": attempt + 1}


def ensure_ready(directory):
    check_mode()
    binary = shutil.which("codex")
    if not binary:
        raise ReaderError("cli_missing", "lookup")
    shared = _session.get()[0] or directory
    state = shared / "preflight.json"
    if not state.exists():
        try:
            (shared / "probe.lock").touch(exist_ok=False)
        except FileExistsError:
            deadline = monotonic() + 430
            while not state.exists():
                if monotonic() >= deadline:
                    raise ReaderError("probe_timeout", "wait")
                sleep(0.1)
        else:
            try:
                result = probe(binary)
            except ReaderError as exc:
                result = {"status": "blocked", "code": exc.code, "stage": exc.stage}
            except Exception:
                result = {"status": "blocked", "code": "probe_failed", "stage": "smoke"}
            write_atomic(state, result)
    result = json.loads(state.read_text(encoding="utf-8"))
    if result["status"] != "passed":
        raise ReaderError(result["code"], result["stage"])
    return binary


def main():
    import sys
    try:
        with TemporaryDirectory(prefix="check-reader-") as tmp:
            binary = ensure_ready(Path(tmp))
            info = json.loads((Path(tmp) / "preflight.json").read_text(encoding="utf-8"))
            print(json.dumps(dict(info, executable=binary)))
    except ReaderError as exc:
        print(json.dumps(dict(status="blocked", stage=exc.stage, code=exc.code, message=str(exc))), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
