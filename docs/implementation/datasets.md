<!-- docs/implementation/datasets.md -->

# Datasets

A dataset is a table that belongs to one conversation and is queried in SQL.
It is for rows that are too large for a Code Mode script to carry, such as a
50,000-row ad report or an uploaded CSV file. Datasets stay out of the script
sandbox, model context, and workspace **Files**. For the sandbox limits that
make them necessary, see [Code Mode design](../architecture/code-mode.md).

## Agent tools

Four tools in `services/agents/runtime/tools/datasets/` work with datasets.
Every agent has them, and a script can call them inside `run_code`.

| Tool | Use |
| --- | --- |
| `save_dataset(alias, data, list_name?)` | Saves a report result or a script's own rows as a dataset |
| `load_dataset(file_id, alias?, sheet?, range?, header_row?, list_name?)` | Loads a CSV, TSV, `.xlsx` sheet, or saved JSON report File |
| `query_datasets(sql, params?, limit?)` | Runs one read-only SQL query over the conversation's datasets |
| `list_datasets()` | Lists the conversation's datasets that haven't expired |

`save_dataset` and `load_dataset` return the row count, the columns with their
types, up to five sample rows, and `errors`, the accounts of a report that
failed. `load_dataset` also returns `uncalculated_count`: the workbook formulas
with no saved value, which load as empty cells.

`query_datasets` returns at most `limit` rows and sets `truncated` when it left
rows out. A direct call, outside a script, also has to fit
`AGENT_STRUCTURED_RESULT_MAX_CHARS`. A longer result loses its last rows, and
`row_count` and `truncated` describe what is left. A script gets the whole
result.

Later messages can query the same datasets. The **Conversation Datasets**
block of the system prompt lists them, newest first, with their row counts and
first columns, so an agent can answer a follow-up question without running a
slow report again.

A dataset keeps what its report held beside the rows in `metadata_json`: the
totals, the truncation flags, and `errors`, the accounts that failed.
`list_datasets` returns it as `metadata`, and sets `incomplete` when an account
failed or a report stopped at its row limit. The system prompt block marks an
incomplete dataset too, so a later message doesn't present partial totals as
complete.

### Long reports are saved automatically

When a script calls a read tool that declares `preview_list_path` and the
result is larger than `AGENT_DATASET_AUTO_SAVE_BYTES`, dispatch saves the rows
as a dataset. The script gets a description in place of the rows:

| Key | Value |
| --- | --- |
| `dataset` | `True`, so a script can tell a description from a plain result |
| `dataset_id`, `alias`, `row_count` | The dataset and its SQL table name |
| `columns`, `sample_rows` | Column names and types, and up to five rows |
| `errors` | The accounts that failed |
| `metadata` | What the report held beside its rows, such as totals, truncation, and sampling notes |
| `hint` | How to query the dataset |

Totals matter because some, such as users or reach, don't add up across rows
and can't be rebuilt in SQL. `metadata` holds at most 64 KiB, shared equally
between accounts, and keeps the smallest fields first.

Passing that description to `save_dataset` fails with the alias of the dataset
that already holds the report.

The transcript card shows the report's own first rows, and the tool's audit
record carries `result_dataset_id`. A direct call isn't affected: a long result
there is saved as a File. `query_datasets` results are never saved again.

If the save is refused, the script gets the plain result and the API logs a
warning. That covers a conversation at a dataset limit, busy dataset work, a
load that passes its time or memory limit, and rows DuckDB can't store. When the plain result is also over
`AGENT_CODE_MODE_VALUE_MAX_BYTES`, the call fails and says why the result
couldn't be saved. The call also fails when storage or the database fails.

In the conversation, each tool has its own card. The cards call a dataset a
saved table, show failed accounts and formulas without a value before the
rows, and keep the SQL under **Show SQL**. The list of saved tables marks an
incomplete one and says that its totals are partial.

A table larger than `AGENT_DATASET_MAX_CONVERSATION_BYTES` is refused with the
storage limit as the reason, wherever the work runs. The compute service gets
that size with its upload URL and stops before it uploads.

## Storage and limits

