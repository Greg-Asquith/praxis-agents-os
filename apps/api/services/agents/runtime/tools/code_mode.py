# apps/api/services/agents/runtime/tools/code_mode.py

"""Runtime-owned `run_code` registration and per-run tool factory."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import replace
from typing import Annotated

from pydantic import StringConstraints
from pydantic_ai import ModelRetry, RunContext, Tool, ToolReturn
from pydantic_ai.toolsets import FunctionToolset

from core.settings import settings
from services.agents.runtime.code_mode.bridge import execute_code_mode_workflow
from services.agents.runtime.code_mode.metadata import RUN_CODE_TOOL_NAME
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EFFECT_SCOPE_INTERNAL,
    TOOL_EGRESS_NONE,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPolicy,
    ToolPresentation,
)
from services.agents.runtime.tools.registry import register_tool_definition

_REASON = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
_GUIDANCE = """Run a short Python script in a sandbox that calls your tools and processes their
results. Only the script's final value returns to you. This is your only way to run code.

Choose between direct calls and a script with these rules:
- Call a tool directly for a single simple lookup whose full result you will read directly (such as
  one small summary, account list, or single-object read), or when you need to inspect a result
  before deciding the next step.
- Use run_code for three or more calls, loops over results, maths, comparisons, or any report or
  query whose rows you will filter, rank, group, total, or compare, even when that is a single
  report call. A report called in a script returns every row the tool fetched and saves no file.
  When a report stopped at a row limit, a `note` beside your result names it.
- Do not wrap a single simple lookup in a script when no filtering, aggregation, or follow-up
  computation is needed.
- Search for a deferred tool before using it, directly or in a script, so you know its arguments.
  Never guess a tool's arguments.

Write the script like this:
- Call a tool as an async function with its tool name, `await`, and the same keyword arguments as
  its JSON schema: `report = await tool_name(argument=value)`. A tool returns the shape its
  return schema describes.
- Leave the answer as the last expression. Return compact, decision-ready values with relevant
  counts and caveats, not raw payloads. For fan-out results, read each entry's `data`; the outer
  `results` length is the number of resources queried, not the number of rows.
- A failed call raises `RuntimeError` and a denied call raises `PermissionError`; catch them to
  report partial failures. A call that needs approval pauses the script until someone decides,
  then resumes where it stopped. Calls run one at a time, even under `asyncio.gather`.
- Work with files through tools; the sandbox has no `open()` and no file access through `os` or
  `pathlib`. `read_table` reads rows from sheets, CSV files, and saved results, and in a script
  one call returns every row that fits, so omit `limit` and follow `next_offset`;
  to filter, total, or join a large table, load it with `load_dataset` and use SQL instead;
  `read_workbook`, `read_presentation`, and `read_word_document` read Office files; the
  `edit_*` and `create_*` document tools change and create them. Total rows in the script, and check each edit's
  `readback` against what you wrote. In a script, `read_file` reads large windows and
  `fetch_url` returns a page's whole text, so parse long pages and sitemaps in the script.
  `check_urls` checks the status and redirects of many URLs per call, and `inspect_page`
  returns a page's facts or a sitemap's entries. Each URL these tools open counts against the
  run's URL budget, even in a script that fails, so fetch each page once, wrap each call in
  `try`, and return what finished. `measure_page_speed` tests up to 50 key pages per call
  against its own run budget; read one page's full report from `report_file` only when needed.
  Send `not_checked` rows again while `budget_remaining` is above 0.
- Datasets hold large tables outside the sandbox and stay for later messages in this
  conversation. `save_dataset(alias=..., data=...)` saves a report result or your own rows, and
  `load_dataset(file_id=...)` loads a CSV, TSV, Excel sheet, or saved JSON report. One
  `query_datasets(sql=...)` call then filters, totals, and joins them by alias. A report result
  over {auto_save_mb} MiB is saved for you: the call returns `dataset: True` with the `alias`,
  `columns`, `sample_rows`, `errors` (accounts that failed), and `metadata` (totals and notes) in
  place of `results` or `rows`, so check for `dataset` before you read a report's rows. Save a long
  report you may be asked about again, and query the datasets you already have, listed in your
  instructions and by `list_datasets`, before you run a slow report again.
- The sandbox supports classes, dataclasses, async code, f-strings, and `match` statements.
  Allowed imports are asyncio, base64, binascii, bisect, collections, copy, csv, dataclasses,
  datetime, decimal, fnmatch, functools, hashlib, itertools, json, math, pathlib (path strings
  only), random, re, sys, time, typing, and unicodedata. Use `decimal.Decimal` for money. There
  is no `io` module, so pass `csv.reader` a list of lines, such as `text.splitlines()`. There is
  no network access except through tools, no environment or filesystem access, and no other
  packages. `datetime.now()` reads UTC time; sleeps return immediately.
