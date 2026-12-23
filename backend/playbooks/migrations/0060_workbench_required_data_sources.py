from django.db import migrations, models


def seed_from_linked_playbooks(apps, schema_editor):
    Graph = apps.get_model('playbooks', 'PlaybookGraph')
    for graph in Graph.objects.iterator():
        ids = set()
        for playbook in graph.playbooks.filter(organization_id=graph.organization_id):
            ids.update(playbook.required_data_sources.filter(
                organization_id=graph.organization_id).values_list('pk', flat=True))
        graph.required_data_sources.set(ids)


class Migration(migrations.Migration):
    dependencies = [
        ('playbooks', '0059_playbookgraph_atlas_technique'),
        ('data_catalog', '0002_mitredeepimportjob'),
    ]
    operations = [
        migrations.AddField(
            model_name='playbookgraph', name='required_data_sources',
            field=models.ManyToManyField(blank=True, related_name='workbenches', to='data_catalog.datasource'),
        ),
        migrations.RunPython(seed_from_linked_playbooks, migrations.RunPython.noop),
    ]
