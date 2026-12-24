"""The manuscript and Additional file 1 as Word files, for reading and for the submission.

    python paper/bmc_bioinformatics/build_the_documents.py OUT_DIR [--name PREFIX] [--pdf]

Writes PREFIX_manuscript.docx and PREFIX_additional_file_1.docx into OUT_DIR (PREFIX: the date and the commit, if
none is given). Each is the Markdown source as it stands, without its comments (the marks for the authors and the
notes of the scripts are comments), with its tables as tables and its figures in place, double-spaced, with
continuous line numbers and with the number of the page at the foot, as the journal asks of a main manuscript. Change
tracking is switched on in the file, so that whatever a reader types into it is recorded as a change;
read_the_tracked_changes.py lists such changes. With --pdf, Additional file 1 is also written as a PDF (by
LibreOffice, from its Word file) and every figure of the manuscript is copied as a file of its own, named by its number.

The script needs pandoc. It stops when a comment is left in the text that it renders, or when the Word file does not
hold the figures and the tables of the source.
"""
import datetime
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = {"manuscript": HERE / "manuscript.md", "additional_file_1": HERE / "additional_file_1.md"}
COMMENT = re.compile(r"<!--.*?-->", re.S)
FOOTER = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:pPr><w:jc w:val="center"/></w:pPr>'
          '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
          '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>')
FOOTER_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"
FOOTER_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer"


def without_comments(markdown):
    text = COMMENT.sub("", markdown)
    if "<!--" in text or "-->" in text:
        raise SystemExit("a comment is left in the text that would be rendered")
    return text


def once(text, pattern, replacement, what):
    new, made = re.subn(pattern, replacement, text, count=1)
    if made != 1:
        raise SystemExit(f"the Word file has no place for {what}")
    return new


