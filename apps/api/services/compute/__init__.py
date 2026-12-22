# apps/api/services/compute/__init__.py

"""Calls to the isolated compute service."""

from services.compute.run_compute_operation import run_compute_operation

__all__ = ["run_compute_operation"]
