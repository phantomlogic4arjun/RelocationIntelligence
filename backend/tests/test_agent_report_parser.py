import json
import unittest

from relocation_intelligence.orchestration.service import _parse_agent_report


class AgentReportParserTests(unittest.TestCase):
    def test_parses_canonical_report(self):
        report = _parse_agent_report(json.dumps({
            "summary": "Evidence review completed.",
            "findings": [],
            "limitations": ["Limited geographic coverage."],
            "follow_up_questions": [],
            "requires_human_review": True,
        }))

        self.assertEqual(report.summary, "Evidence review completed.")
        self.assertEqual(report.limitations, ["Limited geographic coverage."])

    def test_normalizes_analysis_summary_wrapper(self):
        report = _parse_agent_report(json.dumps({
            "analysis_summary": {
                "overall_assessment": "Evidence is incomplete.",
                "geographic_coverage": "Statewide only.",
            },
            "findings": [{
                "statement": "The available evidence is not sufficient for a complete comparison.",
                "evidence_ids": [],
                "confidence": "medium",
            }],
            "limitations": ["Employment data is unavailable."],
            "follow_up_questions": ["Which counties should be examined?"],
            "requires_human_review": True,
        }))

        self.assertIn("Evidence is incomplete.", report.summary)
        self.assertIn("Statewide only.", report.summary)
        self.assertEqual(len(report.findings), 1)
        self.assertEqual(report.limitations, ["Employment data is unavailable."])
        self.assertTrue(report.requires_human_review)

    def test_normalizes_nested_analysis_summary_report_fields(self):
        report = _parse_agent_report(json.dumps({
            "analysis_summary": {
                "summary": "The evidence has important limitations.",
                "findings": [],
                "limitations": ["No employment observations."],
                "follow_up_questions": [],
            },
            "requires_human_review": True,
        }))

        self.assertEqual(report.summary, "The evidence has important limitations.")
        self.assertEqual(report.limitations, ["No employment observations."])


if __name__ == "__main__":
    unittest.main()
