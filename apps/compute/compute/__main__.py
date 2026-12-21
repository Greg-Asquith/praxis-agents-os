# apps/compute/compute/__main__.py

"""Starts the compute service."""

from driver.server import serve

from compute.operations import build_operations
from compute.self_check import check_workers
from compute.worker_config import WorkerConfig

# Holds 8 MiB of inline bytes as base64 (10.7 MiB) beside the operation's arguments.
MAX_REQUEST_BYTES = 16 * 1024 * 1024

operations = build_operations(WorkerConfig.from_environment())
serve(
    operations,
    max_request_bytes=MAX_REQUEST_BYTES,
    ready_check=lambda config: check_workers(config, operations),
)
