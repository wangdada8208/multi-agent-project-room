"""Shared configuration for the backend property-based regression suite."""

from __future__ import annotations

from hypothesis import settings


settings.register_profile(
    "mapr-backend-pbt",
    max_examples=25,
    stateful_step_count=20,
    deadline=None,
    derandomize=True,
    print_blob=True,
    database=None,
)
settings.load_profile("mapr-backend-pbt")
