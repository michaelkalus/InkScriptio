from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0073_webhook_endpoints_deliveries'),
    ]

    operations = [
        migrations.AlterField(
            model_name='sitesettings',
            name='api_read_sign_in_max_age_days',
            field=models.PositiveIntegerField(blank=True, default=30, help_text='A key with the read scope works only while its owner has signed in to the web application within this many days, and so do outgoing automation steps (e-mail with a summary, webhook steps, cloud summaries started by automations), so a person removed from SSO also loses API read access and these automation steps. Empty = no limit.', null=True, verbose_name='Sign-in max age for API reads and outgoing automation steps (days)'),
        ),
    ]
