"""Review-only path-length control. No product or formal test/assertion changes."""
import pytest


@pytest.fixture
def tmp_path(tmp_path_factory):
    # Same unique directory per test, but avoid adding 30 characters of test
    # name to an already long, explicitly required isolated worktree path.
    return tmp_path_factory.mktemp("t")
