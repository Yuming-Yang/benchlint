import json

import pytest

from benchlint.cli import main


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "benchlint" in capsys.readouterr().out


def test_scan_fails_on_error_findings(v1_root, capsys):
    assert main(["scan", str(v1_root), "--seeds", "2"]) == 1
    out = capsys.readouterr().out
    assert "null-pass" in out and "shop" in out


def test_scan_fail_on_never(v1_root):
    assert main(["scan", str(v1_root), "--fail-on", "never", "--seeds", "2"]) == 0


def test_scan_json(v1_root, tmp_path):
    out = tmp_path / "r.json"
    main(["scan", str(v1_root), "--format", "json", "--output", str(out), "--seeds", "2"])
    data = json.loads(out.read_text())
    assert data[0]["benchmark"] == "tau-bench" and data[0]["n_tasks"] == 4
    assert data[0]["counts"]["null-pass"] == 1


def test_scan_markdown(tau2_root, capsys):
    main(["scan", str(tau2_root), "--format", "markdown", "--fail-on", "never", "--seeds", "2"])
    assert "| null |" in capsys.readouterr().out


def test_scan_bad_path(tmp_path, capsys):
    assert main(["scan", str(tmp_path)]) == 2
    assert "not a tau-bench" in capsys.readouterr().err
