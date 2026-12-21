# apps/api/utils/worker_frames.py

"""Framed protocol between a worker pool and its worker processes.

A frame is a length prefix, a JSON header, and raw bytes, so the parent never
unpickles data from a process that parsed an untrusted file. A worker process
imports this module, so it uses the standard library only.
"""

import json
import math
import resource
import struct
import sys
from typing import Any, BinaryIO

FRAME_PREFIX = struct.Struct(">IQ")
MEMORY_EXIT_CODE = 70


def read_frame(stream: BinaryIO) -> tuple[dict[str, Any], bytes] | None:
    """Reads one frame, or returns None at end of input."""
    prefix = stream.read(FRAME_PREFIX.size)
    if len(prefix) < FRAME_PREFIX.size:
        return None
    header_size, payload_size = FRAME_PREFIX.unpack(prefix)
    header = json.loads(stream.read(header_size))
    return header, stream.read(payload_size)


def write_frame(stream: BinaryIO, header: dict[str, Any], payload: bytes = b"") -> None:
    encoded = json.dumps(header).encode()
    stream.write(FRAME_PREFIX.pack(len(encoded), len(payload)) + encoded)
    stream.write(payload)
    stream.flush()


def set_cpu_budget(cpu_seconds: int) -> None:
    """Allows the process `cpu_seconds` more CPU time before the kernel stops it."""
    usage = resource.getrusage(resource.RUSAGE_SELF)
    used = math.ceil(usage.ru_utime + usage.ru_stime)
    _, hard = resource.getrlimit(resource.RLIMIT_CPU)
    resource.setrlimit(resource.RLIMIT_CPU, (used + cpu_seconds, hard))


def set_address_space_limit(memory_bytes: int) -> None:
    """Fails allocations once the process holds `memory_bytes` of address space."""
    try:
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
    except (ValueError, OSError):
        # macOS doesn't support RLIMIT_AS; the pool's timeout still applies locally.
        if sys.platform != "darwin":
            raise
