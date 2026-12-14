# A worked genomics example: from a GEO accession to the exported script

This example takes one public RNA-seq study from its accession to the exported script of its analysis. It is the study of
Case Study 2 of the article. Every step is carried out by `paper/replication/case_study_4/worked_example.py`, and the output shown
is what that script printed on 15 December 2026 against a local server of this version of the software
(`python worked_example.py http://127.0.0.1:8077`).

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
{'genes_read': 63677, 'genes_kept': 28141, 'genes_with_a_p_value': 28141, 'genes_without_a_p_value': 0, 'genes_called': 111}
R version 4.4.1 (2024-06-14); edgeR 4.2.2; limma 3.60.6
```

**6. The export.** The answer also holds the script of the analysis, `count_model_analysis.R`: the count-model runner of the
site with the design of this request written under it. It reads two files, `counts.csv` (a line of sample names, then a line
for every gene) and `samples.csv` (the columns `sample`, `condition` and `subject`), which the example writes from the two
uploaded files. Saved beside them and run by `Rscript --vanilla count_model_analysis.R`, the script writes `results.csv`,
`diagnostics.json` and `session_info.txt`, outside the site:

```
counts.csv and samples.csv (sample, condition, subject), written from the two uploaded files
Rscript --vanilla count_model_analysis.R: 28141 genes in results.csv
The script gives the results of the job for every gene.
```

**What runs where.** Guardian's design check, with its five checks, and the choice of the design run in the request, on the
server. The model runs as a job of a worker with R, on a server that runs count models; the files and the results of a job are
removed 24 hours after it ends. A server that does not run count models answers with the design check, the design and the
script, and says that the analysis was not run there, so that the model is run from the script. This example goes through the API; the
genomics page of the web interface sends the same form to the same route and asks the same address of the job.
