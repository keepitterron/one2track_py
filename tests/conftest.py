"""Pytest configuration for One2Track tests (runs against a real Home Assistant)."""

import sys
from pathlib import Path

import pytest

# Make custom_components importable from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield
