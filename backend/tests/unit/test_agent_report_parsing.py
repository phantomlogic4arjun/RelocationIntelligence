import unittest

from relocation_intelligence.infrastructure.llm.contracts import ProviderError
from relocation_intelligence.orchestration.service import (
    _parse_agent_report,
)


class AgentReportParsingTests(unittest.TestCase):
    def test_parses_top_level_report(self):
        report = _parse_agent_report(
            '{"summary":"Verified demographic review.","findings":[],"limitations":[]}'
        )
        self.assertEqual(report.summary, "Verified demographic review.")

    def test_parses_analysis_wrapped_report(self):
        report = _parse_agent_report(
            '{"analysis":{"summary":"Verified demographic review.","findings":[],"limitations":[]}}'
        )
        self.assertEqual(report.summary, "Verified demographic review.")

    def test_preserves_top_level_fields_with_analysis_wrapper(self):
        report = _parse_agent_report(
            '{"analysis":{"summary":"Verified demographic review."},'
            '"limitations":["Limited source coverage"]}'
        )
        self.assertEqual(report.summary, "Verified demographic review.")
        self.assertEqual(report.limitations, ["Limited source coverage"])

    def test_normalizes_string_limitations(self):
        report = _parse_agent_report(
            '{"summary":"Employment review.",'
            '"findings":[],"limitations":"BLS coverage is unavailable."}'
        )
        self.assertEqual(
            report.limitations,
            ["BLS coverage is unavailable."],
        )

    def test_normalizes_string_follow_up_questions(self):
        report = _parse_agent_report(
            '{"summary":"Employment review.",'
            '"findings":[],"follow_up_questions":"Obtain Florida LAUS data."}'
        )
        self.assertEqual(
            report.follow_up_questions,
            ["Obtain Florida LAUS data."],
        )

    def test_preserves_existing_report_lists(self):
        report = _parse_agent_report(
            '{"summary":"Employment review.",'
            '"findings":[],"limitations":["Limited coverage"],'
            '"follow_up_questions":["Obtain more data"]}'
        )
        self.assertEqual(report.limitations, ["Limited coverage"])
        self.assertEqual(report.follow_up_questions, ["Obtain more data"])

    def test_rejects_report_without_summary(self):
        with self.assertRaises(ProviderError):
            _parse_agent_report('{"findings":[]}')


if __name__ == "__main__":
    unittest.main()
