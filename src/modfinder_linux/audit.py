"""Audit installed mod directories against their canonical manifest IDs."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .steam import GameContext


@dataclass(frozen=True)
class ModFinding:
    severity: str  # "warning" or "error"
    kind: str
    path: Path
    message: str
    canonical_name: str | None = None

    @property
    def fixable(self) -> bool:
        return self.kind in {"umm-name-mismatch", "owlcat-name-mismatch"} and bool(
            self.canonical_name
        )


@dataclass
class AuditReport:
    findings: list[ModFinding] = field(default_factory=list)
    umm_mods_scanned: int = 0
    owlcat_mods_scanned: int = 0

    @property
    def errors(self) -> list[ModFinding]:
        return [finding for finding in self.findings if finding.severity == "error"]

    @property
    def warnings(self) -> list[ModFinding]:
        return [finding for finding in self.findings if finding.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors and not self.warnings


def _manifest_file(directory: Path, wanted_name: str) -> Path | None:
    try:
        for child in directory.iterdir():
            if child.is_file() and child.name.casefold() == wanted_name.casefold():
                return child
    except OSError:
        return None
    return None


def _read_id(path: Path, field_name: str) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    value = data.get(field_name)
    return str(value) if isinstance(value, str) and value else None


def _safe_child_name(name: str) -> bool:
    return bool(name) and name not in {".", ".."} and "/" not in name and "\\" not in name


def _scan_tree(
    root: Path,
    manifest_name: str,
    id_field: str,
    kind_prefix: str,
) -> tuple[int, list[ModFinding]]:
    if not root.is_dir():
        return 0, []
    findings: list[ModFinding] = []
    entries: list[tuple[Path, str]] = []
    scanned = 0
    try:
        children = sorted((child for child in root.iterdir() if child.is_dir()), key=lambda p: p.name.casefold())
    except OSError as exc:
        return 0, [ModFinding("error", f"{kind_prefix}-unreadable", root, f"cannot read mod directory: {exc}")]

    for child in children:
        manifest = _manifest_file(child, manifest_name)
        if manifest is None:
            # Match ModFinder's scan behavior: directories without a recognized
            # manifest are ignored rather than treated as installable mods.
            continue
        scanned += 1
        canonical = _read_id(manifest, id_field)
        if not canonical or not _safe_child_name(canonical):
            findings.append(
                ModFinding(
                    "error",
                    f"{kind_prefix}-invalid-manifest",
                    child,
                    f"{manifest.name} is missing a valid {id_field} directory-safe name",
                )
            )
            continue
        entries.append((child, canonical))
        if child.name != canonical:
            findings.append(
                ModFinding(
                    "warning",
                    f"{kind_prefix}-name-mismatch",
                    child,
                    f"directory {child.name!r} does not match canonical mod id {canonical!r}",
                    canonical,
                )
            )

    by_id: dict[str, list[tuple[Path, str]]] = {}
    for entry in entries:
        by_id.setdefault(entry[1].casefold(), []).append(entry)
    for matches in by_id.values():
        if len(matches) > 1:
            canonical = matches[0][1]
            locations = ", ".join(str(path) for path, _ in matches)
            for path, _ in matches:
                findings.append(
                    ModFinding(
                        "error",
                        f"{kind_prefix}-duplicate-id",
                        path,
                        f"multiple directories declare mod id {canonical!r}: {locations}",
                        canonical,
                    )
                )
    return scanned, findings


def audit_game(context: GameContext) -> AuditReport:
    report = AuditReport()
    scanned, findings = _scan_tree(context.umm_mods, "info.json", "Id", "umm")
    report.umm_mods_scanned = scanned
    report.findings.extend(findings)
    scanned, findings = _scan_tree(
        context.owlcat_mods, "OwlcatModificationManifest.json", "UniqueName", "owlcat"
    )
    report.owlcat_mods_scanned = scanned
    report.findings.extend(findings)
    return report


def fix_name_mismatches(report: AuditReport) -> list[str]:
    """Rename simple mismatch directories.  Returns human-readable actions.

    The caller is responsible for obtaining user confirmation.  Colliding and
    duplicate-ID cases are deliberately never fixed automatically.
    """
    duplicate_paths = {finding.path for finding in report.findings if finding.kind.endswith("duplicate-id")}
    actions: list[str] = []
    for finding in list(report.findings):
        if not finding.fixable or finding.path in duplicate_paths:
            continue
        source = finding.path
        canonical = finding.canonical_name or ""
        if not _safe_child_name(canonical):
            continue
        target = source.with_name(canonical)
        if target.exists():
            actions.append(f"skipped {source}: target already exists: {target}")
            continue
        if not source.exists():
            actions.append(f"skipped {source}: source no longer exists")
            continue
        if source.name.casefold() == target.name.casefold():
            temporary = source.with_name(f".{source.name}.rename-{os.getpid()}")
            os.rename(source, temporary)
            os.rename(temporary, target)
        else:
            os.rename(source, target)
        actions.append(f"renamed {source} -> {target}")
    return actions
