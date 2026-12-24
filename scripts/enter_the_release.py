#!/usr/bin/env python3
"""Enters what only a release has, its day, its tag and its version DOI, into the files that name them.

    python scripts/enter_the_release.py VERSION DATE VERSION_DOI [--root FOLDER]
    python scripts/enter_the_release.py 1.3.0 2027-01-15 10.5281/zenodo.12345678

Run once, after the release is made on GitHub and Zenodo has archived it and shows the DOI of that version. It
changes five files, each in a place that says today that the entry is still to come:

  paper/bmc_bioinformatics/manuscript.md          "Availability and requirements" and "Availability of data and materials"
  paper/bmc_bioinformatics/additional_file_1.md   the paragraph on provenance
  CITATION.cff                                    date-released, and the identifier of the version
  .zenodo.json                                    publication_date
  README.md                                       the DOI in the citation

It writes nothing unless every place is found exactly once, so a second run changes nothing and says so. The tag is
"v" and the version. The script refuses a version that is not the one of backend/stickforstats/version.py, a date that is
no date, the concept DOI, and the DOI of an earlier version.
"""
import datetime
import json
import re
import sys
from pathlib import Path

CONCEPT_DOI = "10.5281/zenodo.21258381"
EARLIER = {"10.5281/zenodo.21797621": "1.2.0", "10.5281/zenodo.21258382": "1.1.0"}
MANUSCRIPT = "paper/bmc_bioinformatics/manuscript.md"
ADDITIONAL = "paper/bmc_bioinformatics/additional_file_1.md"


def places(version, day, doi):
    """(file, what stands there before the release, what stands there after it)."""
    tag = f"v{version}"
    return [
        (MANUSCRIPT,
         f"This article describes version {version}; its git tag and its version DOI are entered here when it is released. The last archived "
         "version is v1.2.0 (git tag \x60v1.2.0\x60, version DOI 10.5281/zenodo.21797621)",
         f"This article describes version {version} (git tag \x60{tag}\x60, version DOI {doi}, released on {day})"),
        (MANUSCRIPT,
         f"This article describes version {version}, whose git tag and version DOI are entered here when it is released; the last archived "
         "version is v1.2.0 (git tag \x60v1.2.0\x60, version DOI 10.5281/zenodo.21797621).",
         f"This article describes version {version} (git tag \x60{tag}\x60, version DOI https://doi.org/{doi}, released on {day})."),
        (ADDITIONAL,
         f"The git tag and the version DOI of version {version} are entered here when it is released.",
         f"Version {version} is the git tag \x60{tag}\x60, archived on Zenodo as {doi} (released on {day})."),
        ("CITATION.cff",
         "# The day of the release (date-released) and the version DOI that Zenodo gives the archive of this version are entered\n"
         "# when the version is released, by scripts/enter_the_release.py. Until then neither is written here: the day and the\n"
         "# DOI of version 1.2.0 would be false of this version.\n",
         'date-released: "{date}"\n'),
        ("CITATION.cff",
         f"doi: {CONCEPT_DOI}\n",
         f"doi: {CONCEPT_DOI}\n# The DOI of this version, given by Zenodo when it archived the tag {tag}.\nidentifiers:\n  - type: doi\n    value: {doi}\n"
         f'    description: "Archived snapshot of {tag} (this release)"\n'),
        ("README.md",
         "  url    = {https://github.com/visvikbharti/stickforstats_new},\n  note   = {Software, version " + version + "}\n",
         "  url    = {https://github.com/visvikbharti/stickforstats_new},\n  doi    = {" + doi + "},\n  note   = {Software, version " + version + "}\n"),
    ]


def main(argv):
    root = Path(argv[argv.index("--root") + 1]).resolve() if "--root" in argv else Path(__file__).resolve().parents[1]
    given = [word for index, word in enumerate(argv) if word != "--root" and (index == 0 or argv[index - 1] != "--root")]
    if len(given) != 3:
        raise SystemExit(__doc__)
    version, date, doi = given
    namespace = {}
    exec((root / "backend/stickforstats/version.py").read_text(encoding="utf-8"), namespace)
    if version != namespace["VERSION"]:
        raise SystemExit(f"the version of the code is {namespace['VERSION']}, not {version}")
    try:
        released = datetime.date.fromisoformat(date)
    except ValueError:
        raise SystemExit(f"not a date (YYYY-MM-DD): {date}")
    if not re.fullmatch(r"10\.5281/zenodo\.\d+", doi):
        raise SystemExit(f"not a DOI of Zenodo (10.5281/zenodo.NUMBER): {doi}")
    if doi == CONCEPT_DOI:
        raise SystemExit("that is the concept DOI, which names every version; the DOI of this version is asked for")
    if doi in EARLIER:
        raise SystemExit(f"that is the DOI of version {EARLIER[doi]}")
    day = f"{released.day} {released.strftime('%B %Y')}"
    texts, missing = {}, []
    for name, before, after in places(version, day, doi):
        text = texts.setdefault(name, (root / name).read_text(encoding="utf-8"))
        if text.count(before) != 1:
            missing.append(f"{name}: found {text.count(before)} times, not once: {before[:70]!r}")
            continue
        texts[name] = text.replace(before, after.replace("{date}", date), 1)
    zenodo = json.loads((root / ".zenodo.json").read_text(encoding="utf-8"))
    if "publication_date" in zenodo:
        missing.append(".zenodo.json: holds a publication_date already")
    if missing:
        raise SystemExit("nothing was written. " + ("The release seems to be entered already. " if len(missing) > 3 else "") + "\n  " + "\n  ".join(missing))
    entered = {}
    for key, value in zenodo.items():
        entered[key] = value
        if key == "version":
            entered["publication_date"] = date
    assert "publication_date" in entered
    for name, text in texts.items():
        (root / name).write_text(text, encoding="utf-8")
    (root / ".zenodo.json").write_text(json.dumps(entered, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"version {version}, tag v{version}, released on {day}, version DOI {doi}: entered in {len(texts) + 1} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
