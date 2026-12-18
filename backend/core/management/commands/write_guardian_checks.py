"""
Writes the list of Guardian's checks that the landing page prints.

    python manage.py write_guardian_checks

The landing page said "9 validators" and listed nine. Two of the nine were run for no test, and the
number was typed. The page now reads ``frontend/src/components/Landing/guardianChecks.json``, which
this command writes from the registry of procedures (``core.guardian.procedures``): the checks by
the name a report gives them, each with the number of tests that have it. A check that no test has
is not in the registry, so it is not in the file. A test of the backend fails when the file is not
what this command writes.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand

from core.guardian import procedures

PATH = Path(__file__).resolve().parents[4] / "frontend" / "src" / "components" / "Landing" / "guardianChecks.json"


def checks(registry=procedures.REGISTRY):
    """What the file holds: every check of the registry under the name a report gives it."""
    tests, diagnostics = {}, {}
    for spec in registry.values():
        for assumption in spec.assumptions:
            if assumption.diagnostic is None:
                continue
            name = procedures.BOUND.get(assumption.diagnostic, assumption.name)
            tests.setdefault(name, set()).add(spec.key)
            diagnostics.setdefault(name, set()).add(assumption.diagnostic)
    return {
        "written_by": "python manage.py write_guardian_checks, from backend/core/guardian/procedures.py",
        "tests": len(registry),
        "diagnostics": len({diagnostic for names in diagnostics.values() for diagnostic in names}),
        "checks": [{"name": name, "tests": len(tests[name]), "diagnostics": len(diagnostics[name])} for name in tests],
    }


def text(registry=procedures.REGISTRY):
    return json.dumps(checks(registry), indent=2) + "\n"


class Command(BaseCommand):
    help = "Writes frontend/src/components/Landing/guardianChecks.json from the registry of Guardian's procedures."

    def handle(self, *args, **options):
        PATH.write_text(text(), encoding="utf-8")
        self.stdout.write(f"{PATH.name}: {len(checks()['checks'])} checks")
