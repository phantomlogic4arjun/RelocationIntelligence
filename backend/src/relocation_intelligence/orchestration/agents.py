from typing import Literal

from pydantic import BaseModel, Field

AgentName = Literal[
    "demographics",
    "employment",
    "climate",
    "safety",
    "critic",
]


class AgentDefinition(BaseModel):
    name: AgentName
    display_name: str
    purpose: str
    focus: list[str]


AGENTS: dict[str, AgentDefinition] = {
    "demographics": AgentDefinition(
        name="demographics",
        display_name="Demographics Specialist",
        purpose="Assess population, age, household, income and housing evidence.",
        focus=["population", "age", "income", "housing", "poverty"],
    ),
    "employment": AgentDefinition(
        name="employment",
        display_name="Employment Specialist",
        purpose="Assess labor market and employment evidence.",
        focus=["employment", "unemployment", "labor force", "industry"],
    ),
    "climate": AgentDefinition(
        name="climate",
        display_name="Climate Specialist",
        purpose="Assess climate patterns and environmental conditions.",
        focus=["temperature", "precipitation", "seasonality", "climate"],
    ),
    "safety": AgentDefinition(
        name="safety",
        display_name="Public Safety Specialist",
        purpose="Assess public safety evidence and its coverage limitations.",
        focus=["crime", "violent crime", "agency coverage", "jurisdiction"],
    ),
    "critic": AgentDefinition(
        name="critic",
        display_name="Evidence Evaluator",
        purpose="Challenge unsupported claims, weak evidence and invalid comparisons.",
        focus=["evidence quality", "geographic alignment", "uncertainty", "limitations"],
    ),
}


class PlannedAgent(BaseModel):
    agent_name: AgentName
    objective: str = Field(min_length=5, max_length=1000)


class InvestigationPlan(BaseModel):
    summary: str = Field(min_length=5, max_length=2000)
    agents: list[PlannedAgent] = Field(min_length=1, max_length=5)


class AgentFinding(BaseModel):
    statement: str = Field(min_length=1, max_length=2000)
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: Literal["low", "medium", "high"] = "low"


class AgentReport(BaseModel):
    summary: str = Field(min_length=1, max_length=4000)
    findings: list[AgentFinding] = Field(default_factory=list, max_length=30)
    limitations: list[str] = Field(default_factory=list, max_length=30)
    follow_up_questions: list[str] = Field(default_factory=list, max_length=20)
    requires_human_review: bool = True
