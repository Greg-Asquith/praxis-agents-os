# apps/api/core/settings/datasets.py

"""Settings for conversation datasets and the DuckDB workers that query them."""

from pydantic import Field


class DatasetSettingsMixin:
    AGENT_DATASET_POOL_SIZE: int = Field(
        default=2,
        ge=1,
        description=(
            "Dataset worker processes kept by each API and worker while COMPUTE_URL is unset."
        ),
    )
    AGENT_DATASET_TIMEOUT_SECONDS: float = Field(
        default=30.0, gt=0, description="Longest one dataset load or query may take."
    )
    AGENT_DATASET_MEMORY_MAX_MB: int = Field(
        default=256, ge=32, description="DuckDB memory limit for one dataset worker, in MiB."
    )
    AGENT_DATASET_THREADS: int = Field(
        default=2, ge=1, description="DuckDB threads in one dataset worker."
    )
    AGENT_DATASET_AUTO_SAVE_BYTES: int = Field(
        default=1 * 1024 * 1024,
        ge=1,
        description="A report larger than this that a script reads is saved as a dataset.",
    )
    AGENT_DATASET_QUERY_MAX_ROWS: int = Field(
        default=5_000, ge=1, description="Most rows one dataset query returns."
    )
    AGENT_DATASET_QUERY_MAX_BYTES: int = Field(
        default=2 * 1024 * 1024, ge=1, description="Most JSON bytes one dataset query returns."
    )
    AGENT_DATASET_TTL_DAYS: int = Field(
        default=7, ge=1, description="Days a dataset is kept before it is deleted."
    )
    AGENT_DATASET_MAX_PER_CONVERSATION: int = Field(
        default=25,
        ge=1,
        # One query can name them all, and the compute service takes 100 files a request.
        le=100,
        description="Most datasets one conversation keeps.",
    )
    AGENT_DATASET_MAX_CONVERSATION_BYTES: int = Field(
        default=250 * 1024 * 1024,
        ge=1,
        description="Most Parquet bytes one conversation's datasets use together.",
    )
