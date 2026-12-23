from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase


class AIRuleRepairPolicyTests(SimpleTestCase):
    def test_round_limit_includes_initial_generation_and_flagged_draft_is_advisory(self):
        from services import ai_generation_worker as worker

        for rounds in range(1, 5):
            with self.subTest(rounds=rounds):
                task = MagicMock()
                task.organization_id = task.user.organization_id = 1
                task.input_data = {'output_format': 'KQL', 'playbook_context': {}}
                invalid = {'is_valid': False, 'issues': [{'code': 'SYNTAX', 'message': 'Unterminated string'}]}

                with patch('ai_assistant.models.UserAISettings.objects.get'), \
                     patch('ai_assistant.schema._get_effective_ai_settings'), \
                     patch('ai_assistant.engine.generate_rule_bundle', return_value=({'primary_rule': "T | where A == 'unterminated"}, 'P')), \
                     patch('ai_assistant.engine.repair_rule_with_validation_feedback', return_value=("T | where B == 'unterminated", 'P')) as repair, \
                     patch('ai_assistant.rag_templates.retrieve_reference_context', return_value=[]), \
                     patch('rules.validation_gateway.validate_rule_content', return_value=invalid) as validate, \
                     patch('ai_assistant.rule_feedback.capture_generation') as capture, \
                     patch.object(worker, 'AI_VALIDATION_GATE_FORMATS', {'KQL'}), \
                     patch.object(worker, 'AI_RULE_REPAIR_MAX_ATTEMPTS', rounds), \
                     patch.object(worker, '_mark_reference_files_used'):
                    result = worker._run_generate_rule(task)

                self.assertEqual(repair.call_count, rounds - 1)
                self.assertEqual(validate.call_count, rounds)
                self.assertEqual(result['repair_attempts'], rounds - 1)
                self.assertEqual(result['validation_status'], 'ADVISORY_REVIEW_REQUIRED')
                self.assertFalse(result['guardrail_passed'])
                self.assertTrue(result['rule'])
                self.assertEqual(result['generation_artifacts'], {})
                capture.assert_not_called()
