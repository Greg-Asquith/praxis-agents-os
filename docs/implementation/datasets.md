<!-- docs/implementation/datasets.md -->

# Datasets

A dataset is a table that belongs to one conversation and is queried in SQL.
It is for rows that are too large for a Code Mode script to carry, such as a
50,000-row ad report or an uploaded CSV file. Datasets stay out of the script
sandbox, model context, and workspace **Files**. For the sandbox limits that
make them necessary, see [Code Mode design](../architecture/code-mode.md).

This reference covers storage and the DuckDB worker. The agent tools that
create and query datasets are pending.

## Storage and limits

Each dataset is one Parquet object in the workspace's private bucket at
`workspaces/{workspace_id}/conversations/{conversation_id}/datasets/{dataset_id}.parquet`,
with a row in `conversation_datasets`. The table has forced workspace
row-level security. Datasets never appear in **Files**.

| Setting | Default | Limit |
| --- | --- | --- |
| `AGENT_DATASET_MAX_PER_CONVERSATION` | 25 | Datasets in one conversation |
| `AGENT_DATASET_MAX_CONVERSATION_BYTES` | 250 MiB | Parquet bytes in one conversation |
| `AGENT_DATASET_TTL_DAYS` | 7 | Days before a dataset expires |
| `AGENT_DATASET_QUERY_MAX_ROWS` | 5,000 | Rows one query returns |
| `AGENT_DATASET_QUERY_MAX_BYTES` | 2 MiB | JSON bytes one query returns |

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

## Worker processes

DuckDB runs only in dataset worker processes (`services/datasets/worker.py`
and `worker_process.py`). The API and the jobs worker each keep up to
`AGENT_DATASET_POOL_SIZE` of them. The pool is the same `WorkerPool`
(`utils/worker_pool.py`) the [document tools](document-tools.md) use: a
minimal environment with no settings, secrets, or database access,
length-prefixed frames, a CPU budget per call, and a kill when a call passes
`AGENT_DATASET_TIMEOUT_SECONDS`.

The parent reads the Parquet objects and sends their bytes, so a worker has no
storage access. For each query the worker:

1. Opens a new in-memory DuckDB connection with `memory_limit` set to
   `AGENT_DATASET_MEMORY_MAX_MB`, `AGENT_DATASET_THREADS` threads, no
   temporary directory, and extension install and load turned off.
2. Refuses SQL that isn't one `SELECT`, `WITH`, `DESCRIBE`, or `SUMMARIZE`
   statement.
3. Writes the datasets the SQL mentions to a temporary directory and sets
   `allowed_paths` to those files.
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
also has a 2 GiB address-space limit. A call that passes either limit fails,
and the next call works. That limit is larger than the memory of a small API
instance, so it stops one call from growing without bound but doesn't reserve
room for it.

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
always records that File. A query returns the sources of every dataset its SQL
mentions, so the caller can treat the result as untrusted.

## Module layout

```
apps/api/
  core/settings/datasets.py            # AGENT_DATASET_* settings
  models/conversation_dataset.py       # conversation_datasets model
  services/datasets/
    rows.py                            # row lists from tool results (pure; the worker imports it)
    worker.py, worker_process.py       # DuckDB worker pool and its process
    create_dataset.py                  # row records to a dataset
    ingest_dataset_file.py             # File bytes to a dataset
    save_parquet_dataset.py            # limits, alias replacement, and storage
    list_datasets.py                   # a conversation's unexpired datasets
    query_datasets.py                  # conversation-scoped SQL
    sweep_expired_datasets.py          # deletion
```
