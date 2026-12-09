from typer.testing import CliRunner

import probelauf
from probelauf.cli.app import app


def test_version_is_set() -> None:
    assert probelauf.__version__


def test_cli_version() -> None:
    result = CliRunner().invoke(app, ["--version"])
    assert result.exit_code == 0
    assert probelauf.__version__ in result.output
