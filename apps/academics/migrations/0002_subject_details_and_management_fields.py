# Generated as an explicit data-safe evolution of the initial empty foundation.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('academics', '0001_initial')]

    operations = [
        migrations.RenameField('subject', 'code', 'faculty_name'),
        migrations.AlterField('subject', 'name', models.CharField(max_length=120, unique=True)),
        migrations.AlterField('subject', 'faculty_name', models.CharField(max_length=120)),
        migrations.AddField('subject', 'credits', models.PositiveSmallIntegerField(choices=[(2, '2 credits'), (4, '4 credits')], default=2), preserve_default=False),
        migrations.RenameField('task', 'title', 'description'),
        migrations.RemoveField('task', 'due_date'),
        migrations.RemoveField('task', 'subject'),
        migrations.AddField('task', 'category', models.CharField(choices=[('academic', 'Academic'), ('casual', 'Casual'), ('other', 'Other')], default='other', max_length=12)),
        migrations.AlterModelOptions('task', {'ordering': ['completed', '-created_at']}),
        migrations.RenameField('assignment', 'title', 'description'),
        migrations.RenameField('assignment', 'submitted', 'completed'),
        migrations.RemoveField('assignment', 'priority'),
        migrations.AddField('assignment', 'difficulty', models.CharField(choices=[('easy', 'Easy'), ('medium', 'Medium'), ('hard', 'Hard')], default='medium', max_length=10)),
        migrations.AlterField('assignment', 'deadline', models.DateTimeField()),
        migrations.AlterField('assignment', 'subject', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='assignments', to='academics.subject')),
        migrations.AlterModelOptions('assignment', {'ordering': ['completed', 'deadline']}),
    ]
