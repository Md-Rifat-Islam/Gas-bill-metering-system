from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('projects', '0004_project_manager_unit')]

    operations = [
        migrations.AddField(
            model_name='project',
            name='service_charge_type',
            field=models.CharField(
                choices=[('fixed', 'Fixed amount'), ('percent', 'Percentage of base amount')],
                default='fixed', max_length=10),
        ),
        migrations.AddField(
            model_name='project',
            name='service_charge_percentage',
            field=models.DecimalField(
                decimal_places=2, default=0, max_digits=5,
                validators=[MinValueValidator(0), MaxValueValidator(100)]),
        ),
    ]
