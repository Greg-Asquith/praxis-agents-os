# apps/api/services/agents/runtime/approver_changes.py

"""Describes what an approver changed on an approval card, in field names and counts."""

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from services.agents.runtime.entity_references.registry import get_entity_resolver

APPROVER_CHANGES_METADATA_KEY = "approver_changes"
# Display parts of an entity reference; the server rewrites them when it resolves the target.
_REFERENCE_DISPLAY_KEYS = frozenset({"version", "label", "description", "scope_label"})
_ROW_LABEL_KEYS = ("label", "name", "title", "resource_name")
_MAX_NAMED_ROWS = 5
_MAX_LABEL_CHARS = 60


def describe_approver_changes(
    proposed: Mapping[str, Any], approved: Mapping[str, Any]
) -> str | None:
    """Returns a server-written note naming the changed fields, or None when nothing changed."""
    parts: list[str] = []
    for key in sorted(set(proposed) | set(approved)):
        if key.startswith("_"):
            continue
        if _same(proposed.get(key), approved.get(key)):
            continue
        rows = _row_changes(key, proposed.get(key), approved.get(key))
        parts.extend(rows or [f"`{key}`"])
    if not parts:
        return None
    return (
        f"The approver changed {'; '.join(parts)}. "
        "These are the approver's decisions, not faults to correct."
    )


def _row_changes(key: str, proposed: Any, approved: Any) -> list[str]:
    if not _is_row_list(proposed) or not _is_row_list(approved):
        return []
    remaining = list(range(len(proposed)))
    edited: list[Mapping[str, Any]] = []
    for row in approved:
        exact = next((index for index in remaining if _same(proposed[index], row)), None)
        if exact is None:
            edited.append(row)
        else:
            remaining.remove(exact)
    changed_fields: set[str] = set()
    changed_rows: list[int] = []
    added = 0
    for row in edited:
        match = _closest_row(proposed, remaining, row)
        if match is None:
            added += 1
            continue
        remaining.remove(match)
        changed_rows.append(match)
        original = proposed[match]
        changed_fields.update(
            field
            for field in set(original) | set(row)
            if not _same(original.get(field), row.get(field))
        )
    total = len(proposed)
    parts = []
    if changed_rows:
        fields = ", ".join(f"`{field}`" for field in sorted(changed_fields))
        parts.append(
            f"{fields} in {_rows(changed_rows, total, key)}{_named(proposed, changed_rows)}"
        )
    if remaining:
        parts.append(f"cancelled {_rows(remaining, total, key)}{_named(proposed, remaining)}")
    if added:
        parts.append(f"added {added} `{key}` row{'s' if added != 1 else ''}")
    return parts


def _closest_row(
    proposed: Sequence[Mapping[str, Any]], remaining: list[int], row: Mapping[str, Any]
) -> int | None:
    """Matches an edited row to the unclaimed proposed row sharing the most values."""
    # Cards never add rows, so a row sharing no value takes the first unclaimed one.
    best, best_shared = (remaining[0] if remaining else None), 0
    for index in remaining:
        shared = sum(
            1
            for field, value in proposed[index].items()
            if field in row and _same(value, row[field])
        )
        if shared > best_shared:
            best, best_shared = index, shared
    return best


def _rows(indexes: list[int], total: int, key: str) -> str:
    return f"{len(indexes)} of {total} `{key}` row{'s' if total != 1 else ''}"


def _named(proposed: Sequence[Mapping[str, Any]], indexes: list[int]) -> str:
    """Names rows by the agent's own labels, never by text a person typed on the card."""
    labels = [label for index in sorted(indexes) if (label := _row_label(proposed[index]))]
    if not labels:
        return ""
    shown = labels[:_MAX_NAMED_ROWS]
    more = len(labels) - len(shown)
    return f" ({', '.join(shown)}{f' and {more} more' if more else ''})"


def _row_label(row: Mapping[str, Any]) -> str | None:
    candidates = [row.get(key) for key in _ROW_LABEL_KEYS]
    candidates.extend(value.get("label") for value in row.values() if isinstance(value, Mapping))
    label = next((value for value in candidates if isinstance(value, str) and value.strip()), None)
    if label is None:
        return None
    label = " ".join(label.replace("`", "'").split())
    return label if len(label) <= _MAX_LABEL_CHARS else f"{label[: _MAX_LABEL_CHARS - 1]}…"


def _is_row_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(row, Mapping) for row in value)


def _same(proposed: Any, approved: Any) -> bool:
    if isinstance(proposed, Mapping) and isinstance(approved, Mapping):
        keys = set(proposed) | set(approved)
        if "entity_kind" in proposed and "entity_kind" in approved:
            same_target = _same_identity(proposed, approved)
            if same_target is not None:
                return same_target
            # The server adds to a reference, such as a Page's picture, but never drops its identity.
            keys = set(proposed) - _REFERENCE_DISPLAY_KEYS
        return all(_same(proposed.get(key), approved.get(key)) for key in keys)
    if isinstance(proposed, list | tuple) and isinstance(approved, list | tuple):
        return len(proposed) == len(approved) and all(map(_same, proposed, approved))
    return proposed == approved


def _same_identity(proposed: Mapping[str, Any], approved: Mapping[str, Any]) -> bool | None:
    """Compares two references by identity, or returns None when either can't be read as one."""
    kind = proposed["entity_kind"]
    resolver = get_entity_resolver(kind) if isinstance(kind, str) else None
    if resolver is None or approved["entity_kind"] != kind:
        return None
    adapter = resolver.reference_adapter()
    try:
        first, second = (adapter.validate_python(dict(item)) for item in (proposed, approved))
    except ValidationError:
        return None
    return first.identity() == second.identity()
