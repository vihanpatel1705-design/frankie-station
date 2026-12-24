from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pos', '0004_alter_staffprofile_is_approved'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='external_ref',
            field=models.CharField(blank=True, max_length=120, null=True, unique=True),
        ),
        migrations.AddField(
            model_name='order',
            name='source',
            field=models.CharField(blank=True, default='Counter POS', max_length=30, null=True),
        ),
    ]
