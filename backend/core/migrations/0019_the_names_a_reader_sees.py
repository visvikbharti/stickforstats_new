"""Two names, as a reader sees them: the verdict "Statistic reproduced" and the "Reporting checklist score".

The codes in the columns stay ("VERIFIED", "sqs_rule_pack"); only their labels change, so no row is
touched for them. One question of the certification exam, with its topic, names the score: a row that
still holds the old question word for word gets the new words, and keeps its options and its answer.
"""

from django.db import migrations, models

BEFORE = {
    "question_text": 'What does the SQS engine check for in the "Assumption Reporting" category?',
    "explanation": "The SQS assumption reporting rules verify that authors documented their "
    "assumption checks (normality, homogeneity, etc.).",
    "topic": "SQS Manuscript Quality Scoring",
}
AFTER = {
    "question_text": 'What does the reporting checklist score look for in its "Assumption Transparency" category?',
    "explanation": "Its rules look for words that report a check of the assumptions (normality, equal variances). "
    "They do not check the assumptions themselves.",
    "topic": "Reporting Checklist Score of a Manuscript",
}


def _reword(apps, old, new):
    apps.get_model("core", "CertificationQuestion").objects.filter(question_text=old["question_text"]).update(**new)


def forwards(apps, schema_editor):
    _reword(apps, BEFORE, AFTER)


def backwards(apps, schema_editor):
    _reword(apps, AFTER, BEFORE)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0018_expert_mode_is_retired"),
    ]

    operations = [
        migrations.AlterField(
            model_name="claimverdictrecord",
            name="verdict",
            field=models.CharField(
                choices=[
                    ("VERIFIED", "Statistic reproduced"),
                    ("DISCREPANT", "Discrepant"),
                    ("ASSUMPTION_VIOLATED", "Assumption violated"),
                    ("ASSUMPTION_UNREPORTED", "Assumption unreported"),
                    ("INSUFFICIENT_DATA", "Insufficient data"),
                    ("UNVERIFIABLE_EXTRACTION", "Unverifiable extraction"),
                    ("INCONSISTENT_REPORTING", "Inconsistent reporting"),
                ],
                db_index=True,
                max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="plugin",
            name="plugin_type",
            field=models.CharField(
                choices=[
                    ("statistical_test", "Statistical Test"),
                    ("sqs_rule_pack", "Checklist Rule Pack"),
                    ("visualization", "Visualization Template"),
                    ("data_connector", "Data Connector"),
                    ("report_template", "Report Template"),
                ],
                max_length=30,
            ),
        ),
        migrations.RunPython(forwards, backwards),
    ]
