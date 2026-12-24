# The RNA-seq study (GSE271517) by four count-model analyses: the analysis plan

This plan was fixed on 14 December 2026 at 15:10 IST, before any of its four analyses was run, and
this file was committed before the first of them was run. Nothing of it is changed after a result
has been seen.

## The plan

The data are GSE271517: 91 samples from 55 patients. 10 patients gave both a primary tumour and a
metastasis (35 samples), 39 gave a primary only, 6 a metastasis only. The contrast is metastasis
against primary. These four analyses are fixed now, and all four are reported whatever they show:

| | Samples | Engine and design | What it answers |
|---|---|---|---|
| A | the 35 samples of the 10 patients with both tissues | edgeR, paired (patient and tissue) | a negative binomial GLM that takes the pairing |
| B | all 91 samples | limma-voom, patient as a random block | the same contrast with every sample |
| C | one sample from each of the 45 patients with a single tissue (the first by accession) | edgeR, independent | the evidence between patients alone |
| D | as A | DESeq2, paired | that the two negative binomial GLMs agree |

Genes are kept by `filterByExpr` on the design of each analysis. The false discovery rate is 5%
(Benjamini-Hochberg). Reported: the genes tested and the genes called in each analysis, the
agreement of the log2 fold changes between the four, and how many calls of the old per-gene tests
keep their call. The old numbers (1,006, 1,411, 553 flips) are retired.

## How each word of the plan is read

Written on 14 December 2026 at 18:45 IST. By then the data had been opened only to see their form
(item 1) and the old output only to count its calls (item 7). No analysis had been run.

1. **The data.** `data/GSE271517_Sample_Counts.csv.gz` (MD5 `305be1592dd5f00670aab55c6c0375c9`)
   holds 63,677 genes by 91 samples, and every cell is a whole number of zero or more. Its columns
   are the 91 sample titles of `data/GSE271517_sample_assignment.csv`, in the order of that file,
   which gives each sample its accession (`gsm`), its patient (`patient_id`) and its tissue
   (`tumor_type`: `Primary_tumor` or `Metastasis`).
2. **A patient with both tissues** has at least one sample of each. Analyses A and D use every
   sample of these patients.
3. **The first by accession** is, among the samples of a patient, the one with the smallest
   number in its GEO accession.
4. **The engines** are run by the count-model runner of this repository
   (`backend/core/services/genomics/count_model_runner.R`), each from the script that the genomics
   service writes for the request (`backend/core/services/genomics/count_models.py`). The
   settings of each engine are the runner's, as its head describes them.
5. **Tested** means kept by `filterByExpr`. **Called** means a Benjamini-Hochberg adjusted p-value
   below 0.05 among the genes kept in that analysis. A gene that an engine returns without a
   p-value counts as tested and is not called; their number is reported.
6. **The agreement of the log2 fold changes** is Spearman's rho, for each of the six pairs of
   analyses, over the genes kept in both.
7. **The calls of the old per-gene tests** are the genes with an adjusted p-value below 0.05 in
   `outputs/D_guardian_vs_naive.csv`: 1,411 by the test that was chosen for each gene (column
   `adjusted_p_value`) and 1,006 by the t-test on every gene (column `naive_adjusted_p`). An old
   call **keeps its call** in A or in B if the gene is called there and its log2 fold change has
   the sign that it has in that file (column `log2_fold_change`). Reported beside it: how many of
   the old calls were tested there, and how many were called there whatever the sign.
8. **The versions** of R and of the packages are reported as the runner writes them.

## A note added after the results were seen (14 December 2026, 23:56 IST)

The plan above was fixed and committed before any of its analyses was run. Nothing in it is
changed, and its four analyses and their results stand as they were reported.

Two things are reported that the plan did not name. They were chosen after the results of the
four analyses had been seen, and they are said here to be so:

1. **The genes that both analyses of a pair call**, for each of the six pairs, and how many of
   them change in the same direction in both.
2. **The most samples that one patient gives** to an analysis.

Both are computed from the stored results of the four analyses, and from the samples that their
stored scripts name, by `paper/replication/case_study_4_genomics.py`. They stand in
`outputs/count_models/summary.json` under `genes_called_by_both_analyses_of_a_pair` and, for
each analysis, `most_samples_of_one_patient`. No analysis was run for them.

**Added on 15 December 2026.** One more number is reported that the plan did not name. It was
chosen after the results had been seen: for each of the six pairs, the number of genes that both
analyses would call if their two lists were unrelated. It is the number of genes that the first
calls, multiplied by the number that the second calls, both counted among the genes kept in both,
and divided by the number of genes kept in both. It stands in `outputs/count_models/summary.json`
under `expected_in_both_if_unrelated`, with the two counts beside it (`called_by_the_first`,
`called_by_the_second`). No analysis was run for it.

## A note added before the analyses were run again (15 December 2026, 16:28 IST)