- Your scripts share one sandbox until the person's next message. Every variable, helper, and
  import an earlier script defined is still there, whether that script succeeded or failed. To
  filter, narrow, regroup, or re-total data an earlier script fetched, such as a shorter date
  range or one campaign, read its variable in a new script; call a tool again only for data no
  earlier script fetched. When a script fails, continue from the values it assigned. Await every
  call in the script that makes it. There is no `del`; assign `None` to a large value you no
  longer need. Pass `restart=true` for a clean sandbox.
- Each script allows at most {max_calls} tool calls and {timeout} seconds. Keep the final value
  under {result_kb} KB of JSON; printed output is capped at {output_chars} characters.

Loaded tools you can call in a script: {loaded_tool_names}.
Deferred tools you can call in a script after you search for them: {deferred_tool_names}."""


async def _unbound_run_code(
    _ctx: RunContext[RuntimeDeps],
    code: str,
    reason: _REASON | None = None,
    restart: bool = False,
) -> ToolReturn:
    raise RuntimeError("run_code must be built with the run's code-eligible tools")


RUN_CODE_DEFINITION = RuntimeToolDefinition(
    name=RUN_CODE_TOOL_NAME,
    defer_loading=False,
    function=_unbound_run_code,
    description="Run a short sandboxed Python script that calls your tools and does the maths.",
    provider="core",
    label="Run Code",
    effect=TOOL_EFFECT_READ,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    egress=TOOL_EGRESS_NONE,
    code_eligible=False,
    takes_ctx=True,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    supports_approval=True,
    max_retries=1,
    configurable=False,
    auto_mount=False,
    presentation=ToolPresentation(
        icon="workflow",
        running_label="Running Script…",
        completed_label="Ran Script",
        failed_label="Couldn't Run Script",
        arg_fields=(
            ToolFieldPresentation(key="code", label="Script", format="multiline"),
            ToolFieldPresentation(key="reason", label="Reason", secondary=True),
        ),
    ),
)

register_tool_definition(RUN_CODE_DEFINITION)


def build_run_code_tool(
    entries: Sequence[tuple[RuntimeToolDefinition, ToolPolicy]],
    *,
    unselected_tool_names: Collection[str] = (),
) -> Tool[RuntimeDeps]:
    """Close the run's mounted code-eligible tools over one `run_code` tool.

    Scripts can call a tool in `unselected_tool_names` once its account is selected, so the
    description leaves it out.
    """
    ordered = sorted(entries, key=lambda entry: entry[0].name)
    # Nested calls resolve here, so a script can call a deferred tool the model has not loaded.
    workflow_toolset = FunctionToolset(
        tools=[
            definition.to_pydantic_tool(policy=policy, defer_loading=False)
            for definition, policy in ordered
        ],
        sequential=True,
    )

    async def run_code(
        ctx: RunContext[RuntimeDeps],
        code: str,
        reason: _REASON | None = None,
        restart: bool = False,
    ) -> ToolReturn:
        if ctx.tool_call_id is None:
            raise ModelRetry("The run_code call is missing its runtime identity.")
        # A failed script raises ToolFailedError; run usage limits bound rewrites, not retries.
        return await execute_code_mode_workflow(
            ctx=ctx,
            wrapped_toolset=workflow_toolset,
            outer_tool_call_id=ctx.tool_call_id,
            code=code,
            reason=reason,
            restart=restart,
        )

    definition = replace(
        RUN_CODE_DEFINITION,
        function=run_code,
        description=render_run_code_description(
            [
                definition
                for definition, _policy in ordered
                if definition.name not in unselected_tool_names
            ]
        ),
    )
    return definition.to_pydantic_tool()


def render_run_code_description(definitions: Sequence[RuntimeToolDefinition]) -> str:
    """Render the choice rules, sandbox limits, and callable tool names."""
    return _GUIDANCE.format(
        max_calls=settings.AGENT_CODE_MODE_MAX_NESTED_CALLS,
        timeout=f"{settings.AGENT_CODE_MODE_TIMEOUT_SECONDS:g}",
        result_kb=settings.AGENT_CODE_MODE_RESULT_MAX_BYTES // 1024,
        auto_save_mb=f"{settings.AGENT_DATASET_AUTO_SAVE_BYTES / (1024 * 1024):g}",
        output_chars=f"{settings.AGENT_CODE_MODE_OUTPUT_MAX_CHARS:,}",
        loaded_tool_names=_names(definitions, deferred=False),
        deferred_tool_names=_names(definitions, deferred=True),
    )


def _names(definitions: Sequence[RuntimeToolDefinition], *, deferred: bool) -> str:
    names = [definition.name for definition in definitions if definition.defer_loading is deferred]
    return ", ".join(names) or "none"
