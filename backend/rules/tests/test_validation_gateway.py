from django.test import SimpleTestCase

from rules.validation_gateway import validate_rule_content


class ValidationGatewayTests(SimpleTestCase):
    def test_kql_syntax_error_returns_blocking_issue(self):
        result = validate_rule_content(
            format_name='KQL',
            context='DeviceProcessEvents |',
            position=21,
        )
        self.assertFalse(result['is_valid'])
        self.assertTrue(any(issue.get('code') == 'SYNTAX' for issue in result['issues']))

    def test_format_mismatch_is_warning(self):
        result = validate_rule_content(
            format_name='KQL',
            context='index=main | stats count by host',
            position=32,
        )
        self.assertTrue(any(issue.get('code') == 'FORMAT_MISMATCH' for issue in result['issues']))
        self.assertTrue(any(issue.get('severity') == 'warning' for issue in result['issues']))

    def test_empty_content_is_invalid(self):
        result = validate_rule_content(
            format_name='SPL',
            context='   ',
            position=3,
        )
        self.assertFalse(result['is_valid'])
        self.assertTrue(any(issue.get('code') == 'EMPTY_RULE' for issue in result['issues']))


    def test_spl_where_with_search_marker_has_no_format_mismatch(self):
        for text in ('index=x | where a=1', 'sourcetype=foo | where a=1', '| stats count | where count > 2'):
            with self.subTest(text=text):
                result = validate_rule_content(format_name='SPL', context=text)
                self.assertFalse(any(issue.get('code') == 'FORMAT_MISMATCH' for issue in result['issues']))

    def test_kql_strong_operator_precedes_spl_markers(self):
        result = validate_rule_content(format_name='KQL', context='T | where Message == "index=x" | project Message')
        self.assertFalse(any(issue.get('code') == 'FORMAT_MISMATCH' for issue in result['issues']))
