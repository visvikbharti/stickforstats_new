"""
Celery Tasks for StickForStats
================================
Async task definitions for manuscript processing, report generation, GDPR
operations, and scheduled maintenance.

There is no task that runs a statistical test or a Guardian check: every analysis is answered
in the request that asks for it. (Two such tasks were defined here. Nothing scheduled or called
them, and neither could give an answer: one called a method of Guardian that does not exist and
returned that error as its result, the other read the engine's result as a dictionary and raised.)
"""

from celery import shared_task
from celery.utils.log import get_task_logger

logger = get_task_logger(__name__)


# ── Manuscript Processing Tasks ───────────────────────────


@shared_task(bind=True, max_retries=1, time_limit=600)
def process_manuscript(self, submission_id):
    """
    Process a manuscript submission asynchronously.
    Runs SQS scoring + advanced validators + discipline profile.

    Args:
        submission_id: UUID of ManuscriptSubmission
    """
    try:
        from core.models import ManuscriptSubmission

        submission = ManuscriptSubmission.objects.get(id=submission_id)
        submission.status = "processing"
        submission.save(update_fields=["status"])

        logger.info(f"Processing manuscript: {submission_id}")

        # Run SQS analysis
        from core.sqs_scoring import SQSScorer

        scorer = SQSScorer()

        text = submission.extracted_text or ""
        if not text:
            submission.status = "failed"
            submission.save(update_fields=["status"])
            return {"error": "No text extracted from manuscript"}

        sqs_result = scorer.score(text, field=submission.field or "general")

        # Run advanced validators
        from core.manuscript.advanced_validators import run_all_validators

        run_all_validators(text)

        # Run discipline profile if applicable
        if submission.field:
            from core.manuscript.discipline_profiles import evaluate_checklist

            evaluate_checklist(text, submission.field)

        # Update submission
        submission.sqs_score = sqs_result.get("total_score", 0)
        submission.sqs_details = sqs_result
        submission.status = "completed"
        submission.save()

        # Send webhook if journal has one configured
        if submission.journal and submission.journal.webhook_url:
            send_webhook_delivery.delay(
                str(submission.journal.id),
                "submission.completed",
                {
                    "submission_id": str(submission_id),
                    "sqs_score": submission.sqs_score,
                },
            )

        logger.info(f"Manuscript processed: {submission_id}, SQS={submission.sqs_score}")

        return {
            "submission_id": str(submission_id),
            "sqs_score": submission.sqs_score,
            "status": "completed",
        }

    except ManuscriptSubmission.DoesNotExist:
        logger.error(f"Submission not found: {submission_id}")
        return {"error": "Submission not found"}
    except Exception as exc:
        logger.error(f"Manuscript processing failed: {exc}")
        raise self.retry(exc=exc)


@shared_task(bind=True, time_limit=1800)
def batch_manuscript_analysis(self, submission_ids):
    """
    Process multiple manuscripts in sequence.

    Args:
        submission_ids: list of UUID strings
    """
    results = []
    for sid in submission_ids:
        result = process_manuscript(sid)
        results.append(result)

    return {
        "total": len(submission_ids),
        "completed": len([r for r in results if r.get("status") == "completed"]),
        "failed": len([r for r in results if r.get("error")]),
        "results": results,
    }


# ── Report Generation Tasks ──────────────────────────────


@shared_task(bind=True, time_limit=300)
def generate_full_report(self, analysis_results, report_config):
    """
    Generate a comprehensive statistical report asynchronously.

    Args:
        analysis_results: dict with test results
        report_config: dict with format, sections, etc.
    """
    try:
        from core.services.plain_language_translator import PlainLanguageTranslator

        translator = PlainLanguageTranslator()

        report_format = report_config.get("format", "plain")
        test_type = analysis_results.get("test_type", "unknown")

        sections = {}

        # Plain English summary
        sections["plain_english"] = translator.translate(test_type, analysis_results)

        # APA formatted results
        if report_config.get("include_apa", True):
            sections["apa_results"] = translator.translate(test_type, analysis_results, style="apa")

        # Methods section
        if report_config.get("include_methods", True):
            sections["methods"] = translator.translate(test_type, analysis_results, style="methods")

        logger.info(f"Report generated for {test_type}")

        return {
            "sections": sections,
            "format": report_format,
            "test_type": test_type,
        }

    except Exception as exc:
        logger.error(f"Report generation failed: {exc}")
        return {"error": str(exc)}


