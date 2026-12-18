# A worked genomics example: from a GEO accession to the exported script

This example takes one public RNA-seq study from its accession to the exported script of its analysis. It is the study of
Case Study 2 of the article. Every step is carried out by `paper/replication/case_study_4/worked_example.py`, and the output shown
is what that script printed on 18 December 2026 against the Docker Compose stack of this repository on one machine, whose
backend image holds R and the packages of the article. The script was run from a container of the same image
(`python worked_example.py http://backend:8000`), so that the exported script of step 6 was run by the same R.

**What is needed.** A running StickForStats server (a local one is enough: `python manage.py runserver` in `backend/`, or the
Docker Compose stack), Python for the example script, and, for steps 5 and 6, R with the packages edgeR, limma, DESeq2 and
jsonlite: on a server that runs count models (the setting `COUNT_MODELS_RUN_HERE`) for step 5, and on the machine that runs the
exported script for step 6.

**1. The accession.** GSE271517 at the NCBI Gene Expression Omnibus: synovial sarcoma, 91 tumours of 55 patients (Chen et al.
2024). Among its supplementary files the series offers a table of raw counts, `GSE271517_Sample_Counts.csv.gz`. The replication
package holds the file as it was downloaded (`paper/replication/case_study_4/data/`), and the example checks its MD5.

```
GSE271517_Sample_Counts.csv.gz: 63677 genes by 91 samples (MD5 305be1592dd5f00670aab55c6c0375c9)
GSE271517_sample_assignment.csv: 91 samples of 55 patients
```

**2. The sample sheet, with the patient, and the upload.** A count model has to be told which samples come from the same
patient. The sample records of the accession give, for every sample, its title (which is its column in the table of counts), its
patient and its tissue; `data/GSE271517_sample_assignment.csv` holds them (the columns `gsm`, `sample_title`, `patient_id` and
`tumor_type`, and four more). The request to `POST /api/v1/genomics/count-models/` is a form with two files, and both are
uploaded as they are: the count table, gzipped as it was downloaded, and the sample sheet. The form names the columns of the
sheet that hold the sample and the condition (the tissue), and the two conditions that are compared, metastasis against primary
tumour:

```
counts: GSE271517_Sample_Counts.csv.gz, gzipped as it was downloaded; samples: GSE271517_sample_assignment.csv; 3.3 MB together
the sample is the column sample_title of the sheet, the condition its column tumor_type
```

**3. Without the patients.** Sent without the column of the patient, the request is not run:

```
status 422; stopped by the check unit_of_analysis: The unit of analysis is not declared, so no model is fitted. Send "subjects": the patient, animal or culture that each sample comes from, one for every sample, in the order of the samples. If every sample comes from another one, send "declared_independent": true instead.
```

**4. Guardian's design check.** With the patient of every sample the first three of its five checks pass. The fourth stops the
request, because the patients gave unequal sets of samples, and the answer offers the two designs that take that into account:

```
status 422; stopped by the check design: Subjects gave unequal sets of samples, so the request names the design in "design". "random_block": all samples, with the subject as a random block (91 samples of 55 subjects). "paired": the samples of the subjects who gave every condition, with the subject and the condition in the model (35 samples of 10 subjects).
```

**5. The analysis.** The request names the paired design. Guardian's design check is passed in its five checks, and the request
becomes a job: no model is fitted inside a request. The answer gives the address of the job, and the example asks that address
until the job has ended. edgeR is run by a worker of the site on the samples of the patients who gave both tissues, and the
address then holds the results of every gene, the diagnostics and the versions:

