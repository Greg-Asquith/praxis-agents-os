#!/usr/bin/env python3
# deploy/gcp/helpers.py
"""Small, dependency-free helpers used by the GCP deployment scripts."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

AUDIT_SERVICES = (
    "secretmanager.googleapis.com",
    "storage.googleapis.com",
    "cloudsql.googleapis.com",
)
AUDIT_LOG_TYPES = ("ADMIN_READ", "DATA_READ", "DATA_WRITE")
PRIVILEGED_ROLES = ("roles/owner", "roles/editor")
GCS_BROWSER_CORS_METHODS = ("GET", "HEAD", "PUT")
GCS_BROWSER_CORS_RESPONSE_HEADERS = (
    "Content-Length",
    "Content-Type",
    "ETag",
    "x-goog-generation",
    "x-goog-if-generation-match",
)
GCS_BROWSER_CORS_MAX_AGE_SECONDS = 3600
MEDIA_STAGING_PREFIX = "platform/media-staging/"
MICROSOFT_GRAPH_ENV_DEFAULTS = {
    "MICROSOFT_GRAPH_TENANT": "",
    "MICROSOFT_GRAPH_REQUESTS_PER_SECOND": "4.0",
    "OUTLOOK_MAIL_OAUTH_CLIENT_ID": "",
    "OUTLOOK_MAIL_OAUTH_TENANT": "",
    "OUTLOOK_MAIL_OAUTH_CREDENTIAL": "client_secret",
    "OUTLOOK_CALENDAR_OAUTH_CLIENT_ID": "",
    "OUTLOOK_CALENDAR_OAUTH_TENANT": "",
    "OUTLOOK_CALENDAR_OAUTH_CREDENTIAL": "client_secret",
    "OUTLOOK_CALENDAR_MAX_RANGE_DAYS": "62",
    "SHAREPOINT_OAUTH_CLIENT_ID": "",
    "SHAREPOINT_OAUTH_TENANT": "",
    "SHAREPOINT_OAUTH_CREDENTIAL": "client_secret",
    "SHAREPOINT_DISCOVERY_MAX_SITES": "50",
    "MICROSOFT_TEAMS_OAUTH_CLIENT_ID": "",
    "MICROSOFT_TEAMS_OAUTH_TENANT": "",
    "MICROSOFT_TEAMS_OAUTH_CREDENTIAL": "client_secret",
    "MICROSOFT_TEAMS_MAX_RANGE_DAYS": "31",
}


_LOGICAL_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9_/-]{1,255}$")
_TEMPLATE_VARIABLE_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def cloud_secret_id(name: str) -> str:
    """Mirror apps/api/services/secrets/utils.py::cloud_secret_id."""
    if not _LOGICAL_NAME_PATTERN.fullmatch(name) or name.startswith("/") or "//" in name:
        raise ValueError("invalid logical secret name")
    return f"praxis-{hashlib.sha256(name.encode('utf-8')).hexdigest()}"


def add_data_access_audit_configs(policy: dict[str, Any]) -> dict[str, Any]:
    """Merge the required Data Access audit types without touching bindings."""
    configs = list(policy.get("auditConfigs") or [])
    by_service = {config.get("service"): config for config in configs}
    for service in AUDIT_SERVICES:
        config = by_service.get(service)
        if config is None:
            config = {"service": service, "auditLogConfigs": []}
            configs.append(config)
            by_service[service] = config
        log_configs = list(config.get("auditLogConfigs") or [])
        existing = {entry.get("logType") for entry in log_configs}
        for log_type in AUDIT_LOG_TYPES:
            if log_type not in existing:
                log_configs.append({"logType": log_type})
        config["auditLogConfigs"] = log_configs
    policy["auditConfigs"] = configs
    return policy


def privileged_members(policy: dict[str, Any], members: list[str]) -> list[str]:
    """Return the given members that hold a project Owner or Editor binding."""
    held: set[str] = set()
    for binding in policy.get("bindings") or []:
        if binding.get("role") in PRIVILEGED_ROLES:
            held.update(binding.get("members") or [])
    return [member for member in members if member in held]


def gcs_browser_cors_config(origins_csv: str) -> list[dict[str, object]]:
    """Build the explicit-origin CORS policy used by browser signed URLs."""
    origins = list(
        dict.fromkeys(
            origin.strip() for origin in origins_csv.split(",") if origin.strip()
        )
    )
    if not origins:
        raise ValueError("at least one GCS browser CORS origin is required")
    for origin in origins:
        parsed = urlsplit(origin)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            raise ValueError(f"invalid GCS browser CORS origin: {origin!r}")
    normalized_origins = list(dict.fromkeys(origin.rstrip("/") for origin in origins))
    return [
        {
            "origin": normalized_origins,
            "method": list(GCS_BROWSER_CORS_METHODS),
            "responseHeader": list(GCS_BROWSER_CORS_RESPONSE_HEADERS),
            "maxAgeSeconds": GCS_BROWSER_CORS_MAX_AGE_SECONDS,
        }
    ]


def media_staging_lifecycle_config(bucket: dict[str, Any]) -> dict[str, Any]:
    """Add the one-day media staging expiry while keeping every other lifecycle rule.

    The bucket is versioned, so a second rule removes the noncurrent versions the
    first rule leaves behind.
    """
    existing = (bucket.get("lifecycle_config") or {}).get("rule") or []
    kept = [
        rule
        for rule in existing
        if (rule.get("condition") or {}).get("matchesPrefix") != [MEDIA_STAGING_PREFIX]
    ]
    delete = {"type": "Delete"}
    prefix = [MEDIA_STAGING_PREFIX]
    kept.append(
        {"action": delete, "condition": {"age": 1, "isLive": True, "matchesPrefix": prefix}}
    )
    kept.append(
        {
            "action": delete,
            "condition": {"daysSinceNoncurrentTime": 1, "isLive": False, "matchesPrefix": prefix},
        }
    )
    return {"rule": kept}


def render_template(template: str, values: dict[str, str], allowed: list[str]) -> str:
    """Substitute only allowlisted ${VAR} references; every allowed value is required."""
    missing = [name for name in allowed if not values.get(name)]
    if missing:
        raise ValueError(f"template variables unset or empty: {', '.join(missing)}")
    allowed_set = set(allowed)

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        return values[name] if name in allowed_set else match.group(0)

    return _TEMPLATE_VARIABLE_PATTERN.sub(replace, template)


def microsoft_graph_env_yaml(values: dict[str, str], indent: str) -> str:
    """Renders Microsoft Graph settings while leaving bound values to Secret Manager."""
    bound_names = {
        binding.split("=", 1)[0]
        for binding in values.get("RUNTIME_SECRET_BINDINGS", "").split(",")
    }
    lines = []
    for name, default in MICROSOFT_GRAPH_ENV_DEFAULTS.items():
        if name in bound_names:
            continue
        value = values.get(name, default)
        lines.extend((f"{indent}- name: {name}", f"{indent}  value: {json.dumps(value)}"))
    return "\n".join(lines) or f"{indent}# Microsoft Graph settings use runtime secret bindings."


def api_key_limited_to(key: dict[str, Any], service: str) -> bool:
    """Whether the API key's only API target is the given service."""
    targets = (key.get("restrictions") or {}).get("apiTargets") or []
    return [target.get("service") for target in targets if isinstance(target, dict)] == [service]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)

    secret_id_parser = subparsers.add_parser("secret-id")
    secret_id_parser.add_argument("logical_name")

    audit_parser = subparsers.add_parser("audit-policy")
    audit_parser.add_argument("input", type=Path)
    audit_parser.add_argument("output", type=Path)

    privileged_parser = subparsers.add_parser("privileged-members")
    privileged_parser.add_argument("input", type=Path)
    privileged_parser.add_argument("members", nargs="+")

    cors_parser = subparsers.add_parser("storage-cors")
    cors_parser.add_argument("origins")
    cors_parser.add_argument("output", type=Path)

    lifecycle_parser = subparsers.add_parser("storage-lifecycle")
    lifecycle_parser.add_argument("bucket_json", type=Path)
    lifecycle_parser.add_argument("output", type=Path)

    render_parser = subparsers.add_parser("render-template")
    render_parser.add_argument("input", type=Path)
    render_parser.add_argument("output", type=Path)
    render_parser.add_argument("allowlist", help="space-separated ${VAR} references")
    subparsers.add_parser("partner-locations")
    vertex_models_parser = subparsers.add_parser("vertex-models")
    vertex_models_parser.add_argument("list_variable")
    vertex_models_parser.add_argument("switch_variable")
    microsoft_env_parser = subparsers.add_parser("microsoft-graph-env")
    microsoft_env_parser.add_argument("indent")
    key_parser = subparsers.add_parser("api-key-limited-to", help="reads the key's JSON on stdin")
    key_parser.add_argument("service")
    return parser