# ── GDPR Tasks ────────────────────────────────────────────


@shared_task(bind=True, time_limit=300)
def export_user_data_async(self, user_id):
    """
    Export all user data asynchronously (GDPR Art. 15 + 20).
    For users with large datasets, this can take time.
    """
    try:
        from django.contrib.auth import get_user_model
        from core.services.gdpr_service import GDPRService

        User = get_user_model()
        user = User.objects.get(id=user_id)

        export = GDPRService.export_user_data(user)

        logger.info(f"Data export completed for user {user_id}")
        return export

    except Exception as exc:
        logger.error(f"Data export failed for user {user_id}: {exc}")
        return {"error": str(exc)}


@shared_task(bind=True, time_limit=300)
def erase_user_data_async(self, user_id):
    """
    Erase user data asynchronously (GDPR Art. 17).
    """
    try:
        from django.contrib.auth import get_user_model
        from core.services.gdpr_service import GDPRService

        User = get_user_model()
        user = User.objects.get(id=user_id)

        result = GDPRService.erase_user_data(user, confirm=True)

        logger.info(f"Data erasure completed for user {user_id}")
        return result

    except Exception as exc:
        logger.error(f"Data erasure failed for user {user_id}: {exc}")
        return {"error": str(exc)}


# ── Webhook Tasks ─────────────────────────────────────────


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_webhook_delivery(self, journal_id, event, payload):
    """
    Send a webhook delivery to a journal's endpoint.
    Retries on failure with exponential backoff.
    """
    try:
        from core.models import Journal
        from core.services.webhook_service import WebhookDeliveryService

        journal = Journal.objects.get(id=journal_id)
        if not journal.webhook_url or not journal.webhook_secret:
            return {"skipped": True, "reason": "No webhook configured"}

        result = WebhookDeliveryService.deliver(
            url=journal.webhook_url,
            secret=journal.webhook_secret,
            event=event,
            payload=payload,
        )

        return result

    except Exception as exc:
        logger.error(f"Webhook delivery failed: {exc}")
        raise self.retry(exc=exc)


# ── Analytics Tasks ───────────────────────────────────────


@shared_task
def compute_journal_analytics():
    """
    Compute aggregated analytics for all journals.
    Runs daily via Celery Beat.
    """
    try:
        from core.models import Journal, ManuscriptSubmission
        from django.db.models import Avg, Count, Q

        journals = Journal.objects.filter(is_active=True)

        for journal in journals:
            submissions = ManuscriptSubmission.objects.filter(journal=journal)

            stats = submissions.aggregate(
                total=Count("id"),
                avg_score=Avg("sqs_score"),
                completed=Count("id", filter=Q(status="completed")),
                pending=Count("id", filter=Q(status="pending")),
            )

            logger.info(f"Analytics computed for journal {journal.name}: {stats}")

        return {"journals_processed": journals.count()}

    except Exception as exc:
        logger.error(f"Journal analytics computation failed: {exc}")
        return {"error": str(exc)}


# ── Maintenance Tasks ─────────────────────────────────────


