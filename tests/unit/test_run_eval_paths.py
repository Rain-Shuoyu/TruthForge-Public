import subprocess

from scripts.run_eval import _git_revision


def test_evaluation_uses_repository_root_for_git_revision():
    expected = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

    assert _git_revision() == expected
