"""Pytest configuration and shared fixtures."""

import pytest
import numpy as np
import torch


@pytest.fixture(scope="session")
def device():
    return torch.device("cpu")


@pytest.fixture(scope="session")
def seed():
    """Ensure reproducibility for all tests."""
    torch.manual_seed(42)
    np.random.seed(42)
    return 42
