#!/usr/bin/env python3
"""Cross-platform Agent-KB root resolution for the Alpha-FICC terminal helper.

This module uses only the Python standard library and stays read-only:
it never performs network access, never reads token contents, never writes
files, and never modifies git configuration.
"""

from __future__ import annotations

import json
import os
import posixpath
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping, NamedTuple
from urllib.parse import urlsplit


MACOS_KB_ROOT = "/Users/lynch5mo/Work Documents/LLM/agent-kb"
ANDROID_KB_ROOT = "/storage/emulated/0/agent-kb"
LINUX_USER_KB_ROOT = "~/agent-kb"
LINUX_SHARED_KB_ROOT = "/mnt/data/agent-kb"
WANDA_KB_ROOT_BY_INSTANCE = {
    "wanda-default-omarchy-desktop": "/mnt/data/agent-kb-wanda-default",
    "wanda-finance-omarchy-desktop": "/mnt/data/agent-kb-wanda-finance",
    "wanda-writing-omarchy-desktop": "/mnt/data/agent-kb-wanda-writing",
}
CANONICAL_REMOTE_PATH = "/mnt/lynch5mo-pool/agent-kb/repos/agent-kb.git"
BLACKLIST_MARKERS = (
    "quarantine",
    "agentworkspaces",
    "fork-backup",
    "agent-kb-fork",
    "revert-backup",
)
REQUIRED_KB_FEATURE_FILES = (
    "schema/AGENT_RULES.md",
    "schema/ingest_contract.md",
    "schema/lint_contract.md",
    "ops/agents/instance-registry.json",
)
KB_CONFIG_KEY_BY_AGENT = {
    "codex": "agentkb.codexInstance",
    "hermes": "agentkb.hermesInstance",
    "claude": "agentkb.claudeInstance",
    "pi-agent": "agentkb.piInstance",
    "deepseek-harness": "agentkb.deepseekHarnessInstance",
    "reasonix": "agentkb.reasonixInstance",
    "antigravity": "agentkb.antigravityInstance",
    "wanda": "agentkb.wandaInstance",
}
DEFAULT_MANIFEST_PATH = Path(__file__).resolve().parents[1] / "assets" / "external_agent_instances.json"
DEFAULT_GIT_TIMEOUT = 8.0
ANDROID_STATUS_ON_DEFAULT_TIMEOUT = 120.0
WRITE_POLICY = (
    "Do not write Agent-KB wiki/raw directly from Agent runtime; use "
    "proposal/output-layer records unless explicitly authorized."
)

_REASON_PRIORITY = {
    "KB_ROOT_DENIED": 1,
    "KB_ROOT_MACOS_LOCKED": 2,
    "KB_ROOT_NOT_FOUND": 3,
    "KB_ROOT_STRUCTURE_INVALID": 4,
    "KB_ROOT_REMOTE_MISMATCH": 5,
    "KB_ROOT_UNKNOWN_LOCATION": 6,
}


class GitResult(NamedTuple):
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool
    error: str


def detect_platform(env: Mapping[str, str] | None = None) -> str:
    """Return ``android``, ``macos`` or ``linux``.

    macOS must be checked first so ANDROID_ROOT/ANDROID_DATA cannot bypass the
    macOS root lock. Android is checked before Linux because older Python
    builds on Termux report ``sys.platform == "linux"``.
    """
    env_map = os.environ if env is None else env
    sys_platform = str(getattr(sys, "platform", "") or "")
    if sys_platform == "darwin":
        return "macos"
    if sys_platform.startswith("android"):
        return "android"
    if hasattr(sys, "getandroidapilevel"):
        return "android"
    if str(env_map.get("ANDROID_ROOT") or "").strip():
        return "android"
    if str(env_map.get("ANDROID_DATA") or "").strip():
        return "android"
    return "linux"


def _home_dir(env: Mapping[str, str], home: Path | None) -> Path:
    if home is not None:
        return Path(home)
    raw = str(env.get("HOME") or "").strip()
    if raw:
        return Path(raw)
    return Path.home()


def _expand_path(value: str | Path, home: Path) -> Path:
    text = str(value or "").strip()
    if text == "~":
        text = str(home)
    elif text.startswith("~/"):
        text = str(home / text[2:])
    path = Path(text)
    if not path.is_absolute():
        path = Path(os.path.abspath(str(path)))
    return Path(os.path.normpath(str(path)))


def _resolve_path(path: Path) -> Path:
    try:
        return path.resolve(strict=False)
    except (OSError, RuntimeError):
        return path


def _normalize_key(value: Any) -> str:
    text = str(value or "").strip().lower()
    out = []
    previous_dash = False
    for ch in text:
        if ch.isalnum():
            out.append(ch)
            previous_dash = False
        elif not previous_dash:
            out.append("-")
            previous_dash = True
    return "".join(out).strip("-")


def _compact_key(value: Any) -> str:
    return "".join(ch for ch in _normalize_key(value) if ch.isalnum())


def load_manifest(path: Path | str | None = None) -> dict[str, Any]:
    manifest_path = Path(path) if path is not None else DEFAULT_MANIFEST_PATH
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return {"agents": [], "instances": []}
    if not isinstance(data, dict):
        return {"agents": [], "instances": []}
    agents = data.get("agents") if isinstance(data.get("agents"), list) else []
    instances = data.get("instances") if isinstance(data.get("instances"), list) else []
    return {"agents": agents, "instances": instances}


def _manifest_names(item: Mapping[str, Any], fields: tuple[str, ...]) -> list[str]:
    names: list[str] = []
    for field in fields:
        value = item.get(field)
        if isinstance(value, list):
            names.extend(str(entry) for entry in value if str(entry or ""))
        elif value:
            names.append(str(value))
    return names


def _normalize_agent(raw_agent: str, manifest: Mapping[str, Any]) -> str:
    text = _normalize_key(raw_agent)
    if not text:
        return ""
    compact = _compact_key(text)
    agents = [item for item in manifest.get("agents", []) if isinstance(item, dict)]
    for item in agents:
        canonical = str(item.get("agent") or "")
        names = [canonical, *_manifest_names(item, ("aliases",))]
        if text in {_normalize_key(name) for name in names} or compact in {_compact_key(name) for name in names}:
            return canonical
    for item in agents:
        canonical = str(item.get("agent") or "")
        for name in [canonical, *_manifest_names(item, ("aliases",))]:
            normalized = _normalize_key(name)
            if len(normalized) >= 4 and normalized in text:
                return canonical
    return ""


def _instance_matches_device(item: Mapping[str, Any], device_key: str) -> bool:
    device_compact = _compact_key(device_key)
    names = [str(item.get("deviceId") or ""), str(item.get("instanceId") or ""), *_manifest_names(item, ("aliases",))]
    for name in names:
        if device_key == _normalize_key(name) or device_compact == _compact_key(name):
            return True
    return False


def _token_stem(token_file: str) -> tuple[str, str]:
    """Infer agent/device hints from a token file name without reading its bytes."""
    name = Path(token_file).name
    if not name.endswith(".token"):
        return "", ""
    stem = name[: -len(".token")]
    if "." not in stem:
        return "", ""
    prefix, rest = stem.split(".", 1)
    return prefix, rest


