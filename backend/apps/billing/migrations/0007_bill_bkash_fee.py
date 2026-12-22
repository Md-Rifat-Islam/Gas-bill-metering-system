from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('billing', '0006_cylindertype_cylindersupply')]

    operations = [
        migrations.AddField(
            model_name='bill',
            name='bkash_fee_rate',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=5),
        ),
        migrations.AddField(
            model_name='bill',
            name='bkash_fee_amount',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=12),
        ),
    ]