Each dataset is one Parquet object in the workspace's private bucket at
`workspaces/{workspace_id}/conversations/{conversation_id}/datasets/{dataset_id}.parquet`,
with a row in `conversation_datasets`. The table has forced workspace
row-level security. Datasets never appear in **Files**.

| Setting | Default | Limit |
| --- | --- | --- |
| `AGENT_DATASET_MAX_PER_CONVERSATION` | 25 (at most 100) | Datasets in one conversation |
| `AGENT_DATASET_MAX_CONVERSATION_BYTES` | 250 MiB | Parquet bytes in one conversation |
| `AGENT_DATASET_TTL_DAYS` | 7 | Days before a dataset expires |
| `AGENT_DATASET_AUTO_SAVE_BYTES` | 1 MiB | JSON bytes of a report before a script gets a dataset |
| `AGENT_DATASET_QUERY_MAX_ROWS` | 5,000 | Rows one query returns |
| `AGENT_DATASET_QUERY_MAX_BYTES` | 2 MiB | JSON bytes one query returns |

`load_dataset` also refuses a File over `DOCUMENT_TOOLS_MAX_SOURCE_BYTES` and
applies the document tools' ZIP package limits to a workbook.

A dataset's alias is its SQL table name, and it is unique in the conversation.
Saving to an alias in use replaces that dataset. The replaced dataset loses
its alias and expires at once, in the same transaction.

Only the `datasets.sweep_expired` job deletes a stored table: it deletes the
object and then the row. It runs every `JOBS_SWEEP_INTERVAL_SECONDS` and takes
datasets that expired, were replaced, or belong to a deleted conversation.
Because nothing else deletes an object, a transaction that rolls back can't
leave a row without its table.

## Column types

DuckDB infers each column's type from every row. Four rules differ from its
defaults, so that a column keeps its name and its values:

- Each key is a column, however many there are and however few rows use it.
- A column that mixes types, such as numbers and `N/A`, is text. Use
  `TRY_CAST` to total its numbers.
- Only `2026-04-03` becomes a date and only `2026-04-03T10:00:00` becomes a
  timestamp. Other forms stay text, because `03-04-2026` doesn't say which
  number is the month.
- A timestamp with an offset stays text, so its time isn't moved to UTC.

A result from several accounts becomes one table. Each row gains
`_account_id`, `_account_name`, and `_currency_code`, and accounts that
failed are returned separately. A result that holds several lists is refused
until the caller names one.

## Where the work runs

`services/datasets/runner.py` runs each load and query in one of two places.
Both run the same worker code (`worker_process.py`):

