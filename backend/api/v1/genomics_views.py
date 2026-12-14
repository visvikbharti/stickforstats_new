"""
Genomics Analysis API Views
=============================

Differential expression between two groups of samples: Welch's t-test for every gene, decided
once for the whole matrix by Guardian's router, with Benjamini-Hochberg correction.

Endpoints:
    POST /api/v1/genomics/differential-expression/
    POST /api/v1/genomics/volcano-plot/
    POST /api/v1/genomics/count-models/
    GET  /api/v1/genomics/count-models/jobs/<job>/

The first two read the same request (see `differential_expression`). The third puts a table of
raw counts to Guardian's design check and, where the site runs count models, makes a job of it
(see `count_models`); the fourth is the address of a job (see `count_model_job`).
"""

import logging

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.guardian import router
from core.guardian.guardian_core import GuardianInputError
from core.services.genomics import count_model_jobs
from core.services.genomics import count_models as count_model_service
from core.tasks import run_count_model_job
from core.services.genomics.differential_expression import (
    DifferentialExpressionService,
)

from .guardian_first import STATUS_OF_A_STOPPED_REQUEST, ask_about_a_design

logger = logging.getLogger(__name__)


def _number(data, name, default):
    value = data.get(name, default)
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f'"{name}" must be a number')
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):   # OverflowError: a whole number beyond 1.8e308
        raise ValueError(f'"{name}" must be a number') from None


def _analysis_for_request(data, default_log2fc_threshold=None):
    """Read one request and run it. Both routes read a request here, so that a field means the
    same on both: the fold-change threshold of the volcano route was reported in its answer and
    not applied, while the other route applied it.

    Raises ValueError or GuardianInputError for a request that cannot be read.
    """
    alpha = _number(data, "alpha", 0.05)
    log2fc_threshold = _number(data, "log2fc_threshold", default_log2fc_threshold)

    # The scale the caller's matrix is already on. The service has no default for this
    # because the fold change is a RATIO on a linear scale and a DIFFERENCE on a log2
    # scale, and getting it wrong returns a plausible number that is not a fold change.
    # The HTTP API keeps "linear" as its default so existing clients uploading counts are
    # unaffected -- but it validates the value and echoes it back in the response, so the
    # assumption is visible to whoever reads the result.
    input_scale = data.get("input_scale", "linear")
    if input_scale not in DifferentialExpressionService.VALID_INPUT_SCALES:
        raise ValueError(
            f"input_scale must be one of {list(DifferentialExpressionService.VALID_INPUT_SCALES)}, "
            f"got {input_scale!r}."
        )

    # What the request declares about the samples. A yes/no field is read strictly: a value that
    # is not true or false is refused, never guessed ("false" as a text would count as yes).
    declared_independent = data.get("declared_independent", False)
    if not isinstance(declared_independent, bool):
        raise GuardianInputError('"declared_independent" must be true or false.')

    service = DifferentialExpressionService(input_scale=input_scale, alpha=alpha, log2fc_threshold=log2fc_threshold)

    # The matrix: either rows of numbers with their names, or the text of a CSV file.
    if "csv_data" in data:
        if not isinstance(data["csv_data"], str):
            raise ValueError("csv_data must be the text of a CSV file")
        matrix, gene_names, _sample_names = service.parse_expression_matrix(data["csv_data"])
    elif "expression_matrix" in data:
        # The gate of the router says what a number is: a number written as text, a word and
        # true or false are refused with its sentences. What it cannot lay out as a table (rows
        # of unequal length, a mapping, a row that is no list) gets the sentence of this route,
        # which names the field.
        try:
            matrix = router._as_numbers(data["expression_matrix"])
        except GuardianInputError as refusal:
            if str(refusal) not in (router.NOT_NUMBERS, router.ROWS_OF_UNEQUAL_LENGTH, router.NOT_READ_AS_A_LIST):
                raise
            raise ValueError("expression_matrix must be rows of numbers of equal length") from None
        gene_names = data.get("gene_names") or [f"Gene_{i + 1}" for i in range(len(matrix))]
    else:
        raise ValueError("Provide either 'expression_matrix' or 'csv_data'")
    sample_groups = data.get("sample_groups")
    if not isinstance(sample_groups, (list, tuple)) or not sample_groups:
        raise ValueError("sample_groups is required: one group label for every sample, in the order of the columns")
    if matrix.ndim == 2 and len(sample_groups) != matrix.shape[1]:
        raise ValueError(
            f"sample_groups length ({len(sample_groups)}) must match number of samples ({matrix.shape[1]})"
        )

    return service.analyze(
        expression_matrix=matrix,
        gene_names=gene_names,
        group_labels=sample_groups,
        group1_name=data.get("group1_name"),
        group2_name=data.get("group2_name"),
        unit_ids=data.get("unit_ids"),
        declared_independent=declared_independent,
        outcome_type=data.get("outcome_type") or None,
    )


