from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('app', '0037_add_custom_item_ordering_and_default_label'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name='MemoFolder',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100, verbose_name='フォルダー名')),
                ('parent', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='children', to='app.memofolder')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='memo_folders', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['name', 'pk'], 'constraints': [
                models.UniqueConstraint(fields=('user', 'parent', 'name'), name='memo_folder_sibling_name'),
                models.UniqueConstraint(fields=('user', 'name'), condition=models.Q(parent__isnull=True), name='memo_folder_root_name'),
            ]},
        ),
        migrations.AddField(
            model_name='memo', name='folder',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name='memos', to='app.memofolder', verbose_name='フォルダー'),
        ),
    ]
