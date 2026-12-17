"""Two sentences that described the retired Expert Mode, or a t-test stopped by a finding.

The help text of an organization's settings no longer names the mode (no column changes), and the
question of the certification exam that said "when Guardian blocks a t-test" says what Guardian does.
Only a row that still holds the old question word for word is changed; its options and its right
answer stay. An organization's own saved settings are not touched.
"""

from django.db import migrations, models

BEFORE = (
    "When Guardian blocks a t-test due to non-normality, what alternative does it suggest?",
    "The Mann-Whitney U test is the non-parametric alternative to the independent t-test.",
)
AFTER = (
    "Guardian finds that two small independent groups depart from normality. Which test does it name beside the t-test?",
    "The t-test runs and its result is shown. For small groups Guardian names the Mann-Whitney U test "
    "beside it. That test compares the groups by ranks, not by their means.",
)


def _reword(apps, old, new):
    rows = apps.get_model("core", "CertificationQuestion").objects.filter(question_text=old[0])
    rows.update(question_text=new[0], explanation=new[1])


def forwards(apps, schema_editor):
    _reword(apps, BEFORE, AFTER)


def backwards(apps, schema_editor):
    _reword(apps, AFTER, BEFORE)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0016_purge_imported_tables_from_sessions"),
    ]

    operations = [
        migrations.AlterField(
            model_name="organization",
            name="settings",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text='{"default_alpha": 0.05, "default_field": "general", "require_guardian": true}',
            ),
        ),
        migrations.RunPython(forwards, backwards),
    ]
