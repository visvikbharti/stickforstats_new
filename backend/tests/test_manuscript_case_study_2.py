"""
Case Study 2 of the manuscript, the RNA-seq study: every number of the passage is that of the stored summary.

The four analyses of the study were fixed before any was run, and their results are stored in
paper/replication/case_study_4/outputs/count_models/ (tests/test_the_rna_seq_study_by_four_count_models.py
holds summary.json to the results of every gene). These tests hold the manuscript to summary.json: the
passage, the abstract, Table 5 (the six pairs), Table 6 and the conclusions. The numbers of the per-gene
analysis of version 1.2.0 are gone. The worked example of Additional file 1 and of docs/ is run against the route.
"""

import contextlib
import csv
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings

from core.guardian import design_check
from core.services.genomics import count_models

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "paper" / "bmc_bioinformatics"
STUDY = ROOT / "paper" / "replication" / "case_study_4"
SUMMARY = json.loads((STUDY / "outputs" / "count_models" / "summary.json").read_text(encoding="utf-8"))
# The first run of the four analyses, kept as it was. The worked example was made on a site with its versions of the packages.
FIRST_RUN = json.loads((STUDY / "outputs" / "count_models_first_run" / "summary.json").read_text(encoding="utf-8"))
A_FIRST = FIRST_RUN["analyses"]["A"]
A, B, C, D = (SUMMARY["analyses"][letter] for letter in "ABCD")
AGREEMENT = SUMMARY["agreement_of_the_log2_fold_changes"]
BOTH = SUMMARY["genes_called_by_both_analyses_of_a_pair"]
OLD = SUMMARY["calls_of_the_old_per_gene_tests"]
CHOSEN, T_TEST = OLD["the test chosen for each gene"], OLD["the t-test on every gene"]
MARK = re.compile(r"<!-- DRAFT, to be read by V\.B\..*?-->\n?", re.S)
N = r"([0-9][0-9,]*)"
RHO = r"(-?[0-9]\.[0-9]{3})"


