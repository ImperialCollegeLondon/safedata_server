"""Replace the DatasetProject link table with a Project model and a
many-to-many Dataset.projects field.

Existing links are carried across, with a blank placeholder Project
created for each project id found.
"""

import django.db.models.deletion
from django.db import migrations, models


def copy_project_links(apps, schema_editor):
    Dataset = apps.get_model("datasets", "Dataset")
    DatasetProject = apps.get_model("datasets", "DatasetProject")
    Project = apps.get_model("datasets", "Project")

    for link in DatasetProject.objects.all():
        Project.objects.get_or_create(id=link.project_id)
        Dataset.objects.get(pk=link.dataset_id).projects.add(link.project_id)


class Migration(migrations.Migration):
    dependencies = [
        ("datasets", "0002_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Project",
            fields=[
                ("id", models.IntegerField(primary_key=True, serialize=False)),
                ("title", models.TextField(blank=True)),
                ("rationale", models.TextField(blank=True)),
                ("methods", models.TextField(blank=True)),
            ],
        ),
        # Free up the "projects" name on Dataset for the new field.
        migrations.AlterField(
            model_name="datasetproject",
            name="dataset",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="datasets.dataset",
            ),
        ),
        migrations.AddField(
            model_name="dataset",
            name="projects",
            field=models.ManyToManyField(
                blank=True, related_name="datasets", to="datasets.project"
            ),
        ),
        migrations.RunPython(copy_project_links, migrations.RunPython.noop),
        migrations.DeleteModel(name="DatasetProject"),
    ]
