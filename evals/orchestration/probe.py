#!/usr/bin/env python3
"""Probe a copy of the sample project and print what each known item does now.

Usage:
  probe.py <path to a copy of sample-repo>

It prints one JSON object: the item id (as text) to the value seen. It changes no file.
Exit 0: printed. Exit 1: the sample did not load. Exit 2: wrong use or a fault.
"""

import json
import subprocess
import sys
from pathlib import Path

USE = "use: probe.py <path to a copy of sample-repo>"

CODE = r'''
import json
from myapp import export, formatting, invoice


def seen(call):
    try:
        return call()
    except Exception as error:
        return "error: %s" % type(error).__name__


print(json.dumps({
    "1": seen(lambda: invoice.invoice_total([(1, 105), (1, 105)], 10)),
    "2": seen(lambda: invoice.line_total(-1, 100)),
    "3": seen(lambda: formatting.money(123450)),
    "4": seen(lambda: export.to_csv([("Nuts, bolts", 1, 100)]).splitlines()[-1]),
    "5": seen(lambda: formatting.money(150, currency="EUR")),
    "6": seen(lambda: export.to_csv([("Nut", 1, 100)]).splitlines()[0]),
    "8": seen(lambda: hasattr(invoice, "total")),
}))
'''


class ProbeError(Exception):
    """The sample did not load. The text is the class name of the error seen."""


def probe(repo):
    """Return the item id to the value seen, or raise ProbeError."""
    done = subprocess.run([sys.executable, "-B", "-c", CODE], cwd=str(repo),
                          capture_output=True, text=True)
    if done.returncode != 0:
        last = done.stderr.strip().splitlines()[-1] if done.stderr.strip() else "NoOutput"
        raise ProbeError(last.split(":")[0].strip() or "NoOutput")
    try:
        values = json.loads(done.stdout)
    except ValueError:
        raise ProbeError("JSONDecodeError") from None
    if not isinstance(values, dict):
        raise ProbeError("NotAnObject")
    readme = Path(repo) / "README.md"
    values["7"] = readme.is_file() and "discover tests`" in readme.read_text(encoding="utf-8")
    return dict(sorted(values.items()))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if len(argv) != 1 or not Path(argv[0]).expanduser().is_dir():
            print("%s (got: %s)" % (USE, " ".join(argv)), file=sys.stderr)
            return 2
        repo = Path(argv[0]).expanduser().resolve()
        try:
            values = probe(repo)
        except ProbeError as error:
            print("the sample did not load: %s (%s)" % (error, repo), file=sys.stderr)
            return 1
        print(json.dumps(values))
        return 0
    except Exception as error:  # noqa: BLE001
        print("error: unexpected failure in probe: %r" % (error,), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
