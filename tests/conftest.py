from pathlib import Path

import pytest

from benchlint.loaders import tau2, tau_v1

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def v1_root() -> Path:
    return FIXTURES / "mini_tau_v1"


@pytest.fixture
def tau2_root() -> Path:
    return FIXTURES / "mini_tau2"


@pytest.fixture
def v1_bench(v1_root):
    return tau_v1.load(v1_root, "shop")


@pytest.fixture
def tau2_bench(tau2_root):
    return tau2.load(tau2_root, "shop")
