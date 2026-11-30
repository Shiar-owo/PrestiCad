# Generated manually to match Django 6.1.1 schema for Reserva (PRTCAD-256)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reservas", "0005_dianolaborable"),
    ]

    operations = [
        migrations.AddField(
            model_name="reserva",
            name="aviso_cancelacion_pendiente",
            field=models.BooleanField(
                default=False,
                help_text="Indica si el prestatario tiene pendiente ver el aviso de cancelación automática por día no laborable.",
            ),
        ),
    ]
