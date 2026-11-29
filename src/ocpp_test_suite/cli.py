import click

from ocpp_test_suite import __version__


@click.group()
@click.version_option(__version__, prog_name="ocpp-test", message="%(prog)s %(version)s")
def main() -> None:
    """Run YAML OCPP test scenarios against a charging-station simulator."""
