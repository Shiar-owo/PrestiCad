# Generated manually to match Django 6.1.1 schema for Devolucion (PRTCAD-254)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("prestamos", "0014_alter_prestamo_tiempo_prestamo_minutos"),
    ]

    operations = [
        migrations.AddField(
            model_name="devolucion",
            name="justificacion_tardanza",
            field=models.TextField(
                blank=True,
                default="",
                help_text="Motivo opcional registrado por gestión cuando la devolución supera la tolerancia.",
                verbose_name="Justificación de retraso",
            ),
        ),
        migrations.AddField(
            model_name="devolucion",
            name="tardanza_justificada",
            field=models.BooleanField(
                default=False,
                help_text="Si es verdadero, no se aplica deducción por tardanza (sin otorgar bonificación).",
                verbose_name="Tardanza exonerada por justificación",
            ),
        ),
    ]
