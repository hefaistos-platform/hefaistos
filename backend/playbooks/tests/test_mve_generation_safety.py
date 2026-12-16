"""MVE generation fail-closed safety: conflicts, size, EQL aggregation, UNSUPPORTED output, lifecycle.

Drives the real ``GenerateMveDetectionRule`` mutation; only the provider and retrieval are stubbed.
Every refusal must happen without a stored artifact, and pre-provider refusals without a provider call.
All fixtures are synthetic.
"""
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from ai_assistant import engine
from ai_assistant.models import AIGenerationTask, AIRuleGenerationArtifact, UserAISettings
from ai_assistant.prompt_defaults import PROMPT_DEFAULTS
from ai_assistant.prompt_registry import ResolvedPrompt
from organizations.models import Organization
from playbooks import mve_generation_spec as spec
from playbooks.models import MveDraft, MveNode
from playbooks.schema import GenerateMveDetectionRule
from playbooks.tests.test_mve_generation_prompt import RESPONSE, MveGenerationPromptTests, _base_draft_fields


def response_with_primary(text):
    return RESPONSE.replace('---PRIMARY-RULE-START---\nrule\n', f'---PRIMARY-RULE-START---\n{text}\n')


class SpecUnitTests(SimpleTestCase):
    def test_marker_detection(self):
        for text in ('# UNSUPPORTED CLAUSE: threshold', '// unsupported clause: x', 'UNSUPPORTED', '-- UNSUPPORTED: no',
                     'sequence ...\n/* UNSUPPORTED CLAUSE */', 'note: UNSUPPORTED CLAUSE here'):
            self.assertTrue(spec.has_unsupported_marker(text), text)
        for text in ('where unsupported_flag == true', 'a supported rule', '', None):
            self.assertFalse(spec.has_unsupported_marker(text), text)

    def test_builder_refuses_instead_of_truncating(self):
        draft = {'time_window_logic': {}, 'measurement_model': {}}
        with self.assertRaises(spec.MveSpecTooLarge) as ctx:
            spec.build_mve_detection_specification(draft, [{'type': 'CONTEXT', 'label': 'x', 'criteria': {'a': 'x' * 5000}}])
        self.assertIn('character limit', str(ctx.exception))
        nodes = [{'type': 'CONTEXT', 'label': str(i)} for i in range(spec.MAX_NODES + 1)]
        with self.assertRaises(spec.MveSpecTooLarge):
            spec.build_mve_detection_specification(draft, nodes)
        with self.assertRaises(spec.MveSpecTooLarge):
            spec.build_mve_detection_specification(draft, [], [{'source': 'a', 'target': 'b'}] * (spec.MAX_EDGES + 1))

    def test_builder_never_picks_a_side_on_conflict(self):
        text = spec.build_mve_detection_specification(
            {'max_total_span_ms': 5000, 'time_window_logic': {'max_total_span_ms': 3000}}, [])
        self.assertIn('CONFLICT', text)
        self.assertIn('Neither is preferred', text)
        self.assertNotIn('is the one to implement', text)


class MveGenerationSafetyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Organization.objects.create(name='MVE safety pilot')
        cls.user = get_user_model().objects.create_user('mve-safety-analyst', organization=cls.org, role='ANALYST')
        UserAISettings.objects.create(user=cls.user)

    make_draft = MveGenerationPromptTests.make_draft

    def run_generation(self, draft, fmt='KQL', output=RESPONSE):
        calls = []

        def provider(user_settings, provider_name, system_prompt, user_prompt):
            calls.append(user_prompt)
            return output

        default = PROMPT_DEFAULTS['rule_generation.generate']
        resolved = ResolvedPrompt(default['instructions'], 'DEFAULT', 'v', 'h', 'f')
        info = SimpleNamespace(context=SimpleNamespace(user=self.user))
        with patch.object(engine, 'build_available', return_value=['GPT-5.5']), \
             patch.object(engine, '_invoke_detection_generation_model', side_effect=provider), \
             patch('ai_assistant.prompt_registry.resolve_prompt', return_value=resolved), \
             patch('ai_assistant.rag_templates.retrieve_reference_context', return_value=[]):
            result = GenerateMveDetectionRule.mutate(None, info, draft.id, fmt)
        return result, calls

    def codes(self, result):
        return [e['code'] for e in result.validation_errors]

    def assertRefusedBeforeProvider(self, result, calls, code):
        self.assertFalse(result.success)
        self.assertEqual(calls, [])
        self.assertEqual(result.generated_rule, '')
        self.assertIn(code, self.codes(result))
        self.assertEqual(AIGenerationTask.objects.count(), 0)
        self.assertEqual(AIRuleGenerationArtifact.objects.count(), 0)

    # -- span: explicit values preserved, conflicts refused ------------------------------------
    def test_conflicting_scalar_and_nested_span_fail_before_provider(self):
        for scalar in (5000, 3001, 2999, 1):
            AIGenerationTask.objects.all().delete()
            result, calls = self.run_generation(self.make_draft(max_total_span_ms=scalar))
            self.assertRefusedBeforeProvider(result, calls, 'span_conflict')
            text = ' '.join(e['message'] for e in result.validation_errors)
            self.assertIn(str(scalar), text)
            self.assertIn('3000', text)
            self.assertTrue(any('agree' in w for w in result.warnings))

    def test_conflict_refusal_is_deterministic(self):
        draft = self.make_draft(max_total_span_ms=5000)
        first, _ = self.run_generation(draft)
        second, _ = self.run_generation(draft)
        self.assertEqual((first.message, first.validation_errors, first.warnings),
                         (second.message, second.validation_errors, second.warnings))

    def test_default_scalar_800_with_nested_span_is_not_a_conflict_but_is_flagged(self):
        result, calls = self.run_generation(self.make_draft(max_total_span_ms=800))
        self.assertTrue(result.success, result.message)
        self.assertEqual(len(calls), 1)
        self.assertIn('max_total_span_ms = 3000 (milliseconds, authored in time_window_logic', calls[0])
        self.assertIn('stored default', calls[0])
        self.assertTrue(any('legacy default' in w for w in result.warnings))

    def test_explicit_non_default_scalar_only_is_preserved_not_treated_as_default(self):
        window = dict(_base_draft_fields()['time_window_logic'])
        window.pop('max_total_span_ms')
        window['max_inter_step_gap_ms'] = 700
        result, calls = self.run_generation(self.make_draft(time_window_logic=window, max_total_span_ms=3000))
        self.assertTrue(result.success, result.message)
        self.assertIn('draft-level max_total_span_ms = 3000 (milliseconds, authored in the draft span field', calls[0])
        self.assertNotIn('unconfirmed', calls[0][calls[0].index('TIME FIELD'):calls[0].index('NODES IN STEP ORDER')])

    def test_default_800_scalar_only_stays_unconfirmed(self):
        window = dict(_base_draft_fields()['time_window_logic'])
        window.pop('max_total_span_ms')
        window['max_inter_step_gap_ms'] = 700
        result, calls = self.run_generation(self.make_draft(time_window_logic=window, max_total_span_ms=800))
        self.assertTrue(result.success, result.message)
        self.assertIn('unconfirmed: this equals the stored default', calls[0])

    def test_prompt_never_tells_model_to_prefer_nested_value(self):
        result, calls = self.run_generation(self.make_draft(max_total_span_ms=800))
        for phrase in ('is the one to implement', 'prefer'):
            self.assertNotIn(phrase, calls[0][calls[0].index('TIME FIELD'):calls[0].index('NODES IN STEP ORDER')])

    def test_gap_larger_than_span_is_refused_by_shared_timing_helper(self):
        window = dict(_base_draft_fields()['time_window_logic'], max_inter_step_gap_ms=9000)
        result, calls = self.run_generation(self.make_draft(time_window_logic=window))
        self.assertRefusedBeforeProvider(result, calls, 'invalid_combination')

    # -- size: never truncate ---------------------------------------------------------------------
    def test_oversized_specification_fails_clearly_without_provider_call(self):
        draft = self.make_draft()
        node = draft.nodes.get(node_type='EVENT', step_order=1)
        node.criteria = {'event.action': 'x' * 50000}
        node.save()
        result, calls = self.run_generation(draft)
        self.assertRefusedBeforeProvider(result, calls, 'spec_too_large')
        self.assertIn('too large', result.message)
        self.assertTrue(any('never truncated' in w for w in result.warnings))

    def test_too_many_nodes_fails_instead_of_dropping_decision_logic(self):
        draft = self.make_draft()
        for index in range(spec.MAX_NODES):
            MveNode.objects.create(draft=draft, step_order=10 + index, node_type='CONTEXT', label=f'filler {index}',
                                   node_config={'type': 'CONTEXT', 'condition': 'c', 'effect': 'e'})
        result, calls = self.run_generation(draft)
        self.assertRefusedBeforeProvider(result, calls, 'spec_too_large')

    # -- EQL aggregation ---------------------------------------------------------------------------
    def test_eql_with_authored_aggregation_is_refused_before_provider(self):
        result, calls = self.run_generation(self.make_draft(), 'EQL')
        self.assertRefusedBeforeProvider(result, calls, 'eql_aggregation_unsupported')
        text = ' '.join(e['message'] for e in result.validation_errors)
        for needle in ('formula', 'threshold_logic'):
            self.assertIn(needle, text)
        self.assertTrue(any('free-text' in w for w in result.warnings))

    def test_eql_sequence_only_draft_is_not_refused(self):
        draft = self.make_draft()
        MveNode.objects.filter(draft=draft, node_type__in=['FEATURE', 'DECISION']).delete()
        result, calls = self.run_generation(draft, 'EQL')
        self.assertTrue(result.success, result.message)
        self.assertEqual(len(calls), 1)

    def test_same_aggregation_draft_still_generates_for_kql(self):
        result, calls = self.run_generation(self.make_draft(), 'KQL')
        self.assertTrue(result.success, result.message)

    # -- UNSUPPORTED model output --------------------------------------------------------------------
    def test_unsupported_marker_is_rejected_and_not_captured(self):
        draft = self.make_draft(status=MveDraft.DraftStatus.MODELED)
        for text in ('# UNSUPPORTED CLAUSE: distinct count >= 4 in rolling 10m\nsequence by user.name [any where true]',
                     'UNSUPPORTED CLAUSE: threshold\nsequence by user.name [any where true]',
                     '```\n// UNSUPPORTED: whole rule\n```'):
            AIGenerationTask.objects.all().delete()
            result, calls = self.run_generation(draft, 'KQL', response_with_primary(text))
            self.assertEqual(len(calls), 1)
            self.assertFalse(result.success)
            self.assertEqual(result.generated_rule, '')
            self.assertIsNone(result.generation_artifact_id)
            self.assertIn('unsupported_clause', self.codes(result))
            self.assertEqual(AIRuleGenerationArtifact.objects.count(), 0)
            task = AIGenerationTask.objects.get()
            self.assertEqual(task.status, AIGenerationTask.TaskStatus.FAILED)
            self.assertNotIn('rule', task.result_data)
            draft.refresh_from_db()
            self.assertEqual(draft.status, 'MODELED')

    def test_clean_output_is_still_captured(self):
        result, _ = self.run_generation(self.make_draft(), 'KQL', response_with_primary('T | where x == 1'))
        self.assertTrue(result.success, result.message)
        self.assertIsNotNone(result.generation_artifact_id)
        self.assertTrue(any('unverified' in w for w in result.warnings))

    def test_identifier_containing_unsupported_is_not_rejected(self):
        result, _ = self.run_generation(self.make_draft(), 'KQL', response_with_primary('T | where unsupported_flag == 1'))
        self.assertTrue(result.success, result.message)

    # -- lifecycle -----------------------------------------------------------------------------------
    def test_generation_does_not_downgrade_validated_or_exported(self):
        for status in (MveDraft.DraftStatus.VALIDATED, MveDraft.DraftStatus.EXPORTED):
            draft = self.make_draft(status=status)
            result, _ = self.run_generation(draft)
            self.assertTrue(result.success, result.message)
            draft.refresh_from_db()
            self.assertEqual(draft.status, status)

    def test_generation_advances_modeled_and_draft(self):
        for status in (MveDraft.DraftStatus.DRAFT, MveDraft.DraftStatus.MODELED):
            draft = self.make_draft(status=status)
            result, _ = self.run_generation(draft)
            self.assertTrue(result.success, result.message)
            draft.refresh_from_db()
            self.assertEqual(draft.status, 'GENERATION_READY')