The first run of the four analyses, of which the note above speaks, used R 4.4.1, edgeR 4.2.2,
limma 3.60.6 and DESeq2 1.44.0. They were the packages of the machine on which it was run.

The conda channels (conda-forge and bioconda) hold no build of these versions of the three
packages. So a reader could not make that environment from one file, and the site could not
install it without compiling the packages.

The four analyses are therefore run again, unchanged in every other respect: the same samples,
the same designs, the same filter and the same false discovery rate. They are run in the
environment of `environment.yml`, with the builds for R 4.4 that the channels hold:

    R 4.4.1, edgeR 4.4.0, limma 3.62.0, DESeq2 1.46.0

The numbers of the article are those of that run, whatever they show. The results of the first
run stay in the repository, and they are reported beside the new ones in Additional file 1.

This was decided on 15 December 2026 at 13:27 IST, before the new environment was made and
before any analysis was run in it. This note was committed before either. If the solver of the
environment gives another version than the note names, a dated line under this one says so
before any analysis is run.

## A note added before the worked example was run through a site (18 December 2026, 14:37 IST)

The worked example of Additional file 1 (section S1.7, `worked_example.py`) is run once through a
site with the image of the article: the composed stack of this repository on one machine, whose
backend image holds R and the three packages in the builds of `environment.linux-64.lock`. The
example reaches the site through the route of the genomics page. Additional file 1 shows the
output of that run, whatever it is.

What is expected is the numbers of analysis A of the run of the article: 28,136 genes kept and
107 genes called. A difference is reported and not repaired.

The output that section S1.7 showed until now was made with the packages of the first run. It
is kept beside the new one, and named as that.

This note was committed before the stack was started and before the example was run.

## A note added before the four analyses were run once more in the image of the release candidate (22 December 2026, 22:02 IST)

The four analyses of this plan are run once more, each once, in the image of the release candidate
of version 1.3.0, whose R and whose three packages are the builds of `environment.linux-64.lock`.
Nothing else changes: the same samples, the same designs, the same filter and the same false
discovery rate.

The run is made to be compared with the stored results of the run of the article
(`outputs/count_models/`), and for nothing else. The numbers of the article stay those of the stored
run, whatever this run gives.

What is expected is that every result of this run equals its stored file byte for byte. If one
differs, no number of the article is changed: the difference is reported.

The worked example of Additional file 1 is then run once through the composed stack of the release
candidate, by its script, and once through the genomics page in a browser, so that both show the
numbers of analysis A of the run of the article (28,136 genes kept, 107 called).

This note was committed before the image was started and before any analysis was run in it. If the
image that is used is not built from the archive of the candidate itself, a dated line under this
note says which image it is, before any analysis is run.

A line added on 22 December 2026, 22:49 IST, before any analysis was run: the image of the candidate
could not be built from its archive today, because Docker on this machine did not reach the
registry for the base images. The run uses the image that was built on 18 December 2026 from the
same Dockerfile and the same two lock files (`backend/Dockerfile`, `backend/requirements.txt`,
`environment.linux-64.lock`; none of the three has changed since), which therefore holds the same R
and the same builds of the three packages. The scripts that are run are those of the archive of the
candidate, in a copy of it, so that the stored results are not touched.

## A note added on 23 December 2026: what existed of these data before the plan

The plan above is unchanged. This note says what the repository held of GSE271517 when the plan was
committed (14 December 2026, 19:00 IST), because the sentence "No analysis had been run" under "How
each word of the plan is read" is true of the four analyses of the plan and is not true of the data.
The authors knew the results below when they wrote the plan.

| What | Committed | Samples | Design | Engine | Genes called at an FDR of 5% |
|---|---|---|---|---|---|
| `outputs/C_full_deseq2_results.csv` | 7 May 2026 | all 91 | the tissue alone | pyDESeq2 | 1,781 of 27,221 kept |
| `outputs/C_patient_level_sensitivity.md` | 7 May 2026 | 55, one from each patient (the primary tumour where a patient gave both) | the tissue alone | pyDESeq2 | 704 |
| `outputs/D_guardian_vs_naive.csv`, the per-gene tests of version 1.2.0 | 7 May 2026 | all 91 | every sample as independent | a test for each gene, and a t-test on every gene | 1,411 and 1,006 |
| `outputs/threeway/` | 24 June 2026 | all 91 | the tissue alone, no patient and no block | DESeq2, edgeR and limma-voom in R | 1,782, 2,506 and 964 |

None of the four analyses of the plan had been run in its samples, its design and its engine. No
earlier analysis used the 35 samples of the 10 patients with both tissues (A and D), and none had
the patient in its design. limma-voom had been run on the 91 samples of B without the block. The
analysis of one sample for each patient is of the kind of C, with 55 samples and another engine.

The series had been chosen on 7 May 2026 for the submitted version of the article, among the
candidate series of a search of GEO whose records are kept in `evidence/`; the audit log of that
day gives the reasons: its topic, and at least 20 samples in each group. The submitted version
reported the per-gene tests alone. The earlier files stay in this folder.
