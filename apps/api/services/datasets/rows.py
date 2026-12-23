# apps/api/services/datasets/rows.py

"""Row records for a dataset, taken from a tool result or a JSON file.

The dataset worker imports this module, so it must not import application
settings, models, or storage.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from core.exceptions.general import AppValidationError
from services.documents.tables import (
    is_account_fan_out,
    is_untrusted_node,
    list_at,
    result_list_names,
    result_list_paths,
)

TAINT_SOURCE_LIMIT = 32
_FAN_OUT_PREFIX = "results.*.data."
MAX_SAMPLE_ROWS = 5
_MAX_SAMPLE_BYTES = 8 * 1024
_MAX_METADATA_BYTES = 64 * 1024
_MAX_METADATA_LIST_ITEMS = 50
_MAX_LISTED_NAMES = 20


@dataclass(frozen=True)
class ExtractedDataset:
    """The rows of a value, with the accounts that failed and where untrusted text came from."""

    rows: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    metadata: dict[str, Any]
    taint_sources: list[dict[str, str]]

    @property
    def kept_metadata(self) -> dict[str, Any]:
        """What the dataset keeps beside its rows: the metadata and the accounts that failed."""
        return self.metadata | ({"errors": self.errors} if self.errors else {})


def extract_dataset_rows(
    value: Any, *, list_name: str | None = None, list_path: str | None = None
) -> ExtractedDataset:
    """Returns the row records of a list of records or a structured tool result.

    `list_name` is a dotted path the caller chose. `list_path` is the row list a
    tool declares, which may fan out over accounts. Untrusted-content nodes
    become plain text, and their sources are returned so the dataset stays tainted.
    A fan-out result becomes one table with `_account_id`, `_account_name`, and
    `_currency_code` columns, and accounts without a row list add no rows.
    """
    sources: dict[tuple[str, str], None] = {}
    plain = _unwrap_untrusted(value, sources)
    taint_sources = [
        {"source_kind": kind, "source_ref": ref} for kind, ref in list(sources)[:TAINT_SOURCE_LIMIT]
    ]
    if isinstance(plain, list):
        return ExtractedDataset(_records(plain), [], {}, taint_sources)
    if not isinstance(plain, Mapping):
        raise AppValidationError("Dataset input must be a list of records or a structured result.")
    if list_name is not None:
        items = list_at(plain, list_name)
        if items is None:
            raise AppValidationError(f"The data has no list named {list_name!r}.")
        return ExtractedDataset(_records(items), [], _other_fields(plain, items), taint_sources)
    results = plain.get("results")
    if isinstance(results, list) and is_account_fan_out(results):
        inner_path = list_path.removeprefix(_FAN_OUT_PREFIX) if list_path else None
        rows, errors, metadata = _fan_out_rows(plain, inner_path)
        return ExtractedDataset(rows, errors, metadata, taint_sources)
    items = _row_list(plain, list_path, root=plain)
    if items is None:
        raise AppValidationError("No row list was found in the data.")
    return ExtractedDataset(_records(items), [], _other_fields(plain, items), taint_sources)


def sample_dataset_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Returns the leading rows that fit a small preview."""
    sample: list[dict[str, Any]] = []
    used = 0
    for row in rows[:MAX_SAMPLE_ROWS]:
        used += len(json.dumps(row))
        if used > _MAX_SAMPLE_BYTES:
            break
        sample.append(dict(row))
    return sample


def encode_ndjson_rows(rows: Sequence[Mapping[str, Any]]) -> bytes:
    """Returns the rows as newline-delimited JSON."""
    try:
        return "\n".join(json.dumps(row, allow_nan=False) for row in rows).encode()
    except (TypeError, ValueError):
        raise AppValidationError(
            "Dataset rows can hold only JSON values. Replace NaN and Infinity with None."
        ) from None


def _row_list(
    value: Mapping[str, Any], list_path: str | None, *, root: Mapping[str, Any]
) -> list[Any] | None:
    """Returns the declared list, else `rows`, else the only list the value holds, if any.

    Several lists are refused by their names in `root`, the value a caller's
    `list_name` selects from.
    """
    if list_path and (declared := list_at(value, list_path)) is not None:
        return declared
    if isinstance(value.get("rows"), list):
        return value["rows"]
    paths = result_list_paths(value, None)
    if not paths:
        return None
    if len(paths) == 1:
        return _at_path(value, paths[0])
    names = ", ".join(result_list_names(root)[:_MAX_LISTED_NAMES])
    raise AppValidationError(f"Pass list_name. The lists in this data are: {names}.")


def _fan_out_rows(
    plain: Mapping[str, Any], inner_path: str | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    accounts: list[dict[str, Any]] = []
    # An equal share each, so a long account list can't drop an account's truncation flag.
    account_budget = _MAX_METADATA_BYTES // len(plain["results"])
    for entry in plain["results"]:
        account = {
            "_account_id": str(entry.get("external_id") or ""),
            "_account_name": str(entry.get("display_name") or ""),
        }
        data = entry["data"]
        if entry["status"] != "success" or not isinstance(data, Mapping):
            errors.append(
                {
                    "external_id": account["_account_id"],
                    "display_name": account["_account_name"],
                    "error_code": entry.get("error_code"),
                    "error_message": entry.get("error_message"),
                }
            )
            continue
        currency = data.get("currency_code") or data.get("currency")
        columns = account | {"_currency_code": currency if isinstance(currency, str) else None}
        items = _row_list(data, inner_path, root=plain)
        items = [] if items is None else items
        rows.extend(columns | record for record in _records(items))
        if fields := _other_fields(data, items, budget=account_budget):
            accounts.append(account | fields)
    return rows, errors, {"accounts": accounts} if accounts else {}


def _records(items: Sequence[Any]) -> list[dict[str, Any]]:
    return [dict(item) if isinstance(item, Mapping) else {"value": item} for item in items]


def _other_fields(
    value: Mapping[str, Any], items: list[Any], *, budget: int = _MAX_METADATA_BYTES
) -> dict[str, Any]:
    """Returns what a result holds beside its row list, such as totals and truncation flags.

    The smallest fields are kept first, so a long one can't push out a flag.
    """
    sizes: dict[str, int] = {}
    for key, item in value.items():
        if item is items or (isinstance(item, list) and len(item) > _MAX_METADATA_LIST_ITEMS):
            continue
        sizes[key] = len(json.dumps({key: item}))
    fields: dict[str, Any] = {}
    for key in sorted(sizes, key=sizes.__getitem__):
        if sizes[key] > budget:
            break
        fields[key] = value[key]
        budget -= sizes[key]
    return fields


def _at_path(value: Any, path: tuple[str | int, ...]) -> Any:
    for key in path:
        value = value[key]
    return value


def _unwrap_untrusted(value: Any, sources: dict[tuple[str, str], None]) -> Any:
    if isinstance(value, Mapping):
        if is_untrusted_node(value):
            sources[(value["source_kind"], value["source_ref"])] = None
            return value["content"]
        return {key: _unwrap_untrusted(item, sources) for key, item in value.items()}
    if isinstance(value, list):
        return [_unwrap_untrusted(item, sources) for item in value]
    return value
