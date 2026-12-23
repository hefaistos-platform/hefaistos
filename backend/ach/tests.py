from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from ach.schema import DeleteACHAnalysis, DeleteEvidence, DeleteHypothesis


class TestSuperuserDeletePermissions(SimpleTestCase):
    def _make_info(self, is_superuser=True):
        user = SimpleNamespace(
            is_anonymous=False,
            is_superuser=is_superuser,
            is_staff=False,
            username="admin",
            id="admin-1",
        )
        return SimpleNamespace(context=SimpleNamespace(user=user))

    @patch("ach.schema.Hypothesis.objects.get")
    def test_delete_hypothesis_allows_superuser_without_owner_filter(self, mock_get):
        hypothesis = MagicMock()
        mock_get.return_value = hypothesis

        result = DeleteHypothesis().mutate(self._make_info(), hypothesis_id="hyp-1")

        self.assertTrue(result.ok)
        mock_get.assert_called_once_with(id="hyp-1")
        hypothesis.delete.assert_called_once()

    @patch("ach.schema.Evidence.objects.get")
    def test_delete_evidence_allows_superuser_without_owner_filter(self, mock_get):
        evidence = MagicMock()
        mock_get.return_value = evidence

        result = DeleteEvidence().mutate(self._make_info(), evidence_id="ev-1")

        self.assertTrue(result.ok)
        mock_get.assert_called_once_with(id="ev-1")
        evidence.delete.assert_called_once()

    @patch("ach.schema.ACHAnalysis.objects.get")
    def test_delete_analysis_allows_superuser_without_owner_filter(self, mock_get):
        analysis = MagicMock()
        mock_get.return_value = analysis

        result = DeleteACHAnalysis().mutate(self._make_info(), analysis_id="an-1")

        self.assertTrue(result.ok)
        mock_get.assert_called_once_with(id="an-1")
        analysis.delete.assert_called_once()


class ACHWriteBoundaryTests(SimpleTestCase):
    def info(self, role="ANALYST"):
        return SimpleNamespace(context=SimpleNamespace(user=SimpleNamespace(
            is_anonymous=False, is_superuser=False, is_staff=False,
            is_service_account=False, username="analyst", id=1,
            role=role, organization="org-a",
        )))

    def test_viewer_cannot_create_analysis(self):
        from ach.schema import CreateACHAnalysis
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            CreateACHAnalysis().mutate(self.info("VIEWER"), title="Denied")

    @patch("ach.schema.DataSource.objects.get")
    @patch("ach.schema.ACHAnalysis.objects.get")
    def test_evidence_foreign_source_is_rejected(self, analysis_get, source_get):
        from ach.schema import AddEvidence, DataSource
        source_get.side_effect = DataSource.DoesNotExist()
        with self.assertRaisesMessage(Exception, "Data source not found"):
            AddEvidence().mutate(self.info(), analysis_id="a", content="Evidence", data_source_id="foreign")
        source_get.assert_called_once_with(id="foreign", organization="org-a")
