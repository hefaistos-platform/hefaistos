from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase
from playbooks.schema import _restore_hex_data_sources


class HEXDataSourceTests(SimpleTestCase):
    @patch("playbooks.schema.DataSource.objects.filter")
    def test_source_names_resolve_only_in_receiving_tenant(self, filtered):
        graph = SimpleNamespace(organization="org", required_data_sources=MagicMock())
        _restore_hex_data_sources(graph, {"data_sources": ["Security logs"]})
        filtered.assert_called_once_with(organization="org", name__in=["Security logs"])
        graph.required_data_sources.set.assert_called_once_with(filtered.return_value)

    def test_old_missing_sources_preserved(self):
        graph = SimpleNamespace(required_data_sources=MagicMock())
        _restore_hex_data_sources(graph, {})
        graph.required_data_sources.set.assert_not_called()
