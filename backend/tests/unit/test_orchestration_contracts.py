import unittest
from unittest.mock import Mock

from pydantic import ValidationError

from relocation_intelligence.orchestration.agents import (
    AGENTS,
    AgentReport,
    InvestigationPlan,
)
from relocation_intelligence.orchestration.evidence import retrieve_evidence


class OrchestrationContractTests(unittest.TestCase):
    def test_agent_registry_contains_expected_specialists(self):
        self.assertEqual(
            set(AGENTS),
            {"demographics", "employment", "climate", "safety", "critic"},
        )

    def test_valid_investigation_plan(self):
        plan = InvestigationPlan.model_validate(
            {
                "summary": "Review climate and employment evidence.",
                "agents": [
                    {
                        "agent_name": "climate",
                        "objective": "Assess the supplied climate observations.",
                    },
                    {
                        "agent_name": "employment",
                        "objective": "Assess the supplied labor market observations.",
                    },
                ],
            }
        )

        self.assertEqual(len(plan.agents), 2)

    def test_invalid_agent_name_is_rejected(self):
        with self.assertRaises(ValidationError):
            InvestigationPlan.model_validate(
                {
                    "summary": "Review the evidence.",
                    "agents": [
                        {
                            "agent_name": "unregistered_agent",
                            "objective": "Review available evidence.",
                        }
                    ],
                }
            )

    def test_agent_report_requires_human_review_by_default(self):
        report = AgentReport(summary="Evidence is insufficient.")
        self.assertTrue(report.requires_human_review)
        self.assertEqual(report.findings, [])

    def test_evidence_retrieval_without_geographies_returns_empty(self):
        session = Mock()
        self.assertEqual(retrieve_evidence(session, []), [])
        session.execute.assert_not_called()

    def test_evidence_retrieval_rejects_invalid_geography_id(self):
        with self.assertRaisesRegex(ValueError, "valid UUIDs"):
            retrieve_evidence(Mock(), ["not-a-uuid"])


if __name__ == "__main__":
    unittest.main()
