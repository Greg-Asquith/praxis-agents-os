# apps/compute/compute/child.py

"""The isolated child: runs one request through the API's own worker code.

The driver starts it with the path of a request file and no standard input. It writes
the worker's response header and bytes to the paths the request names.
"""

import json
import os
import sys
from pathlib import Path

# The driver's child environment holds neither, and both apply when a library loads.
os.environ["OPENPYXL_DEFUSEDXML"] = "True"
os.environ["PYDANTIC_DISABLE_PLUGINS"] = "__all__"
# The image copies the worker files here, apart from the driver's own code.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))


def main() -> None:
    request = json.loads(Path(sys.argv[1]).read_text())
    payload = [Path(path) for path in request["payload_paths"]]
    if not request["read_in_place"]:
        payload = b"".join(path.read_bytes() for path in payload)
    header, data = _handle(request["worker"], request["config"], request["header"], payload)
    Path(request["result_path"]).write_text(json.dumps(header))
    Path(request["data_path"]).write_bytes(data)


def _handle(
    worker: str, config: dict, header: dict, payload: bytes | list[Path]
) -> tuple[dict, bytes]:
    # Each branch loads only the libraries its worker needs.
    if worker == "dataset":
        from services.datasets.worker_process import handle as handle_dataset

        return handle_dataset(config, header, payload)
    from services.documents.handlers import HANDLERS
    from services.documents.packages import require_safe_parsers
    from services.documents.precheck import PackageLimits
    from services.documents.worker_process import handle as handle_document

    require_safe_parsers()
    return handle_document(HANDLERS, PackageLimits(**config["limits"]), header, payload)


if __name__ == "__main__":
    main()
