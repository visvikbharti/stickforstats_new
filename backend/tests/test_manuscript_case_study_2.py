"""
Case Study 2 of the manuscript, the RNA-seq study: every number of the passage is that of the stored summary.

The four analyses of the study were fixed before any was run, and their results are stored in
paper/replication/case_study_4/outputs/count_models/ (tests/test_the_rna_seq_study_by_four_count_models.py
holds summary.json to the results of every gene). These tests hold the manuscript to summary.json: the
passage, the abstract, Table 6, the conclusions and Fig. 6. The numbers of the per-gene analysis of the
first version are gone. The worked example of Additional file 1 and of docs/ is run against the route.
"""

import contextlib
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
A, B, C, D = (SUMMARY["analyses"][letter] for letter in "ABCD")
AGREEMENT = SUMMARY["agreement_of_the_log2_fold_changes"]
BOTH = SUMMARY["genes_called_by_both_analyses_of_a_pair"]
OLD = SUMMARY["calls_of_the_old_per_gene_tests"]
CHOSEN, T_TEST = OLD["the test chosen for each gene"], OLD["the t-test on every gene"]
MARK = re.compile(r"<!-- DRAFT, to be read by V\.B\..*?-->\n?", re.S)
N = r"([0-9][0-9,]*)"
RHO = r"(-?[0-9]\.[0-9]{3})"


def whole(text):
    return int(text.replace(",", ""))