def patched(docx, track_changes=True):
    """Line numbers, double spacing, the number of the page at the foot, and (for a copy that is read) change tracking switched on."""
    folder = Path(tempfile.mkdtemp())
    with zipfile.ZipFile(docx) as archive:
        names = archive.namelist()
        archive.extractall(folder)
    document = folder / "word" / "document.xml"
    text = document.read_text(encoding="utf-8")
    # pandoc closes the document with an empty <w:sectPr />: the properties of the one section are written here, in the
    # order of the schema (the foot, the size of an A4 page, its margins, the line numbers)
    section = ('<w:sectPr><w:footerReference w:type="default" r:id="rIdFooterOfThePage"/><w:pgSz w:w="11906" w:h="16838"/>'
               '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>'
               '<w:lnNumType w:countBy="1" w:restart="continuous"/></w:sectPr>')
    text = once(text, r"<w:sectPr\s*/>(?=\s*</w:body>)", section, "the section's properties")
    document.write_text(text, encoding="utf-8")
    (folder / "word" / "footer1.xml").write_text(FOOTER, encoding="utf-8")
    relations = folder / "word" / "_rels" / "document.xml.rels"
    relations.write_text(once(relations.read_text(encoding="utf-8"), r"</Relationships>",
                              f'<Relationship Id="rIdFooterOfThePage" Type="{FOOTER_REL}" Target="footer1.xml"/></Relationships>', "a relation"),
                         encoding="utf-8")
    types = folder / "[Content_Types].xml"
    types.write_text(once(types.read_text(encoding="utf-8"), r"</Types>",
                          f'<Override PartName="/word/footer1.xml" ContentType="{FOOTER_TYPE}"/></Types>', "a content type"), encoding="utf-8")
    styles = folder / "word" / "styles.xml"
    text = styles.read_text(encoding="utf-8")
    spacing = '<w:spacing w:line="480" w:lineRule="auto" w:after="0"/>'
    if re.search(r"<w:pPrDefault>\s*<w:pPr>", text):
        text = once(text, r"(<w:pPrDefault>\s*<w:pPr>)", r"\1" + spacing, "the spacing")
    else:
        text = once(text, r"<w:pPrDefault\s*/>", f"<w:pPrDefault><w:pPr>{spacing}</w:pPr></w:pPrDefault>", "the spacing")
    styles.write_text(text, encoding="utf-8")
    if track_changes:
        settings = folder / "word" / "settings.xml"
        settings.write_text(once(settings.read_text(encoding="utf-8"), r"(<w:settings\b[^>]*>)", r"\1<w:trackRevisions/>", "the settings"),
                            encoding="utf-8")
    with zipfile.ZipFile(docx, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names + ["word/footer1.xml"]:
            archive.write(folder / name, name)
    shutil.rmtree(folder)


def checked(docx, markdown):
    """What the Word file holds against what the source holds; returns the counts."""
    figures = len(re.findall(r"!\[", markdown))
    tables = len(re.findall(r"(?m)^\|[^\n]*\|\s*$\n\|[\s\-:|]+\|\s*$", markdown))
    with zipfile.ZipFile(docx) as archive:
        document = archive.read("word/document.xml").decode("utf-8")
        styles = archive.read("word/styles.xml").decode("utf-8")
        settings = archive.read("word/settings.xml").decode("utf-8")
        media = [name for name in archive.namelist() if name.startswith("word/media/")]
        foot = "word/footer1.xml" in archive.namelist()
    section = re.search(r"<w:sectPr>(.*?)</w:sectPr>\s*</w:body>", document, flags=re.S)      # the properties stand inside the section
    inside = section.group(1) if section else ""
    found = {"figures": (len(media), figures), "tables": (document.count("<w:tbl>"), tables),
             "line numbers": ('<w:lnNumType w:countBy="1" w:restart="continuous"/>' in inside, True),
             "double spacing": ('w:line="480"' in styles, True),
             "page numbers": (foot and "rIdFooterOfThePage" in inside, True), "change tracking": ("<w:trackRevisions/>" in settings, True),
             "no comment": ("&lt;!--" not in document and "DRAFT, to be read by" not in document and "FOR V.B." not in document, True)}
    wrong = {what: pair for what, pair in found.items() if pair[0] != pair[1]}
    if wrong:
        raise SystemExit(f"{docx.name}: (found, wanted) {wrong}")
    return {"figures": figures, "tables": tables, "paragraphs": document.count("<w:p>") + document.count("<w:p ")}


def built(name, out, prefix):
    markdown = without_comments(SOURCES[name].read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as scratch:
        source = Path(scratch) / f"{name}.md"
        source.write_text(markdown, encoding="utf-8")
        docx = out / f"{prefix}_{name}.docx"
        ran = subprocess.run(["pandoc", str(source), "--from=markdown+pipe_tables+yaml_metadata_block+raw_html+strikeout+tex_math_dollars",
                              "--to=docx", f"--resource-path={HERE}:{HERE / 'figures'}", f"--output={docx}"], capture_output=True, text=True)
        if ran.returncode != 0:
            raise SystemExit("pandoc: " + ran.stderr[-600:])
    patched(docx)
    return docx, checked(docx, markdown), ran.stderr.strip()


def figures_of(markdown):
    """(number, file) for every figure of the manuscript, in its order."""
    return [(int(number), HERE / path) for number, path in re.findall(r"!\[\*\*Fig\. (\d+)\..*?\]\((figures/[^)]+)\)", without_comments(markdown), flags=re.S)]


def main(argv):
    out = Path(argv[0]).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    head = subprocess.run(["git", "log", "-1", "--format=%h"], cwd=HERE, capture_output=True, text=True).stdout.strip() or "no_commit"
    prefix = argv[argv.index("--name") + 1] if "--name" in argv else f"{datetime.date.today().isoformat()}_{head}"
    for name in SOURCES:
        docx, counts, said = built(name, out, prefix)
        print(f"{docx.name}: {docx.stat().st_size:,} bytes; {counts}" + (f"; pandoc said: {said[:300]}" if said else ""))
        if "--pdf" in argv and name == "additional_file_1":
            ran = subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(out), str(docx)], capture_output=True, text=True)
            pdf = docx.with_suffix(".pdf")
            if ran.returncode != 0 or not pdf.is_file():
                raise SystemExit("LibreOffice wrote no PDF: " + (ran.stderr or ran.stdout)[-400:])
            print(f"{pdf.name}: {pdf.stat().st_size:,} bytes")
    if "--pdf" in argv:
        for number, path in figures_of(SOURCES["manuscript"].read_text(encoding="utf-8")):
            copy = out / f"{prefix}_Fig{number}{path.suffix}"
            shutil.copyfile(path, copy)
            print(f"{copy.name}: {copy.stat().st_size:,} bytes (from {path.name})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
