"""MVE generation prompt fidelity.

These tests drive the real ``GenerateMveDetectionRule`` mutation, the real MVE context builder, the
real RAG enrichment/prompt builder and the real ``generate_rule_bundle`` prompt assembly. Only the
model provider call (and the retrieval backend) is stubbed, so the assertions are made on the exact
prompt text that would be sent. All fixtures are synthetic. Nothing here verifies that a generated
rule works: generation is not verification.
"""
import json
import pathlib
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from ai_assistant import engine
from ai_assistant.models import UserAISettings
from ai_assistant.prompt_defaults import PROMPT_DEFAULTS
from ai_assistant.prompt_registry import ResolvedPrompt
from organizations.models import Organization
from playbooks.models import MveDraft, MveEdge, MveNode
from playbooks.schema import GenerateMveDetectionRule

GOLDEN = pathlib.Path(__file__).resolve().parents[2] / 'ai_assistant' / 'tests' / 'golden' / 'non_mve_prompts.json'

SPEC_START = 'MVE DETECTION SPECIFICATION'
EQL_GUIDANCE = 'EQL FORMAT GUIDANCE (MVE)'
FORBIDDEN_EQUIVALENCE = 'Do not present an approximation as equivalent'

RESPONSE = (
    '---GENERATION-SUMMARY-START---\nsummary\n---GENERATION-SUMMARY-END---\n'
    '---PRIMARY-RULE-START---\nrule\n---PRIMARY-RULE-END---\n'
    '---QUICK-WIN-RULE-START---\nq\n---QUICK-WIN-RULE-END---\n'
    '---ROBUST-RULE-START---\nr\n---ROBUST-RULE-END---\n'
    '---CORRELATION-IDEAS-START---\nc\n---CORRELATION-IDEAS-END---\n'
    '---EXPECTED-BLIND-SPOTS-START---\nb\n---EXPECTED-BLIND-SPOTS-END---\n'
    '---TEST-GUIDANCE-START---\nt\n---TEST-GUIDANCE-END---\n'
)

CONFLICTING_EXAMPLE = [{
    'title': 'Retrieved synthetic example', 'source_ref': 'synthetic/ref', 'repository_name': 'synthetic',
    'language': 'KQL', 'description': 'sequence within 60s, threshold 2',
    'content': 'sequence by user.name with maxspan=60s [any where true] [any where true] | where dcount > 2',
}]


def _base_draft_fields(**overrides):
    fields = dict(
        name='Synthetic burst across targets',
        anchor_entity='user.name',
        # Deliberately different from the nested authored span so a conflict is visible.
        max_total_span_ms=5000,
        analytic_family='sequence_compression',
        behavior_object={
            'actor_entity_type': 'user', 'action_family': 'authentication', 'target_entity_type': 'host',
            'channel': 'network', 'detection_objective': 'Detect one account touching many hosts quickly',
            'canonical_sentence': 'One user fails then succeeds against many distinct hosts',
        },
        dimensions={'primary': ['cardinality'], 'secondary': [], 'rationale': 'distinct hosts'},
        measurement_model={
            'counted_action': 'logon attempt',
            'aggregation_keys': ['destination.host'],
            'grouping_keys': ['user.name'],
            'feature_set': ['distinct_targets'],
        },
        time_window_logic={
            'lookback_window': '24h', 'detection_window': '10m', 'window_type': 'sequence_window',
            'event_time_field': '@timestamp', 'ordering_confidence': 'high',
            'max_total_span_ms': 3000, 'envelope_window': '2h',
        },
        baseline_strategy={'baseline_required': False, 'baseline_types': [], 'historical_period': ''},
        context_risk={'expected_automation': 'scheduled scanner svc-scan',
                      'benign_overlaps': ['svc-scan service account', 'vuln scanner subnet']},
        generation_profile={
            'selected_output_format': 'KQL', 'generation_mode': 'single_hardened_rule',
            'hardening_options': {k: True for k in (
                'include_benign_overlap_handling', 'include_baseline_comparison', 'include_triage_evidence_fields',
                'include_deception_confidence_logic', 'include_threshold_rationale_comments')},
            'grounding_inputs': {k: True for k in (
                'use_behavior_object', 'use_dimensions', 'use_measurement_model', 'use_time_window_logic',
                'use_baseline_strategy', 'use_context_risk', 'use_node_graph')},
        },
        downstream_handoff={'open_in_monaco_editor': True, 'save_to_rule_hub': False,
                            'generate_opentide_yaml': False, 'append_to_workbench': False},
    )
    fields.update(overrides)
    return fields


class MveGenerationPromptTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Organization.objects.create(name='MVE prompt pilot')
        cls.user = get_user_model().objects.create_user('mve-prompt-analyst', organization=cls.org, role='ANALYST')
        UserAISettings.objects.create(user=cls.user)

    # -- fixtures -----------------------------------------------------------------------------
    def make_draft(self, **overrides):
        draft = MveDraft.objects.create(organization=self.org, author=self.user, **_base_draft_fields(**overrides))
        self.nodes = [
            MveNode.objects.create(draft=draft, step_order=1, node_type='EVENT', label='Stage ALPHA failed logon',
                                   criteria={'event.action': 'logon-failed', 'event.outcome': 'failure'}),
            MveNode.objects.create(draft=draft, step_order=2, node_type='EVENT', label='Stage BRAVO successful logon',
                                   criteria={'event.action': 'logon-success'}),
            MveNode.objects.create(draft=draft, step_order=3, node_type='FEATURE', label='Distinct hosts',
                                   node_config={'type': 'FEATURE', 'feature_type': 'distinct_targets',
                                                'output_field': 'distinct_target_count',
                                                'formula': 'count_distinct(destination.host) over rolling 10m by user.name'}),
            MveNode.objects.create(draft=draft, step_order=4, node_type='DECISION', label='Alert gate',
                                   node_config={'type': 'DECISION', 'downstream_recommendation': 'review',
                                                'threshold_logic': 'distinct_target_count >= 4'}),
        ]
        MveEdge.objects.create(draft=draft, source_node=self.nodes[1], target_node=self.nodes[0])
        return draft

    def generate(self, draft, fmt='KQL', *, rag=()):
        """Run the real mutation with only the provider and retrieval backend stubbed."""
        captured = {}

        def provider(user_settings, provider_name, system_prompt, user_prompt):
            captured.update(system=system_prompt, user=user_prompt)
            return RESPONSE

        default = PROMPT_DEFAULTS['rule_generation.generate']
        resolved = ResolvedPrompt(default['instructions'], 'DEFAULT', 'v', 'h', 'f')
        info = SimpleNamespace(context=SimpleNamespace(user=self.user))
        with patch.object(engine, 'build_available', return_value=['GPT-5.5']), \
             patch.object(engine, '_invoke_detection_generation_model', side_effect=provider), \
             patch('ai_assistant.prompt_registry.resolve_prompt', return_value=resolved), \
             patch('ai_assistant.rag_templates.retrieve_reference_context', return_value=list(rag)):
            result = GenerateMveDetectionRule.mutate(None, info, draft.id, fmt)
        self.assertTrue(result.success, result.message)
        return captured, result

    def spec_of(self, prompt):
        start = prompt.index(SPEC_START)
        end = prompt.index('</mve_detection_specification>')
        return prompt[start:end]

    # -- the authored specification reaches the real prompt ------------------------------------
    def test_prompt_carries_authored_span_window_formula_threshold_keys(self):
        captured, _ = self.generate(self.make_draft())
        spec = self.spec_of(captured['user'])
        for exact in (
            'max_total_span_ms = 3000',
            '"detection_window": "10m"', '"lookback_window": "24h"', '"envelope_window": "2h"',
            '"event_time_field": "@timestamp"', '"window_type": "sequence_window"',
            'count_distinct(destination.host) over rolling 10m by user.name',
            'distinct_target_count >= 4',
            '"grouping_keys": ["user.name"]', '"aggregation_keys": ["destination.host"]',
            '"event.action": "logon-failed"', '"event.outcome": "failure"',
            'svc-scan service account', 'vuln scanner subnet',
            'anchor_entity: user.name',
        ):
            self.assertIn(exact, spec)

    def test_sequence_stage_order_is_explicit_and_edges_are_not_interpreted(self):
        captured, _ = self.generate(self.make_draft())
        spec = self.spec_of(captured['user'])
        self.assertLess(spec.index('Stage ALPHA'), spec.index('Stage BRAVO'))
        self.assertLess(spec.index('Stage BRAVO'), spec.index('Distinct hosts'))
        self.assertIn('Ordered sequence stages (EVENT/RULE nodes by step order)', spec)
        # The drawn edge points BRAVO -> ALPHA; it must be reported verbatim as a graph edge only.
        self.assertIn('Stage BRAVO successful logon -> Stage ALPHA failed logon', spec)
        self.assertIn('not interpreted as ordering or branching', spec)

    def test_model_scalar_span_is_reported_separately_and_conflict_is_flagged(self):
        captured, _ = self.generate(self.make_draft())
        spec = self.spec_of(captured['user'])
        self.assertIn('draft-level max_total_span_ms scalar = 5000', spec)
        self.assertIn('CONFLICT', spec)
        self.assertIn('do not choose between them silently', spec)
        self.assertNotIn('max_total_span_ms = 5000', spec)

    def test_scalar_only_span_is_not_presented_as_authored(self):
        window = dict(_base_draft_fields()['time_window_logic'])
        window.pop('max_total_span_ms')
        window['max_inter_step_gap_ms'] = 700
        captured, _ = self.generate(self.make_draft(time_window_logic=window))
        spec = self.spec_of(captured['user'])
        self.assertIn('max_total_span_ms = NOT AUTHORED', spec)
        self.assertIn('max_inter_step_gap_ms = 700', spec)
        self.assertIn('unconfirmed', spec)

    def test_missing_logic_is_marked_not_invented(self):
        draft = self.make_draft()
        MveNode.objects.filter(draft=draft, node_type__in=['FEATURE', 'DECISION']).delete()
        captured, _ = self.generate(draft)
        spec = self.spec_of(captured['user'])
        self.assertIn('Formulas: none authored', spec)
        self.assertIn('Thresholds: none authored', spec)
        self.assertNotIn('distinct_target_count >= 4', spec)

    def test_boundary_values_pass_through_without_rounding(self):
        for span in (2999, 3000, 3001):
            window = dict(_base_draft_fields()['time_window_logic'], max_total_span_ms=span)
            captured, _ = self.generate(self.make_draft(time_window_logic=window))
            self.assertIn(f'max_total_span_ms = {span}', self.spec_of(captured['user']))
        for logic in ('distinct_target_count >= 4', 'distinct_target_count > 3', 'distinct_target_count > 4'):
            draft = self.make_draft()
            node = draft.nodes.get(node_type='DECISION')
            node.node_config = dict(node.node_config, threshold_logic=logic)
            node.save()
            captured, _ = self.generate(draft)
            self.assertIn(f'"threshold_logic": "{logic}"', self.spec_of(captured['user']))
            self.assertIn(logic, self.spec_of(captured['user']))

    def test_spec_is_bounded_but_keeps_exact_span(self):
        draft = self.make_draft()
        node = draft.nodes.get(node_type='EVENT', step_order=1)
        node.criteria = {'event.action': 'x' * 50000}
        node.save()
        for index in range(100):
            MveNode.objects.create(draft=draft, step_order=10 + index, node_type='CONTEXT', label=f'filler {index}',
                                   node_config={'type': 'CONTEXT', 'condition': 'c', 'effect': 'e'})
        captured, _ = self.generate(draft)
        spec = self.spec_of(captured['user'])
        self.assertLess(len(spec), 30000)
        self.assertIn('truncated', spec)
        self.assertIn('max_total_span_ms = 3000', spec)

    def test_directives_forbid_substitution_invention_and_false_equivalence(self):
        captured, _ = self.generate(self.make_draft())
        spec = self.spec_of(captured['user'])
        for phrase in (
            'exact distinct counts', 'rolling', 'fixed bins', 'comparison operator',
            FORBIDDEN_EQUIVALENCE, 'UNSUPPORTED CLAUSE', 'Do not invent fields',
            'Generation is not verification',
        ):
            self.assertIn(phrase, spec)

    # -- retrieved examples cannot override ------------------------------------------------------
    def test_retrieved_examples_cannot_override_authored_spec(self):
        captured, result = self.generate(self.make_draft(), rag=CONFLICTING_EXAMPLE)
        prompt = captured['user']
        self.assertIn('maxspan=60s', prompt)  # the real RAG block is present...
        self.assertLess(prompt.index(SPEC_START), prompt.index('STRICT RETRIEVED'))
        tail = prompt[prompt.index('REQUIREMENTS:'):]  # ...but the precedence rule comes after it
        self.assertIn('Retrieved examples are style guidance only and never override', tail)
        self.assertNotIn('maxspan=60s', self.spec_of(prompt))
        self.assertIn('max_total_span_ms = 3000', self.spec_of(prompt))

    # -- EQL ---------------------------------------------------------------------------------------
    def test_eql_branch_adds_sequence_guidance_without_claiming_aggregation(self):
        captured, _ = self.generate(self.make_draft(), 'EQL')
        prompt = captured['user']
        self.assertIn(EQL_GUIDANCE, prompt)
        guidance = prompt[prompt.index(EQL_GUIDANCE):]
        self.assertIn('maxspan', guidance)
        self.assertIn('sequence by', guidance)
        self.assertIn('does not provide', guidance)
        self.assertIn('group-by aggregation', guidance)
        self.assertIn('rolling-window distinct counts', guidance)
        self.assertIn('UNSUPPORTED CLAUSE', guidance)
        self.assertIn('Elastic EQL', captured['system'])
        for claim in ('EQL supports aggregation', 'EQL can aggregate', 'equivalent to a threshold'):
            self.assertNotIn(claim, prompt)

    def test_eql_guidance_not_added_to_other_mve_formats(self):
        for fmt in ('KQL', 'SPL', 'WAZUH'):
            captured, _ = self.generate(self.make_draft(), fmt)
            self.assertNotIn(EQL_GUIDANCE, captured['user'])
            self.assertIn(SPEC_START, captured['user'])

    # -- real task/provenance path -------------------------------------------------------------------
    def test_recorded_provenance_and_context_match_sent_prompt(self):
        from ai_assistant.models import AIGenerationTask
        captured, result = self.generate(self.make_draft())
        task = AIGenerationTask.objects.get()
        self.assertEqual(task.prompt_provenance['user_prompt'], captured['user'])
        self.assertIn('mve_detection_specification', task.prompt_provenance['context'])

    # -- non-MVE behaviour preserved -----------------------------------------------------------------
    def test_non_mve_prompts_are_byte_identical_to_baseline(self):
        golden = json.loads(GOLDEN.read_text())
        context = {'title': 'Synthetic workbench', 'technique_id': 'T0000', 'technique_name': 'Synthetic technique',
                   'strategy_name': 'Custom', 'technical_context': 'Synthetic context', 'goal': 'Synthetic goal',
                   'data_sources': 'Synthetic logs', 'false_positives': 'None', 'existing_logic': 'event.action == "x"'}
        default = PROMPT_DEFAULTS['rule_generation.generate']
        resolved = ResolvedPrompt(default['instructions'], 'DEFAULT', 'v', 'h', 'f')
        for fmt, expected in golden.items():
            seen = {}

            def provider(settings, name, system, user):
                seen.update(system=system, user=user)
                return ''
            us = SimpleNamespace(user=SimpleNamespace(username='analyst', organization_id=None),
                                 preferred_model='GPT-5.5')
            with patch.object(engine, 'build_available', return_value=['GPT-5.5']), \
                 patch.object(engine, '_invoke_detection_generation_model', side_effect=provider), \
                 patch('ai_assistant.prompt_registry.resolve_prompt', return_value=resolved), \
             patch.object(engine, '_format_chokepoint_guidance_for_prompt', return_value='-'), \
                 patch.object(engine.uuid, 'uuid4', return_value=uuid.UUID(int=1)):
                engine.generate_rule_bundle(us, dict(context), fmt, organization_id=None)
            self.assertEqual(seen['system'], expected['system'], fmt)
            self.assertEqual(seen['user'], expected['user'], fmt)