@shared_task
def sync_usage_aggregates():
    """
    Aggregate usage records into summary tables.
    Runs hourly via Celery Beat.
    """
    try:
        from core.models import UsageRecord
        from django.db.models import Count
        from django.utils import timezone
        from datetime import timedelta

        one_hour_ago = timezone.now() - timedelta(hours=1)

        # Count recent usage per organization
        usage = (
            UsageRecord.objects.filter(timestamp__gte=one_hour_ago).values("organization").annotate(count=Count("id"))
        )

        logger.info(f"Usage aggregation: {len(usage)} orgs with activity")
        return {"orgs_with_activity": len(usage)}

    except Exception as exc:
        logger.error(f"Usage aggregation failed: {exc}")
        return {"error": str(exc)}


@shared_task
def cleanup_expired_sessions():
    """
    Delete expired browser sessions, and count analysis sessions older than 30 days.
    Runs daily via Celery Beat (03:00).

    A browser session (django_session row) expires SESSION_COOKIE_AGE (14 days) after it
    was last saved. Django never deletes expired rows by itself, so before this task did,
    they stayed in the database for good. Old analysis sessions are only counted.
    """
    try:
        from core.models import AnalysisSession
        from django.contrib.sessions.models import Session
        from django.utils import timezone
        from datetime import timedelta

        expired_deleted, _ = Session.objects.filter(expire_date__lt=timezone.now()).delete()

        cutoff = timezone.now() - timedelta(days=30)
        old_sessions = AnalysisSession.objects.filter(
            created_at__lt=cutoff,
        )
        count = old_sessions.count()

        logger.info(
            f"Session cleanup: deleted {expired_deleted} expired browser sessions; "
            f"{count} analysis sessions older than 30 days"
        )
        return {"expired_sessions_deleted": expired_deleted, "sessions_found": count}

    except Exception as exc:
        logger.error(f"Session cleanup failed: {exc}")
        return {"error": str(exc)}


@shared_task
def check_subscription_expirations():
    """
    Check for expiring subscriptions and send notifications.
    Runs daily via Celery Beat.
    """
    try:
        from core.models import Organization
        from django.utils import timezone
        from datetime import timedelta

        # Find orgs expiring in the next 7 days
        expiring_soon = timezone.now() + timedelta(days=7)

        orgs = Organization.objects.filter(
            is_active=True,
            subscription_expires_at__lte=expiring_soon,
            subscription_expires_at__gt=timezone.now(),
        )

        logger.info(f"Subscription check: {orgs.count()} orgs expiring within 7 days")
        return {"expiring_count": orgs.count()}

    except Exception as exc:
        logger.error(f"Subscription check failed: {exc}")
        return {"error": str(exc)}


# The runner is stopped by the service at the seconds of the limit; the two limits of the task lie above it.
from django.conf import settings as _settings  # noqa: E402  (the other tasks of this module import what they need when they run)

_SECONDS_OF_A_COUNT_MODEL_JOB = int(_settings.COUNT_MODEL_JOB_SECONDS)


@shared_task(bind=True, max_retries=None, default_retry_delay=10,
             soft_time_limit=_SECONDS_OF_A_COUNT_MODEL_JOB + 60, time_limit=_SECONDS_OF_A_COUNT_MODEL_JOB + 120)
def run_count_model_job(self, job_id):
    """
    Run the count-model runner for one job (core/services/genomics/count_model_jobs.py).
    It is routed to the queue "count_models", which a worker with R serves.

    Where as many jobs are running as may run at the same time, the task is put back and tried
    again ten seconds later: the job goes on waiting.
    """
    from core.services.genomics import count_model_jobs

    try:
        job = count_model_jobs.run(job_id)
    except count_model_jobs.NoPlaceFree as no_place:
        raise self.retry(exc=no_place)
    return None if job is None else job["state"]


@shared_task
def remove_expired_count_model_jobs():
    """
    Remove the files and the results of the count-model jobs that ended more than
    COUNT_MODEL_JOB_KEPT_HOURS hours ago. Runs every hour via Celery Beat (at half past).
    """
    from core.services.genomics import count_model_jobs

    done = count_model_jobs.remove_what_has_expired()
    logger.info(f"Count-model jobs: {done['expired']} expired, {done['records_removed']} records removed")
    return done
