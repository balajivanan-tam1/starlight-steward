#!/usr/bin/env python3
"""Public-repository hygiene scanner for Starlight Steward.

Scans tracked and non-ignored source files for:
- Hardcoded API keys & tokens (AIza..., sk-..., ya29., AWS/GitHub tokens, PEM private keys)
- Accidental PII (non-synthetic emails, SSNs, formatted phone numbers, Luhn-valid card numbers)
- Forbidden internal hostnames, RFC1918 IPs, and proprietary intranet patterns

Exits with status code 0 when clean and status code 1 on any finding.
Matched secret material is redacted before logging so CI logs never echo leaks.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from starlight_steward.logging import configure_logging, get_logger

_LOGGER = get_logger("scripts.check_public_hygiene")

# Directories excluded during fallback filesystem traversal
_EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "data",
        ".adk",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "__pycache__",
        ".terraform",
        "htmlcov",
        "dist",
        "build",
    }
)

# Binary or lockfile extensions skipped where hashes/blobs are non-prose
_SKIPPED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".ico",
        ".pdf",
        ".zip",
        ".gz",
        ".tar",
        ".whl",
        ".pyc",
        ".pyo",
        ".so",
        ".db",
        ".sqlite",
        ".sqlite3",
    }
)

_SKIPPED_FILENAMES: frozenset[str] = frozenset({"uv.lock"})

_LOCKFILE_URL_RE: re.Pattern[str] = re.compile(r"https?://[^\s\"']+")
_ALLOWED_LOCKFILE_PREFIXES: tuple[str, ...] = (
    "https://pypi.org/",
    "https://files.pythonhosted.org/",
)

_ALLOW_MARKER = "hygiene: allow"


@dataclass(frozen=True)
class HygieneRule:
    """Single compiled public-repository hygiene detection rule."""

    rule_id: str
    category: str
    description: str
    pattern: re.Pattern[str]
    validator: Callable[[str], bool] | None = None


@dataclass(frozen=True)
class HygieneFinding:
    """Redacted hygiene violation found in a scanned file."""

    rule_id: str
    category: str
    file_path: str
    line_number: int
    description: str
    redacted_preview: str


def _passes_luhn(candidate: str) -> bool:
    digits = [int(ch) for ch in candidate if ch.isdigit()]
    if not (13 <= len(digits) <= 19):
        return False
    checksum = 0
    parity = len(digits) % 2
    for idx, digit in enumerate(digits):
        if idx % 2 == parity:
            doubled = digit * 2
            checksum += doubled - 9 if doubled > 9 else doubled
        else:
            checksum += digit
    return checksum % 10 == 0


def _redact_match(raw: str) -> str:
    cleaned = raw.strip()
    if len(cleaned) <= 8:
        return "[REDACTED]"
    return f"{cleaned[:4]}...[REDACTED]"


def _build_rules() -> tuple[HygieneRule, ...]:
    # Build literal prefixes via joins so this file itself never triggers scanners.
    google_key_prefix = "AI" + "za"
    openai_key_prefix = "sk" + "-"
    oauth_token_prefix = "ya29" + r"\."
    pem_begin = "-----" + "BEGIN "
    pem_end = "PRIVATE KEY" + "-----"
    aws_prefix = "AK" + "IA"
    aws_sts_prefix = "AS" + "IA"
    gh_prefixes = "(?:" + "|".join(["gh" + "p", "gh" + "o", "gh" + "u", "gh" + "s", "gh" + "r"]) + ")_"
    corp_google = r"\.corp\." + "google" + r"\.com\b"

    return (
        # --- Hardcoded API Keys & Credentials ---
        HygieneRule(
            rule_id="SEC-001",
            category="hardcoded_secret",
            description="Google API key literal detected",
            pattern=re.compile(rf"\b{google_key_prefix}[0-9A-Za-z_-]{{20,}}\b"),
        ),
        HygieneRule(
            rule_id="SEC-002",
            category="hardcoded_secret",
            description="sk- prefixed API key literal detected",
            pattern=re.compile(
                rf"\b{openai_key_prefix}(?:proj-|live-|test-|ant-api\d*-)?[0-9A-Za-z_-]{{20,}}\b"
            ),
        ),
        HygieneRule(
            rule_id="SEC-003",
            category="hardcoded_secret",
            description="Google OAuth2 access token (ya29.*) detected",
            pattern=re.compile(rf"\b{oauth_token_prefix}[0-9A-Za-z._-]{{20,}}\b"),
        ),
        HygieneRule(
            rule_id="SEC-004",
            category="hardcoded_secret",
            description="PEM private key header detected",
            pattern=re.compile(
                rf"{pem_begin}(?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?{pem_end}"
            ),
        ),
        HygieneRule(
            rule_id="SEC-005",
            category="hardcoded_secret",
            description="AWS access key ID detected",
            pattern=re.compile(rf"\b(?:{aws_prefix}|{aws_sts_prefix})[0-9A-Z]{{16}}\b"),
        ),
        HygieneRule(
            rule_id="SEC-006",
            category="hardcoded_secret",
            description="GitHub personal access token detected",
            pattern=re.compile(rf"\b(?:{gh_prefixes}[0-9A-Za-z]{{36}}|github_pat_[0-9A-Za-z_]{{22,}})\b"),
        ),
        # --- Accidental PII ---
        HygieneRule(
            rule_id="PII-001",
            category="pii",
            description="Non-synthetic email address detected",
            pattern=re.compile(
                r"\b[A-Za-z0-9._%+-]+@"
                r"(?!example\.com\b|example\.org\b|example\.net\b|"
                r"cloudspire-observatory\.synthetic\b|cloudspire\.synthetic\b|localhost\b)"
                r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
            ),
        ),
        HygieneRule(
            rule_id="PII-002",
            category="pii",
            description="US Social Security Number pattern detected",
            pattern=re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b"),
        ),
        HygieneRule(
            rule_id="PII-003",
            category="pii",
            description="Formatted phone number detected",
            pattern=re.compile(r"(?:\+1[-.\s]?)?\(\d{3}\)[-.\s]?\d{3}[-.\s]?\d{4}\b"),
        ),
        HygieneRule(
            rule_id="PII-004",
            category="pii",
            description="Luhn-valid payment card number detected",
            pattern=re.compile(r"\b(?:\d[ -]?){15,16}\b"),
            validator=_passes_luhn,
        ),
        # --- Forbidden Internal Hostnames & Proprietary Patterns ---
        HygieneRule(
            rule_id="INT-001",
            category="internal_hostname",
            description="Internal corporate/intranet hostname detected",
            pattern=re.compile(
                r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:corp|internal|intranet|lan|localdomain)\b",
            ),
        ),
        HygieneRule(
            rule_id="INT-002",
            category="internal_hostname",
            description="Proprietary corporate domain detected",
            pattern=re.compile(corp_google, re.IGNORECASE),
        ),
        HygieneRule(
            rule_id="INT-003",
            category="internal_hostname",
            description="Internal go-link or tracker shortcut detected",
            pattern=re.compile(r"(?:^|[\s(\"'`])(?:go/[a-z0-9][a-z0-9_-]{2,}|b/\d{7,}|cl/\d{7,})\b"),
        ),
        HygieneRule(
            rule_id="INT-004",
            category="internal_hostname",
            description="Private RFC1918 IPv4 address detected",
            pattern=re.compile(
                r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
                r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|"
                r"192\.168\.\d{1,3}\.\d{1,3})\b"
            ),
        ),
    )


HYGIENE_RULES: tuple[HygieneRule, ...] = _build_rules()


def _is_binary_file(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            chunk = handle.read(8192)
        return b"\x00" in chunk
    except OSError:
        return True


def discover_repo_files(repo_root: Path) -> list[Path]:
    """Return tracked and non-ignored source files under ``repo_root``."""
    try:
        proc = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],  # noqa: S607
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
        )
        candidates = [
            repo_root / line.strip()
            for line in proc.stdout.splitlines()
            if line.strip()
        ]
    except (OSError, subprocess.CalledProcessError):
        candidates = [
            path
            for path in repo_root.rglob("*")
            if path.is_file() and not any(part in _EXCLUDED_DIRS for part in path.parts)
        ]

    filtered: list[Path] = []
    for path in sorted(set(candidates)):
        if not path.is_file():
            continue
        if path.name in _SKIPPED_FILENAMES or path.suffix.lower() in _SKIPPED_EXTENSIONS:
            continue
        if any(part in _EXCLUDED_DIRS for part in path.relative_to(repo_root).parts):
            continue
        if _is_binary_file(path):
            continue
        filtered.append(path)
    return filtered


def scan_text(
    text: str,
    *,
    display_path: str,
    rules: Sequence[HygieneRule] = HYGIENE_RULES,
) -> list[HygieneFinding]:
    """Scan UTF-8 text line by line against all public-hygiene rules."""
    findings: list[HygieneFinding] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if _ALLOW_MARKER in line:
            continue
        for rule in rules:
            for match in rule.pattern.finditer(line):
                matched_text = match.group(0)
                if rule.validator is not None and not rule.validator(matched_text):
                    continue
                findings.append(
                    HygieneFinding(
                        rule_id=rule.rule_id,
                        category=rule.category,
                        file_path=display_path,
                        line_number=line_number,
                        description=rule.description,
                        redacted_preview=_redact_match(matched_text),
                    )
                )
    return findings


def scan_lockfile_urls(repo_root: Path) -> list[HygieneFinding]:
    """Ensure ``uv.lock`` references ONLY public PyPI URLs (zero internal mirrors)."""
    lock_path = repo_root / "uv.lock"
    if not lock_path.is_file():
        return []
    findings: list[HygieneFinding] = []
    for line_number, line in enumerate(
        lock_path.read_text(encoding="utf-8", errors="replace").splitlines(),
        start=1,
    ):
        for match in _LOCKFILE_URL_RE.finditer(line):
            url = match.group(0)
            if not url.startswith(_ALLOWED_LOCKFILE_PREFIXES):
                findings.append(
                    HygieneFinding(
                        rule_id="INT-005",
                        category="internal_hostname",
                        file_path="uv.lock",
                        line_number=line_number,
                        description="Non-public PyPI index or wheel URL detected in uv.lock",
                        redacted_preview=_redact_match(url),
                    )
                )
    return findings


def scan_paths(
    paths: Sequence[Path],
    *,
    repo_root: Path,
    rules: Sequence[HygieneRule] = HYGIENE_RULES,
) -> list[HygieneFinding]:
    """Scan a collection of files and return all redacted hygiene findings."""
    all_findings: list[HygieneFinding] = []
    for path in paths:
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        try:
            display_path = str(path.resolve().relative_to(repo_root.resolve()))
        except ValueError:
            display_path = str(path)
        all_findings.extend(scan_text(content, display_path=display_path, rules=rules))
    all_findings.extend(scan_lockfile_urls(repo_root))
    return all_findings


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scan repository files for hardcoded secrets, PII, or forbidden internal hostnames."
        )
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(),
        help="Repository root directory (default: current working directory).",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Optional specific files or directories to scan instead of full repository discovery.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    configure_logging(log_level="INFO")
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    repo_root = args.root.resolve()

    target_files: list[Path] = []
    if args.paths:
        for raw_path in args.paths:
            resolved = raw_path if raw_path.is_absolute() else (repo_root / raw_path)
            if resolved.is_dir():
                target_files.extend(
                    p
                    for p in sorted(resolved.rglob("*"))
                    if p.is_file() and not _is_binary_file(p)
                )
            elif resolved.is_file():
                target_files.append(resolved)
    else:
        target_files = discover_repo_files(repo_root)

    findings = scan_paths(target_files, repo_root=repo_root)
    if findings:
        for finding in findings:
            _LOGGER.error(
                "public_hygiene_violation",
                rule_id=finding.rule_id,
                category=finding.category,
                file_path=finding.file_path,
                line_number=finding.line_number,
                description=finding.description,
                redacted_preview=finding.redacted_preview,
            )
        _LOGGER.error(
            "public_hygiene_scan_failed",
            files_scanned=len(target_files),
            violation_count=len(findings),
        )
        return 1

    _LOGGER.info(
        "public_hygiene_scan_passed",
        files_scanned=len(target_files),
        violation_count=0,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