def the_table_script():
    """paper/replication/table_of_the_six_pairs.py, which writes Table 5 from the summary."""
    spec = importlib.util.spec_from_file_location("table_of_the_six_pairs", ROOT / "paper" / "replication" / "table_of_the_six_pairs.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def whole(text):
    return int(text.replace(",", ""))


class ThePassage(unittest.TestCase):

    def setUp(self):
        self.text = MARK.sub("", (PAPER / "manuscript.md").read_text(encoding="utf-8"))
        self.assertEqual(self.text.count("### Case Study 2: Synovial sarcoma RNA-seq, with the patient in the design of a count model\n"), 1)
        self.passage = self.text[self.text.index("### Case Study 2: Synovial sarcoma RNA-seq"):self.text.index("### Case study summary")]

    def numbers(self, pattern, text=None):
        found = re.findall(pattern, self.passage if text is None else text)
        self.assertEqual(len(found), 1, pattern)
        return found[0] if isinstance(found[0], tuple) else (found[0],)

    def test_the_samples_and_the_patients(self):
        data = SUMMARY["data"]
        found = self.numbers(r"raw RNA-seq counts of " + N + r" synovial-sarcoma tumours from " + N + r" patients \(Chen et al\., \*Adv Sci\* 2024\): "
                             + N + r" primary tumours, given by " + N + r" of the patients, and " + N + r" metastases, given by " + N + r"\. The " + N
                             + r" samples are not " + N + r" independent observations: " + N + r" patients gave both a primary tumour and a metastasis \("
                             + N + r" samples: " + N + r" primary tumours and " + N + r" metastases\), " + N + r" gave a primary tumour only and "
                             + N + r" a metastasis only\.")
        # the sample sheet itself: who gave what
        with open(STUDY / "data" / "GSE271517_sample_assignment.csv", newline="", encoding="utf-8") as handle:
            sheet = list(csv.DictReader(handle))
        gave = {}
        for row in sheet:
            gave.setdefault(row["patient_id"], []).append(row["tumor_type"])
        primary, metastasis = (sum(tissue in tissues for tissues in gave.values()) for tissue in ("Primary_tumor", "Metastasis"))
        of_both = [tissue for tissues in gave.values() if len(set(tissues)) == 2 for tissue in tissues]
        self.assertEqual((len(sheet), len(gave), primary, metastasis, len(of_both)), (91, 55, 49, 16, 35))
        self.assertEqual([whole(number) for number in found], [
            data["samples"], data["patients"], B["samples_of_each_tissue"]["Primary_tumor"], primary, B["samples_of_each_tissue"]["Metastasis"], metastasis,
            data["samples"], data["samples"], data["patients_with_both_tissues"], A["samples"], of_both.count("Primary_tumor"), of_both.count("Metastasis"),
            data["patients_with_a_primary_only"], data["patients_with_a_metastasis_only"]])
        # the two counts of 55 are two counts: the primary tumours of the sheet, and its patients
        self.assertEqual((sum(row["tumor_type"] == "Primary_tumor" for row in sheet), len(gave)), (55, 55))
        self.assertEqual(A["samples_of_each_tissue"], {"Metastasis": of_both.count("Metastasis"), "Primary_tumor": of_both.count("Primary_tumor")})
        self.assertEqual(primary + metastasis - data["patients_with_both_tissues"], data["patients"])

    def test_what_the_two_stopped_requests_are_told(self):
        found = self.numbers(r"all " + N + r" samples of the " + N + r" patients with the patient as a random block, or the paired design on the " + N
                             + r" samples of the " + N + r" patients who gave both tissues\.")
        self.assertEqual([whole(number) for number in found], [B["samples"], B["patients"], A["samples"], A["patients"]])
        self.assertIn("Sent without the patients, the request for this study is stopped at the third check, the declaration of the unit of "
                      "analysis, and nothing is run.", self.passage)
        self.assertEqual(design_check.CHECKS[2:4], ("unit_of_analysis", "design"))
        self.assertIn("The independent design is not fitted to repeated patients, and no model is chosen by a test on the data.", self.passage)

    def test_the_four_analyses(self):
        a = self.numbers(r"\* \*\*A\*\*, edgeR, paired, on the " + N + r" samples of the " + N + r" patients with both tissues: " + N + r" genes kept, " + N + r" called\.\n")
        b = self.numbers(r"\* \*\*B\*\*, limma-voom with the patient as a random block, on all " + N + r" samples: " + N + r" genes kept, " + N + r" called\.\n")
        c = self.numbers(r"\* \*\*C\*\*, edgeR, independent, on one sample of each of the " + N + r" patients with one tissue \(the first by accession\): "
                         + N + r" genes kept, " + N + r" called\.\n")
        d = self.numbers(r"\* \*\*D\*\*, DESeq2, paired, on the samples of A: " + N + r" genes kept, " + N + r" called; " + N
                         + r" genes came back without a p-value and are not called\.\n")
        self.assertEqual([whole(number) for number in a], [A["samples"], A["patients"], A["genes_kept"], A["genes_called"]])
        self.assertEqual([whole(number) for number in b], [B["samples"], B["genes_kept"], B["genes_called"]])
        self.assertEqual([whole(number) for number in c], [C["patients"], C["genes_kept"], C["genes_called"]])
        self.assertEqual([whole(number) for number in d], [D["genes_kept"], D["genes_called"], D["genes_without_a_p_value"]])
        self.assertEqual([(row["engine"], row["design"]) for row in (A, B, C, D)],
                         [("edger_ql", "paired"), ("limma_voom", "random_block"), ("edger_ql", "independent"), ("deseq2", "paired")])
        self.assertEqual(whole(self.numbers(r"Of " + N + r" genes read, genes were kept by edgeR's `filterByExpr` on the design of each analysis")[0]),
                         A["genes_read"])
        self.assertIn("a gene was called at a false discovery rate of 5% (Benjamini-Hochberg)", self.passage)
        self.assertEqual(SUMMARY["alpha"], 0.05)

    def test_the_versions(self):
        versions = dict(line.split()[:2] for line in D["versions"][2:])
        self.assertIn(f"with R {D['versions'][1].split()[2]}, edgeR {versions['edgeR']} [33, 34], DESeq2 {versions['DESeq2']} [35] and limma "
                      f"{versions['limma']} [37, 38, 39].", self.passage)
        for row in (A, B, C):
            self.assertEqual(row["versions"][1:4], D["versions"][1:4])

    def test_how_far_the_four_agree(self):
        found = self.numbers(r"is " + RHO + r" between the two paired analyses \(A and D, " + N + r" genes\), " + RHO + r" between A and B and " + RHO
                             + r" between B and D \(" + N + r" genes each\), " + RHO + r" between B and C \(" + N + r" genes\), and " + RHO
                             + r" between A and C and " + RHO + r" between C and D \(" + N + r" genes each\) \(Table 5\)\.")

        def rho(pair):
            return f"{AGREEMENT[pair]['spearman_rho']:.3f}"

        def genes(pair):
            return f"{AGREEMENT[pair]['genes_kept_in_both']:,}"
        self.assertEqual(list(found), [rho("A and D"), genes("A and D"), rho("A and B"), rho("B and D"), genes("A and B"), rho("B and C"), genes("B and C"),
                                       rho("A and C"), rho("C and D"), genes("A and C")])
        self.assertEqual((genes("B and D"), genes("C and D")), (genes("A and B"), genes("A and C")))
        called = self.numbers(r"the two negative binomial models rank the changes much alike \(rho = " + RHO + r"\) and differ in how many genes they "
                              r"call: " + N + r" \(A\) and " + N + r" \(D\), and " + N + r" genes are called by both\.")
        self.assertEqual(called[0], rho("A and D"))
        self.assertEqual([whole(number) for number in called[1:]], [A["genes_called"], D["genes_called"], BOTH["A and D"]["called_in_both"]])
        self.assertNotIn("agree on the size", self.passage)            # Spearman's rho says nothing of size
        # "by both": each of the two calls them, so they are no more than either calls
        self.assertLessEqual(BOTH["A and D"]["called_in_both"], min(A["genes_called"], D["genes_called"]))
        # of C the text says what the table shows, in one sentence, and draws nothing from it
        of_c = self.numbers(r"Of C, which holds other patients than A and D, the table shows a rho of " + RHO + r" with A and of " + RHO + r" with D, and "
                            + N + r" and " + N + r" genes called by both, where two unrelated lists would give ([0-9.]+) and ([0-9.]+)\.")
        self.assertEqual(list(of_c), [rho("A and C"), rho("C and D"), str(BOTH["A and C"]["called_in_both"]), str(BOTH["C and D"]["called_in_both"]),
                                      f"{BOTH['A and C']['expected_in_both_if_unrelated']:.1f}", f"{BOTH['C and D']['expected_in_both_if_unrelated']:.1f}"])
        paragraph = self.passage[self.passage.index("**How far the four agree.**"):]
        paragraph = paragraph[:paragraph.index("\n\n")]
        self.assertTrue(paragraph.endswith(f"where two unrelated lists would give {BOTH['A and C']['expected_in_both_if_unrelated']:.1f} and "
                                           f"{BOTH['C and D']['expected_in_both_if_unrelated']:.1f}."))
        for drawn in ("nearly unrelated", "does not show", "so this", "because", "therefore", "which shows"):
            self.assertNotIn(drawn, paragraph)

    def test_what_the_case_study_shows_and_what_it_does_not(self):
        start = self.passage.index("**What this case study shows, and what it does not.**")
        paragraph = self.passage[start:self.passage.index("\n\n", start)]
        found = self.numbers(r"A per-gene test on these samples, put to Guardian with the patient of every sample, is stopped: " + N
                             + r" observations come from " + N + r" units\. Of the " + N + r" calls of version 1\.2\.0, " + N + r" keep their call in A and "
                             + N + r" in B; of the " + N + r" calls of the t-test on every gene, " + N + r" and " + N + r"\. A uses " + N + r" of the " + N
                             + r" samples and B all " + N + r", so that A keeps and calls fewer genes comes from the smaller sample as well as from the "
                             r"design\.", paragraph)
        self.assertEqual([whole(number) for number in found], [
            SUMMARY["data"]["samples"], SUMMARY["data"]["patients"], CHOSEN["calls"], CHOSEN["A"]["keep_their_call"], CHOSEN["B"]["keep_their_call"],
            T_TEST["calls"], T_TEST["A"]["keep_their_call"], T_TEST["B"]["keep_their_call"], A["samples"], SUMMARY["data"]["samples"], B["samples"]])
        self.assertLess(A["genes_called"], B["genes_called"])
        self.assertLess(CHOSEN["A"]["keep_their_call"], CHOSEN["B"]["keep_their_call"])
        self.assertIn("The answer depends on the design and on the engine, and both are named in the answer and in the exported script.", paragraph)
        self.assertTrue(paragraph.endswith("We draw no conclusion on the biology of metastasis from these lists of genes, and none on which engine is right."))
        # the passage ends in that paragraph and the table of the six pairs, and says of no engine that it is the right one
        try:
            table = the_table_script().render()
        except SystemExit as refused:
            self.fail(f"the script does not write the table from the stored summary: {refused}")
        self.assertEqual(self.passage[start + len(paragraph):].strip(), table)
        for claimed in ("is the right", "is correct", "more reliable", "should be preferred", "biologically"):
            self.assertNotIn(claimed, self.passage)

    def test_the_four_limits_of_the_case_study(self):
        limitations = self.text[self.text.index("### Limitations"):self.text.index("## Conclusions")]
        fourth = self.numbers(r"Analysis A uses " + N + r" of the " + N + r" samples and analysis B all " + N + r", so that A calls fewer genes, and keeps fewer "
                              r"of the calls of version 1\.2\.0, comes from the smaller sample as well as from the design\.", limitations)
        self.assertEqual([whole(number) for number in fourth], [A["samples"], SUMMARY["data"]["samples"], B["samples"]])
        found = self.numbers(r"Four further limits are those of the RNA-seq study of Case Study 2 itself\.\s+On the same samples and the same design the two engines call "
                             r"different numbers of genes, " + N + r" and " + N + r", and we do not say which is right\.\s+One patient gives " + N + r" of the "
                             + N + r" samples of the paired analyses, and the samples of one patient and tissue are treated as replicates of each other; Guardian's "
                             r"design check passes this design, and it does not assess whether several tumours of one patient and tissue are independent "
                             r"given the patient\.\s+"
                             r"Analysis C compares other patients, the " + N + r" who gave a primary tumour only with the " + N + r" who gave a metastasis "
                             r"only, so its fold changes do not show what the pairing changes\.", limitations)
        self.assertEqual([whole(number) for number in found], [
            A["genes_called"], D["genes_called"], A["most_samples_of_one_patient"], A["samples"], SUMMARY["data"]["patients_with_a_primary_only"],
            SUMMARY["data"]["patients_with_a_metastasis_only"]])
        # the same samples and the same design; the paired analyses are A and D; C holds one sample of each of the other patients
        self.assertEqual((A["samples"], A["patients"], A["design"], A["most_samples_of_one_patient"]),
                         (D["samples"], D["patients"], D["design"], D["most_samples_of_one_patient"]))
        self.assertEqual(A["design"], "paired")
        self.assertEqual((C["samples_of_each_tissue"]["Primary_tumor"], C["samples_of_each_tissue"]["Metastasis"], C["most_samples_of_one_patient"]),
                         (SUMMARY["data"]["patients_with_a_primary_only"], SUMMARY["data"]["patients_with_a_metastasis_only"], 1))

    def test_what_became_of_the_calls_of_version_1_2_0(self):
        found = self.numbers(r"The per-gene analysis of version 1\.2\.0 called " + N + r" genes, and the t-test on every gene called " + N + r"\. Both lists "
                             r"are those of that version; they are kept with the replication package, and the script that made them is in the archive of "
                             r"that version\. Of the " + N
                             + r", " + N + r" were tested in A and " + N + r" were called there; " + N + r" were tested in B and " + N
                             + r" were called there\. Of the " + N + r", " + N + r" of " + N + r" were called in A and " + N + r" of " + N + r" in B\. "
                             + r"Every one of these calls has the direction that it had\.")
        self.assertEqual([whole(number) for number in found], [
            CHOSEN["calls"], T_TEST["calls"], CHOSEN["calls"], CHOSEN["A"]["tested"], CHOSEN["A"]["called"], CHOSEN["B"]["tested"], CHOSEN["B"]["called"],
            T_TEST["calls"], T_TEST["A"]["called"], T_TEST["A"]["tested"], T_TEST["B"]["called"], T_TEST["B"]["tested"]])
        # "the direction that it had": every old call that is called again keeps its call
        for calls in (CHOSEN, T_TEST):
            for letter in "AB":
                self.assertEqual(calls[letter]["keep_their_call"], calls[letter]["called"])

    def test_the_abstract_table_7_and_the_conclusions(self):
        abstract = self.text[self.text.index("## Abstract"):self.text.index("## Keywords")]
        both_numbers = (r"f the " + N + r" genes that the per-gene analysis of version 1\.2\.0 called(?: in one study)?, " + N + r" keep their call in the "
                        r"paired analysis of " + N + r" samples and " + N + r" in the analysis of all " + N + r" samples with the patient as a random block\.")
        found = self.numbers(r"For a synovial-sarcoma RNA-seq study of " + N + r" samples from " + N + r" patients \(GSE271517\), Guardian's design check lets "
                             r"no count model be fitted until the unit of analysis is declared, and then offers the two designs that hold the patient\. Four "
                             r"count-model analyses were fixed before any was run, and all are reported: with edgeR and the paired design on the " + N
                             + r" patients who gave both tissues, " + N + r" of " + N + r" genes are called at a false discovery rate of 5%\. O" + both_numbers,
                             abstract)
        the_calls = [CHOSEN["calls"], CHOSEN["A"]["keep_their_call"], A["samples"], CHOSEN["B"]["keep_their_call"], B["samples"]]
        self.assertEqual([whole(number) for number in found], [SUMMARY["data"]["samples"], SUMMARY["data"]["patients"], A["patients"], A["genes_called"],
                                                               A["genes_kept"]] + the_calls)
        # the paragraph under the summary table and the conclusions give both numbers as the abstract does
        three = re.findall(both_numbers, self.text)
        self.assertEqual([[whole(number) for number in each] for each in three], [the_calls] * 3)
        # the cell under "Impact" of the summary table
        impact = self.numbers(r"\| Of " + N + r" genes called gene by gene as if the samples were independent, " + N + r" keep their call with the patient "
                              r"as a random block \(" + N + r" samples\) and " + N + r" in the paired analysis \(" + N + r" samples\) \|", self.text)
        self.assertEqual([whole(number) for number in impact], [CHOSEN["calls"], CHOSEN["B"]["keep_their_call"], B["samples"], CHOSEN["A"]["keep_their_call"],
                                                                A["samples"]])
        self.assertEqual((B["design"], A["design"]), ("random_block", "paired"))
        row = self.numbers(r"\| Synovial sarcoma RNA-seq \[42\] \| Repeated units: " + N + r" samples of " + N + r" patients, " + N + r" of them with both tissues \|", self.text)
        self.assertEqual([whole(number) for number in row], [SUMMARY["data"]["samples"], SUMMARY["data"]["patients"], SUMMARY["data"]["patients_with_both_tissues"]])
        limitation = self.numbers(r"GSE271517 comprises " + N + r" tumour samples from " + N + r" patients, " + N + r" of whom gave both tissues", self.text)
        self.assertEqual([whole(number) for number in limitation], [SUMMARY["data"]["samples"], SUMMARY["data"]["patients"], SUMMARY["data"]["patients_with_both_tissues"]])

    def test_the_numbers_of_the_per_gene_analysis_of_version_1_2_0_are_gone(self):
        for gone in ("27,221", "90.5", "89.6", "24,648", "24,391", "2,394", "553 genes", "for 553", "MKI67", "TOP2A", "Group A", "Group B",
                     "verdict-flipped", "479 rescued", "n = 479", "rerouted **", "Guardian-augmented vs naive", "per-gene assumption checking at scale",
                     "cascade rate"):
            self.assertNotIn(gone, self.text)
        self.assertIn("That analysis is withdrawn.", self.passage)

    def test_fig_6_is_gone_and_the_four_references_stand(self):
        self.assertEqual(re.findall(r"!\[\*\*Fig\. ([0-9]+)\.", self.text), ["1", "2", "3"])
        self.assertNotIn("Fig. 6", self.text)
        self.assertEqual(sorted(path.name for path in (PAPER / "figures").iterdir() if "fig6" in path.name), [])
        body = self.text[:self.text.index("## References")]
        for number, begins in ((33, "Robinson MD, McCarthy DJ, Smyth GK. edgeR:"), (35, "Love MI, Huber W, Anders S. Moderated estimation"),
                               (37, "Law CW, Chen Y, Shi W, Smyth GK. voom:"), (39, "Smyth GK, Michaud J, Scott HS. Use of within-array replicate spots"),
                               # three more since the text says what each engine fits: the quasi-likelihood method, edgeR 4, and limma
                               (36, "Lund SP, Nettleton D, McCarthy DJ, Smyth GK."), (34, "Chen Y, Chen L, Lun ATL, Baldoni PL, Smyth GK. edgeR v4:"),
                               (38, "Ritchie ME, Phipson B, Wu D, Hu Y, Law CW, Shi W, Smyth GK. limma powers")):
            self.assertEqual(len(re.findall(rf"(?m)^{number}\. {re.escape(begins)}", self.text)), 1, number)
            self.assertRegex(body, rf"\[(?:[0-9]+, ?)*{number}(?:, ?[0-9]+)*\]")
        # the seven stand together in the list, in the order in which the paragraph on the count models first cites them
        listed = re.findall(r"(?m)^([0-9]+)\. ([A-Z][a-z]+)", self.text[self.text.index("## References"):])
        self.assertEqual([name for number, name in listed if 33 <= int(number) <= 39],
                         ["Robinson", "Chen", "Love", "Lund", "Law", "Ritchie", "Smyth"])


class TheTableOfTheSixPairs(unittest.TestCase):
    """Table 5 took the place of Fig. 6. It is written from the summary by a script, and nothing in it is typed."""

    def setUp(self):
        self.marked = (PAPER / "manuscript.md").read_text(encoding="utf-8")
        self.script = the_table_script()

    def rendered(self):
        try:
            return self.script.render()
        except SystemExit as refused:
            self.fail(f"the script does not write the table from the stored summary: {refused}")

    def test_the_manuscript_holds_the_table_that_the_script_writes(self):
        table = self.rendered()
        self.assertEqual(self.marked.count(table), 1)
        self.assertEqual(self.script.replace_in(self.marked, table), self.marked)
        self.assertEqual((self.marked.count(self.script.BEGINS), self.marked.count(self.script.ENDS)), (1, 1))
        self.assertTrue(table.splitlines()[1].startswith("**Table 5. Case Study 2: how far the four analyses agree, pair by pair.**"))
        # it stands in the passage of Case Study 2, before the summary of the two case studies, which is Table 6
        self.assertLess(self.marked.index("### Case Study 2: Synovial sarcoma RNA-seq"), self.marked.index(self.script.BEGINS))
        self.assertLess(self.marked.index(self.script.ENDS), self.marked.index("**Table 6. Summary of the findings of the two case studies.**"))
        self.assertEqual(re.findall(r"(?m)^\*\*Table ([0-9]+)\.", self.marked), [str(number) for number in range(1, 7)])

    def test_every_number_of_the_table_is_that_of_the_summary(self):
        lines = [line for line in self.rendered().splitlines() if line.startswith("| ") and not line.startswith("| Pair")]
        self.assertEqual(len(lines), 6)
        for line in lines:
            pair, kept, rho, first, second, both, same, unrelated = (cell.strip() for cell in line.strip("|").split("|"))
            with self.subTest(pair=pair):
                row = BOTH[pair]
                self.assertEqual((whole(kept), rho), (AGREEMENT[pair]["genes_kept_in_both"], f"{AGREEMENT[pair]['spearman_rho']:.3f}"))
                self.assertEqual([whole(cell) for cell in (first, second, both, same)],
                                 [row["called_by_the_first"], row["called_by_the_second"], row["called_in_both"], row["in_the_same_direction"]])
                # the last column: the two counts, multiplied, and divided by the genes kept in both
                self.assertEqual(unrelated, f"{row['called_by_the_first'] * row['called_by_the_second'] / AGREEMENT[pair]['genes_kept_in_both']:.1f}")
                self.assertLessEqual(row["in_the_same_direction"], row["called_in_both"])
                self.assertLessEqual(row["called_in_both"], min(row["called_by_the_first"], row["called_by_the_second"]))
        self.assertEqual([line.split("|")[1].strip() for line in lines], list(AGREEMENT))
        # where both analyses kept the same genes, what each calls among them is all that it calls
        self.assertEqual((BOTH["A and D"]["called_by_the_first"], BOTH["A and D"]["called_by_the_second"]), (A["genes_called"], D["genes_called"]))
        self.assertEqual(AGREEMENT["A and D"]["genes_kept_in_both"], A["genes_kept"])
        self.assertLess(BOTH["A and B"]["called_by_the_first"], A["genes_called"])          # B kept fewer genes than A

    def test_the_caption_describes_the_four_analyses_and_says_that_the_last_column_was_not_named_in_the_plan(self):
        caption = self.rendered().splitlines()[1]
        self.assertIn(f"A: edgeR, paired, the {A['samples']} samples of the {A['patients']} patients with both tissues. B: limma-voom with the patient as "
                      f"a random block, all {B['samples']} samples. C: edgeR, independent, one sample of each of the {C['patients']} patients with one "
                      "tissue. D: DESeq2, paired, the samples of A.", caption)
        self.assertTrue(caption.endswith("divided by the genes kept in both. It was not named in the plan before the results were seen."))
        plan = (STUDY / "ANALYSIS_PLAN_2026-12-14.md").read_text(encoding="utf-8")
        note = plan[plan.index("## A note added after the results were seen (14 December 2026, 23:56 IST)"):]
        self.assertEqual(note.count("**Added on 15 December 2026.**"), 1)
        added = note[note.index("**Added on 15 December 2026.**"):]
        for says in ("One more number is reported that the plan did not name.", "chosen after the results had been seen",
                     "if their two lists were unrelated", "`expected_in_both_if_unrelated`", "`called_by_the_first`", "`called_by_the_second`",
                     "No analysis was run for it."):
            self.assertIn(says, " ".join(added.split()))

    def test_a_summary_with_another_number_gives_another_table_and_a_wrong_product_is_refused(self):
        changed = json.loads(json.dumps(SUMMARY))
        pair, rho = BOTH["A and D"], AGREEMENT["A and D"]
        changed["genes_called_by_both_analyses_of_a_pair"]["A and D"]["called_in_both"] = pair["called_in_both"] + 1
        self.assertNotEqual(self.script.render(changed), self.rendered())
        self.assertIn(f"| A and D | {rho['genes_kept_in_both']} | {rho['spearman_rho']:.3f} | {pair['called_by_the_first']} | "
                      f"{pair['called_by_the_second']} | {pair['called_in_both'] + 1} | {pair['in_the_same_direction']} | "
                      f"{pair['expected_in_both_if_unrelated']:.1f} |", self.script.render(changed))
        self.assertNotIn(f"| {pair['called_in_both'] + 1} | {pair['in_the_same_direction']} |", self.rendered())
        changed["genes_called_by_both_analyses_of_a_pair"]["A and D"]["expected_in_both_if_unrelated"] = 3.0
        with self.assertRaises(SystemExit):
            self.script.render(changed)

    def test_the_figure_is_gone_from_the_script_of_the_figures(self):
        source = (ROOT / "paper" / "plos_compbio" / "figures" / "generate_figures.py").read_text(encoding="utf-8")
        for gone in ("def fig6_case_study_2", "fig6_case_study_2.png", "def agreement_of_the_four_analyses", "def fig6_genomics_case_study"):
            self.assertNotIn(gone, source)
        self.assertIn("paper/replication/table_of_the_six_pairs.py", source)


class TheWordsOfTheRevision(unittest.TestCase):
    """The paper names version 1.2.0 and does not speak of a first version of itself; the passages drafted in this revision
    carry no em dash."""

    def setUp(self):
        self.manuscript = (PAPER / "manuscript.md").read_text(encoding="utf-8")
        self.supplement = (PAPER / "additional_file_1.md").read_text(encoding="utf-8")

    def test_the_first_version_stands_nowhere(self):
        for name, text in (("the manuscript", self.manuscript), ("Additional file 1", self.supplement)):
            self.assertEqual(re.findall(r"(?i)first\s+version", text), [], name)
        for gone in ("of this article called", "The first version of this article", "the first version of the article"):
            self.assertNotIn(gone, self.manuscript + self.supplement)

    def test_the_archive_of_version_1_2_0_is_named_with_its_doi_at_its_first_place_in_the_passage(self):
        text = MARK.sub("", self.manuscript)
        passage = text[text.index("### Case Study 2: Synovial sarcoma RNA-seq"):text.index("### Case study summary")]
        first = passage.index("version 1.2.0")
        self.assertTrue(passage[first - len("The per-gene analysis of "):].startswith(
            "The per-gene analysis of version 1.2.0 of the platform (archived, DOI 10.5281/zenodo.21797621) compared the 55 primary tumours"))
        self.assertEqual(passage.count("10.5281/zenodo.21797621"), 1)
        # the DOI of that version is the one that the script of the release knows as the DOI of version 1.2.0 (CITATION.cff names the
        # version of the code alone)
        release = (ROOT / "scripts" / "enter_the_release.py").read_text(encoding="utf-8")
        self.assertIn('"10.5281/zenodo.21797621": "1.2.0"', release)
        abstract = text[text.index("## Abstract"):text.index("## Keywords")]
        self.assertIn("the per-gene analysis of version 1.2.0 called", abstract)

    def test_the_passages_drafted_in_this_revision_carry_no_em_dash(self):
        text = MARK.sub("", self.manuscript)
        dash = re.compile(r"(?<!-)---(?!-)|\u2014")
        passage = text[text.index("### Case Study 2: Synovial sarcoma RNA-seq"):text.index("### Case study summary")]
        self.assertEqual(dash.findall(re.sub(r"(?m)^\|[-|]+$", "", passage)), [])
        self.assertIn("### Case Study 2: Synovial sarcoma RNA-seq, with the patient in the design of a count model\n", text)
        with_the_design = [paragraph for paragraph in text.split("\n\n") if paragraph.startswith("**Analysis with the design.**")]
        self.assertEqual(len(with_the_design), 1)
        self.assertEqual(dash.findall(with_the_design[0]), [])
        described = [line for line in text.splitlines() if line.startswith("- **Description of data:**")]
        self.assertEqual(len(described), 1)
        self.assertEqual(dash.findall(described[0]), [])
        self.assertEqual(len(re.findall(r"\(S1\.[1-7]\) [^:;]+: ", described[0])), 6)
        supplement = MARK.sub("", self.supplement)
        rules = supplement[supplement.index("### S1.1.2 "):supplement.index("## S1.2 Programmatic access")]
        self.assertEqual(dash.findall(re.sub(r"(?m)^(\|[-|]+|---)$", "", rules)), [])
        for section in ("## S1.6 A worked genomics example",):
            start = supplement.index(section)
            end = supplement.find("\n## ", start + 5)
            self.assertEqual(dash.findall(re.sub(r"(?m)^(\|[-|]+|---)$", "", supplement[start:end if end > 0 else None])), [], section)


class TheWorkedExample(SimpleTestCase):

    def test_the_document_and_the_section_of_additional_file_1_hold_the_same_text(self):
        document = (ROOT / "docs" / "WORKED_EXAMPLE_RNA_SEQ.md").read_text(encoding="utf-8")
        supplement = (PAPER / "additional_file_1.md").read_text(encoding="utf-8")
        body = document[document.index("This example takes one public RNA-seq study"):]
        self.assertTrue(document.startswith("# A worked genomics example: from a GEO accession to the exported script\n\n"))
        self.assertEqual(supplement.count("## S1.6 A worked genomics example: from a GEO accession to the exported script\n"), 1)
        self.assertEqual(supplement.count(body), 1)
        for step in ("**1. The accession.**", "**2. The sample sheet, with the patient, and the upload.**", "**3. Without the patients.**",
                     "**4. Guardian's design check.**", "**5. The analysis.**", "**6. The export.**", "**What runs where.**"):
            self.assertEqual(body.count(step), 1, step)
        # the output that it shows holds the numbers of analysis A of the run of the article; the lines of the first run left the
        # section on 22 Dec 2026, and Table S1 says what the first run gave
        for run, times in ((A, 1), (A_FIRST, 0)):
            self.assertEqual(body.count(f"{{'genes_read': {run['genes_read']}, 'genes_kept': {run['genes_kept']}, 'genes_with_a_p_value': "
                                        f"{run['genes_with_a_p_value']}, 'genes_without_a_p_value': {run['genes_without_a_p_value']}, 'genes_called': "
                                        f"{run['genes_called']}}}"), times)
        self.assertIn("What the first run of the four analyses gave is in Table S1", body)
        self.assertIn(f"status 202; the engine edger_ql, the design paired, {A['samples']} samples of {A['patients']} patients\n"
                      "the request has become a job. The files and the results of a job are removed 24 hours after it ends.\n"
                      "the address of the job: status 200; done\n", body)
        self.assertIn(f"{A['genes_kept']} genes in results.csv\nThe script gives the results of the job for every gene.", body)
        # the output is that of a run through the composed stack, whose worker holds the packages of the article; the lines of the
        # first output left the section, and one sentence points to the table that says what the first run gave
        first, article = (dict(line.split()[:2] for line in run["versions"][2:]) for run in (A_FIRST, A))
        r = A["versions"][1].split()[2]
        self.assertIn(f"R version {r} (2024-06-14); edgeR {article['edgeR']}; limma {article['limma']}\n```", body)
        self.assertIn(f"\nThe output above is that of a run of 22 December 2026 through the composed stack of version 1.3.0, whose worker holds R {r} "
                      f"with edgeR {article['edgeR']} and limma {article['limma']} in the builds of the lock file: {A['genes_kept']:,} genes kept and "
                      f"{A['genes_called']:,} called, the numbers of analysis A of the run of the article, and the results of the exported script are "
                      "the stored file of that analysis, byte for byte. What the first run of the four analyses gave is in Table S1, under the "
                      "heading \"The first run and the run of the article\".\n", body)
        for gone in (f"edgeR {first['edgeR']}; limma {first['limma']}", "count_models_first_run/A_edger_paired/results.csv.gz", "of 15 December 2026",
                     f"{A_FIRST['genes_kept']} genes in results.csv"):
            self.assertNotIn(gone, body, gone)
        self.assertIn("is what that script printed on 22 December 2026 against the Docker Compose stack of this repository on one machine", body)
        self.assertNotEqual((A_FIRST["genes_kept"], A_FIRST["genes_called"]), (A["genes_kept"], A["genes_called"]))
        # the note under the plan stands before the run: what was expected, and that a difference is reported and not repaired
        plan = (STUDY / "ANALYSIS_PLAN_2026-12-14.md").read_text(encoding="utf-8")
        note = plan[plan.index("## A note added before the worked example was run through a site (18 December 2026,"):]
        self.assertIn(f"What is expected is the numbers of analysis A of the run of the article: {A['genes_kept']:,} genes kept and\n"
                      f"{A['genes_called']:,} genes called. A difference is reported and not repaired.", note)
        # the export: the count table as it was uploaded and the sample sheet of the answer, and nothing written by hand
        self.assertIn("counts.csv: GSE271517_Sample_Counts.csv.gz as it was uploaded, still gzipped\n"
                      f"samples.csv: the sample sheet of the answer, with the columns sample,condition,subject and {A['samples']} samples\n", body)
        self.assertIn("results.csv is the stored file of this analysis, byte for byte (count_models/A_edger_paired/results.csv.gz).\n", body)
        for run in ("count_models", "count_models_first_run"):
            self.assertTrue((STUDY / "outputs" / run / "A_edger_paired" / "results.csv.gz").is_file())
        flat = " ".join(body.split())
        self.assertIn("`samples.csv` (the columns `sample`, `condition` and `subject`) is in the answer as well: the sample sheet as the script "
                      f"reads it, made from the columns that the form named, for the {A['samples']} samples of the design. `counts.csv` is the count "
                      "table as it was uploaded, saved under that name and still gzipped. Nothing is renamed or written again by hand.", flat)
        for gone in ("which the example writes from the two uploaded files", "written from the two uploaded files"):
            self.assertNotIn(gone, flat)
        self.assertIn("genomics page of the web interface sends the same form to the same route and asks the same address of the job.", body)
        page = (ROOT / "frontend" / "src" / "pages" / "GenomicsAnalysisPage.jsx").read_text(encoding="utf-8")
        self.assertIn("`${API_BASE}/genomics/count-models/`", page)
        self.assertNotIn("differential-expression", page)
        self.assertIn("no model is fitted inside a request", body)

    def test_the_example_through_the_page_quotes_the_page_and_gives_the_numbers_of_analysis_a(self):
        document = (ROOT / "docs" / "WORKED_EXAMPLE_RNA_SEQ.md").read_text(encoding="utf-8")
        supplement = (PAPER / "additional_file_1.md").read_text(encoding="utf-8")
        part = document[document.index("### The same example through the genomics page\n"):]
        self.assertEqual(supplement.count(part), 1)                       # the section of Additional file 1 holds the same text
        self.assertEqual(part.count("### Which part of the application does each step\n"), 1)
        steps, table = part.split("### Which part of the application does each step\n")
        flat = " ".join(steps.split())
        page = (ROOT / "frontend" / "src" / "pages" / "GenomicsAnalysisPage.jsx").read_text(encoding="utf-8")
        page = " ".join(page.replace("&apos;", "'").split())
        # what the example says the page shows is what the page writes
        for label in ("Choose the count table", "Choose the sample sheet", "The column with the name of the sample", "The column with the condition",
                      "Compare the condition", "against the condition", "Check the design and run",
                      "A column of the sheet holds the subject (patient, animal or culture) of every sample", "The column with the subject",
                      "Run with this design", "Download the results (results.csv)", "Download the versions (session_info.txt)"):
            self.assertIn(f'"{label}"', flat, label)
            self.assertIn(label, page, label)
        for shown, written in (('"Guardian\'s design check: stopped"', "Guardian's design check: {guardian.design_check.outcome === 'passed' ? 'passed' : 'stopped'}"),
                               ('"The count model itself: not assessed by Guardian."', "The count model itself: {guardian.count_model.status}."),
                               ('"The job is done."', "done: 'The job is done.'"),
                               ('"Download the script (count_model_analysis.R)"', "Download the script ({answer.script_name})"),
                               ('"Download the sample sheet (samples.csv)"', "Download the sample sheet ({answer.sample_sheet_name})"),
                               ('"counts.csv is your count table, saved under that name: the script reads a table with commas or with tabs '
                                'between its cells, plain or gzipped."',
                                "counts.csv is your count table, saved under that name: the script reads a table with commas or with tabs "
                                "between its cells, plain or gzipped."),
                               ("genes called at a false discovery rate of", "genes called at a false discovery rate of {job.alpha}, of {job.summary.genes_kept} genes kept"),
                               ("genes with the smallest adjusted p-values, of", "genes with the smallest adjusted p-values, of ${results.length}; the file holds them all.")):
            self.assertIn(shown, flat, shown)
            self.assertIn(written, page, written)
        # the sentences of the checks are those of Guardian's design check, and the numbers those of the study and of analysis A
        data = SUMMARY["data"]
        for sentence in (f"The table holds raw counts: {A['genes_read']} genes by {data['samples']} samples, whole numbers of zero or more.",
                         f"Every condition has at least two samples: Metastasis {B['samples_of_each_tissue']['Metastasis']}, "
                         f"Primary_tumor {B['samples_of_each_tissue']['Primary_tumor']}.",
                         "The unit of analysis is not declared, so no model is fitted.",
                         f"The subject of every sample is given: {data['patients']} subjects for {data['samples']} samples.",
                         f"The design can be estimated: {A['patients'] + 1} coefficients for {A['samples']} samples.",
                         f"({B['samples']} samples of {B['patients']} subjects)", f"({A['samples']} samples of {A['patients']} subjects)",
                         f"on {A['samples']} samples of {A['patients']} subjects",
                         # what the page showed on 22 Dec 2026, against a stack whose worker holds the packages of the article
                         f"{A['genes_called']} genes called at a false discovery rate of 0.05, of {A['genes_kept']} genes kept "
                         f"({A['genes_read']} read; {A['genes_without_a_p_value']} without a p-value).",
                         f"The 200 genes with the smallest adjusted p-values, of {A['genes_kept']}; the file holds them all.",
                         f"{data['samples']} samples, columns gsm, sample_title, patient_id, fusion_gene, histology, tumor_type, metastasis, overall_survival."):
            self.assertIn(sentence, flat, sentence)
        self.assertIn("The files and the results of a job are removed 24 hours after it ends.", flat)
        # each of the two designs with its own samples and subjects
        self.assertIn(f"all samples with the subject as a random block ({B['samples']} samples of {B['patients']} subjects) and the paired design "
                      f"({A['samples']} samples of {A['patients']} subjects)", flat)
        # no column was chosen for the user: the sheet has neither of the two names that the page takes
        self.assertIn("It chooses no column: this sheet has none that is named `sample` or `condition`.", flat)
        self.assertIn("if (read.columns.includes('sample')) setSampleColumn('sample');", page)
        self.assertIn("if (read.columns.includes('condition')) setConditionColumn('condition');", page)
        self.assertEqual(page.count("read.columns.includes("), 2)
        # every quotation of the example is accounted for: 31 of them, and nothing is quoted that was not checked above
        quoted = re.findall(r'"([^"]+)"', flat)
        self.assertEqual(len(quoted), 31)
        checked = " | ".join([
            "Choose the count table", "Choose the sample sheet", "The column with the name of the sample", "The column with the condition",
            "Compare the condition", "against the condition", "Check the design and run",
            "A column of the sheet holds the subject (patient, animal or culture) of every sample", "The column with the subject",
            "Run with this design", "Download the results (results.csv)", "Download the versions (session_info.txt)",
            "Download the script (count_model_analysis.R)", "Download the sample sheet (samples.csv)",
            "counts.csv is your count table, saved under that name: the script reads a table with commas or with tabs between its cells, plain or "
            "gzipped.",
            "Guardian's design check: stopped", "Guardian's design check: passed",
            "The count model itself: not assessed by Guardian.", "The job is done.",
            "The files and the results of a job are removed 24 hours after it ends.",
            f"The table holds raw counts: {A['genes_read']} genes by {data['samples']} samples, whole numbers of zero or more.",
            f"Every condition has at least two samples: Metastasis {B['samples_of_each_tissue']['Metastasis']}, "
            f"Primary_tumor {B['samples_of_each_tissue']['Primary_tumor']}.",
            "The unit of analysis is not declared, so no model is fitted.",
            f"The subject of every sample is given: {data['patients']} subjects for {data['samples']} samples.",
            f"The design can be estimated: {A['patients'] + 1} coefficients for {A['samples']} samples.",
            f"paired, fitted by edger_ql, on {A['samples']} samples of {A['patients']} subjects",
            f"{A['genes_called']} genes called at a false discovery rate of 0.05, of {A['genes_kept']} genes kept ({A['genes_read']} read; "
            f"{A['genes_without_a_p_value']} without a p-value).",
            f"The 200 genes with the smallest adjusted p-values, of {A['genes_kept']}; the file holds them all.",
            f"Sample sheet: GSE271517_sample_assignment.csv, {data['samples']} samples, columns gsm, sample_title, patient_id, fusion_gene, histology, "
            "tumor_type, metastasis, overall_survival."]).split(" | ")
        self.assertEqual(sorted(set(quoted)), sorted(checked))
        self.assertEqual((quoted.count("Run with this design"), quoted.count("Check the design and run")), (2, 2))
        with open(STUDY / "data" / "GSE271517_sample_assignment.csv", encoding="utf-8") as handle:
            self.assertEqual(handle.readline().strip(), "gsm,sample_title,patient_id,fusion_gene,histology,tumor_type,metastasis,overall_survival")
        # the table of the workflow: its seven steps, and every file it names is there
        rows = [line for line in table.splitlines() if line.startswith("| ") and not line.startswith("| Step of the workflow")]
        self.assertEqual([row.split(" | ")[0][2:] for row in rows],
                         ["Public data", "Upload", "Sample annotation", "Design check", "Analysis", "Results", "Export"])
        named = re.findall(r"`((?:paper|frontend|backend)/[^`]+)`", table)
        self.assertEqual(len(named), 6)
        for file in named:
            self.assertTrue((ROOT / file).exists(), file)
        self.assertTrue((ROOT / "backend" / "core" / "services" / "genomics" / "count_model_runner.R").is_file())
        self.assertIn("`POST /api/v1/genomics/count-models/`", table)

    def test_the_example_script_goes_through_its_steps_against_the_route(self):
        """The example is run against the route as it is here: where R is installed the site runs the job (the task runs at
        once in a test), and where it is not the site says that the analysis was not run."""
        spec = importlib.util.spec_from_file_location("worked_example", STUDY / "worked_example.py")
        example = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(example)
        asked, looked = [], []

        def ask(server, fields, files):
            form = {**fields, **{name: SimpleUploadedFile(called, data) for name, (called, data) in files.items()}}
            answer = self.client.post(example.ROUTE, data=form)
            asked.append((sorted(fields), sorted((name, called) for name, (called, _data) in files.items()), answer.status_code))
            return answer.status_code, answer.json()

        def look(server, address):
            answer = self.client.get(address)
            looked.append(answer.status_code)
            return answer.status_code, answer.json()

        r_is_here = count_models.r_is_here()
        printed = io.StringIO()
        with tempfile.TemporaryDirectory() as jobs, override_settings(COUNT_MODELS_RUN_HERE=True, COUNT_MODEL_JOBS_DIR=Path(jobs)), \
                mock.patch.object(example, "ask", ask), mock.patch.object(example, "look", look), contextlib.redirect_stdout(printed):
            try:
                status = example.main("http://the-test-client")
            except SystemExit as stopped:
                self.fail(f"the worked example stopped: {stopped}")
        said = printed.getvalue()
        self.assertEqual(status, 0)
        the_two_files = [("counts", "GSE271517_Sample_Counts.csv.gz"), ("samples", "GSE271517_sample_assignment.csv")]
        named = ["against", "condition_column", "level", "sample_column"]
        self.assertEqual(asked, [(named, the_two_files, 422), (sorted(named + ["subject_column"]), the_two_files, 422),
                                 (sorted(named + ["subject_column", "design"]), the_two_files, 202 if r_is_here else 200)])
        self.assertEqual(looked, [200] if r_is_here else [])
        self.assertIn(f"{A['genes_read']} genes by {SUMMARY['data']['samples']} samples", said)
        self.assertIn("status 422; stopped by the check unit_of_analysis: The unit of analysis is not declared", said)
        self.assertIn("status 422; stopped by the check design: Subjects gave unequal sets of samples", said)
        self.assertIn("estimable: passed. The design can be estimated: 11 coefficients for 35 samples.", said)
        # what Guardian says of the request that runs, in its two parts and in their order, as the document shows it
        document = (ROOT / "docs" / "WORKED_EXAMPLE_RNA_SEQ.md").read_text(encoding="utf-8")
        for first, then in (("design checked by Guardian: passed", "raw_counts: passed."),
                            ("estimable: passed. The design can be estimated: 11 coefficients for 35 samples.", "the count model itself: not assessed by Guardian")):
            self.assertIn(f"   {first}\n   {then}", said)
            self.assertIn(f"\n{first}\n{then}", document)
        if r_is_here:
            # every line that the example printed stands in the document. The lines that the two stored runs share stand there in
            # the order in which they were printed. Four lines differ between the runs (the summary, the versions, the number of
            # genes of the exported script, and the stored file): the document has them for the run of the article and, kept under
            # that, for the first run.
            differ = ("{'genes_read'", "R version ", "Rscript --vanilla count_model_analysis.R:", "results.csv is the stored file")
            place, of_this_run = 0, []
            for line in said.splitlines():
                if not line.startswith("   "):
                    continue
                if line[3:].startswith(differ):
                    of_this_run.append(line[3:] + "\n" in document)
                else:
                    self.assertIn(line[3:] + "\n", document[place:], line)
                    place = document.index(line[3:] + "\n", place)
            # the R of this machine names the versions of one of the two stored runs, and the example compares with that run:
            # the first run's on the machine that made it, the article's in the image (the document shows that output first)
            here = example.the_stored_run_with([line for line in said.splitlines() if line.startswith("   R version ")][0].strip().split("; "))
            self.assertIsNotNone(here)
            run = A_FIRST if here.parent.parent.name == "count_models_first_run" else A
            # the document shows the four lines for the run of the article alone: they stand there when this machine's R is that
            # of the article, and not when it is that of the first run
            self.assertEqual(len(of_this_run), 4)
            self.assertEqual(set(of_this_run), {run is A})
            self.assertIn(f"'genes_kept': {run['genes_kept']}", said)
            self.assertIn(f"'genes_called': {run['genes_called']}", said)
            self.assertIn("   The script gives the results of the job for every gene.\n"
                          f"   results.csv is the stored file of this analysis, byte for byte ({here.parent.parent.name}/A_edger_paired/results.csv.gz).\nDONE", said)
            self.assertIn("   counts.csv: GSE271517_Sample_Counts.csv.gz as it was uploaded, still gzipped\n", said)
        else:
            self.assertIn("The analysis was not run here", said)
            self.assertIn("The design check, the design and the script are in the answer.", said)
