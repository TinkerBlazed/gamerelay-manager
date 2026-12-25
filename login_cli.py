"""Run Oracle's official login CLI, printing its URL instead of choosing a browser."""
import webbrowser
webbrowser.open_new = lambda url: False
from oci_cli.cli import cli
cli()
