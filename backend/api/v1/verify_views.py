"""
Manuscript Verification API — raw-data re-analysis surface (T24-SURFACE).
=========================================================================

Endpoints:
- POST /api/v1/verify/analyze/             — verify claims against the authors' raw data
- GET  /api/v1/verify/report/<run_id>/     — retrieve a stored verification run (token-gated)

This is the "raw-data verification" surface from the 2026-06-15 lab steer: re-run each
extracted statistical claim through the Guardian/cascade engine on the authors' data and
return a per-claim verdict (VERIFIED / DISCREPANT / ASSUMPTION_VIOLATED / ASSUMPTION_UNREPORTED
/ INSUFFICIENT_DATA / UNVERIFIABLE_EXTRACTION). It is DISTINCT from ``/manuscript/analyze``,
which remains the always-available, no-raw-data internal-consistency (statcheck-style) fallback.

Privacy / no-egress: this endpoint verifies only data the caller uploads. It does NOT fetch
external repository accessions (no network egress). Automatic accession fetch (GEO/Zenodo/...)
is a separate, opt-in follow-on built on ``core/manuscript/data_fetcher.py``.

Created: 2026-06-25 IST
Plan:    docs/MANUSCRIPT_MODULE_PLAN_2026-06-24.md
TODO:    docs/MANUSCRIPT_MODULE_TODO_2026-06-24.md
"""

import hashlib
import logging
import time

from django.conf import settings

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from core.manuscript.parser import ManuscriptParser
from core.manuscript.verification_service import run_verification
from core.manuscript.data_loader import load_dataframe
from core.manuscript.bundle_ingest import ingest_bundle
from core.manuscript.reference_linker import make_reference_aware_linker
from core.manuscript.why_not import failed
from ._upload_utils import ACCEPTED_FORMS, file_too_large_error, manuscript_file_type, classify_upload

try:
    from core.models import VerificationRun

    MODELS_AVAILABLE = True
except ImportError:
    MODELS_AVAILABLE = False

logger = logging.getLogger(__name__)


class VerifyAccessPermission(BasePermission):
    """Access policy for the verification endpoints.

    Open by default: the site is public, so these endpoints are reachable without
    per-request auth (they are rate-limited by VERIFY_THROTTLES below either way). Setting ``VERIFY_REQUIRE_AUTH=True`` (Django
    setting / env var) flips them to require an authenticated user, with no code
    change.
    """

    message = "Authentication is required to use the verification API."

    def has_permission(self, request, view):
        if getattr(settings, "VERIFY_REQUIRE_AUTH", False):
            return bool(request.user and request.user.is_authenticated)
        return True


class VerifyAnonThrottle(AnonRateThrottle):
    """Per-IP cap for unauthenticated verification calls (abuse / DoS guard).

    Verification re-runs the authors' tests (and may OCR figures), so it is far
    heavier than a typical read; this bounds anonymous fan-out per source IP.
    """

    scope = "verify_anon"
    rate = "30/hour"


class VerifyUserThrottle(UserRateThrottle):
    """Per-user cap for authenticated verification calls (higher than anon)."""

    scope = "verify_user"
    rate = "200/hour"


# Applied to every verification view: limits anonymous callers by IP and
# authenticated callers by account, independent of the access policy above.
VERIFY_THROTTLES = [VerifyAnonThrottle, VerifyUserThrottle]


def _load_dataframe(uploaded):
    """Read an uploaded tabular data file into a *bounded* pandas DataFrame.

    Thin wrapper over ``core.manuscript.data_loader.load_dataframe`` (shared with the
    bundle endpoint). Raises ValueError on a malformed/oversized table (-> 400 by the caller).
    """
    uploaded.seek(0)
    return load_dataframe(uploaded.name or "", uploaded.read())