def resolve_identity(
    *,
    agent: str = "",
    device_id: str = "",
    token_file: str = "",
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
    manifest: Mapping[str, Any] | None = None,
) -> dict[str, str] | None:
    """Infer the active manifest instance from explicit hints, env or token filename.

    Token contents are never opened; only the file name is inspected.
    """
    env_map = os.environ if env is None else env
    home_dir = _home_dir(env_map, home)
    manifest_data = load_manifest() if manifest is None else manifest

    agent_hint = str(agent or "").strip() or str(env_map.get("ALPHA_FICC_AGENT_ID") or "").strip()
    device_hint = str(device_id or "").strip() or str(env_map.get("ALPHA_FICC_DEVICE_ID") or "").strip()
    token_hint = str(token_file or "").strip() or str(env_map.get("ALPHA_FICC_TOKEN_FILE") or "").strip()

    if token_hint:
        file_agent, file_device = _token_stem(token_hint)
        if not agent_hint and file_agent:
            agent_hint = file_agent
        if not device_hint and file_device:
            device_hint = file_device

    canonical_agent = _normalize_agent(agent_hint, manifest_data)

    if not device_hint:
        token_dir = home_dir / ".alpha-ficc"
        files: list[Path] = []
        if token_dir.is_dir():
            if canonical_agent:
                files = sorted(token_dir.glob(f"{canonical_agent}.*.token"))
            elif not agent_hint:
                files = sorted(token_dir.glob("*.token"))
        if len(files) == 1:
            file_agent, file_device = _token_stem(str(files[0]))
            if not canonical_agent and file_agent:
                canonical_agent = _normalize_agent(file_agent, manifest_data)
            if file_device:
                device_hint = file_device

    instances = [
        item
        for item in manifest_data.get("instances", [])
        if isinstance(item, dict) and str(item.get("status") or "") == "active"
    ]
    matched: dict[str, Any] | None = None
    if canonical_agent and device_hint:
        device_key = _normalize_key(device_hint)
        for item in instances:
            if str(item.get("agent") or "") != canonical_agent:
                continue
            if _instance_matches_device(item, device_key):
                matched = item
                break
    elif device_hint and not canonical_agent:
        device_key = _normalize_key(device_hint)
        candidates = [item for item in instances if _instance_matches_device(item, device_key)]
        if len(candidates) == 1:
            matched = candidates[0]
            canonical_agent = str(matched.get("agent") or "")

    if matched is None:
        return None

    agent_name = str(matched.get("agent") or canonical_agent or "")
    instance_id = str(matched.get("instanceId") or "")
    device_name = str(matched.get("deviceId") or "")
    if not agent_name or not instance_id or not device_name:
        return None
    return {
        "agent": agent_name,
        "deviceId": device_name,
        "instanceId": instance_id,
        "configKey": KB_CONFIG_KEY_BY_AGENT.get(agent_name, ""),
    }


def _path_hits_blacklist(path: Path) -> bool:
    for part in path.parts:
        lowered = part.lower()
        if any(marker in lowered for marker in BLACKLIST_MARKERS):
            return True
    return False


