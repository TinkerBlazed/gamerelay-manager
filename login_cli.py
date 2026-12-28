"""Run Oracle's official login CLI, printing its URL instead of choosing a browser."""
import os, webbrowser
if os.environ.get("GAMERELAY_OPEN_LOGIN_BROWSER")!="1":
    webbrowser.open_new = lambda url: False
from oci_cli.cli import cli
cli()