class VerifyAnalyzeView(APIView):
    """POST /api/v1/verify/analyze/

    Body (multipart/form-data, or JSON for the text-only case):
        - file:  manuscript (PDF / LaTeX / DOCX / TXT)   OR   text: raw manuscript text
        - data:  (optional) a tabular data file (CSV / TSV / XLSX) to link claims against
        - alpha: (optional) significance level (default 0.05)
        - title: (optional) used when posting raw text

    Returns: a paper-level VerificationProfile (verdict distribution, verifiability rate,
    coverage, certify note) + per-claim verdicts, plus a run id and one-time retrieval token.
    """

    permission_classes = [VerifyAccessPermission]
    throttle_classes = VERIFY_THROTTLES
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        t0 = time.time()

        # ---- 1. resolve the manuscript text ----
        manuscript_text = ""
        title = ""
        file_name = ""
        file_hash = ""

        uploaded = request.FILES.get("file")
        if uploaded is not None:
            err = file_too_large_error(uploaded)
            if err:
                return Response({"error": err}, status=status.HTTP_400_BAD_REQUEST)
            file_type = manuscript_file_type(uploaded.name)
            if file_type is None:
                return Response(
                    {"error": f"Unsupported manuscript type: {uploaded.name}. Accepted: {ACCEPTED_FORMS}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                uploaded.seek(0)
                file_hash = hashlib.sha256(uploaded.read()).hexdigest()
                uploaded.seek(0)
                parsed = ManuscriptParser().parse(uploaded, file_type=file_type)
                manuscript_text = parsed.full_text or parsed.results_text or ""
                title = parsed.metadata.title or ""
                file_name = uploaded.name
            except Exception:
                logger.exception("verify: manuscript parse failed")
                return Response(
                    failed("Failed to parse the manuscript (unsupported or corrupt file)."),
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            manuscript_text = request.data.get("text", "") or ""
            title = request.data.get("title", "") or ""

        if not manuscript_text.strip():
            return Response(
                {"error": "No manuscript provided. Send a `file` upload or a `text` field."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ---- 2. optional data table ----
        dataframe = None
        data_source = "none"
        linked_datasets = None
        data_file = request.FILES.get("data")
        if data_file is not None:
            err = file_too_large_error(data_file)
            if err:
                return Response({"error": err}, status=status.HTTP_400_BAD_REQUEST)
            try:
                dataframe = _load_dataframe(data_file)
                data_source = "uploaded_table"
                linked_datasets = [
                    {
                        "source_type": "uploaded",
                        "file_name": data_file.name,
                        "n_rows": int(dataframe.shape[0]),
                        "n_cols": int(dataframe.shape[1]),
                        "link_status": "linked",
                    }
                ]
            except ValueError as exc:
                # bounded/format errors from _load_dataframe are user-actionable
                return Response(failed(f"Could not read the data file: {exc}"), status=status.HTTP_400_BAD_REQUEST)
            except Exception:
                logger.exception("verify: data-file read failed")
                return Response(
                    failed("Could not read the data file (unsupported or corrupt format)."),
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # ---- 3. alpha ----
        try:
            alpha = float(request.data.get("alpha", 0.05))
        except (TypeError, ValueError):
            alpha = 0.05

        # ---- 4. run + (best-effort) persist ----
        try:
            result = run_verification(
                manuscript_text,
                dataframe=dataframe,
                alpha=alpha,
                file_name=file_name,
                file_hash=file_hash,
                title=title,
                data_source=data_source,
                linked_datasets=linked_datasets,
                processing_time_ms=int((time.time() - t0) * 1000),
            )
        except Exception:
            logger.exception("verify: analysis failed")
            return Response(failed("The verification stopped on an error of the server."), status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(result.to_response(), status=status.HTTP_200_OK)


# Max files accepted in a single bundle submission (per-file size is bounded by
# file_too_large_error; this bounds the count so a request can't fan out unbounded work).
_MAX_BUNDLE_FILES = 50


class VerifyBundleView(APIView):
    """POST /api/v1/verify/bundle/

    The editor / publisher case: upload a WHOLE submission at once — the
    manuscript plus supplementary documents, raw-data files, and figure images.

    Body (multipart/form-data): send every file under the repeated field name
    ``files`` (any other file fields are also accepted). Each file is routed by
    type:
        - manuscript: .pdf .docx .tex/.latex .txt .xml(JATS)
        - data:       .csv .tsv .tab .txt .xlsx .xls .sav .sas7bdat .dta .json
        - image:      .png .jpg .jpeg .tif .tiff .bmp .gif .webp  (OCR'd)
    Optional fields: ``alpha`` (default 0.05), ``title``.

    Returns the paper-level VerificationProfile + per-claim verdicts (claims are
    linked against ALL uploaded data tables), plus an ``ingestion`` report
    describing how every file was handled. Privacy/no-egress is unchanged: only
    the uploaded files are read; no external repositories are fetched.
    """

    permission_classes = [VerifyAccessPermission]
    throttle_classes = VERIFY_THROTTLES
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        t0 = time.time()

        # ---- 1. gather every uploaded file (across all field names) ----
        uploaded_files = []
        for key in request.FILES:
            uploaded_files.extend(request.FILES.getlist(key))

        if not uploaded_files:
            return Response(
                {"error": "No files uploaded. Send one or more files under the `files` field."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(uploaded_files) > _MAX_BUNDLE_FILES:
            return Response(
                {"error": f"Too many files ({len(uploaded_files)}); the limit is {_MAX_BUNDLE_FILES} per bundle."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ---- 2. size-check + classify + read each file ----
        items = []
        hasher = hashlib.sha256()
        for uploaded in uploaded_files:
            err = file_too_large_error(uploaded)
            if err:
                return Response({"error": f"{uploaded.name}: {err}"}, status=status.HTTP_400_BAD_REQUEST)
            kind, detail = classify_upload(uploaded.name)
            uploaded.seek(0)
            content = uploaded.read()
            hasher.update(content)
            items.append({"name": uploaded.name, "kind": kind, "detail": detail or "", "content": content})

        # ---- 3. ingest the bundle (parse manuscripts, OCR images, load tables) ----
        try:
            bundle = ingest_bundle(items)
        except Exception:
            logger.exception("verify-bundle: ingestion failed")
            return Response(failed("The uploaded files could not be read."), status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        if not bundle.manuscript_text.strip():
            return Response(
                {
                    **failed("No manuscript text could be extracted from the bundle "
                             "(no readable manuscript or OCR'able figure was found)."),
                    "ingestion": bundle.report(),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ---- 4. alpha + claim->data linker across ALL uploaded tables ----
        try:
            alpha = float(request.data.get("alpha", 0.05))
        except (TypeError, ValueError):
            alpha = 0.05

        # reference-aware linker: a claim's citation ("Supplementary Table S3" / "Additional File 2")
        # selects which uploaded data table to re-run against; pooled artifacts let an href-bearing
        # reference resolve to its data file.
        pooled_artifacts = [a for seg in bundle.segments if len(seg) > 2 and seg[2] is not None
                            for a in seg[2].artifacts]
        linker = make_reference_aware_linker(bundle.dataframes, pooled_artifacts)
        first_df = bundle.dataframes[0][1] if bundle.dataframes else None
        linked_datasets = [
            {
                "source_type": "uploaded",
                "file_name": name,
                "n_rows": int(df.shape[0]),
                "n_cols": int(df.shape[1]),
                "link_status": "candidate",
            }
            for name, df in bundle.dataframes
        ] or None

        title = request.data.get("title", "") or ""
        n_files = len(items)

        # ---- 5. verify + (best-effort) persist ----
        try:
            result = run_verification(
                bundle.manuscript_text,
                segments=bundle.segments,
                dataframe=first_df,
                linker=linker,
                alpha=alpha,
                file_name=f"bundle ({n_files} files)",
                file_hash=hasher.hexdigest(),
                title=title,
                data_source="bundle" if bundle.dataframes else "none",
                linked_datasets=linked_datasets,
                processing_time_ms=int((time.time() - t0) * 1000),
            )
        except Exception:
            logger.exception("verify-bundle: analysis failed")
            return Response(failed("The verification stopped on an error of the server."), status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        payload = result.to_response()
        payload["ingestion"] = bundle.report()
        return Response(payload, status=status.HTTP_200_OK)


class VerifyReportView(APIView):
    """GET /api/v1/verify/report/<run_id>/?token=...

    Retrieve a previously stored verification run. Access is gated by the one-time share token
    returned at analysis time (or the ``X-Report-Token`` header): a missing/incorrect token
    returns 404 (it never confirms whether the id exists), mirroring the manuscript report IDOR
    protection (audit 2026-05-31, SEC-3).
    """

    permission_classes = [VerifyAccessPermission]
    throttle_classes = VERIFY_THROTTLES

    def get(self, request, run_id):
        if not MODELS_AVAILABLE:
            return Response({"error": "Database models not available"}, status=status.HTTP_501_NOT_IMPLEMENTED)
        try:
            run = VerificationRun.objects.get(id=run_id)
        except VerificationRun.DoesNotExist:
            return Response({"error": "Verification run not found"}, status=status.HTTP_404_NOT_FOUND)

        # Fail CLOSED: a valid token is always required. (VerificationRun is a brand-new model
        # with no legacy un-tokenized rows, so — unlike the manuscript report — there is no
        # backward-compat case for allowing access when report_token_hash is empty.)
        supplied = request.query_params.get("token") or request.META.get("HTTP_X_REPORT_TOKEN", "")
        if not run.report_token_hash or not run.verify_report_token(supplied):
            return Response({"error": "Verification run not found"}, status=status.HTTP_404_NOT_FOUND)

        payload = dict(run.profile_data or {})
        payload.update(
            {
                "run_id": str(run.id),
                "title": run.title,
                "file_name": run.file_name,
                "status": run.status,
                "data_source": run.data_source,
                "created_at": run.created_at.isoformat(),
                "processing_time_ms": run.processing_time_ms,
            }
        )
        return Response(payload, status=status.HTTP_200_OK)
