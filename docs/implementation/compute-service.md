<!-- docs/implementation/compute-service.md -->

# Compute service

The compute service runs document and dataset work in an isolated container:
the same worker code that the API's worker pools run (see
[Document tools](document-tools.md) and [Datasets](datasets.md)).

Status: when `COMPUTE_URL` is set, the API and the jobs worker send all document
and dataset work to the service. The GCP deployment always creates the service
and sets `COMPUTE_URL`; see [GCP deployment](../../deploy/gcp/README.md#compute-service).
Without `COMPUTE_URL`, as in local development by default, the work runs in
their own worker pools.

## Layout

`apps/compute/` is a peer of `apps/data-science/` on the shared isolation
driver. See [Video tools](video-tools.md#media-renderer) for the driver.

| Path | Role |
| --- | --- |
| `compute/__main__.py` | Starts the driver with a 16 MiB request cap and the start-up check |
| `compute/operations.py` | The operations: checks a request, runs the child, and checks what it wrote. Standard library only |
| `compute/child.py` | The isolated child: calls the API's worker code |
| `compute/worker_config.py` | Worker limits, read from the environment |
| `compute/self_check.py` | The start-up check |

## Image

The image has no parsers or dependency list of its own. Its build uses two
named contexts, `driver` (`apps/isolation-driver`) and `api` (`apps/api`):

- **Worker code.** The Dockerfile copies the Python files that the worker
  processes import to `/app/api`, and no others. The driver process doesn't
  have that directory on its path. When you add an import to a worker module,
  `tests/contract/test_compute_image_files.py` in the API fails until you add
  the file to the Dockerfile.
- **Dependencies.** The build installs the `isolated-workers` group from
  `apps/api/uv.lock`, so the service and the API always run the same versions,
  and the API's dependency audit covers both. When a worker module imports a
  new package, add it to that group in `apps/api/pyproject.toml`.
- **Start-up time.** The build compiles bytecode for the standard library, the
  packages, and the code, because every request starts a Python process.

The code belongs to root, and the service runs as user 1001.

## Operations

Each worker operation has one service operation with the same name after a
prefix, such as `document.read` or `dataset.query`. A request looks like this:

```json
{
  "operation": "dataset.query",
  "timeout_seconds": 30,
  "inputs": [{"url": "SIGNED_URL", "headers": {}, "size_bytes": 1024}],
  "outputs": [],
  "arguments": {
    "args": {
      "sql": "SELECT count(*) AS n FROM report",
      "params": null,
      "datasets": [{"alias": "report", "size": 1024}],
      "max_rows": 100,
      "max_bytes": 65536
    },
    "data": null
  }
}
```

Replace `SIGNED_URL` with a signed download URL under one of the allowed
prefixes.

- `args` is what the worker operation takes. The worker code checks it.
  `document.page_facts` takes several pages in one call: `args.sizes` gives
  the length of each.
- `format` is required for `document.*` and refused for `dataset.*`.
- `data` holds the request's bytes as base64. Set it to `null` to send them as
  signed inputs instead. One request can't mix the two.
- Signed inputs are joined in order: the document and then its images for
  `document.edit`, one Parquet file per dataset for `dataset.query`, and one
  file for every other operation. A request takes at most 100.

The result is `{"value": {...}, "data": "BASE64"}`, where `data` is `null` when
the operation returns no bytes. `document.edit`, `dataset.ingest_rows`, and
`dataset.ingest_file` return a file. They always need one signed upload, and
`outputs` in the response gives its size and SHA-256. The API sends
`max_size_bytes` with the upload, the size its signed URL accepts, so the
service refuses a larger file instead of trying the upload. For a dataset that
is the conversation's storage limit, and the person is told so.

### Errors

A failed request returns one of these codes, besides the driver's own such as
`invalid_request`, `timeout`, and `transfer_failed`:

| Code | Meaning |
| --- | --- |
| `rejected` | The file was refused, such as one with macros or a password |
| `request` | The arguments don't match the file or data, or the SQL was refused |
| `ocr_required` | The PDF has no text layer |
| `unreadable` | The file couldn't be opened |
| `resource_limit` | The child passed its memory, CPU, or file-size limit |
| `output_too_large` | The JSON result is over 16 MiB, inline bytes are over 20 MiB, or the file is larger than its upload accepts |
| `failed` | Anything else |

`rejected` and `request` carry the worker's message, up to 500 characters. It
can quote the file or the data, so treat it as untrusted.

## API client

`run_compute_operation` (`apps/api/services/compute/`) runs one operation.
Callers don't use it directly. They go through a runner, which picks the
service or the pool and turns service errors into the pool's errors:
`services/documents/runner.py` or `services/datasets/runner.py`.

The caller authorises the workspace's stored objects first, and the client
refuses to sign an object from another workspace. A caller without a
workspace can name only platform objects.

- **Bytes in memory** travel in the request, up to 8 MiB. Larger bytes, such
  as a SharePoint file, go through an object under `platform/media-staging/`,
  which the client deletes after the call.
- **Stored objects** always travel by signed download URL, so the API doesn't
  read them. The images of an edit then go through staging too, because one
  request can't mix the two.
- **The output file** goes to a new object by a signed upload URL that can't
  replace an object. The client reads the stored object's size instead of
  trusting the response, and deletes the object if the call fails. An edited
  document goes to staging: the runner reads it back, deletes it, and saves it
  as a File revision.

The client waits twice the operation's timeout, because an instance might have
to start first. The signed URLs last 60 seconds longer than that. A `429` means
that every instance is in use and nothing ran, so the client tries again after a
random wait that grows from about 0.5 to 4 seconds. It stops when the time left is
shorter than the operation's timeout. That, or no answer in time, is `busy`. A
failed connection is `unavailable`.

The API reads these settings:

| Setting | Default | Purpose |
| --- | --- | --- |
| `COMPUTE_URL` | unset | Service base URL. Needs `gcs` or `local_fs` storage, because the other providers can't sign the upload |
| `COMPUTE_AUTH` | `google_id_token` | `google_id_token` for Cloud Run IAM, `shared_secret` for a private network, or `none` (local only) |
| `COMPUTE_SHARED_SECRET` | empty | At least 32 characters with `shared_secret`. The service holds the same value as `RENDERER_SHARED_SECRET` |

To run the service locally, see
[Local development](local-development.md#compute-service).

## Isolation

Every request runs in a fresh child under the driver's seccomp filter and
limits, with no network, and the driver deletes its directory afterwards. The
driver downloads and uploads; the child sees only files. A `dataset.query`
child reads the downloaded Parquet files in place.

A child that parsed a hostile file might control what it writes, so the driver
reads results as untrusted input. It refuses links, named pipes, and files over
the limit, and accepts only the error codes in the table.

Before the service listens, it reads a small workbook and queries a small
Parquet file, each in a child through the real operations. If either fails, it
exits.

## Settings

The driver needs `RENDERER_ALLOWED_URL_PREFIXES`. On GCP, that is the
deployment's workspace buckets and its platform-private bucket. Set these too,
because the driver's defaults are for larger services:

| Setting | GCP and Compose | Limit |
| --- | --- | --- |
| `RENDERER_CHILD_MEMORY_BYTES` | 1.25 GiB | Address space of a dataset child |
| `RENDERER_MAX_OUTPUT_BYTES` | 384 MiB | Largest file a child writes, including temporary files |
| `RENDERER_MAX_INPUT_BYTES` | 256 MiB | Downloads for one request. On GCP, it rises with `AGENT_DATASET_MAX_CONVERSATION_BYTES` |

These fit an instance with 2 GiB of memory, where `/tmp` counts as memory too. A
104 MiB JSON load used almost all of the child's memory in a local test. CSV and
workbook loads first write their rows as JSON that repeats the column names, so
a wide 34 MiB CSV became about 283 MiB. A load that passes either limit returns
`resource_limit`.

The worker limits use the API's setting names and defaults:

| Setting | Default | Limit |
| --- | --- | --- |
| `DOCUMENT_TOOLS_WORKER_MEMORY_BYTES` | 768 MiB | Address space of a document child. A dataset child gets `RENDERER_CHILD_MEMORY_BYTES` |
| `DOCUMENT_TOOLS_MAX_ZIP_ENTRIES` | 5,000 | Parts in one Office file |
| `DOCUMENT_TOOLS_MAX_UNCOMPRESSED_BYTES` | 200 MiB | Uncompressed size of one Office file |
| `DOCUMENT_TOOLS_MAX_COMPRESSION_RATIO` | 100 | Compression ratio of one large part |
| `AGENT_DATASET_MEMORY_MAX_MB` | 256 | DuckDB's memory limit, in MiB |
| `AGENT_DATASET_THREADS` | 2 | DuckDB threads |

A request can't change any of them.

## Verification

`make compute-check` builds the `test` image target and runs it on Linux in
Docker. It checks that:

- every worker operation is offered, and a read returns what the worker code
  returns
- an edit and a query over 12 datasets work through signed URLs, and a URL
  outside the allowed prefix is refused
- refusals keep their code and message, and work past its time or memory limit
  fails without affecting the next request
- start-up fails when a worker can't run
- the driver refuses links, pipes, and oversized files from a child

On an Apple silicon Mac, run it for arm64 only. The driver's filter can't run
under Rosetta, so CI covers x86-64.
