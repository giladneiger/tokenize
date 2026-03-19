# tests/conftest.py
"""Shared test fixtures."""

import pytest
from pathlib import Path
from click.testing import CliRunner

from tokenize_cli.db import Database


@pytest.fixture
def cli_runner() -> CliRunner:
    """Click CliRunner for testing CLI commands."""
    return CliRunner(mix_stderr=False)


@pytest.fixture
def db(tmp_path: Path) -> Database:
    """Fresh database in a temp directory."""
    return Database(tmp_path / "tokenize.db")


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """Path for a fresh database."""
    return tmp_path / "tokenize.db"


@pytest.fixture
def sample_suite_path() -> Path:
    """Path to the sample suite fixture."""
    return Path(__file__).parent / "fixtures" / "sample_suite.yaml"
