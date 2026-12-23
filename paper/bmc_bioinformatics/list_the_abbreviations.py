"""The list of abbreviations of the manuscript, written from the text.

    python paper/bmc_bioinformatics/list_the_abbreviations.py            # checks; exit status 1 when the list is not the one of the text
    python paper/bmc_bioinformatics/list_the_abbreviations.py --write    # writes the list again

The journal asks for a list of the abbreviations that the text uses. The script reads the text from the abstract
to the declarations, without its comments, its code and its web addresses, and takes every word that is written as
an abbreviation: two capital letters or more, alone or after up to three small letters (iPSC, cssDNA), also as the
part of a compound (DSB-free). Each such word is either an abbreviation, with its long form in ABBREVIATIONS, or a
name that is not one (a gene, a program, an accession, a licence), in NAMES. A word that is in neither stops the
script: somebody has to say which it is. The list holds the abbreviations that the text uses and no other.
"""
import re
import sys
from pathlib import Path

MANUSCRIPT = Path(__file__).resolve().parent / "manuscript.md"
HEADING = "## List of abbreviations\n"

ABBREVIATIONS = {
    "ABE": "adenine base editing",
    "AI": "artificial intelligence",
    "ANOVA": "analysis of variance",
    "API": "application programming interface",
    "BE": "base editing",
    "CI": "continuous integration",
    "CONSORT": "Consolidated Standards of Reporting Trials",
    "CRISPR": "clustered regularly interspaced short palindromic repeats",
    "cssDNA": "circular single-stranded DNA",
    "DOI": "digital object identifier",
    "DSB": "double-strand break",
    "FPKM": "fragments per kilobase of transcript per million mapped reads",
    "GEO": "Gene Expression Omnibus",
    "GLM": "generalized linear model",
    "HDR": "homology-directed repair",
    "iPSC": "induced pluripotent stem cell",
    "JARS-Quant": "Journal Article Reporting Standards for Quantitative Research",
    "NCBI": "National Center for Biotechnology Information",
    "OLS": "ordinary least squares",
    "OSF": "Open Science Framework",
    "PE": "prime editing",
    "REST": "representational state transfer",
    "RNA-seq": "RNA sequencing",
    "SD": "standard deviation",
    "ssODN": "single-stranded oligodeoxynucleotide",
    "TOPSIS": "Technique for Order of Preference by Similarity to Ideal Solution",
    "TPM": "transcripts per million",
    "UCI": "University of California, Irvine",
    "ULP": "unit in the last place",
}
# written like an abbreviation, and a name: genes, editors, programs, an accession, a standard, an institute, a licence,
# a style, two files, the Roman numeral of "Type II", and the unit of "50 MB"
NAMES = {"CFTR", "COL7A1", "DMD", "HBB", "LMNA", "NF1", "PAH", "PCSK9", "SCN1A", "TP53", "ABE8e", "PE3", "CRISPRArchitect", "DESeq2",
         "GSE271517", "IEEE-754", "Material-UI", "CSIR", "MIT", "APA", "KNOWN", "ISSUES", "README", "II", "MB", "macOS", "SQLite"}
WORD = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*")
LOOKS_LIKE_ONE = re.compile(r"^[a-z]{0,3}[A-Z]{2,}[A-Za-z0-9]*$")


def the_text(manuscript):
    """The text that a reader reads, from the abstract to the declarations, without the list itself."""
    text = re.sub(r"<!--.*?-->", "", manuscript, flags=re.S)
    text = text[text.index("## Abstract\n"):text.index("\n## References\n")]
    start = text.index(HEADING)
    text = text[:start] + text[text.index("\n## ", start + 1):]
    text = re.sub(r"\x60[^\x60]*\x60", " ", text)
    return re.sub(r"https?://\S+", " ", text)


def used(manuscript):
    """The abbreviations that the text uses. Stops at a word that is neither an abbreviation nor a name."""
    found, unknown = set(), set()

    def take(word):
        singular = word[:-1] if word.endswith("s") and word[:-1] in ABBREVIATIONS else word
        if singular in ABBREVIATIONS:
            found.add(singular)
            return True
        return word in NAMES

    for word in WORD.findall(the_text(manuscript)):
        if take(word):
            continue
        for part in word.split("-"):
            if not take(part) and LOOKS_LIKE_ONE.match(part):
                unknown.add(part)
    if unknown:
        raise SystemExit(f"written like an abbreviation, and neither in ABBREVIATIONS nor in NAMES: {sorted(unknown)}")
    return sorted(found, key=str.casefold)


def the_list(manuscript):
    return "; ".join(f"{short}: {ABBREVIATIONS[short]}" for short in used(manuscript)) + "."


def listed(manuscript):
    start = manuscript.index(HEADING) + len(HEADING)
    return manuscript[start:manuscript.index("\n## ", start)].strip()


def main(argv):
    manuscript = MANUSCRIPT.read_text(encoding="utf-8")
    wanted, stands = the_list(manuscript), listed(manuscript)
    if "--write" in argv:
        MANUSCRIPT.write_text(manuscript.replace(HEADING + "\n" + stands, HEADING + "\n" + wanted, 1), encoding="utf-8")
        print(f"{len(used(manuscript))} abbreviations written")
        return 0
    print(f"{len(used(manuscript))} abbreviations; " + ("the list is that of the text" if wanted == stands else "the list is not that of the text"))
    return 0 if wanted == stands else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
