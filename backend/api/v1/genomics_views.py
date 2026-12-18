"""
Genomics Analysis API Views
=============================

A count model for a table of RNA-seq counts: edgeR, DESeq2 or limma-voom.

Endpoints:
    POST /api/v1/genomics/count-models/
    GET  /api/v1/genomics/count-models/jobs/<job>/

The first puts a table of raw counts to Guardian's design check and, where the site runs count
models, makes a job of it (see `count_models`); the second is the address of a job (see
`count_model_job`).

Until v1.3.0 two more routes stood here, which ran a test for every gene on its own. They are
gone, with their service: the application tests no gene by a test of its own any more.
"""

import logging

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.services.genomics import count_model_jobs
from core.services.genomics import count_models as count_model_service
from core.tasks import run_count_model_job

from .guardian_first import STATUS_OF_A_STOPPED_REQUEST, ask_about_a_design

logger = logging.getLogger(__name__)


@api_view(["POST"])
@permission_classes([AllowAny])
def count_models(request):
    """
    A count model for a table of RNA-seq counts: edgeR, DESeq2 or limma-voom, with the design that
    follows from what the request declares about the samples.

    The request is a form with two files and the declared design (multipart/form-data):

        counts                the count table: a line of sample names, then a line for every gene
                              with its name and its raw count in every sample; commas or tabs;
                              plain or gzipped
        samples               the sample sheet: a line of column names, then a line for every sample
        level, against        the two conditions that are compared
        sample_column         the column of the sheet with the name of the sample ("sample" if left out)
        condition_column      the column with the condition of the sample ("condition" if left out)
        subject_column        the column with the patient, animal or culture of the sample, or
        declared_independent  "true": every sample is another subject
        batch_column          optional: the column with the batch of the sample
        engine                optional: edger_ql, deseq2 or limma_voom
        design                only where the answer offers two designs
        alpha                 optional

    The same request can be sent as JSON, with the table in it:
    {
        "gene_names": ["GENE_001", ...],            // one for every row of the table
        "sample_names": ["S01", ...],               // one for every column
        "counts": [[...], [...]],                   // genes x samples: raw counts
        "conditions": ["primary", "metastasis", ...],   // the condition of every sample
        "subjects": ["P01", "P01", "P02", ...],     // the patient, animal or culture of every sample
        "declared_independent": true,               // or this: every sample is another subject
        "batches": ["run1", ...],                   // optional: the batch of every sample
        "contrast": {"level": "metastasis", "against": "primary"},
        "engine": "edger_ql",                       // optional: edger_ql, deseq2 or limma_voom
        "design": "random_block",                   // only where the answer offers two designs
        "alpha": 0.05                               // optional
    }

    Guardian's design check comes before any model, in the request itself. It makes five checks,
    in this order: the table holds raw counts; every condition has at least two samples; the unit
    of analysis is declared; repeated subjects are in the design; the design can be estimated. The
    route asks it through the bridge (`guardian_first.ask_about_a_design`), as the routes of the
    registry's procedures ask Guardian. The design is chosen from what was declared, and no model
    is chosen by a test on the data. Subjects who all gave every condition give the paired design.
    Where subjects gave unequal sets of samples the answer offers two designs, and the request
    names one in "design": "random_block" (all samples, the subject as a random block, limma-voom)
    or "paired" (the samples of the subjects who gave every condition).

    No model is fitted inside the request. What a request that passes the design check is answered:

    202  "status": "waiting" (or what the job has become by then). The site runs count models
         (the setting COUNT_MODELS_RUN_HERE), and the request has become a job. "job" holds its
         "address", which gives its state and, when it is done, the results; the files and the
         results of a job are removed 24 hours after it ends, and the answer says so.
    200  "status": "not_run_here". The site does not run count models, or R is not installed on
         it, or the table has more genes or samples than are run here. "sentence" says which.
    503  "status": "busy". Five jobs are waiting already. Send the request again later.

    In all three the answer holds Guardian's design check, the design and the script:
    {
        "status": "...",
        "guardian": {
            "design_check": {"status": "design checked by Guardian", "outcome": "passed", "stopped_by": null,
                             "checks": [{"check": "raw_counts", "outcome": "passed", "sentence": "..."}, ... five]},
            "count_model": {"assessed": false, "status": "not assessed by Guardian", "message": "..."}
        },
        "caveats": ["..."],
        "design": {"design": "paired", "engine": "edger_ql", "why": "...", "samples": 12, "subjects": 6, ...},
        "script": "...", "script_name": "count_model_analysis.R",
        "sample_sheet": "sample,condition,subject\n...", "sample_sheet_name": "samples.csv"
    }
    The script is the analysis of the request: beside counts.csv and samples.csv it gives the same
    results outside the site. "sample_sheet" is that samples.csv: the sample sheet as the script
    reads it, made from the columns that the request named, for the samples that the design uses.
    counts.csv is the count table of the request, with commas between its cells, plain or gzipped.

    A check that is not passed gives status 422, at once: "status": "stopped", the check in
    "stopped_by" and its sentence in "sentence"; under "guardian" the outcome of the design check
    is then "stopped", the check has the outcome "failed" and the checks after it "not_reached".
    A request that cannot be read gives status 400, and one above 50 MB status 413.

    A count model is not a procedure of the Guardian registry. Under "guardian" every answer but
    those with status 400 or 413 says two things, in this order: the design was checked by
    Guardian, with the outcome of each of the five checks; the assumptions of the count model
    itself are not assessed. It never says "clear".
    """
    limit = count_model_jobs.limits()
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) > limit["upload_bytes"]:
            raise count_model_jobs.TooLarge(
                f"The request is larger than {count_model_jobs.megabytes(limit['upload_bytes'])}, the most that this site reads.")
        as_a_form = (request.content_type or "").startswith("multipart/form-data")
        data = count_model_jobs.read_the_form(request.POST, request.FILES) if as_a_form else request.data
        read = count_model_service.read(data)
        del data
        answer, analysis = count_model_service.prepare(read, ask_about_a_design(read))
        if analysis is None:
            return Response(answer, status=STATUS_OF_A_STOPPED_REQUEST)
        why = count_model_jobs.why_no_job(read)
        if why is not None:
            if why in count_model_service.NOT_RUN_HERE:
                count_model_service.not_run_here(answer, why)
            else:
                answer["status"], answer["sentence"] = "not_run_here", why
            return Response(answer, status=status.HTTP_200_OK)
        waiting = count_model_jobs.waiting()
        if waiting >= limit["waiting_at_most"]:
            answer["status"] = "busy"
            answer["sentence"] = (f"The site is busy: {waiting} analyses are waiting, and no more are taken. Send the request again in a "
                                  "few minutes. " + count_model_service.THE_SCRIPT_RUNS_IT)
            return Response(answer, status=status.HTTP_503_SERVICE_UNAVAILABLE, headers={"Retry-After": "60"})
        job = count_model_jobs.create(answer, analysis, read)
        del read
        try:
            run_count_model_job.delay(job["id"])
        except Exception as not_handed_over:
            count_model_jobs.could_not_be_handed_over(job["id"], not_handed_over)
        job = count_model_jobs.state_of(job["id"])
        answer.update(status=job["state"], sentence=job["sentence"], job={
            "id": job["id"], "state": job["state"], "address": request.path.rstrip("/") + f"/jobs/{job['id']}/",
            "kept_for": count_model_jobs.kept_for()})
        return Response(answer, status=status.HTTP_202_ACCEPTED)
    except count_model_service.Unreadable as unreadable:
        return Response({"error": str(unreadable)}, status=status.HTTP_400_BAD_REQUEST)
    except count_model_jobs.TooLarge as too_large:
        return Response({"error": str(too_large)}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    except Exception as e:
        logger.error(f"Error in the count models: {e}", exc_info=True)
        return Response({"error": f"Analysis failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
@permission_classes([AllowAny])
def count_model_job(request, job_id):
    """
    The address of a count-model job: its state and, when it is done, its results.

    "status" and "job.state" are "waiting", "running", "done", "failed" or "expired". The answer
    holds what the request was answered (Guardian's design check, the design, the script) and,
    for a job that is done:
    {
        "summary": {"genes_read": ..., "genes_kept": ..., "genes_with_a_p_value": ...,
                    "genes_without_a_p_value": ..., "genes_called": ...},
        "results": [{"gene": "...", "log2_fold_change": ..., "statistic": ..., "p_value": ...,
                     "adjusted_p_value": ..., "mean": ...}, ...],
        "diagnostics": {...},
        "versions": "R version ... and the packages"
    }
    For a job that failed, "sentence" says why: the runner refused the analysis (its own
    sentence, and "refused_by_the_runner"), or the job was stopped at the limit of time. The
    files and the results of a job are removed 24 hours after it ends ("job.removed_after"); from
    then on its state is "expired". A job is known by its name alone, which is drawn at random:
    whoever holds the address can read the results. A name that is not that of a job gives 404.
    """
    job = count_model_jobs.state_of(job_id)
    if job is None:
        return Response({"error": "There is no such job."}, status=status.HTTP_404_NOT_FOUND)
    return Response(count_model_jobs.answer_of(job), status=status.HTTP_200_OK)
