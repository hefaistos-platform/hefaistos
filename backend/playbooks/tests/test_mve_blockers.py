"""MVE release blockers: draft-row serialization, worker lifecycle, export timing blocks, repair.

Synthetic fixtures only. SQLite (test settings) ignores ``SELECT ... FOR UPDATE``, so real row-lock
contention is not reproducible here. These tests instead assert (a) that every content writer and the
final export take the draft-row lock, (b) the deterministic interleavings the lock exists to serialize
(by injecting the competing write at the exact point a race would land), and (c) that no provider/Git
call runs inside a transaction.
"""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models import QuerySet
from django.test import TestCase
from django.utils import timezone

from data_catalog.models import DataSource
from organizations.models import Organization
from playbooks.models import MveDraft, MveEdge, MveNode, MveValidationRun, PlaybookGraph
from playbooks.schema import (
    AddMveEdge, AddMveNode, CreateWorkbenchFromMve, DeleteMveEdge, DeleteMveNode, ExportMveOpenTideYaml,
    UpdateMveDraft, UpdateMveNode,
)
from rules.models import RuleRepository

SEQ = {'window_type': 'sequence_window'}


class Base(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Synthetic org')
        self.user = get_user_model().objects.create_user(username='mve_blockers', organization=self.org, role='ADMIN')
        self.info = SimpleNamespace(context=SimpleNamespace(user=self.user))
        self.draft = MveDraft.objects.create(name='Synthetic chain', organization=self.org, author=self.user,
                                             max_total_span_ms=3000)
        self.ds = DataSource.objects.create(name='Synthetic DS', organization=self.org, platform='x')
        patcher = patch('playbooks.schema._validate_mve_draft_instance', return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.base_savepoints = len(connection.savepoint_ids)

    def node(self, step, ntype='EVENT', **kw):
        if ntype == 'EVENT':
            kw.setdefault('data_source', self.ds)
        return MveNode.objects.create(draft=self.draft, step_order=step, node_type=ntype, label=f's{step}', **kw)

    def export(self, mode='SAVE', **kw):
        return ExportMveOpenTideYaml.mutate(None, self.info, draft_id=self.draft.id, mode=mode, **kw)

    def status(self):
        return MveDraft.objects.get(pk=self.draft.pk).status

    def assert_outside_transaction(self):
        """Provider/Git/engine calls must not run inside a mutation's own atomic block."""
        self.assertEqual(len(connection.savepoint_ids), self.base_savepoints)


class LockUsageTests(Base):
    def spy(self):
        original = QuerySet.select_for_update
        locked_models = []

        def wrapper(qs, *a, **k):
            locked_models.append(qs.model)
            return original(qs, *a, **k)

        return patch.object(QuerySet, 'select_for_update', autospec=True, side_effect=wrapper), locked_models

    def assert_locks_draft(self, call):
        patcher, locked = self.spy()
        with patcher:
            call()
        self.assertIn(MveDraft, locked)

    def test_every_content_writer_takes_the_draft_row_lock(self):
        a, b = self.node(1), self.node(2)
        edge = MveEdge.objects.create(draft=self.draft, source_node=a, target_node=b)
        self.assert_locks_draft(lambda: UpdateMveDraft.mutate(None, self.info, draft_id=self.draft.id, name='renamed'))
        self.assert_locks_draft(lambda: AddMveNode.mutate(None, self.info, draft_id=self.draft.id, node_type='EVENT', data_source_id=self.ds.id))
        self.assert_locks_draft(lambda: UpdateMveNode.mutate(None, self.info, node_id=a.id, label='x'))
        self.assert_locks_draft(lambda: UpdateMveNode.mutate(None, self.info, node_id=a.id, position_x=3.0))
        self.assert_locks_draft(lambda: DeleteMveEdge.mutate(None, self.info, edge_id=edge.id))
        self.assert_locks_draft(lambda: AddMveEdge.mutate(None, self.info, draft_id=self.draft.id,
                                                          source_node_id=a.id, target_node_id=b.id))
        self.assert_locks_draft(lambda: DeleteMveNode.mutate(None, self.info, node_id=b.id))

    def test_final_exports_take_the_lock_but_preview_does_not(self):
        self.node(1)
        graph = PlaybookGraph.objects.create(title='W', organization=self.org, author=self.user, status='DEVELOPMENT',
                                             tlp_classification=self.draft.tlp_classification)
        patcher, locked = self.spy()
        with patcher:
            self.export('PREVIEW')
        self.assertEqual(locked, [])
        self.assert_locks_draft(lambda: self.export('SAVE'))
        self.assert_locks_draft(lambda: self.export('APPEND_WORKBENCH', target_graph_id=graph.id))

    def test_create_workbench_takes_the_lock(self):
        self.node(1)
        with patch('playbooks.schema._enrich_mve_workbench_context_with_ai') as enrich:
            enrich.return_value = ('ctx', None, None)
            self.assert_locks_draft(lambda: CreateWorkbenchFromMve.mutate(None, self.info, draft_id=self.draft.id,
                                                                          enrich_with_ai=False))
        self.assertEqual(self.status(), 'EXPORTED')

    def test_node_and_edge_writes_bump_draft_updated_at_but_position_only_does_not(self):
        a, b = self.node(1), self.node(2)
        before = MveDraft.objects.get(pk=self.draft.pk).updated_at
        UpdateMveNode.mutate(None, self.info, node_id=a.id, position_x=9.0)
        self.assertEqual(MveDraft.objects.get(pk=self.draft.pk).updated_at, before)
        for call in (
            lambda: UpdateMveNode.mutate(None, self.info, node_id=a.id, label='changed'),
            lambda: AddMveNode.mutate(None, self.info, draft_id=self.draft.id, node_type='EVENT', data_source_id=self.ds.id),
            lambda: AddMveEdge.mutate(None, self.info, draft_id=self.draft.id, source_node_id=a.id, target_node_id=b.id),
        ):
            prev = MveDraft.objects.get(pk=self.draft.pk).updated_at
            call()
            self.assertGreater(MveDraft.objects.get(pk=self.draft.pk).updated_at, prev)


class ExportConsistencyTests(Base):
    def make_repo(self):
        repo = RuleRepository.objects.create(organization=self.org, name='r', git_url='https://git.example.test/o/r.git')
        repo.token = 'synthetic-token'
        repo.save()
        return repo

    def test_push_git_claims_exported_before_push_so_edits_during_push_are_refused(self):
        a = self.node(1)
        repo = self.make_repo()
        seen = {}

        def push(**kwargs):
            self.assert_outside_transaction()
            seen['status_during_push'] = self.status()
            seen['yaml'] = kwargs['files']
            with self.assertRaisesRegex(Exception, 'immutable'):
                UpdateMveNode.mutate(None, self.info, node_id=a.id, label='edited during push')
            with self.assertRaisesRegex(Exception, 'immutable'):
                UpdateMveDraft.mutate(None, self.info, draft_id=self.draft.id, name='edited during push')
            client = MagicMock()
            client.file_web_url.return_value = 'https://git.example.test/o/r/blob/main/x.yaml'
            return None, client

        with patch('playbooks.hef_publish.create_repository_commit', side_effect=push):
            result = self.export('PUSH_GIT', repository_id=repo.id)
        self.assertTrue(result.success)
        self.assertEqual(seen['status_during_push'], 'EXPORTED')
        a.refresh_from_db()
        self.assertEqual(a.label, 's1')
        # what was pushed is what the frozen draft contains
        self.assertIn('MVE-CHAIN', next(iter(seen['yaml'].values())))
        self.assertEqual(self.status(), 'EXPORTED')

    def test_push_failure_releases_the_claim_only_if_still_ours(self):
        self.node(1)
        repo = self.make_repo()
        with patch('playbooks.hef_publish.create_repository_commit', side_effect=RuntimeError('git down')):
            with self.assertRaisesRegex(RuntimeError, 'git down'):
                self.export('PUSH_GIT', repository_id=repo.id)
        self.assertEqual(self.status(), 'DRAFT')
        # and the draft is editable again
        UpdateMveDraft.mutate(None, self.info, draft_id=self.draft.id, name='again')

    def test_push_failure_does_not_downgrade_a_draft_that_was_already_exported(self):
        self.node(1)
        MveDraft.objects.filter(pk=self.draft.pk).update(status='EXPORTED')
        repo = self.make_repo()
        with patch('playbooks.hef_publish.create_repository_commit', side_effect=RuntimeError('git down')):
            with self.assertRaises(RuntimeError):
                self.export('PUSH_GIT', repository_id=repo.id)
        self.assertEqual(self.status(), 'EXPORTED')

    def test_push_config_errors_do_not_claim_the_draft(self):
        self.node(1)
        with self.assertRaisesRegex(Exception, 'repositoryId'):
            self.export('PUSH_GIT')
        self.assertEqual(self.status(), 'DRAFT')

    def test_empty_draft_and_blocked_export_leave_status_alone(self):
        with self.assertRaisesRegex(Exception, 'empty'):
            self.export('SAVE')
        self.assertEqual(self.status(), 'DRAFT')

    def test_save_sees_edit_committed_before_it_and_exports_that_content(self):
        a = self.node(1)
        UpdateMveNode.mutate(None, self.info, node_id=a.id, label='final label')
        result = self.export('SAVE')
        self.assertTrue(result.success)
        a.refresh_from_db()
        self.assertEqual(a.label, 'final label')


class ExportTimingBlockTests(Base):
    def setUp(self):
        super().setUp()
        self.node(1)

    def set_timing(self, scalar, twl):
        self.draft.max_total_span_ms = scalar
        self.draft.time_window_logic = twl
        self.draft.save()

    def assert_blocked(self, code):
        graph = PlaybookGraph.objects.create(title='W', organization=self.org, author=self.user, status='DEVELOPMENT',
                                             tlp_classification=self.draft.tlp_classification)
        for mode, kw in (('SAVE', {}), ('PUSH_GIT', {}), ('APPEND_WORKBENCH', {'target_graph_id': graph.id}), ('PREVIEW', {})):
            with patch('playbooks.hef_publish.create_repository_commit') as git:
                result = self.export(mode, **kw) if mode != 'PUSH_GIT' else self.export_push_blocked()
            self.assertFalse(result.success, mode)
            self.assertIn(code, [e['code'] for e in result.validation_errors], mode)
            self.assertEqual(result.yaml_text, '')
            git.assert_not_called()
        graph.refresh_from_db()
        self.assertEqual(self.status(), 'DRAFT')
        self.assertFalse(graph.opentide_yaml)

    def export_push_blocked(self):
        repo = RuleRepository.objects.create(organization=self.org, name='r2', git_url='https://git.example.test/o/r.git')
        repo.token = 'synthetic-token'
        repo.save()
        return self.export('PUSH_GIT', repository_id=repo.id)

    def test_default_800_with_conflicting_nested_bound_is_blocked_everywhere(self):
        self.set_timing(800, {**SEQ, 'max_total_span_ms': 5000})
        self.assert_blocked('span_default_conflict')

    def test_default_800_gap_only_is_blocked_everywhere(self):
        self.set_timing(800, {**SEQ, 'max_inter_step_gap_ms': 500})
        self.assert_blocked('span_default_gap_only')

    def test_preview_reports_the_conflict_with_both_values(self):
        self.set_timing(800, {**SEQ, 'max_total_span_ms': 5000})
        errors = self.export('PREVIEW').validation_errors
        self.assertTrue(any('800' in e['message'] and '5000' in e['message'] for e in errors))

    def test_values_are_never_rewritten(self):
        self.set_timing(800, {**SEQ, 'max_total_span_ms': 5000})
        self.export('SAVE')
        self.draft.refresh_from_db()
        self.assertEqual((self.draft.max_total_span_ms, self.draft.time_window_logic['max_total_span_ms']), (800, 5000))

    def test_equal_800_and_800_exports(self):
        self.set_timing(800, {**SEQ, 'max_total_span_ms': 800})
        self.assertTrue(self.export('SAVE').success)


class OptimisticUpdatedAtTests(Base):
    def test_draft_edit_with_stale_precondition_is_refused_and_writes_nothing(self):
        stale = self.draft.updated_at - timedelta(seconds=5)
        with self.assertRaisesRegex(Exception, 'changed since'):
            UpdateMveDraft.mutate(None, self.info, draft_id=self.draft.id, name='lost update', expected_updated_at=stale)
        self.assertEqual(MveDraft.objects.get(pk=self.draft.pk).name, 'Synthetic chain')

    def test_draft_edit_with_current_or_absent_precondition_works(self):
        UpdateMveDraft.mutate(None, self.info, draft_id=self.draft.id, name='one',
                              expected_updated_at=MveDraft.objects.get(pk=self.draft.pk).updated_at)
        UpdateMveDraft.mutate(None, self.info, draft_id=self.draft.id, name='two')
        self.assertEqual(MveDraft.objects.get(pk=self.draft.pk).name, 'two')

    def test_node_edit_with_stale_precondition_is_refused(self):
        a = self.node(1)
        stale = a.updated_at - timedelta(seconds=5)
        with self.assertRaisesRegex(Exception, 'changed since'):
            UpdateMveNode.mutate(None, self.info, node_id=a.id, label='lost update', expected_updated_at=stale)
        a.refresh_from_db()
        self.assertEqual(a.label, 's1')
        UpdateMveNode.mutate(None, self.info, node_id=a.id, label='ok', expected_updated_at=a.updated_at)
        a.refresh_from_db()
        self.assertEqual(a.label, 'ok')


class WorkerLifecycleTests(Base):
    def setUp(self):
        super().setUp()
        from playbooks import mve_validation_worker as worker
        self.worker = worker
        self.node(1)
        self.run_row = MveValidationRun.objects.create(draft=self.draft, status=MveValidationRun.RunStatus.PENDING)
        for target, value in (('validate_mve_draft_payload', []),):
            p = patch.object(worker, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(worker, 'publish_event')
        self.events = p.start()
        self.addCleanup(p.stop)

    def process(self, advops=None):
        match = [{'report_id': 'r', 'confidence': 1.0}]
        calls = {'n': 0}

        def fake_advops(draft, terms):
            self.assert_outside_transaction()
            calls['n'] += 1
            if advops:
                advops()
            return match

        with patch.object(self.worker, '_validate_against_advops', side_effect=fake_advops), \
             patch.object(self.worker, '_validate_against_ach', return_value=[]):
            self.worker.process_validation_run(str(self.run_row.id))
        self.run_row.refresh_from_db()
        return MveDraft.objects.get(pk=self.draft.pk)

    def test_normal_run_validates_and_runs_provider_work_outside_a_transaction(self):
        draft = self.process()
        self.assertEqual(draft.status, 'MODELED')
        self.assertTrue(draft.is_advops_validated)
        self.assertEqual(self.run_row.status, 'COMPLETED')

    def test_concurrent_export_is_never_overwritten_or_annotated(self):
        draft = self.process(advops=lambda: MveDraft.objects.filter(pk=self.draft.pk).update(status='EXPORTED'))
        self.assertEqual(draft.status, 'EXPORTED')
        self.assertFalse(draft.is_advops_validated)
        self.assertEqual(draft.validation_summary, {})
        self.assertEqual(self.run_row.status, 'COMPLETED')
        self.assertTrue(self.run_row.result_data.get('draft_not_updated'))

    def test_draft_edited_mid_run_discards_stale_result(self):
        node = MveNode.objects.get(draft=self.draft)
        draft = self.process(advops=lambda: UpdateMveNode.mutate(None, self.info, node_id=node.id, label='edited mid-run'))
        self.assertEqual(draft.status, 'DRAFT')
        self.assertFalse(draft.is_advops_validated)
        self.assertEqual(self.run_row.status, 'FAILED')
        self.assertIn('changed during validation', self.run_row.error_message)

    def test_draft_metadata_edit_mid_run_also_discards(self):
        draft = self.process(advops=lambda: UpdateMveDraft.mutate(None, self.info, draft_id=self.draft.id, name='renamed'))
        self.assertFalse(draft.is_advops_validated)
        self.assertEqual(self.run_row.status, 'FAILED')

    def test_worker_final_write_takes_the_draft_lock(self):
        original = QuerySet.select_for_update
        locked = []

        def wrapper(qs, *a, **k):
            locked.append(qs.model)
            return original(qs, *a, **k)

        with patch.object(QuerySet, 'select_for_update', autospec=True, side_effect=wrapper):
            self.process()
        self.assertIn(MveDraft, locked)


class GenerationStaleStatusTests(TestCase):
    """GenerateMveDetectionRule must not advance/overwrite lifecycle from a stale in-memory draft."""

    def setUp(self):
        from ai_assistant.models import UserAISettings
        from playbooks.tests.test_mve_generation_safety import MveGenerationSafetyTests as G

        class T(G):
            def runTest(self):
                pass

        self.helper = T()
        self.org = self.helper.org = Organization.objects.create(name='gen-stale')
        self.user = self.helper.user = get_user_model().objects.create_user('gen-stale-user', organization=self.org, role='ANALYST')
        UserAISettings.objects.create(user=self.user)
        self.draft = self.helper.make_draft()
        self.info = SimpleNamespace(context=SimpleNamespace(user=self.user))
        self.base = len(connection.savepoint_ids)

    def generate(self, during_provider):
        def provider(settings, context, fmt, **kwargs):
            self.assertEqual(len(connection.savepoint_ids), self.base)  # provider call outside any transaction
            during_provider()
            return 'rule text', 'P'

        from playbooks.schema import GenerateMveDetectionRule
        with patch('playbooks.schema.generate_rule', side_effect=provider), \
             patch('playbooks.schema._get_effective_ai_settings', return_value=SimpleNamespace()), \
             patch('playbooks.schema._enrich_with_rag_reference_context', side_effect=lambda user, ctx, **k: (ctx, [])):
            return GenerateMveDetectionRule.mutate(None, self.info, self.draft.id, 'KQL')

    def status(self):
        return MveDraft.objects.get(pk=self.draft.pk).status

    def test_no_competition_advances_status(self):
        result = self.generate(lambda: None)
        self.assertTrue(result.success)
        self.assertEqual(self.status(), 'GENERATION_READY')

    def test_concurrent_export_is_not_overwritten(self):
        result = self.generate(lambda: MveDraft.objects.filter(pk=self.draft.pk).update(status='EXPORTED'))
        self.assertTrue(result.success)
        self.assertEqual(self.status(), 'EXPORTED')

    def test_concurrent_edit_blocks_advance_and_warns(self):
        result = self.generate(lambda: MveDraft.objects.filter(pk=self.draft.pk).update(
            name='edited', updated_at=timezone.now() + timedelta(seconds=1)))
        self.assertEqual(self.status(), 'DRAFT')
        self.assertTrue(any('status was not advanced' in w for w in result.warnings))


class RepairPathTests(TestCase):
    def test_repair_is_never_invoked_for_mve_specification_context(self):
        from services import ai_generation_worker as w
        spec_text = '<mve_detection_specification>max_total_span_ms = 3000</mve_detection_specification>'
        task = MagicMock()
        task.organization_id = 1
        task.user.organization_id = 1
        task.input_data = {'output_format': 'KQL', 'playbook_context': {'mve_detection_specification': spec_text}}
        task.id = 'task'
        bundle = {'primary_rule': 'broken kql'}
        invalid = {'is_valid': False, 'issues': [{'code': 'X', 'message': 'bad'}]}
        with patch('ai_assistant.models.UserAISettings.objects.get'), \
             patch('ai_assistant.schema._get_effective_ai_settings'), \
             patch('ai_assistant.engine.generate_rule_bundle', return_value=(bundle, 'P')), \
             patch('ai_assistant.engine.repair_rule_with_validation_feedback') as repair, \
             patch('ai_assistant.rag_templates.retrieve_reference_context', return_value=[]), \
             patch('rules.validation_gateway.validate_rule_content', return_value=invalid), \
             patch.object(w, 'AI_VALIDATION_GATE_FORMATS', {'KQL'}), \
             patch.object(w, '_mark_reference_files_used'):
            result = w._run_generate_rule(task)
        repair.assert_not_called()
        self.assertEqual(result['validation_status'], 'ADVISORY_REVIEW_REQUIRED')

    def test_repair_still_runs_for_non_mve_context(self):
        from services import ai_generation_worker as w
        task = MagicMock()
        task.organization_id = 1
        task.user.organization_id = 1
        task.input_data = {'output_format': 'KQL', 'playbook_context': {}}
        task.id = 'task'
        invalid = {'is_valid': False, 'issues': [{'code': 'X', 'message': 'bad'}]}
        with patch('ai_assistant.models.UserAISettings.objects.get'), \
             patch('ai_assistant.schema._get_effective_ai_settings'), \
             patch('ai_assistant.engine.generate_rule_bundle', return_value=({'primary_rule': 'broken'}, 'P')), \
             patch('ai_assistant.engine.repair_rule_with_validation_feedback', return_value=('fixed', 'P')) as repair, \
             patch('ai_assistant.rag_templates.retrieve_reference_context', return_value=[]), \
             patch('rules.validation_gateway.validate_rule_content', return_value=invalid), \
             patch.object(w, 'AI_VALIDATION_GATE_FORMATS', {'KQL'}), \
             patch.object(w, '_mark_reference_files_used'):
            w._run_generate_rule(task)
        repair.assert_called()

    def test_mve_generation_mutation_does_not_import_or_call_repair(self):
        import inspect
        from playbooks import schema
        source = inspect.getsource(schema.GenerateMveDetectionRule)
        self.assertNotIn('repair', source.lower())
