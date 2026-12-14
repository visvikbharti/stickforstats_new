"""
Genomics Analysis API Views
=============================

Differential expression between two groups of samples: Welch's t-test for every gene, decided
once for the whole matrix by Guardian's router, with Benjamini-Hochberg correction.

Endpoints:
    POST /api/v1/genomics/differential-expression/
    POST /api/v1/genomics/volcano-plot/
    POST /api/v1/genomics/count-models/

The first two read the same request (see `differential_expression`). The third fits a count
model to a table of raw counts (see `count_models`).
"""

import logging

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.guardian import router
from core.guardian.guardian_core import GuardianInputError
from core.services.genomics import count_models as count_model_service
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

    Request body:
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

    Guardian's design check comes before any model. It makes five checks, in this order: the
    table holds raw counts; every condition has at least two samples; the unit of analysis is
    declared; repeated subjects are in the design; the design can be estimated. The route asks it
    through the bridge (`guardian_first.ask_about_a_design`), as the routes of the registry's
    procedures ask Guardian. The design is chosen from what was declared, and no model
    is chosen by a test on the data. Subjects who all gave every condition give the paired design.
    Where subjects gave unequal sets of samples the answer offers two designs, and the request
    names one in "design": "random_block" (all samples, the subject as a random block, limma-voom)
    or "paired" (the samples of the subjects who gave every condition).

    Returns, with status 200:
    {
        "status": "ran" | "not_run_here",
        "guardian": {
            "design_check": {"status": "design checked by Guardian", "outcome": "passed", "stopped_by": null,
                             "checks": [{"check": "raw_counts", "outcome": "passed", "sentence": "..."}, ... five]},
            "count_model": {"assessed": false, "status": "not assessed by Guardian", "message": "..."}
        },
        "caveats": ["..."],
        "design": {"design": "paired", "engine": "edger_ql", "why": "...", "samples": 12, "subjects": 6, ...},
        "summary": {"genes_read": ..., "genes_kept": ..., "genes_with_a_p_value": ...,
                    "genes_without_a_p_value": ..., "genes_called": ...},
        "results": [{"gene": "...", "log2_fold_change": ..., "statistic": ..., "p_value": ...,
                     "adjusted_p_value": ..., "mean": ...}, ...],
        "diagnostics": {...},
        "versions": "R version ... and the packages",
        "script": "...", "script_name": "count_model_analysis.R"
    }
    "not_run_here": R with edgeR, limma and DESeq2 is not installed on this server; the answer then
    holds the design check, the design and the script, and no results. The script is the analysis of the
    request: beside counts.csv and samples.csv it gives the same results outside the site.

    A check that is not passed gives status 422, "status": "stopped", the check in "stopped_by" and
    its sentence in "sentence"; under "guardian" the outcome of the design check is then "stopped",
    the check has the outcome "failed" and the checks after it "not_reached". A request that cannot
    be read gives status 400.

    A count model is not a procedure of the Guardian registry. Under "guardian" every answer with
    status 200 or 422 says two things, in this order: the design was checked by Guardian, with the
    outcome of each of the five checks; the assumptions of the count model itself are not assessed.
    It never says "clear".
    """
    try:
        read = count_model_service.read(request.data)
        answer = count_model_service.analyse(read, ask_about_a_design(read))
    except count_model_service.Unreadable as unreadable:
        return Response({"error": str(unreadable)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        logger.error(f"Error in the count models: {e}", exc_info=True)
        return Response({"error": f"Analysis failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    return Response(answer, status=STATUS_OF_A_STOPPED_REQUEST if answer["status"] == "stopped" else status.HTTP_200_OK)