def _answered(request, build, default_log2fc_threshold=None):
    try:
        result = _analysis_for_request(request.data, default_log2fc_threshold)
    except GuardianInputError as e:
        # A declaration that cannot be read: the caller's to correct, not a server error.
        return Response({"error": str(e), "error_type": type(e).__name__}, status=status.HTTP_400_BAD_REQUEST)
    except ValueError as e:
        logger.warning(f"Validation error in differential expression: {e}")
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        logger.error(f"Error in differential expression: {e}", exc_info=True)
        return Response({"error": f"Analysis failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    return Response(build(result), status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([AllowAny])
def differential_expression(request):
    """
    Welch's t-test for every gene between two groups of samples, or for none.

    Request body:
    {
        "expression_matrix": [[...], [...]],  // genes x samples
        "gene_names": ["GENE_001", ...],
        "csv_data": "gene,s1,s2,...\\n...",    // alternative to the two fields above: the text of a CSV file
        "sample_groups": ["control", "treatment", ...],   // one label per sample
        "group1_name": "control",       // the reference group: one of the labels
        "group2_name": "treatment",     // the comparison group: one of the labels. Both may be
                                        //   left out when the samples carry exactly two labels.
        "unit_ids": ["P01", "P02", "P01", ...],   // one per sample: the patient, animal or culture
                                        //   the sample comes from
        "declared_independent": true,   // or this: every sample comes from a different one
        "outcome_type": "continuous",   // optional: "continuous", "ordinal", "count" or "binary"
        "alpha": 0.05,                  // optional: the level of the correction
        "log2fc_threshold": 1.0,        // optional: a gene is significant only at or beyond it
        "input_scale": "linear"         // optional, "linear" (counts/CPM/TPM) or "log2"
                                        //   (matrix already log2-transformed). Decides how
                                        //   the fold change is computed; echoed back under
                                        //   "summary" so the assumption is never silent.
    }

    One of "unit_ids" and "declared_independent" is needed: without either, no gene is tested.

    Returns, when the genes were tested:
    {
        "summary": {"n_genes": 100, "test": "welch_t", "n_tested": 99, "n_not_computed": 1,
                    "n_significant": 15, ...},
        "gene_results": [...],
        "volcano_data": [...],
        "guardian_summary": {"procedure_for_all_features": "welch_t", "reason": "...",
                             "independence": "satisfied", "normality": {...}, "ruleset": "...", ...},
        "outcome_type_note": "...",     // when the outcome type was not declared
        "how_to_declare": null
    }

    When Guardian's decision is that nothing is tested (the unit of analysis is not declared, samples
    share subjects, the outcome was declared a count), the status is 200 as well: "summary.test",
    "gene_results" and "volcano_data" are null, and "guardian_summary.reason" says why.
    """
    return _answered(request, lambda result: result.to_dict())


@api_view(["POST"])
@permission_classes([AllowAny])
def volcano_plot_data(request):
    """
    The points of a volcano plot.

    Reads the request of `differential_expression`, with one difference: left out,
    "log2fc_threshold" is 1.0. The threshold is applied: a point is significant only at or beyond it.

    Returns:
    {
        "volcano_data": [
            {"gene": "GENE_001", "log2fc": 1.5, "neg_log10_padj": 3.2, "significant": true},
            ...
        ],                               // null when nothing was tested
        "thresholds": {"log2fc_threshold": 1.0, "padj_threshold": 0.05},
        "summary": {"n_genes": 100, "test": "welch_t", "n_tested": 99, "n_not_computed": 1, "n_significant": 15},
        "guardian_summary": {...}
    }
    """
    def build(result):
        return {
            "volcano_data": result.volcano_data,
            "thresholds": {
                "log2fc_threshold": result.log2fc_threshold,
                "padj_threshold": result.alpha,
            },
            "summary": {
                "n_genes": result.n_genes,
                "test": result.test,
                "n_tested": result.n_tested,
                "n_not_computed": result.n_not_computed,
                "not_tested": result.not_tested,
                "n_significant": result.n_significant,
            },
            "guardian_summary": result.guardian_summary,
            "outcome_type_note": result.outcome_type_note,
            "how_to_declare": result.how_to_declare,
        }

    return _answered(request, build, default_log2fc_threshold=1.0)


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
        "script": "...", "script_name": "count_model_analysis.R"
    }
    The script is the analysis of the request: beside counts.csv and samples.csv it gives the same
    results outside the site.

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