```
design checked by Guardian: passed
raw_counts: passed. The table holds raw counts: 63677 genes by 91 samples, whole numbers of zero or more.
replicates: passed. Every condition has at least two samples: Metastasis 36, Primary_tumor 55.
unit_of_analysis: passed. The subject of every sample is given: 55 subjects for 91 samples.
design: passed. Subjects gave unequal sets of samples. The request names the design: the samples of the subjects who gave every condition, with the subject and the condition in the model (35 samples of 10 subjects).
estimable: passed. The design can be estimated: 11 coefficients for 35 samples.
the count model itself: not assessed by Guardian
status 202; the engine edger_ql, the design paired, 35 samples of 10 patients
the request has become a job. The files and the results of a job are removed 24 hours after it ends.
the address of the job: status 200; done
{'genes_read': 63677, 'genes_kept': 28136, 'genes_with_a_p_value': 28136, 'genes_without_a_p_value': 0, 'genes_called': 107}
R version 4.4.1 (2024-06-14); edgeR 4.4.0; limma 3.62.0
```

**6. The export.** The answer also holds the script of the analysis, `count_model_analysis.R`: the count-model runner of the
site with the design of this request written under it. It reads two files that stand beside it. `samples.csv` (the columns
`sample`, `condition` and `subject`) is in the answer as well: the sample sheet as the script reads it, made from the columns
that the form named, for the 35 samples of the design. `counts.csv` is the count table as it was uploaded, saved under that
name and still gzipped. Nothing is renamed or written again by hand. Run by `Rscript --vanilla count_model_analysis.R`, the
script writes `results.csv`, `diagnostics.json` and `session_info.txt`, outside the site:

```
counts.csv: GSE271517_Sample_Counts.csv.gz as it was uploaded, still gzipped
samples.csv: the sample sheet of the answer, with the columns sample,condition,subject and 35 samples
Rscript --vanilla count_model_analysis.R: 28136 genes in results.csv
The script gives the results of the job for every gene.
results.csv is the stored file of this analysis, byte for byte (count_models/A_edger_paired/results.csv.gz).
```

The output above is that of a site with the image of the article (R 4.4.1, edgeR 4.4.0, limma 3.62.0): 28,136 genes kept and 107 called, the numbers of analysis A of the run of the article, and the results of the exported script are the stored file of that run, byte for byte. The first output of this example, of 15 December 2026, was made on a site with the packages of the first run of the four analyses (R 4.4.1, edgeR 4.2.2, limma 3.60.6). It is kept here beside the new one, in the lines in which the two differ:

```
{'genes_read': 63677, 'genes_kept': 28141, 'genes_with_a_p_value': 28141, 'genes_without_a_p_value': 0, 'genes_called': 111}
R version 4.4.1 (2024-06-14); edgeR 4.2.2; limma 3.60.6
Rscript --vanilla count_model_analysis.R: 28141 genes in results.csv
results.csv is the stored file of this analysis, byte for byte (count_models_first_run/A_edger_paired/results.csv.gz).
```

The two runs are set side by side in Additional file 1, under the heading "The first run and the run of the article".

**What runs where.** Guardian's design check, with its five checks, and the choice of the design run in the request, on the
server. The model runs as a job of a worker with R, on a server that runs count models; the files and the results of a job are
removed 24 hours after it ends. A server that does not run count models answers with the design check, the design and the
script, and says that the analysis was not run there, so that the model is run from the script. The steps above go through the API; the
genomics page of the web interface sends the same form to the same route and asks the same address of the job.

### The same example through the genomics page

The same study was taken through the genomics page of the web interface (`/genomics-analysis`) on 15 December 2026, in a
browser, against a local server of this version that runs count models. That server had the packages of the first run
of the four analyses, so the numbers of step 6 below are those of the first run. Each step is given with what the page showed.

1. **The two files.** "Choose the count table": `GSE271517_Sample_Counts.csv.gz`, gzipped as it was downloaded. "Choose the
   sample sheet": `GSE271517_sample_assignment.csv`. The page reads the sheet and says: "Sample sheet:
   GSE271517_sample_assignment.csv, 91 samples, columns gsm, sample_title, patient_id, fusion_gene, histology, tumor_type,
   metastasis, overall_survival." It chooses no column: this sheet has none that is named `sample` or `condition`.