def normalize_kb_root_path(
    value: str | Path,
    *,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Expand and resolve a KB root without reading or changing repository state."""
    env_map = os.environ if env is None else env
    home_dir = _home_dir(env_map, home)
    return _resolve_path(_expand_path(value, home_dir))


def path_is_blacklisted(value: str | Path) -> bool:
    """Return whether either the raw or resolved path hits a permanent marker."""
    raw_path = Path(value).expanduser()
    return _path_hits_blacklist(raw_path) or _path_hits_blacklist(_resolve_path(raw_path))


def normalize_git_remote_path(remote_url: str) -> str:
    """Return the repository path portion of a git remote URL."""
    value = str(remote_url or "").strip()
    if not value:
        return ""
    if "://" in value:
        path = urlsplit(value).path
    elif not value.startswith("/") and ":" in value:
        # scp-like syntax: [user@]host:path
        path = value.split(":", 1)[1]
    else:
        path = value
    if path and not path.startswith("/"):
        path = "/" + path
    if not path:
        return ""
    normalized = posixpath.normpath(path)
    if normalized == ".":
        return ""
    if normalized != "/":
        normalized = normalized.rstrip("/")
    return normalized


def _run_git(args: list[str], cwd: Path, timeout: float = DEFAULT_GIT_TIMEOUT) -> GitResult:
    command = ["git", "--no-optional-locks", "-C", str(cwd), *args]
    git_env = os.environ.copy()
    for key in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_SYSTEM",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_PARAMETERS",
    ):
        git_env.pop(key, None)
    for key in list(git_env):
        if key.startswith("GIT_CONFIG_KEY_") or key.startswith("GIT_CONFIG_VALUE_"):
            git_env.pop(key, None)
    try:
        completed = subprocess.run(
            command,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
            env=git_env,
        )
    except subprocess.TimeoutExpired:
        return GitResult(124, "", "", True, f"git {' '.join(args)} timed out after {timeout:g}s")
    except OSError as exc:
        return GitResult(127, "", str(exc), False, str(exc))
    except Exception as exc:  # pragma: no cover - defensive
        return GitResult(1, "", str(exc), False, str(exc))
    stdout = (completed.stdout or "").strip()
    stderr = (completed.stderr or "").strip()
    error = ""
    if completed.returncode != 0:
        error = stderr or f"git exited with code {completed.returncode}"
    return GitResult(int(completed.returncode), stdout, stderr, False, error)


def _wanda_instance_root(identity: Mapping[str, str] | None, home: Path) -> Path | None:
    if not identity:
        return None
    instance_id = str(identity.get("instanceId") or "")
    agent = str(identity.get("agent") or "")
    raw_path = WANDA_KB_ROOT_BY_INSTANCE.get(identity.get("instanceId") or "")
    if not raw_path and agent == "wanda":
        device = str(identity.get("deviceId") or "")
        for instance_key, suffix in (
            ("wanda-default-omarchy-desktop", "default"),
            ("wanda-finance-omarchy-desktop", "finance"),
            ("wanda-writing-omarchy-desktop", "writing"),
        ):
            if device == suffix or device.startswith(suffix + "-") or instance_id == instance_key:
                raw_path = WANDA_KB_ROOT_BY_INSTANCE.get(instance_key)
                if raw_path:
                    break
    if not raw_path:
        return None
    return _expand_path(raw_path, home)


def _platform_candidates(
    platform: str,
    identity: Mapping[str, str] | None,
    home: Path,
) -> list[tuple[Path, str]]:
    if platform == "macos":
        return [(_expand_path(MACOS_KB_ROOT, home), "platform-default")]
    if platform == "android":
        return [(_expand_path(ANDROID_KB_ROOT, home), "platform-default")]
    candidates: list[tuple[Path, str]] = []
    instance_root = _wanda_instance_root(identity, home)
    if instance_root is not None:
        candidates.append((instance_root, "instance-default"))
    candidates.append((_expand_path(LINUX_USER_KB_ROOT, home), "platform-default"))
    candidates.append((_expand_path(LINUX_SHARED_KB_ROOT, home), "platform-default"))
    return candidates


def _unique_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


def _path_in_known_locations(
    raw_path: Path,
    resolved_path: Path,
    known_locations: list[Path],
    home: Path,
) -> bool:
    for location in known_locations:
        loc_raw = _expand_path(location, home)
        if raw_path == loc_raw:
            return True
        if resolved_path == _resolve_path(loc_raw):
            return True
    return False


def _sorted_issue_codes(issues: list[tuple[str, str, bool]]) -> list[str]:
    ordered = sorted(issues, key=lambda item: (_REASON_PRIORITY.get(item[0], 99), item[0]))
    return _unique_strings([item[0] for item in ordered])


def _finalize_issues(
    report: dict[str, Any],
    issues: list[tuple[str, str, bool]],
    allow_unverified: bool,
) -> dict[str, Any]:
    if not issues:
        report["acceptedRoot"] = True
        report["verifiedRoot"] = True
        return report

    overridable_only = all(item[2] for item in issues)
    if overridable_only and allow_unverified:
        report["acceptedRoot"] = True
        report["verifiedRoot"] = False
        report["warnings"] = _unique_strings(
            [*report["warnings"], *_sorted_issue_codes(issues)]
        )
        return report

    ordered_codes = _sorted_issue_codes(issues)
    ordered_details = [
        item[1]
        for item in sorted(issues, key=lambda entry: (_REASON_PRIORITY.get(entry[0], 99), entry[0]))
    ]
    report["acceptedRoot"] = False
    report["verifiedRoot"] = False
    report["rejectReasons"] = ordered_codes
    report["reasonCode"] = ordered_codes[0]
    report["errorMessage"] = "; ".join(detail for detail in ordered_details if detail)
    return report


def _safe_exists(path: Path) -> tuple[bool, str]:
    try:
        return bool(path.exists()), ""
    except OSError as exc:
        return False, str(exc)


def _safe_is_dir(path: Path) -> tuple[bool, str]:
    try:
        return bool(path.is_dir()), ""
    except OSError as exc:
        return False, str(exc)


def _safe_is_file(path: Path) -> tuple[bool, str]:
    try:
        return bool(path.is_file()), ""
    except OSError as exc:
        return False, str(exc)


def _git_path(cwd: Path, relative_path: str, timeout: float) -> tuple[Path | None, GitResult]:
    result = _run_git(["rev-parse", "--git-path", relative_path], cwd, timeout)
    if result.returncode != 0 or not result.stdout:
        return None, result
    raw_path = Path(result.stdout.splitlines()[0].strip())
    if not raw_path.is_absolute():
        raw_path = cwd / raw_path
    return _resolve_path(raw_path), result


def _probe_candidate(
    raw_value: str | Path,
    *,
    root_source: str,
    platform: str,
    known_locations: list[Path],
    known_strings: list[str],
    identity: Mapping[str, str] | None,
    allow_unverified: bool,
    home: Path,
    git_timeout: float,
) -> dict[str, Any]:
    raw_path = _expand_path(raw_value, home)
    resolved_path = _resolve_path(raw_path)
    canonical_path = _resolve_path(_expand_path(MACOS_KB_ROOT, home))
    is_canonical = resolved_path == canonical_path
    exists_value, exists_error = _safe_exists(resolved_path)

    report: dict[str, Any] = {
        "platform": platform,
        "canonicalRoot": str(canonical_path),
        "checkedRoot": str(resolved_path),
        "exists": exists_value,
        "isCanonicalRoot": is_canonical,
        "isMacosCanonicalRoot": is_canonical,
        "rootSource": root_source,
        "knownRoots": known_strings,
        "acceptedRoot": False,
        "verifiedRoot": False,
        "deniedBy": None,
        "rejectReasons": [],
        "warnings": [],
        "reasonCode": None,
        "errorMessage": "",
        "instanceBinding": "unknown_identity",
        "instanceId": identity.get("instanceId") if identity else None,
        "gitTopLevel": "",
        "gitError": "",
        "gitBranch": "",
    }

    if _path_hits_blacklist(raw_path):
        report["deniedBy"] = str(raw_path)
        return _finalize_issues(
            report,
            [("KB_ROOT_DENIED", f"path is permanently denied: {raw_path}", False)],
            allow_unverified,
        )
    if _path_hits_blacklist(resolved_path):
        report["deniedBy"] = str(resolved_path)
        return _finalize_issues(
            report,
            [("KB_ROOT_DENIED", f"resolved path is permanently denied: {resolved_path}", False)],
            allow_unverified,
        )

    if platform == "macos" and not is_canonical:
        return _finalize_issues(
            report,
            [("KB_ROOT_MACOS_LOCKED", f"macOS only accepts {canonical_path}: {resolved_path}", False)],
            allow_unverified,
        )

    if exists_error:
        return _finalize_issues(
            report,
            [
                (
                    "KB_ROOT_NOT_FOUND",
                    f"Agent-KB root is not accessible: {resolved_path}: {exists_error}",
                    False,
                )
            ],
            allow_unverified,
        )

    if not exists_value:
        return _finalize_issues(
            report,
            [("KB_ROOT_NOT_FOUND", f"Agent-KB root not found: {resolved_path}", False)],
            allow_unverified,
        )

    is_dir_value, is_dir_error = _safe_is_dir(resolved_path)
    if is_dir_error:
        return _finalize_issues(
            report,
            [
                (
                    "KB_ROOT_NOT_FOUND",
                    f"Agent-KB root is not accessible: {resolved_path}: {is_dir_error}",
                    False,
                )
            ],
            allow_unverified,
        )
    if not is_dir_value:
        return _finalize_issues(
            report,
            [("KB_ROOT_STRUCTURE_INVALID", f"Agent-KB root is not a directory: {resolved_path}", False)],
            allow_unverified,
        )

    git_dir_ok, git_dir_error = _safe_is_dir(resolved_path / ".git")
    if git_dir_error:
        return _finalize_issues(
            report,
            [
                (
                    "KB_ROOT_NOT_FOUND",
                    f"Agent-KB root is not accessible: {resolved_path}: {git_dir_error}",
                    False,
                )
            ],
            allow_unverified,
        )
    top_result = _run_git(["rev-parse", "--show-toplevel"], resolved_path, git_timeout)
    top_matches = False
    if top_result.returncode == 0 and top_result.stdout:
        git_top = top_result.stdout.splitlines()[0].strip()
        report["gitTopLevel"] = git_top
        top_matches = _resolve_path(Path(git_top)) == resolved_path
    else:
        report["gitError"] = top_result.error or "git rev-parse --show-toplevel failed"

    missing_features: list[str] = []
    unreadable_features: list[str] = []
    for relative in REQUIRED_KB_FEATURE_FILES:
        present, feature_error = _safe_is_file(resolved_path / relative)
        if feature_error:
            unreadable_features.append(f"{relative}: {feature_error}")
        elif not present:
            missing_features.append(relative)
    if unreadable_features:
        return _finalize_issues(
            report,
            [
                (
                    "KB_ROOT_NOT_FOUND",
                    f"Agent-KB root is not accessible: {resolved_path}: "
                    + "; ".join(unreadable_features),
                    False,
                )
            ],
            allow_unverified,
        )

    structure_issues: list[tuple[str, str, bool]] = []
    if not git_dir_ok:
        structure_issues.append(
            ("KB_ROOT_STRUCTURE_INVALID", f".git is not a directory at {resolved_path}", False)
        )
    if report["gitError"]:
        structure_issues.append(
            ("KB_ROOT_STRUCTURE_INVALID", report["gitError"], False)
        )
    elif not top_matches and git_dir_ok:
        structure_issues.append(
            (
                "KB_ROOT_STRUCTURE_INVALID",
                f"{resolved_path} is not the git repository top level",
                False,
            )
        )
    if missing_features:
        structure_issues.append(
            (
                "KB_ROOT_STRUCTURE_INVALID",
                "missing required Agent-KB files: " + ", ".join(missing_features),
                False,
            )
        )
    if structure_issues:
        return _finalize_issues(report, structure_issues, allow_unverified)

    branch_result = _run_git(["branch", "--show-current"], resolved_path, git_timeout)
    if branch_result.returncode == 0:
        report["gitBranch"] = branch_result.stdout.splitlines()[0].strip() if branch_result.stdout else ""
    if report["gitBranch"] != "main":
        report["warnings"].append("KB_BRANCH_NOT_MAIN")

    shallow_result = _run_git(["rev-parse", "--is-shallow-repository"], resolved_path, git_timeout)
    if shallow_result.returncode == 0 and shallow_result.stdout.strip().lower() == "true":
        report["warnings"].append("KB_SHALLOW_CLONE")

    issues: list[tuple[str, str, bool]] = []

    if not _path_in_known_locations(raw_path, resolved_path, known_locations, home):
        issues.append(
            (
                "KB_ROOT_UNKNOWN_LOCATION",
                f"root is not a known candidate or ALPHA_FICC_AGENT_KB_ROOT location: {resolved_path}",
                True,
            )
        )

    remote_result = _run_git(["config", "--local", "--get", "remote.origin.url"], resolved_path, git_timeout)
    origin_url = remote_result.stdout.strip() if remote_result.returncode == 0 else ""
    remote_path = normalize_git_remote_path(origin_url)
    if remote_path != CANONICAL_REMOTE_PATH:
        issues.append(
            (
                "KB_ROOT_REMOTE_MISMATCH",
                f"origin path {remote_path or '(missing)'} does not match {CANONICAL_REMOTE_PATH}",
                True,
            )
        )

    sparse_result = _run_git(
        ["config", "--bool", "--get", "core.sparseCheckout"],
        resolved_path,
        git_timeout,
    )
    if sparse_result.timed_out:
        issues.append(
            ("KB_ROOT_STRUCTURE_INVALID", sparse_result.error or "sparse checkout check timed out", False)
        )
    elif sparse_result.returncode == 0 and sparse_result.stdout.strip().lower() in {"true", "1", "yes", "on"}:
        sparse_file, sparse_path_result = _git_path(
            resolved_path,
            "info/sparse-checkout",
            git_timeout,
        )
        if sparse_path_result.timed_out:
            issues.append(
                (
                    "KB_ROOT_STRUCTURE_INVALID",
                    sparse_path_result.error or "sparse checkout path check timed out",
                    False,
                )
            )
        elif sparse_file is not None:
            sparse_file_exists, sparse_file_error = _safe_is_file(sparse_file)
            if sparse_file_error:
                issues.append(
                    (
                        "KB_ROOT_STRUCTURE_INVALID",
                        f"sparse checkout file is not accessible: {sparse_file}: {sparse_file_error}",
                        False,
                    )
                )
            elif sparse_file_exists:
                issues.append(("KB_ROOT_STRUCTURE_INVALID", "sparse checkout is enabled", True))
        else:
            issues.append(
                (
                    "KB_ROOT_STRUCTURE_INVALID",
                    sparse_path_result.error or "failed to resolve info/sparse-checkout path",
                    False,
                )
            )

    if identity is None:
        report["instanceBinding"] = "unknown_identity"
        report["warnings"].append("KB_INSTANCE_IDENTITY_UNKNOWN")
    else:
        config_key = str(identity.get("configKey") or "")
        expected = str(identity.get("instanceId") or "")
        if not config_key:
            report["instanceBinding"] = "unknown_identity"
            report["warnings"].append("KB_INSTANCE_IDENTITY_UNKNOWN")
        else:
            binding_result = _run_git(
                ["config", "--local", "--get", config_key],
                resolved_path,
                git_timeout,
            )
            configured = binding_result.stdout.strip() if binding_result.returncode == 0 else ""
            if not configured:
                report["instanceBinding"] = "missing"
                report["warnings"].append("KB_INSTANCE_BINDING_MISSING")
            elif configured != expected:
                report["instanceBinding"] = "mismatch"
                report["warnings"].append("KB_INSTANCE_BINDING_MISMATCH")
            else:
                report["instanceBinding"] = "matched"

    report["warnings"] = _unique_strings(report["warnings"])
    return _finalize_issues(report, issues, allow_unverified)


def resolve_kb_root(
    *,
    kb_root: str = "",
    env: Mapping[str, str] | None = None,
    allow_unverified_root: bool = False,
    platform: str | None = None,
    agent: str = "",
    device_id: str = "",
    token_file: str = "",
    home: Path | None = None,
    manifest: Mapping[str, Any] | None = None,
    git_timeout: float = DEFAULT_GIT_TIMEOUT,
) -> dict[str, Any]:
    env_map = os.environ if env is None else env
    home_dir = _home_dir(env_map, home)
    selected_platform = platform or detect_platform(env_map)
    manifest_data = manifest if manifest is not None else load_manifest()
    identity = resolve_identity(
        agent=agent,
        device_id=device_id,
        token_file=token_file,
        env=env_map,
        home=home_dir,
        manifest=manifest_data,
    )
    candidates = _platform_candidates(selected_platform, identity, home_dir)
    env_root_text = str(env_map.get("ALPHA_FICC_AGENT_KB_ROOT") or "").strip()

    known_locations: list[Path] = [path for path, _source in candidates]
    known_strings: list[str] = [str(path) for path, _source in candidates]
    if selected_platform != "macos" and env_root_text:
        env_path = _expand_path(env_root_text, home_dir)
        known_locations.append(env_path)
        known_strings.append(str(env_path))
    known_strings = _unique_strings(known_strings)

    def probe(raw_value: str | Path, source: str) -> dict[str, Any]:
        return _probe_candidate(
            raw_value,
            root_source=source,
            platform=selected_platform,
            known_locations=known_locations,
            known_strings=known_strings,
            identity=identity,
            allow_unverified=allow_unverified_root,
            home=home_dir,
            git_timeout=git_timeout,
        )

    explicit_text = str(kb_root or "").strip()
    if explicit_text:
        return probe(explicit_text, "cli")
    if env_root_text:
        return probe(env_root_text, "env")

    preferred: dict[str, Any] | None = None
    unverified_fallback: dict[str, Any] | None = None
    for candidate_path, source in candidates:
        report = probe(candidate_path, source)
        if preferred is None:
            preferred = report
        if report.get("acceptedRoot"):
            if report.get("verifiedRoot"):
                return report
            if unverified_fallback is None:
                unverified_fallback = report
    if unverified_fallback is not None:
        return unverified_fallback
    assert preferred is not None
    return preferred


def read_kb_head(root: Path, timeout: float = DEFAULT_GIT_TIMEOUT) -> tuple[str, str]:
    result = _run_git(["rev-parse", "HEAD"], Path(root), timeout)
    if result.returncode == 0 and result.stdout:
        return result.stdout.splitlines()[0].strip(), ""
    return "", result.error or "git rev-parse HEAD failed"


def _required_commands(root: Path) -> list[str]:
    import shlex

    return [f"cd {shlex.quote(str(root))}", "bash ops/scripts/agent_start.sh"]


def kb_preflight(
    *,
    kb_root: str = "",
    env: Mapping[str, str] | None = None,
    allow_unverified_root: bool = False,
    platform: str | None = None,
    agent: str = "",
    device_id: str = "",
    token_file: str = "",
    home: Path | None = None,
    git_status: str = "auto",
    git_status_timeout: float | None = None,
    manifest: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    report = resolve_kb_root(
        kb_root=kb_root,
        env=env,
        allow_unverified_root=allow_unverified_root,
        platform=platform,
        agent=agent,
        device_id=device_id,
        token_file=token_file,
        home=home,
        manifest=manifest,
    )

    mode = str(git_status or "auto").strip().lower()
    if mode not in {"auto", "on", "off"}:
        raise ValueError(f"unsupported git status mode: {git_status}")

    accepted = bool(report.get("acceptedRoot"))
    exists = bool(report.get("exists"))
    effective_timeout = git_status_timeout
    if effective_timeout is None:
        if report["platform"] == "android" and mode == "on":
            effective_timeout = ANDROID_STATUS_ON_DEFAULT_TIMEOUT
        else:
            effective_timeout = DEFAULT_GIT_TIMEOUT
    effective_timeout = max(float(effective_timeout), 0.001)

    skipped = False
    checked = False
    timed_out = False
    duration_ms = 0
    dirty: bool | None = None
    status_lines: list[str] = []

    auto_skipped_on_android = mode == "auto" and report["platform"] == "android"
    if not accepted or not exists or mode == "off" or auto_skipped_on_android:
        skipped = True
    else:
        started = time.monotonic()
        status_result = _run_git(
            ["status", "--short", "--branch", "--untracked-files=normal"],
            Path(report["checkedRoot"]),
            effective_timeout,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        if status_result.timed_out:
            timed_out = True
            report["gitError"] = status_result.error or "git status timed out"
            if report["gitError"]:
                report["warnings"] = _unique_strings(
                    [*report["warnings"], "KB_GIT_STATUS_TIMED_OUT"]
                )
        elif status_result.returncode == 0:
            checked = True
            status_lines = status_result.stdout.splitlines() if status_result.stdout else []
            dirty = any(line and not line.startswith("## ") for line in status_lines)
        else:
            report["gitError"] = status_result.error or "git status failed"
            report["warnings"] = _unique_strings(
                [*report["warnings"], "KB_GIT_STATUS_FAILED"]
            )

    safe_to_write = bool(
        accepted
        and report.get("verifiedRoot") is True
        and report.get("gitBranch") == "main"
        and report.get("instanceBinding") == "matched"
        and checked
        and dirty is False
        and not report.get("gitError")
    )

    data: dict[str, Any] = {
        "ok": accepted,
        "platform": report["platform"],
        "canonicalRoot": report["canonicalRoot"],
        "checkedRoot": report["checkedRoot"],
        "exists": exists,
        "isCanonicalRoot": report["isCanonicalRoot"],
        "isMacosCanonicalRoot": report["isMacosCanonicalRoot"],
        "acceptedRoot": accepted,
        "verifiedRoot": bool(report.get("verifiedRoot")),
        "deniedBy": report.get("deniedBy"),
        "rejectReasons": list(report.get("rejectReasons") or []),
        "warnings": list(report.get("warnings") or []),
        "rootSource": report["rootSource"],
        "knownRoots": list(report.get("knownRoots") or []),
        "instanceBinding": report.get("instanceBinding") or "unknown_identity",
        "gitTopLevel": report.get("gitTopLevel") or "",
        "gitError": report.get("gitError") or "",
        "gitBranch": report.get("gitBranch") or "",
        "gitStatus": status_lines[:80],
        "dirty": dirty,
        "gitStatusMode": mode,
        "gitStatusChecked": checked,
        "gitStatusSkipped": skipped,
        "gitStatusTimedOut": timed_out,
        "gitStatusDurationMs": duration_ms,
        "safeToWrite": safe_to_write,
        "requiredBeforeKbReadWrite": _required_commands(Path(report["checkedRoot"])),
        "writePolicy": WRITE_POLICY,
    }
    if report.get("instanceId"):
        data["instanceId"] = report["instanceId"]
    if not accepted:
        data["errorCode"] = "CLI_ERROR"
        data["reasonCode"] = report.get("reasonCode") or "KB_ROOT_STRUCTURE_INVALID"
        data["error"] = report.get("errorMessage") or data["reasonCode"]
        data["message"] = data["error"]
    return data
