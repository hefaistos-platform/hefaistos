from types import SimpleNamespace
from django.contrib.auth import get_user_model
from django.test import TestCase
from data_catalog.models import DataSource
from organizations.models import Organization
from playbooks.models import PlaybookGraph
from playbooks.schema import UpdatePlaybookDetails


class WorkbenchRequiredDataSourceTests(TestCase):
    def test_sources_persist_and_clear_on_unlinked_graph(self):
        org = Organization.objects.create(name='Source Org')
        actor = get_user_model().objects.create_user(username='source-author', organization=org, role='ANALYST')
        graph = PlaybookGraph.objects.create(title='Workbench', organization=org, author=actor)
        source = DataSource.objects.create(name='Windows logs', organization=org)
        info = SimpleNamespace(context=SimpleNamespace(user=actor))
        UpdatePlaybookDetails.mutate(None, info, graph_id=graph.pk, required_data_source_ids=[source.pk])
        graph.refresh_from_db()
        self.assertEqual(list(graph.required_data_sources.all()), [source])
        foreign = DataSource.objects.create(name='Foreign', organization=Organization.objects.create(name='Other'))
        with self.assertRaises(ValueError):
            UpdatePlaybookDetails.mutate(None, info, graph_id=graph.pk, required_data_source_ids=[foreign.pk])
        self.assertEqual(list(graph.required_data_sources.all()), [source])
        UpdatePlaybookDetails.mutate(None, info, graph_id=graph.pk, required_data_source_ids=[])
        self.assertFalse(graph.required_data_sources.exists())