2. **What the samples are.** "The column with the name of the sample": `sample_title`. "The column with the condition":
   `tumor_type`. "Compare the condition": `Metastasis`; "against the condition": `Primary_tumor`. Of the subject nothing is
   declared yet: neither statement is ticked beforehand.
3. **Without the patients.** "Check the design and run". The page shows "Guardian's design check: stopped". The first two
   checks are passed ("The table holds raw counts: 63677 genes by 91 samples, whole numbers of zero or more."; "Every
   condition has at least two samples: Metastasis 36, Primary_tumor 55."); the third is not passed ("The unit of analysis is
   not declared, so no model is fitted."); the fourth and the fifth are not reached. Under the checks: "The count model
   itself: not assessed by Guardian." Nothing was run.
4. **With the patients.** "A column of the sheet holds the subject (patient, animal or culture) of every sample", and "The
   column with the subject": `patient_id`. "Check the design and run". The third check is passed ("The subject of every
   sample is given: 55 subjects for 91 samples."), and the fourth stops the request: the patients gave unequal sets of
   samples. The page offers the two designs, all samples with the subject as a random block (91 samples of 55 subjects) and
   the paired design (35 samples of 10 subjects), and "Run with this design" cannot be pressed until one is chosen.
5. **The analysis.** The paired design is chosen; "Run with this design". The page shows "Guardian's design check: passed",
   all five checks passed ("The design can be estimated: 11 coefficients for 35 samples."), the design ("paired, fitted by
   edger_ql, on 35 samples of 10 subjects"), and the state of the job until it reads "The job is done." with "The files and
   the results of a job are removed 24 hours after it ends."
6. **The results.** "111 genes called at a false discovery rate of 0.05, of 28141 genes kept (63677 read; 0 without a
   p-value)." A table of the genes, "The 200 genes with the smallest adjusted p-values, of 28141; the file holds them all.",
   the diagnostics, and the versions, which begin with R version 4.4.1.
7. **The export.** Under the job, two buttons: "Download the script (count_model_analysis.R)" and "Download the sample sheet
   (samples.csv)". The script is the one of step 6 of the example above, and the sample sheet is its `samples.csv`: the 35
   samples of the design under the names `sample`, `condition` and `subject`. Under the two buttons the page says what else
   stands beside the script: "counts.csv is your count table, saved under that name: the script reads a table with commas
   or with tabs between its cells, plain or gzipped." With the results, two
   more: "Download the results (results.csv)" and "Download the versions (session_info.txt)". What the two buttons under
   the job hand over was read in the page: beside the count table as it was uploaded, that script and that sheet give the
   stored results of this analysis.

### Which part of the application does each step

| Step of the workflow | What is done | The part that does it |
|---|---|---|
| Public data | The count table is downloaded from the accession, and the sample sheet with the patient of every sample is made from its sample records | Outside the application. The replication package holds both files (`paper/replication/case_study_4/data/`), and `paper/replication/case_study_4_genomics.py` downloads the count table when it is not there |
| Upload | The two files are chosen and sent as a form | The genomics page (`frontend/src/pages/GenomicsAnalysisPage.jsx`), to `POST /api/v1/genomics/count-models/` |
| Sample annotation | The columns of the sheet are named: the sample, the condition and its two levels, the subject or the statement that every sample is another subject, a batch | The genomics page; nothing is declared until the user declares it |
| Design check | Five checks before any model, and the design from what was declared | Guardian's design check (`backend/core/guardian/design_check.py`), in the request |
| Analysis | edgeR, DESeq2 or limma-voom is fitted | A job of a worker with R (`backend/core/services/genomics/count_model_jobs.py`, `count_model_runner.R`) |
| Results | The state of the job, the genes called, the table of genes, the diagnostics, the versions | The genomics page, from the address of the job |
| Export | The script, the sample sheet as the script reads it, the results and the versions as files | The genomics page; the sheet is made by the server (`backend/core/services/genomics/count_models.py`), and the script then runs outside the application |
