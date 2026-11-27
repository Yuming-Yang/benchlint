import pytest

from benchlint.cli import main


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "benchlint" in capsys.readouterr().out
