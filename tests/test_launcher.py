from pathlib import Path

from qc_platform import launcher


def test_base_dir_is_the_working_directory_when_not_packaged():
    assert launcher.base_dir() == Path.cwd()


def test_selftest_runs_the_whole_dashboard(capsys):
    assert launcher.main(["--selftest"]) == 0
    assert "SELFTEST OK" in capsys.readouterr().out
