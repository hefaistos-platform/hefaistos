"""Django tests: MVE export preflight, PREVIEW mode, node validation and immutability.

Synthetic fixtures only. Git/Workbench side effects are asserted absent.
"""
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from organizations.models import Organization
from playbooks.models import MveDraft, MveEdge, MveNode, PlaybookGraph
from playbooks.schema import (
    AddMveEdge, AddMveNode, DeleteMveEdge, DeleteMveNode, ExportMveOpenTideYaml, UpdateMveNode,
)


class MveExportGuardrailTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Synthetic org')
        self.user = get_user_model().objects.create_user(username='mve_exporter', organization=self.org, role='ADMIN')
        self.info = SimpleNamespace(context=SimpleNamespace(user=self.user))
        self.draft = MveDraft.objects.create(name='Synthetic chain', organization=self.org, author=self.user, max_total_span_ms=3000)
        self.val_patch = patch('playbooks.schema._validate_mve_draft_instance', return_value=[])
        self.val_patch.start()
        self.addCleanup(self.val_patch.stop)

    def _node(self, step, ntype='EVENT', **kw):
        return MveNode.objects.create(draft=self.draft, step_order=step, node_type=ntype, label=f's{step}', **kw)

    def export(self, mode='SAVE', **kw):
        return ExportMveOpenTideYaml.mutate(None, self.info, draft_id=self.draft.id, mode=mode, **kw)

    # --- export ---
    def test_lossy_feature_decision_blocked_without_any_effect(self):
        self._node(1)
        self._node(2, 'FEATURE', node_config={'type': 'FEATURE', 'feature_type': 'x', 'output_field': 'y', 'formula': 'dc(z)'})
        self._node(3, 'DECISION', node_config={'type': 'DECISION', 'threshold_logic': 'y>=4'})
        graph = PlaybookGraph.objects.create(title='W', organization=self.org, author=self.user, status='DEVELOPMENT', tlp_classification=self.draft.tlp_classification)
        for mode, kw in (('SAVE', {}), ('PREVIEW', {}), ('APPEND_WORKBENCH', {'target_graph_id': graph.id})):
            with patch('playbooks.hef_publish.create_repository_commit') as git:
                result = self.export(mode, **kw)
            self.assertFalse(result.success, mode)
            self.assertEqual({e['code'] for e in result.validation_errors}, {'unsupported_node_type'})
            self.assertEqual(result.yaml_text, '')
            git.assert_not_called()
        self.draft.refresh_from_db(); graph.refresh_from_db()
        self.assertEqual(self.draft.status, 'DRAFT')
        self.assertFalse(graph.opentide_yaml)

    def test_branching_edge_blocked(self):
        a, b, c = self._node(1), self._node(2), self._node(3)
        MveEdge.objects.create(draft=self.draft, source_node=a, target_node=c)
        result = self.export('SAVE')
        self.assertFalse(result.success)
        self.assertEqual(result.validation_errors[0]['code'], 'unsupported_graph_edge')
        self.draft.refresh_from_db(); self.assertEqual(self.draft.status, 'DRAFT')

    def test_span_conflict_blocked_and_values_preserved(self):
        self._node(1)
        self.draft.time_window_logic = {'window_type': 'sequence_window', 'max_total_span_ms': 5000}
        self.draft.save()
        result = self.export('SAVE')
        self.assertFalse(result.success)
        self.assertEqual(result.validation_errors[0]['code'], 'span_conflict')
        self.draft.refresh_from_db()
        self.assertEqual((self.draft.max_total_span_ms, self.draft.time_window_logic['max_total_span_ms']), (3000, 5000))

    def test_valid_event_rule_export_and_preview_do_not_change_status(self):
        self._node(1); self._node(2)
        preview = self.export('PREVIEW')
        self.assertTrue(preview.success)
        self.assertIn('max_total_span: 3000ms', preview.yaml_text)
        self.draft.refresh_from_db(); self.assertEqual(self.draft.status, 'DRAFT')
        saved = self.export('SAVE')
        self.assertTrue(saved.success)
        self.draft.refresh_from_db(); self.assertEqual(self.draft.status, 'EXPORTED')

    def test_corpus_overlap_does_not_raise_export_severity(self):
        self._node(1)
        self.draft.is_advops_validated = True
        self.draft.save()
        preview = self.export('PREVIEW')
        self.assertTrue(preview.success)
        self.assertIn('severity: HIGH', preview.yaml_text)
        self.assertNotIn('severity: CRITICAL', preview.yaml_text)

    def test_append_requires_editable_workbench(self):
        self._node(1)
        graph = PlaybookGraph.objects.create(title='W', organization=self.org, author=self.user,
                                             status='DEPLOYED', tlp_classification=self.draft.tlp_classification)
        with self.assertRaisesRegex(Exception, 'DEVELOPMENT or TUNING'):
            self.export('APPEND_WORKBENCH', target_graph_id=graph.id)
        self.draft.refresh_from_db(); graph.refresh_from_db()
        self.assertEqual(self.draft.status, 'DRAFT')
        self.assertFalse(graph.opentide_yaml)
        graph.status = 'TUNING'
        graph.save(update_fields=['status'])
        result = self.export('APPEND_WORKBENCH', target_graph_id=graph.id)
        self.assertTrue(result.success)
        graph.refresh_from_db()
        self.assertEqual(graph.status, 'TUNING')
        self.assertTrue(graph.opentide_yaml['mve_velocity_detections'])

    # --- node validation / immutability ---
    def _add(self, **kw):
        return AddMveNode.mutate(None, self.info, draft_id=self.draft.id, **kw)

    def test_new_feature_requires_content(self):
        with self.assertRaisesRegex(Exception, 'feature_type'):
            self._add(node_type='FEATURE', node_config={'type': 'FEATURE'})
        self.assertEqual(self.draft.nodes.count(), 0)
        ok = self._add(node_type='FEATURE', node_config={'type': 'FEATURE', 'feature_type': 'distinct_targets', 'output_field': 'n'})
        self.assertEqual(ok.node.node_type, 'FEATURE')

    def test_position_only_save_of_legacy_incomplete_node_still_works(self):
        legacy = self._node(1, 'FEATURE', node_config={'feature_type': 'x'})  # incomplete, pre-validation era
        result = UpdateMveNode.mutate(None, self.info, node_id=legacy.id, position_x=10.0, position_y=20.0)
        self.assertEqual(result.node.position_x, 10.0)
        # resending the identical legacy config is also not a content change
        UpdateMveNode.mutate(None, self.info, node_id=legacy.id, node_config={'feature_type': 'x'}, position_x=11.0)
        # changing it to something still invalid is rejected and nothing is written
        with self.assertRaises(Exception):
            UpdateMveNode.mutate(None, self.info, node_id=legacy.id, node_config={'type': 'FEATURE'})
        legacy.refresh_from_db(); self.assertEqual(legacy.node_config, {'feature_type': 'x'})

    def test_edit_reload_valid_decision_config(self):
        n = self._node(1, 'DECISION', node_config={'type': 'DECISION', 'downstream_recommendation': 'a'})
        cfg = {'type': 'DECISION', 'downstream_recommendation': 'a', 'threshold_logic': 'n>=4'}
        UpdateMveNode.mutate(None, self.info, node_id=n.id, node_config=cfg)
        n.refresh_from_db(); self.assertEqual(n.node_config, cfg)

    def test_exported_draft_blocks_content_writes_but_not_position(self):
        a, b = self._node(1), self._node(2)
        edge = MveEdge.objects.create(draft=self.draft, source_node=a, target_node=b)
        self.draft.status = 'EXPORTED'; self.draft.save()
        with self.assertRaisesRegex(Exception, 'immutable'):
            UpdateMveNode.mutate(None, self.info, node_id=a.id, label='changed')
        with self.assertRaisesRegex(Exception, 'immutable'):
            DeleteMveNode.mutate(None, self.info, node_id=a.id)
        with self.assertRaisesRegex(Exception, 'immutable'):
            self._add(node_type='EVENT')
        with self.assertRaisesRegex(Exception, 'immutable'):
            DeleteMveEdge.mutate(None, self.info, edge_id=edge.id)
        with self.assertRaisesRegex(Exception, 'immutable'):
            AddMveEdge.mutate(None, self.info, draft_id=self.draft.id, source_node_id=b.id, target_node_id=a.id)
        UpdateMveNode.mutate(None, self.info, node_id=a.id, position_x=5.0)
        a.refresh_from_db(); self.assertEqual((a.label, a.position_x), ('s1', 5.0))