- **The compute service,** when `COMPUTE_URL` is set. Each call gets its own
  isolated child. The service downloads the File or the Parquet objects and
  uploads the new Parquet object itself, by signed URL, so the API doesn't
  read them. See [Compute service](compute-service.md#api-client).
- **The API's own worker processes,** when it isn't.

The rules for conversations, limits, and untrusted content are the same in
both, because the API applies them. The API measures a new object in storage,
and deletes it if it passes a limit.

`AGENT_DATASET_TIMEOUT_SECONDS` applies in both. `AGENT_DATASET_POOL_SIZE`
applies only to the API's own processes. The service reads
`AGENT_DATASET_MEMORY_MAX_MB` and `AGENT_DATASET_THREADS` from its own
environment.

## Worker processes

Without the service, DuckDB runs only in dataset worker processes
(`services/datasets/worker.py` and `worker_process.py`). The API and the jobs
worker each keep up to `AGENT_DATASET_POOL_SIZE` of them. The pool is the same `WorkerPool`
(`utils/worker_pool.py`) the [document tools](document-tools.md) use: a
minimal environment with no settings, secrets, or database access,
length-prefixed frames, a CPU budget per call, and a kill when a call passes
`AGENT_DATASET_TIMEOUT_SECONDS`.

The parent reads the Parquet objects and sends their bytes, so a worker has no
storage access. For each query the worker, here and in the service:

1. Opens a new in-memory DuckDB connection with `memory_limit` set to
   `AGENT_DATASET_MEMORY_MAX_MB`, `AGENT_DATASET_THREADS` threads, no
   temporary directory, and extension install and load turned off.
2. Refuses SQL that isn't one `SELECT`, `WITH`, `DESCRIBE`, or `SUMMARIZE`
   statement.
3. Writes the datasets the SQL mentions to a temporary directory, unless the
   service has already downloaded them, and sets `allowed_paths` to those files.
4. Sets `enable_external_access = false`, makes each dataset a view over its
   file, and sets `lock_configuration = true`.
5. Runs the SQL and returns JSON rows. `NaN`, `Infinity`, and timestamps with
   a time zone are refused. Columns that share a name, such as the two `id`
   columns of a join, are numbered (`id`, `id_2`).

With external access off, DuckDB refuses every other file and every network
and extension function, and the locked configuration stops SQL changing either
setting.

DuckDB reads the Parquet files as the query runs, so a query's memory follows
the columns and rows it uses and not the size of its datasets. Its memory
limit doesn't count long strings or Python objects, so on Linux each worker
also has an address-space limit: 2 GiB in the API's own processes, and
`RENDERER_CHILD_MEMORY_BYTES` in the compute service. A call that passes either
limit fails, and the next call works. 2 GiB is larger than the memory of a small
API instance, so it stops one call from growing without bound but doesn't
reserve room for it.

The parent holds one copy of each dataset it sends, and sends it in 1 MiB
pieces. Where the temporary directory is memory-backed, as on Cloud Run, the
files count towards the instance's memory for the length of the call. A worker
that is killed leaves its files behind, and the next worker to start deletes
them.

## Workspace and conversation isolation

`query_conversation_datasets` loads only the calling conversation's unexpired
datasets, chosen by matching the words of the SQL against their aliases. The
worker holds no other tables, so SQL that names another conversation's
dataset fails with a list of the datasets the conversation does have. A word
that matches an alias by chance loads that dataset, which costs time and
never widens access.

## Untrusted content

A dataset records where its untrusted rows came from in `taint_sources`, and
it is untrusted when that list isn't empty. A dataset loaded from a File
always records that File. A saved report records the sources its tool framed,
and both it and `save_dataset` add the sources of a script that is already
tainted, because its arguments can carry untrusted text. A query returns the sources of every dataset its SQL
mentions, so the caller can treat the result as untrusted.

The tools apply that to every value a File can supply: its name, column names,
rows, sample rows, the messages in `errors`, and the text of a DuckDB error,
which can quote a cell.

- **In a script,** the values arrive plain, so SQL results are easy to use. The
  tool calls `report_untrusted_sources` (`code_mode/metadata.py`), and the
  bridge taints the script. A failed call reports its sources too, because a
  script can catch the error and read its message.
- **In a direct call,** each list and the File name are framed as an
  `UntrustedNode`, and a failed query returns its message framed.
- **In lists and the system prompt,** an untrusted dataset appears without its
  column names or metadata; `incomplete` is still given. Its alias is shown. An alias can come from the File's name, so
  it is cut to 64 characters of letters, digits, and underscores.

## Module layout

```
apps/api/
  core/settings/datasets.py            # AGENT_DATASET_* settings
  models/conversation_dataset.py       # conversation_datasets model
  services/datasets/
    rows.py                            # row lists from tool results (pure; the worker imports it)
    runner.py                          # the compute service, or the worker pool without one
    worker.py, worker_process.py       # DuckDB worker pool and its process
    create_dataset.py                  # row records to a dataset
    ingest_dataset_file.py             # File bytes to a dataset
    save_tool_result.py                # a long report to a dataset, and its description
    save_parquet_dataset.py            # limits, alias replacement, and the row
    list_datasets.py                   # a conversation's unexpired datasets
    query_datasets.py                  # conversation-scoped SQL
    sweep_expired_datasets.py          # deletion
    utils.py                           # aliases, storage keys, summaries, and taint sources
  services/jobs/handlers/sweep_expired_datasets.py  # the `datasets.sweep_expired` job
  services/agents/runtime/tools/datasets/
    list_datasets.py, load_dataset.py, query_datasets.py, save_dataset.py
    utils.py                           # result shapes, size fitting, and framing
apps/web/src/features/conversations/components/tools/datasets/
  dataset-tool-presenter.tsx           # which calls the cards take
  dataset-tool-result.ts               # result parsing
  dataset-tool-row.tsx                 # the four cards
```