class ThePassage(unittest.TestCase):

    def setUp(self):
        self.text = MARK.sub("", (PAPER / "manuscript.md").read_text(encoding="utf-8"))
        self.assertEqual(self.text.count("### Case Study 2: Synovial sarcoma RNA-seq --- count models with the patient in the design\n"), 1)
        self.passage = self.text[self.text.index("### Case Study 2: Synovial sarcoma RNA-seq"):self.text.index("### Case study summary")]

    def numbers(self, pattern, text=None):
        found = re.findall(pattern, self.passage if text is None else text)
        self.assertEqual(len(found), 1, pattern)
        return found[0] if isinstance(found[0], tuple) else (found[0],)

    def test_the_samples_and_the_patients(self):
        data = SUMMARY["data"]
        found = self.numbers(r"raw RNA-seq counts of " + N + r" synovial-sarcoma tumours from " + N + r" patients \(Chen et al\., \*Adv Sci\* 2024\): "
                             + N + r" primary tumours and " + N + r" metastases\. The " + N + r" samples are not " + N + r" independent observations: " + N
                             + r" patients gave both a primary tumour and a metastasis \(" + N + r" samples\), " + N + r" gave a primary tumour only and "
                             + N + r" a metastasis only\.")
        self.assertEqual([whole(number) for number in found], [
            data["samples"], data["patients"], B["samples_of_each_tissue"]["Primary_tumor"], B["samples_of_each_tissue"]["Metastasis"],
            data["samples"], data["samples"], data["patients_with_both_tissues"], A["samples"], data["patients_with_a_primary_only"],
            data["patients_with_a_metastasis_only"]])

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
        self.assertIn(f"with R {D['versions'][1].split()[2]}, edgeR {versions['edgeR']} [52], DESeq2 {versions['DESeq2']} [53] and limma "
                      f"{versions['limma']} [54,55].", self.passage)
        for row in (A, B, C):
            self.assertEqual(row["versions"][1:4], D["versions"][1:4])

    def test_how_far_the_four_agree(self):
        found = self.numbers(r"is " + RHO + r" between the two paired analyses \(A and D, " + N + r" genes\), " + RHO + r" between A and B and " + RHO
                             + r" between B and D \(" + N + r" genes each\), " + RHO + r" between B and C \(" + N + r" genes\), and " + RHO
                             + r" between A and C and " + RHO + r" between C and D \(" + N + r" genes each\) \(Fig\. 6\)\.")
        def rho(pair):
            return f"{AGREEMENT[pair]['spearman_rho']:.3f}"
        def genes(pair):
            return f"{AGREEMENT[pair]['genes_kept_in_both']:,}"
        self.assertEqual(list(found), [rho("A and D"), genes("A and D"), rho("A and B"), rho("B and D"), genes("A and B"), rho("B and C"), genes("B and C"),
                                       rho("A and C"), rho("C and D"), genes("A and C")])
        self.assertEqual((genes("B and D"), genes("C and D")), (genes("A and B"), genes("A and C")))
        called = self.numbers(r"differ in how many genes they call: " + N + r" \(A\) and " + N + r" \(D\), and " + N + r" genes are called by both\.")
        self.assertEqual([whole(number) for number in called], [A["genes_called"], D["genes_called"], BOTH["A and D"]["called_in_both"]])
        # "by both": each of the two calls them, so they are no more than either calls
        self.assertLessEqual(BOTH["A and D"]["called_in_both"], min(A["genes_called"], D["genes_called"]))
        self.assertIn("The fold changes of C are nearly unrelated to those of A and D; C holds other patients, so this does not show what the pairing "
                      "changes (Limitations).", self.passage)

    def test_what_the_case_study_shows_and_what_it_does_not(self):
        start = self.passage.index("**What this case study shows, and what it does not.**")
        paragraph = self.passage[start:self.passage.index("\n\n", start)]
        found = self.numbers(r"the per-gene analysis of the first version is stopped: " + N + r" observations come from " + N + r" units\. Of its " + N
                             + r" calls, " + N + r" keep their call in A and " + N + r" in B; of the " + N + r" calls of the t-test on every gene, " + N
                             + r" and " + N + r"\.", paragraph)
        self.assertEqual([whole(number) for number in found], [
            SUMMARY["data"]["samples"], SUMMARY["data"]["patients"], CHOSEN["calls"], CHOSEN["A"]["keep_their_call"], CHOSEN["B"]["keep_their_call"],
            T_TEST["calls"], T_TEST["A"]["keep_their_call"], T_TEST["B"]["keep_their_call"]])
        self.assertIn("The answer depends on the design and on the engine, and both are named in the answer and in the exported script.", paragraph)
        self.assertTrue(paragraph.endswith("We draw no conclusion on the biology of metastasis from these lists of genes, and none on which engine is right."))
        # the passage ends in that paragraph and the figure, and says of no engine that it is the right one
        self.assertEqual(self.passage[start + len(paragraph):].strip().count("\n\n"), 0)
        for claimed in ("is the right", "is correct", "more reliable", "should be preferred", "biologically"):
            self.assertNotIn(claimed, self.passage)

    def test_the_three_limits_of_the_case_study(self):
        limitations = self.text[self.text.index("### Limitations"):self.text.index("## Conclusions")]
        found = self.numbers(r"Three further limits are those of the RNA-seq study of Case Study 2 itself\. On the same samples and the same design the two engines call "
                             r"different numbers of genes, " + N + r" and " + N + r", and we do not say which is right\. One patient gives " + N + r" of the "
                             + N + r" samples of the paired analyses, and the samples of one patient and tissue are treated as replicates of each other\. "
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
                             r"are those of that version, which is archived \(DOI 10\.5281/zenodo\.21797621\); they are kept with the replication package, "
                             r"and the script that made them is in the archive\. Of the " + N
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

    def test_the_abstract_table_6_and_the_conclusions(self):
        abstract = self.text[self.text.index("## Abstract"):self.text.index("## Keywords")]
        found = self.numbers(r"For a synovial-sarcoma RNA-seq study of " + N + r" samples from " + N + r" patients \(GSE271517\).*?with edgeR and the paired "
                             r"design on the " + N + r" patients who gave both tissues, " + N + r" of " + N + r" genes are called at a false discovery rate of "
                             r"5%, and of the " + N + r" genes that the per-gene tests of the first version of this article called, " + N + r" keep their call\.",
                             abstract)
        self.assertEqual([whole(number) for number in found], [SUMMARY["data"]["samples"], SUMMARY["data"]["patients"], A["patients"], A["genes_called"],
                                                               A["genes_kept"], CHOSEN["calls"], CHOSEN["A"]["keep_their_call"]])
        row = self.numbers(r"\| Synovial sarcoma RNA-seq \[40\] \| Repeated units: " + N + r" samples of " + N + r" patients, " + N + r" of them with both tissues \|", self.text)
        self.assertEqual([whole(number) for number in row], [SUMMARY["data"]["samples"], SUMMARY["data"]["patients"], SUMMARY["data"]["patients_with_both_tissues"]])
        twice = re.findall(r"of the " + N + r" genes that the per-gene tests of the first version called(?: in one study)?, " + N
                           + r" keep their call in the paired analysis\.", self.text)
        self.assertEqual([[whole(number) for number in pair] for pair in twice], [[CHOSEN["calls"], CHOSEN["A"]["keep_their_call"]]] * 2)
        limitation = self.numbers(r"GSE271517 comprises " + N + r" tumour samples from " + N + r" patients, " + N + r" of whom gave both tissues", self.text)
        self.assertEqual([whole(number) for number in limitation], [SUMMARY["data"]["samples"], SUMMARY["data"]["patients"], SUMMARY["data"]["patients_with_both_tissues"]])

    def test_the_numbers_of_the_per_gene_analysis_of_the_first_version_are_gone(self):
        for gone in ("27,221", "90.5", "89.6", "24,648", "24,391", "2,394", "553 genes", "for 553", "MKI67", "TOP2A", "Group A", "Group B",
                     "verdict-flipped", "479 rescued", "n = 479", "rerouted **", "Guardian-augmented vs naive", "per-gene assumption checking at scale",
                     "cascade rate"):
            self.assertNotIn(gone, self.text)
        self.assertIn("That analysis is withdrawn.", self.passage)

    def test_fig_6_and_the_four_references(self):
        captions = re.findall(r"!\[\*\*Fig\. 6\. (.*?)\]\((figures/[^)]*)\)", self.text)
        self.assertEqual(len(captions), 1)
        caption, file = captions[0]
        self.assertTrue(caption.startswith("Case Study 2: how far the four analyses agree.** Spearman's rho of the log2 fold changes of metastasis against primary tumour"))
        self.assertIn(f"A: edgeR, paired, the {A['samples']} samples of the {A['patients']} patients with both tissues. B: limma-voom with the patient as a "
                      f"random block, all {B['samples']} samples. C: edgeR, independent, one sample of each of the {C['patients']} patients with one tissue. "
                      "D: DESeq2, paired, the samples of A.", caption)
        self.assertEqual(file, "figures/fig6_case_study_2.png")
        self.assertTrue((PAPER / file).is_file())
        self.assertFalse((PAPER / "figures" / "fig6_genomics_case_study.png").exists())
        body = self.text[:self.text.index("## References")]
        for number, begins in ((52, "Robinson MD, McCarthy DJ, Smyth GK. edgeR:"), (53, "Love MI, Huber W, Anders S. Moderated estimation"),
                               (54, "Law CW, Chen Y, Shi W, Smyth GK. voom:"), (55, "Smyth GK, Michaud J, Scott HS. Use of within-array replicate spots")):
            self.assertEqual(len(re.findall(rf"(?m)^{number}\. {re.escape(begins)}", self.text)), 1, number)
            self.assertRegex(body, rf"\[(?:[0-9]+,)*{number}(?:,[0-9]+)*\]")
        self.assertEqual(re.findall(r"(?m)^([0-9]+)\. ", self.text[self.text.index("## References"):])[-4:], ["52", "53", "54", "55"])


try:
    import matplotlib  # noqa: F401  (the figure script needs it; the server does not)
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False


@unittest.skipUnless(HAS_MATPLOTLIB, "matplotlib is not installed here")
class Fig6(unittest.TestCase):

    def test_it_draws_the_six_correlations_of_the_summary(self):
        import tempfile
        spec = importlib.util.spec_from_file_location("generate_figures", ROOT / "paper" / "plos_compbio" / "figures" / "generate_figures.py")
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        with tempfile.TemporaryDirectory() as folder:
            drawn = script.fig6_case_study_2(folder)
            self.assertEqual(sorted(path.name for path in Path(folder).iterdir()), ["fig6_case_study_2.pdf", "fig6_case_study_2.png"])
        self.assertEqual(drawn, [(pair.replace(" and ", " – "), row["spearman_rho"]) for pair, row in AGREEMENT.items()])
        self.assertEqual(len(drawn), 6)
        source = (ROOT / "paper" / "plos_compbio" / "figures" / "generate_figures.py").read_text(encoding="utf-8")
        function = source[source.index("def fig6_case_study_2"):source.index("if __name__ == '__main__':")]
        for gone in ("annotate(", "set_title(", "fig6_genomics_case_study"):
            self.assertNotIn(gone, function)
        self.assertNotIn("def fig6_genomics_case_study", source)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class TheWorkedExample(SimpleTestCase):

    def test_the_document_and_the_section_of_additional_file_1_hold_the_same_text(self):
        document = (ROOT / "docs" / "WORKED_EXAMPLE_RNA_SEQ.md").read_text(encoding="utf-8")
        supplement = (PAPER / "additional_file_1.md").read_text(encoding="utf-8")
        body = document[document.index("This example takes one public RNA-seq study"):]
        self.assertTrue(document.startswith("# A worked genomics example: from a GEO accession to the exported script\n\n"))
        self.assertEqual(supplement.count("## S1.7 A worked genomics example: from a GEO accession to the exported script\n"), 1)
        self.assertEqual(supplement.count(body), 1)
        for step in ("**1. The accession.**", "**2. The sample sheet, with the patient, and the upload.**", "**3. Without the patients.**",
                     "**4. Guardian's design check.**", "**5. The analysis.**", "**6. The export.**", "**What runs where.**"):
            self.assertEqual(body.count(step), 1, step)
        # the output that it shows holds the numbers of analysis A
        self.assertIn(f"{{'genes_read': {A['genes_read']}, 'genes_kept': {A['genes_kept']}, 'genes_with_a_p_value': {A['genes_with_a_p_value']}, "
                      f"'genes_without_a_p_value': {A['genes_without_a_p_value']}, 'genes_called': {A['genes_called']}}}", body)
        self.assertIn(f"status 202; the engine edger_ql, the design paired, {A['samples']} samples of {A['patients']} patients\n"
                      "the request has become a job. The files and the results of a job are removed 24 hours after it ends.\n"
                      "the address of the job: status 200; done\n", body)
        self.assertIn(f"{A['genes_kept']} genes in results.csv\nThe script gives the results of the job for every gene.", body)
        # the export: the count table as it was uploaded and the sample sheet of the answer, and nothing written by hand
        self.assertIn("counts.csv: GSE271517_Sample_Counts.csv.gz as it was uploaded, still gzipped\n"
                      f"samples.csv: the sample sheet of the answer, with the columns sample,condition,subject and {A['samples']} samples\n", body)
        self.assertIn("results.csv is the stored file of this analysis, byte for byte (A_edger_paired/results.csv.gz).\n", body)
        self.assertTrue((STUDY / "outputs" / "count_models" / "A_edger_paired" / "results.csv.gz").is_file())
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
                               ('"counts.csv is your count table, saved under that name: the script reads a table with commas between its cells, '
                                'plain or gzipped, and a table with tabs has to be saved with commas first."',
                                "counts.csv is your count table, saved under that name: the script reads a table with commas between its cells, "
                                "plain or gzipped, and a table with tabs has to be saved with commas first."),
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
                         f"{A['genes_called']} genes called at a false discovery rate of 0.05, of {A['genes_kept']} genes kept ({A['genes_read']} read; "
                         f"{A['genes_without_a_p_value']} without a p-value).",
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
            "counts.csv is your count table, saved under that name: the script reads a table with commas between its cells, plain or gzipped, "
            "and a table with tabs has to be saved with commas first.",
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
            # every line that the example printed stands in the document, in the order in which it was printed
            place = 0
            for line in said.splitlines():
                if line.startswith("   "):
                    self.assertIn(line[3:] + "\n", document[place:], line)
                    place = document.index(line[3:] + "\n", place)
            self.assertIn(f"'genes_kept': {A['genes_kept']}", said)
            self.assertIn(f"'genes_called': {A['genes_called']}", said)
            self.assertIn("   The script gives the results of the job for every gene.\n"
                          "   results.csv is the stored file of this analysis, byte for byte (A_edger_paired/results.csv.gz).\nDONE", said)
            self.assertIn("   counts.csv: GSE271517_Sample_Counts.csv.gz as it was uploaded, still gzipped\n", said)
        else:
            self.assertIn("The analysis was not run here", said)
            self.assertIn("The design check, the design and the script are in the answer.", said)
