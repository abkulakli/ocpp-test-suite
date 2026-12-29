from click.testing import CliRunner

from ocpp_test_suite.cli import main


def test_version_flag():
    result = CliRunner().invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "ocpp-test 0.10.0" in result.output