def partner_locations_yaml() -> str:
    """Validate override JSON and encode it as a YAML string scalar."""
    if "VERTEX_PARTNER_LOCATION" in os.environ:
        raise ValueError(
            "VERTEX_PARTNER_LOCATION was removed. Remove it for model defaults "
            "or migrate to VERTEX_PARTNER_MODEL_LOCATIONS."
        )
    try:
        locations = json.loads(os.environ.get("VERTEX_PARTNER_MODEL_LOCATIONS", "{}"))
    except json.JSONDecodeError as exc:
        raise ValueError("VERTEX_PARTNER_MODEL_LOCATIONS must contain valid JSON") from exc
    if not isinstance(locations, dict) or any(
        not isinstance(key, str) or not key.strip()
        or not isinstance(value, str) or not value.strip()
        for key, value in locations.items()
    ):
        raise ValueError("VERTEX_PARTNER_MODEL_LOCATIONS must be a JSON object of strings")
    return json.dumps(json.dumps(locations, separators=(",", ":")))


def vertex_models_yaml(list_variable: str, switch_variable: str) -> str:
    """Validate a Vertex model list and encode it as a YAML string scalar."""
    try:
        models = json.loads(os.environ.get(list_variable, "[]"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{list_variable} must contain valid JSON") from exc
    if not isinstance(models, list) or any(
        not isinstance(model, str) or not model.strip() for model in models
    ):
        raise ValueError(f"{list_variable} must be a JSON array of model IDs")
    if os.environ.get(switch_variable) == "true" and not models:
        raise ValueError(f"{switch_variable}=true requires {list_variable}")
    return json.dumps(json.dumps(models, separators=(",", ":")))


def main() -> None:
    args = _build_parser().parse_args()
    if args.command == "microsoft-graph-env":
        print(microsoft_graph_env_yaml(dict(os.environ), args.indent))
        return
    if args.command == "partner-locations":
        try:
            print(partner_locations_yaml())
        except ValueError as exc:
            raise SystemExit(f"error: {exc}") from exc
        return
    if args.command == "vertex-models":
        try:
            print(vertex_models_yaml(args.list_variable, args.switch_variable))
        except ValueError as exc:
            raise SystemExit(f"error: {exc}") from exc
        return

    if args.command == "api-key-limited-to":
        if not api_key_limited_to(json.load(sys.stdin), args.service):
            raise SystemExit(1)
        return

    if args.command == "secret-id":
        # This is a one-way SHA-256 resource identifier, not secret material.
        print(cloud_secret_id(args.logical_name))  # lgtm[py/clear-text-logging-sensitive-data]
        return

    if args.command == "render-template":
        allowed = _TEMPLATE_VARIABLE_PATTERN.findall(args.allowlist)
        template = args.input.read_text(encoding="utf-8")
        try:
            rendered = render_template(template, dict(os.environ), allowed)
        except ValueError as exc:
            raise SystemExit(f"error: {exc}") from exc
        args.output.write_text(rendered, encoding="utf-8")
        return

    if args.command == "storage-lifecycle":
        bucket = json.loads(args.bucket_json.read_text(encoding="utf-8") or "{}")
        config = media_staging_lifecycle_config(bucket)
        args.output.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
        return

    if args.command == "storage-cors":
        try:
            config = gcs_browser_cors_config(args.origins)
        except ValueError as exc:
            raise SystemExit(f"error: {exc}") from exc
        args.output.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
        return

    policy = json.loads(args.input.read_text(encoding="utf-8"))
    if args.command == "privileged-members":
        offenders = privileged_members(policy, args.members)
        for member in offenders:
            print(member)
        if offenders:
            raise SystemExit(1)
        return

    original_audit_configs = copy.deepcopy(policy.get("auditConfigs") or [])
    rendered = add_data_access_audit_configs(policy)
    args.output.write_text(json.dumps(rendered, indent=2) + "\n", encoding="utf-8")
    print("changed" if rendered.get("auditConfigs") != original_audit_configs else "unchanged")


if __name__ == "__main__":
    main()
