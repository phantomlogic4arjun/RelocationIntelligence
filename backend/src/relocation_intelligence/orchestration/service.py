import json
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.orm import Session

from relocation_intelligence.application.investigation_events import (
    InvestigationActorType,
    InvestigationEventType,
    create_event,
)
from relocation_intelligence.config.settings import get_settings
from relocation_intelligence.infrastructure.database.models import (
    AgentExecution,
    Assessment,
)
from relocation_intelligence.infrastructure.database.session import (
    get_session_factory,
)
from relocation_intelligence.infrastructure.llm.contracts import (
    LLMMessage,
    LLMRequest,
    ProviderError,
)
from relocation_intelligence.infrastructure.llm.factory import get_provider
from relocation_intelligence.orchestration.agents import (
    AGENTS,
    AgentReport,
    InvestigationPlan,
)
from relocation_intelligence.orchestration.evidence import retrieve_evidence


def _event(
    session: Session,
    assessment_id: UUID,
    event_type: InvestigationEventType,
    actor_type: InvestigationActorType,
    actor_name: str,
    message: str,
    reason: str | None = None,
    payload: dict | None = None,
) -> None:
    create_event(
        session,
        assessment_id=assessment_id,
        event_type=event_type,
        actor_type=actor_type,
        actor_name=actor_name,
        message=message,
        reason=reason,
        payload=payload or {},
    )


def _configured_model(provider_name: str) -> str:
    settings = get_settings()
    model = settings.ollama_model if provider_name == "ollama" else settings.openrouter_model
    if not model.strip():
        raise ProviderError(
            f"No default model is configured for {provider_name}. "
            "Set the provider's model setting before running an investigation."
        )
    return model.strip()


def _aggregate_climate_evidence(items: list[dict]) -> list[dict]:
    """Build compact statewide climate evidence from county summaries."""
    groups: dict[str, list[dict]] = {}

    for item in items:
        groups.setdefault(item["indicator_code"], []).append(item)

    aggregates = []

    for indicator_code, counties in sorted(groups.items()):
        yearly_values: dict[int, list[float]] = {}
        source_ids = []

        for county in counties:
            source_ids.append(county["evidence_id"])

            for value in county.get("annual_values", []):
                if isinstance(value, dict):
                    year, amount = value["year"], value["value"]
                else:
                    year, amount = value

                if amount is not None:
                    yearly_values.setdefault(int(year), []).append(float(amount))

        if not yearly_values:
            continue

        years = sorted(yearly_values)
        annual_values = []

        for year in years:
            values = yearly_values[year]
            annual_values.append(
                [
                    year,
                    round(sum(values) / len(values), 2),
                    round(min(values), 2),
                    round(max(values), 2),
                    len(values),
                ]
            )

        aggregates.append(
            {
                "evidence_id": (
                    f"summary:noaa_nclimdiv:statewide:{indicator_code}:{years[0]}-{years[-1]}"
                ),
                "evidence_type": "climate_state_aggregate",
                "geography_name": "Statewide county aggregate",
                "geography_type": "state_aggregate",
                "indicator_code": indicator_code,
                "unit": counties[0]["unit"],
                "period_start": min(item["period_start"] for item in counties),
                "period_end": max(item["period_end"] for item in counties),
                "annual_values": annual_values,
                "county_count": len(counties),
                "source_observation_count": sum(
                    item.get("source_observation_count", 0) for item in counties
                ),
                "source_evidence_ids": sorted(source_ids),
            }
        )

    return aggregates


def _build_deterministic_climate_report(items: list[dict]) -> AgentReport:
    """Build a cited climate report directly from verified NOAA aggregates."""
    definitions = {
        "NOAA_TMPCCY": {
            "name": "Annual average temperature",
            "unit": "°F",
            "description": "annual average temperature",
        },
        "NOAA_PCPNCY": {
            "name": "Annual precipitation",
            "unit": "inches",
            "description": "annual precipitation",
        },
    }

    findings = []
    limitations = [
        "The figures are arithmetic averages of county-level annual values, not "
        "area-weighted statewide measurements.",
        "Statewide averages conceal substantial differences between Florida counties.",
        "This ten-year record is not an official 30-year climate normal.",
        "Annual temperature and precipitation summaries do not establish hurricane "
        "risk, flooding exposure, storm-surge risk, drought conditions, or insurance costs.",
    ]

    summaries = []

    for item in items:
        code = item.get("indicator_code")
        definition = definitions.get(code)
        if definition is None:
            continue

        annual_values = item.get("annual_values", [])
        rows = []

        for value in annual_values:
            if not isinstance(value, (list, tuple)) or len(value) < 5:
                continue

            year, average, minimum, maximum, county_count = value[:5]
            if average is None:
                continue

            rows.append(
                {
                    "year": int(year),
                    "average": float(average),
                    "minimum": float(minimum),
                    "maximum": float(maximum),
                    "county_count": int(county_count),
                }
            )

        if not rows:
            continue

        rows.sort(key=lambda row: row["year"])
        averages = [row["average"] for row in rows]
        decade_average = sum(averages) / len(averages)
        lowest = min(rows, key=lambda row: row["average"])
        highest = max(rows, key=lambda row: row["average"])
        first = rows[0]
        last = rows[-1]
        evidence_id = item["evidence_id"]

        if code == "NOAA_TMPCCY":
            statement = (
                f"Across {len(rows)} complete calendar years ({first['year']}–"
                f"{last['year']}), the mean of Florida's annual county-average "
                f"temperatures was {decade_average:.2f}°F. Annual statewide "
                f"county-average values ranged from {lowest['average']:.2f}°F "
                f"({lowest['year']}) to {highest['average']:.2f}°F "
                f"({highest['year']}). The first-to-last-year difference was "
                f"{last['average'] - first['average']:+.2f}°F."
            )
        else:
            statement = (
                f"Across {len(rows)} complete calendar years ({first['year']}–"
                f"{last['year']}), the mean of Florida's annual county precipitation "
                f"totals was {decade_average:.2f} inches. Annual statewide "
                f"county-average values ranged from {lowest['average']:.2f} inches "
                f"({lowest['year']}) to {highest['average']:.2f} inches "
                f"({highest['year']}). The first-to-last-year difference was "
                f"{last['average'] - first['average']:+.2f} inches."
            )

        findings.append(
            {
                "statement": statement,
                "evidence_ids": [evidence_id],
                "confidence": "medium",
            }
        )

        summaries.append(
            f"{definition['name'].lower()}: {decade_average:.2f} {definition['unit']} average"
        )

    if not findings:
        return AgentReport(
            summary=(
                "The climate specialist could not produce a climate assessment "
                "because no usable verified NOAA annual aggregates were available."
            ),
            findings=[],
            limitations=limitations
            + ["No usable annual climate evidence was available for deterministic analysis."],
            requires_human_review=True,
        )

    coverage = max(
        (
            int(item.get("county_count", 0))
            for item in items
            if item.get("indicator_code") in definitions
        ),
        default=0,
    )

    return AgentReport(
        summary=(
            "The climate model did not return a valid report. A deterministic "
            "assessment was generated from verified NOAA aggregates instead. "
            + "; ".join(summaries)
            + f". Geographic coverage: up to {coverage} counties."
        ),
        findings=findings,
        limitations=limitations,
        follow_up_questions=[
            "Which Florida counties or metropolitan areas should be compared?",
            "Should the investigation add hurricane, flood, storm-surge, and "
            "insurance-risk datasets?",
            "Would monthly seasonal patterns be more useful for the intended move?",
        ],
        requires_human_review=True,
    )


def _extract_json(content: str) -> dict:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1]).strip()

    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProviderError("The model did not return valid JSON.") from exc

    if not isinstance(value, dict):
        raise ProviderError("The model response must be a JSON object.")

    return value


def _parse_agent_report(content: str) -> AgentReport:
    payload = _extract_json(content)

    # Normalize known model wrappers without discarding report fields.
    for wrapper in ("analysis", "analysis_summary"):
        nested = payload.get(wrapper)
        if isinstance(nested, dict):
            payload = {**nested, **payload}
            payload.pop(wrapper, None)

    # Some critic responses use analysis_summary as a structured
    # explanation rather than providing the canonical summary field.
    if not isinstance(payload.get("summary"), str) or not payload["summary"].strip():
        analysis_summary = _extract_json(content).get("analysis_summary")

        if isinstance(analysis_summary, str):
            summary = analysis_summary.strip()
        elif isinstance(analysis_summary, dict):
            summary = json.dumps(
                analysis_summary,
                ensure_ascii=False,
                default=str,
            )
        else:
            summary = ""

        if summary:
            payload["summary"] = summary[:4000]

    # Models sometimes return a single string where the report schema
    # expects a list of strings. Normalize those fields safely.
    for field in ("limitations", "follow_up_questions"):
        value = payload.get(field)
        if isinstance(value, str):
            value = value.strip()
            payload[field] = [value] if value else []

    try:
        return AgentReport.model_validate(payload)
    except ValidationError as exc:
        raise ProviderError(f"Invalid specialist report: {exc}") from exc


def _build_deterministic_critic_report(
    specialist_reports: list[dict],
    verified_evidence: list[dict],
) -> AgentReport:
    valid_evidence_ids = {
        item["evidence_id"]
        for item in verified_evidence
        if item.get("evidence_id")
    }

    audit_findings = []
    reviewed_agents = []

    for item in specialist_reports:
        agent_name = item.get("agent_name", "unknown")
        report = item.get("report") or {}
        reviewed_agents.append(agent_name)

        findings = report.get("findings") or []

        if not findings and agent_name in {"employment", "safety"}:
            audit_findings.append({
                "statement": (
                    f"{agent_name.capitalize()} supplied no evidence-backed "
                    "findings. Its subject area remains unassessed."
                ),
                "evidence_ids": [],
                "confidence": "high",
            })

        for finding in findings:
            if not isinstance(finding, dict):
                continue

            cited_ids = set(finding.get("evidence_ids") or [])
            unknown_ids = cited_ids - valid_evidence_ids

            if unknown_ids:
                audit_findings.append({
                    "statement": (
                        f"{agent_name.capitalize()} cited evidence IDs "
                        "that were not present in the critic's verified "
                        "evidence catalogue."
                    ),
                    "evidence_ids": [],
                    "confidence": "high",
                })
            elif not cited_ids:
                audit_findings.append({
                    "statement": (
                        f"{agent_name.capitalize()} supplied a finding "
                        "without an evidence citation: "
                        f"{str(finding.get('statement', ''))[:300]}"
                    ),
                    "evidence_ids": [],
                    "confidence": "medium",
                })

    if not audit_findings:
        audit_findings.append({
            "statement": (
                "No missing or unrecognized evidence IDs were detected "
                "in the supplied specialist findings. This does not "
                "establish semantic accuracy or independently verify "
                "the conclusions."
            ),
            "evidence_ids": [],
            "confidence": "medium",
        })

    return AgentReport.model_validate({
        "summary": (
            "A deterministic audit checked specialist citation IDs and "
            "the presence of evidence-backed findings. Reviewed agents: "
            + ", ".join(reviewed_agents)
            + ". This is not an independent semantic review."
        ),
        "findings": audit_findings,
        "limitations": [
            "The audit validates citation references, not the truth of claims.",
            "It does not independently reproduce specialist calculations.",
            "It does not establish geographic or temporal comparability.",
            "Missing evidence is not evidence of a negative outcome.",
            "Human review remains necessary.",
        ],
        "follow_up_questions": [
            "Verify the cited source observations and calculations.",
            "Obtain missing employment and public-safety datasets before "
            "drawing conclusions about those domains.",
            "Review geographic and temporal comparability.",
        ],
        "requires_human_review": True,
    })


def _create_execution(
    assessment_id: UUID,
    agent_name: str,
    provider_name: str,
    model_name: str,
    input_json: dict,
) -> UUID:
    factory = get_session_factory()
    with factory() as session:
        execution = AgentExecution(
            assessment_id=assessment_id,
            agent_name=agent_name,
            status="running",
            model_provider=provider_name,
            model_name=model_name,
            started_at=datetime.now(UTC),
            input_json=input_json,
            output_json={},
        )
        session.add(execution)
        session.flush()

        _event(
            session,
            assessment_id,
            InvestigationEventType.ASSIGNMENT,
            InvestigationActorType.ORCHESTRATOR,
            "orchestrator",
            f"Assigned work to {agent_name}.",
            reason="Agent execution started",
            payload={
                "agent_execution_id": str(execution.id),
                "agent_name": agent_name,
                "model_provider": provider_name,
                "model_name": model_name,
            },
        )

        execution_id = execution.id
        session.commit()
        return execution_id


def _complete_execution(
    execution_id: UUID,
    output_json: dict,
    input_tokens: int | None,
    output_tokens: int | None,
    cost_usd: float | None,
) -> None:
    factory = get_session_factory()
    with factory() as session:
        execution = session.get(AgentExecution, execution_id)
        if execution is None:
            raise RuntimeError("Agent execution record disappeared.")

        execution.status = "completed"
        execution.completed_at = datetime.now(UTC)
        execution.output_json = output_json
        execution.input_tokens = input_tokens
        execution.output_tokens = output_tokens
        execution.estimated_cost = Decimal(str(cost_usd)) if cost_usd is not None else None
        session.commit()


def _fail_execution(
    execution_id: UUID,
    error: str,
    output_json: dict | None = None,
) -> None:
    factory = get_session_factory()
    with factory() as session:
        execution = session.get(AgentExecution, execution_id)
        if execution is not None:
            execution.status = "failed"
            execution.completed_at = datetime.now(UTC)
            execution.error_message = error[:4000]
            if output_json is not None:
                execution.output_json = output_json
            session.commit()


def _record_agent_report(
    assessment_id: UUID,
    agent_name: str,
    execution_id: UUID,
    report: AgentReport,
) -> None:
    factory = get_session_factory()
    with factory() as session:
        _event(
            session,
            assessment_id,
            InvestigationEventType.EVIDENCE_RESPONSE,
            InvestigationActorType.AGENT,
            agent_name,
            report.summary,
            reason="Specialist report",
            payload={
                "agent_execution_id": str(execution_id),
                "findings": [finding.model_dump() for finding in report.findings],
                "limitations": report.limitations,
                "follow_up_questions": report.follow_up_questions,
                "requires_human_review": report.requires_human_review,
            },
        )
        _event(
            session,
            assessment_id,
            InvestigationEventType.REASONING_SUMMARY,
            InvestigationActorType.AGENT,
            agent_name,
            f"{agent_name} completed its evidence review.",
            reason="High-level approach and conclusion",
            payload={
                "summary": report.summary,
                "finding_count": len(report.findings),
                "limitation_count": len(report.limitations),
            },
        )
        session.commit()


def _build_investigation_snapshot(place: str, completed_reports: list[dict]) -> dict:
    """Build a concise, evidence-bound summary from completed specialist reports."""
    domain_labels = {
        "demographics": "Demographics",
        "employment": "Employment",
        "climate": "Climate",
        "safety": "Public safety",
    }
    reports = {
        item.get("agent_name"): item.get("report") or {}
        for item in completed_reports
        if isinstance(item, dict)
    }

    categories = []
    evidence_gaps = []
    all_limitations = []

    for agent_name, label in domain_labels.items():
        report = reports.get(agent_name, {})
        findings = report.get("findings") or []
        statements = [
            str(item.get("statement", "")).strip()
            for item in findings
            if isinstance(item, dict) and item.get("statement")
        ]
        report_summary = str(report.get("summary") or "").strip()
        limitations = report.get("limitations") or []

        for limitation in limitations:
            if isinstance(limitation, str) and limitation.strip():
                all_limitations.append(limitation.strip())

        if statements:
            status = "Evidence available"
            detail = statements[0]
        elif report_summary:
            status = "Limited evidence"
            detail = report_summary
            evidence_gaps.append(f"{label}: no evidence-backed findings were returned.")
        else:
            status = "No verified findings"
            detail = (
                "The investigation did not produce evidence-backed findings "
                "for this subject."
            )
            evidence_gaps.append(f"{label}: no verified findings were available.")

        categories.append({
            "name": label,
            "status": status,
            "summary": detail[:420],
        })

    available = sum(
        1 for item in categories if item["status"] == "Evidence available"
    )
    overview = (
        f"The investigation produced evidence-backed findings in {available} "
        f"of {len(domain_labels)} research areas. This is an initial evidence "
        "snapshot, not a relocation recommendation."
    )

    # Prefer an explicit limitation as the key consideration. This avoids
    # turning one specialist finding into an unsupported overall conclusion.
    key_consideration = (
        all_limitations[0]
        if all_limitations
        else (
            "The available findings cover only the research areas and "
            "geographies represented in the retrieved data."
        )
    )

    unique_gaps = list(dict.fromkeys(evidence_gaps))
    unique_limitations = list(dict.fromkeys(all_limitations))

    return {
        "place": place,
        "overview": overview,
        "categories": categories,
        "key_consideration": key_consideration[:500],
        "evidence_gaps": unique_gaps[:6],
        "data_limitations": unique_limitations[:6],
        "available_domains": available,
        "total_domains": len(domain_labels),
        "recommendation": None,
    }


async def run_investigation(
    assessment_id: UUID,
    requested_provider: str | None = None,
    requested_model: str | None = None,
) -> None:
    factory = get_session_factory()
    execution_ids: list[UUID] = []

    try:
        with factory() as session:
            assessment = session.get(Assessment, assessment_id)
            if assessment is None:
                return

            if assessment.status in {"running", "awaiting_review", "completed"}:
                return

            assessment.status = "running"
            question = assessment.description or assessment.name or ""
            context = assessment.input_json or {}

            _event(
                session,
                assessment_id,
                InvestigationEventType.STATUS,
                InvestigationActorType.ORCHESTRATOR,
                "orchestrator",
                "Investigation started.",
                payload={"status": "running"},
            )
            session.commit()

        settings = get_settings()
        provider_name = requested_provider or settings.llm_provider

        if provider_name not in {"ollama", "openrouter"}:
            raise ProviderError("Unsupported model provider.")

        model_name = (requested_model or _configured_model(provider_name)).strip()
        if not model_name:
            raise ProviderError("A model must be selected before execution.")

        if provider_name == "openrouter" and not settings.openrouter_api_key.strip():
            raise ProviderError(
                "OpenRouter is not configured. Add its API key to backend settings."
            )

        provider = get_provider(provider_name, settings=settings)

        allowed_agents = {name: definition.model_dump() for name, definition in AGENTS.items()}

        orchestrator_input = {
            "question": question,
            "context": context,
            "available_agents": allowed_agents,
        }

        orchestrator_execution_id = _create_execution(
            assessment_id,
            "orchestrator",
            provider_name,
            model_name,
            orchestrator_input,
        )
        execution_ids.append(orchestrator_execution_id)

        plan_response = await provider.generate(
            LLMRequest(
                model=model_name,
                temperature=0.1,
                max_tokens=2000,
                json_mode=True,
                messages=[
                    LLMMessage(
                        role="system",
                        content=(
                            "You are the Relocation Intelligence orchestrator. "
                            "Create a focused delegation plan for the human's "
                            "investigation. Select only relevant agents from the "
                            "provided registry. Include the critic when claims "
                            "need cross-checking. Do not answer the investigation "
                            "yourself. Return JSON with keys summary and agents. "
                            "Each agent must contain agent_name and objective. "
                            "Do not invent evidence or imply that an agent has "
                            "already completed work."
                        ),
                    ),
                    LLMMessage(
                        role="user",
                        content=json.dumps(orchestrator_input),
                    ),
                ],
            )
        )

        try:
            plan = InvestigationPlan.model_validate(_extract_json(plan_response.content))
        except (ValidationError, ProviderError) as exc:
            raise ProviderError(f"Invalid orchestration plan: {exc}") from exc

        if len({item.agent_name for item in plan.agents}) != len(plan.agents):
            raise ProviderError("The orchestration plan contains duplicate agents.")

        _complete_execution(
            orchestrator_execution_id,
            plan.model_dump(),
            plan_response.input_tokens,
            plan_response.output_tokens,
            plan_response.cost_usd,
        )

        with factory() as session:
            _event(
                session,
                assessment_id,
                InvestigationEventType.REASONING_SUMMARY,
                InvestigationActorType.ORCHESTRATOR,
                "orchestrator",
                plan.summary,
                reason="Investigation delegation plan",
                payload={"agents": [item.model_dump() for item in plan.agents]},
            )
            session.commit()

        geography_ids = context.get("geography_ids", [])
        indicator_codes = context.get("indicator_codes")

        if not isinstance(geography_ids, list):
            geography_ids = []
        if indicator_codes is not None and not isinstance(indicator_codes, list):
            indicator_codes = None

        with factory() as session:
            evidence = retrieve_evidence(
                session,
                geography_ids,
                indicator_codes,
            )

        # Keep complete provenance in the persisted evidence event.
        evidence_payload = [item.model_dump() for item in evidence]

        # Agents need the calculated evidence, not thousands of underlying
        # UUIDs. The full source_observation_ids remain in the event payload.
        agent_evidence_payload = [
            item.model_dump(exclude={"source_observation_ids"}) for item in evidence
        ]

        source_routes = {
            "demographics": ["census_acs"],
            "employment": ["bls_laus"],
            "climate": ["noaa_nclimdiv"],
            "safety": ["fbi_cde"],
            "critic": None,
        }

        demographic_indicators = {
            "B01002_001",
            "B01003_001",
            "B15003_BA_PLUS_PCT",
            "B17001_BELOW_POVERTY_PCT",
            "B19013_001",
            "B25064_001",
            "B25077_001",
        }

        with factory() as session:
            _event(
                session,
                assessment_id,
                InvestigationEventType.EVIDENCE_RESPONSE,
                InvestigationActorType.SYSTEM,
                "evidence_service",
                f"Retrieved {len(evidence_payload)} verified observations.",
                reason=(
                    "Deterministic PostgreSQL evidence retrieval"
                    if evidence_payload
                    else "No geography IDs or matching observations were supplied"
                ),
                payload={
                    "count": len(evidence_payload),
                    "geography_ids": geography_ids,
                    "indicator_codes": indicator_codes,
                    "evidence": evidence_payload,
                },
            )
            session.commit()

        completed_reports: list[dict] = []

        for assignment in plan.agents:
            definition = AGENTS[assignment.agent_name]
            permitted_sources = source_routes.get(assignment.agent_name)
            specialist_evidence = (
                agent_evidence_payload
                if permitted_sources is None
                else [
                    item
                    for item in agent_evidence_payload
                    if item["source_code"] in permitted_sources
                ]
            )

            if assignment.agent_name == "demographics":
                # State-level indicators provide a concise statewide baseline.
                # County-level evidence remains preserved in the evidence event.
                specialist_evidence = [
                    item
                    for item in specialist_evidence
                    if item["geography_type"] == "state"
                    and item["indicator_code"] in demographic_indicators
                ]

            elif assignment.agent_name == "climate":
                # Preserve county evidence in the investigation event while
                # giving the model compact statewide annual statistics.
                specialist_evidence = _aggregate_climate_evidence(specialist_evidence)
            elif assignment.agent_name == "critic":
                # The critic evaluates specialist conclusions, not raw datasets.
                # Keep state-level observations and compact statewide climate
                # aggregates; county-level evidence remains in the audit record.
                state_evidence = [
                    item for item in specialist_evidence if item.get("geography_type") == "state"
                ]
                county_climate = [
                    item
                    for item in specialist_evidence
                    if (
                        item.get("evidence_type") == "climate_summary"
                        and item.get("geography_type") == "county"
                    )
                ]
                specialist_evidence = state_evidence + _aggregate_climate_evidence(county_climate)

                # The critic needs evidence references for citation auditing,
                # not the full evidence payload supplied to specialists.
                specialist_evidence = [
                    {
                        "evidence_id": item["evidence_id"],
                        "source_code": item.get("source_code"),
                        "geography_type": item.get("geography_type"),
                        "indicator_code": item.get("indicator_code"),
                        "unit": item.get("unit"),
                        "period_start": item.get("period_start"),
                        "period_end": item.get("period_end"),
                    }
                    for item in specialist_evidence
                ]

            agent_input = {
                "question": question,
                "objective": assignment.objective,
                "specialist": definition.model_dump(),
                "verified_evidence": specialist_evidence,
                "specialist_reports": (
                    completed_reports if assignment.agent_name == "critic" else []
                ),
                "evidence_scope": (
                    "All retrieved source families for independent evidence evaluation."
                    if permitted_sources is None
                    else f"Only these source families: {permitted_sources}"
                ),
            }

            execution_id = _create_execution(
                assessment_id,
                assignment.agent_name,
                provider_name,
                model_name,
                agent_input,
            )
            execution_ids.append(execution_id)

            raw_response_preview = None
            initial_response_preview = None
            repair_response_preview = None
            response_done_reason = None

            try:
                specialist_system_prompt = (
                    f"You are the {definition.display_name}. "
                    f"{definition.purpose} "
                    "Use only the verified evidence supplied. "
                    "Respect the evidence_scope field. "
                    "The safety specialist must not describe FBI "
                    "agency-level records as complete city, county, "
                    "or metropolitan crime rates. Explain jurisdiction "
                    "and reporting coverage limitations. "
                    "Every factual finding must cite evidence_id "
                    "values from the supplied evidence. Raw records "
                    "use their original observation ID as evidence_id. "
                    "Calculated climate summaries use their summary "
                    "evidence_id; do not cite underlying observation "
                    "IDs that were not supplied. Climate annual values "
                    "are based only on complete 12-month calendar years. "
                    "Monthly climate averages describe the selected "
                    "complete-year period, not official 30-year climate "
                    "normals. Statewide climate aggregates contain "
                    "county averages, minimums, maximums and counts "
                    "for each year. Their source_evidence_ids are "
                    "provenance only; cite the aggregate evidence_id. "
                    "Never invent values, sources, geography names, "
                    "periods or trends. If evidence is absent or "
                    "insufficient, say so and provide no unsupported findings. "
                    "Identify coverage limitations and uncertainty. "
                    "Return exactly one JSON object with these top-level keys: "
                    "summary (a concise non-empty string), "
                    "findings (a list of objects with statement, evidence_ids "
                    "and confidence), limitations (a list of strings), "
                    "follow_up_questions (a list of strings), and "
                    "requires_human_review (a boolean). "
                    "Do not return visualizations, charts, markdown, "
                    "commentary, or additional top-level keys. "
                    "Do not wrap the report in analysis, result, or another object. "
                    "Use an empty findings list when evidence is absent."
                )

                if assignment.agent_name == "critic":
                    specialist_system_prompt = (
                        "You are an independent evidence auditor. "
                        "Review the completed specialist reports. "
                        "Check whether every factual finding cites supplied evidence IDs. "
                        "Identify unsupported citations, missing evidence domains, "
                        "geographic or temporal comparability problems, and contradictions. "
                        "Do not invent facts or claim that an absent dataset "
                        "supports a conclusion. "
                        "Distinguish missing data from evidence of poor outcomes. "
                        "Return ONLY JSON with these keys: summary, findings, limitations, "
                        "follow_up_questions, requires_human_review. "
                        "Each finding must contain statement, evidence_ids, confidence. "
                        "Keep the response concise. "
                        "If no problems are detected, explicitly state that semantic accuracy "
                        "was not independently established. "
                        "Always require human review."
                    )

                response = await provider.generate(
                    LLMRequest(
                        model=model_name,
                        temperature=0.2,
                        max_tokens=900 if assignment.agent_name == "critic" else 3000,
                        json_mode=True,
                        messages=[
                            LLMMessage(
                                role="system",
                                content=specialist_system_prompt,
                            ),
                            LLMMessage(
                                role="user",
                                content=json.dumps(agent_input),
                            ),
                        ],
                    )
                )
                raw_response_preview = response.content[:12000]
                initial_response_preview = raw_response_preview
                response_done_reason = response.done_reason

                if response.done_reason == "length":
                    raise ProviderError(
                        "The model reached its output token limit before "
                        "completing the specialist report. Increase the output "
                        "budget or reduce the evidence supplied."
                    )

                try:
                    report = _parse_agent_report(response.content)
                except ProviderError as first_error:
                    repair_response = await provider.generate(
                        LLMRequest(
                            model=model_name,
                            temperature=0.0,
                            max_tokens=900 if assignment.agent_name == "critic" else 3000,
                            json_mode=True,
                            messages=[
                                LLMMessage(
                                    role="system",
                                    content=(
                                        "You are repairing an invalid specialist report. "
                                        "Return ONLY one valid JSON object matching this "
                                        "exact schema: "
                                        '{"summary":"non-empty string",'
                                        '"findings":[{"statement":"string",'
                                        '"evidence_ids":["supplied evidence_id"],'
                                        '"confidence":"low|medium|high"}],'
                                        '"limitations":["string"],'
                                        '"follow_up_questions":["string"],'
                                        '"requires_human_review":true}. '
                                        "Do not include visualizations or extra keys. "
                                        "Do not invent findings or evidence IDs. "
                                        "If evidence does not support a finding, use "
                                        "an empty findings list and explain the limitation."
                                    ),
                                ),
                                LLMMessage(
                                    role="user",
                                    content=json.dumps(
                                        {
                                            "validation_error": str(first_error),
                                            "invalid_response": response.content[:10000],
                                            "original_task": agent_input,
                                        }
                                    ),
                                ),
                            ],
                        )
                    )
                    repair_response_preview = repair_response.content[:12000]
                    response = repair_response
                    raw_response_preview = response.content[:12000]
                    response_done_reason = response.done_reason

                    if response.done_reason == "length":
                        raise ProviderError(
                            "The repair response reached its output token limit "
                            "before completing valid JSON."
                        ) from None

                    report = _parse_agent_report(response.content)

                valid_evidence_ids = {item["evidence_id"] for item in specialist_evidence}
                for finding in report.findings:
                    if not set(finding.evidence_ids).issubset(valid_evidence_ids):
                        raise ProviderError(f"{assignment.agent_name} cited unknown evidence IDs.")

                _complete_execution(
                    execution_id,
                    report.model_dump(),
                    response.input_tokens,
                    response.output_tokens,
                    response.cost_usd,
                )
                _record_agent_report(
                    assessment_id,
                    assignment.agent_name,
                    execution_id,
                    report,
                )
                completed_reports.append(
                    {
                        "agent_name": assignment.agent_name,
                        "report": report.model_dump(),
                    }
                )

            except Exception as exc:
                if assignment.agent_name == "climate":
                    try:
                        fallback_report = _build_deterministic_climate_report(specialist_evidence)

                        valid_evidence_ids = {item["evidence_id"] for item in specialist_evidence}
                        for finding in fallback_report.findings:
                            if not set(finding.evidence_ids).issubset(valid_evidence_ids):
                                raise ProviderError(
                                    "Deterministic climate report cited unknown evidence."
                                )

                        fallback_output = fallback_report.model_dump()
                        fallback_output["analysis_mode"] = "deterministic_fallback"
                        fallback_output["model_error"] = str(exc)[:2000]

                        _complete_execution(
                            execution_id,
                            fallback_output,
                            None,
                            None,
                            None,
                        )
                        _record_agent_report(
                            assessment_id,
                            assignment.agent_name,
                            execution_id,
                            fallback_report,
                        )
                        completed_reports.append(
                            {
                                "agent_name": assignment.agent_name,
                                "report": fallback_report.model_dump(),
                            }
                        )
                        continue

                    except Exception as fallback_error:
                        exc = ProviderError(
                            "Climate model failed and deterministic fallback failed: "
                            f"{fallback_error}"
                        )

                elif assignment.agent_name == "critic":
                    # Preserve specialist work and run a deterministic citation audit.
                    fallback_report = _build_deterministic_critic_report(
                        completed_reports,
                        specialist_evidence,
                    )

                    fallback_output = fallback_report.model_dump()
                    fallback_output["analysis_mode"] = "deterministic_audit"
                    fallback_output["model_error"] = str(exc)[:2000]
                    fallback_output["raw_response_preview"] = (
                        raw_response_preview[:12000]
                        if raw_response_preview
                        else None
                    )
                    fallback_output["initial_response_preview"] = (
                        initial_response_preview
                    )
                    fallback_output["repair_response_preview"] = (
                        repair_response_preview
                    )
                    fallback_output["done_reason"] = response_done_reason

                    _complete_execution(
                        execution_id,
                        fallback_output,
                        None,
                        None,
                        None,
                    )
                    _record_agent_report(
                        assessment_id,
                        assignment.agent_name,
                        execution_id,
                        fallback_report,
                    )
                    completed_reports.append(
                        {
                            "agent_name": assignment.agent_name,
                            "report": fallback_report.model_dump(),
                        }
                    )
                    continue

                diagnostic_output = {
                    "raw_response_preview": raw_response_preview,
                    "initial_response_preview": initial_response_preview,
                    "repair_response_preview": repair_response_preview,
                    "done_reason": response_done_reason,
                }
                diagnostic_output = {
                    key: value
                    for key, value in diagnostic_output.items()
                    if value is not None
                }

                _fail_execution(
                    execution_id,
                    str(exc),
                    diagnostic_output or None,
                )
                with factory() as session:
                    _event(
                        session,
                        assessment_id,
                        InvestigationEventType.STATUS,
                        InvestigationActorType.AGENT,
                        assignment.agent_name,
                        f"{assignment.agent_name} could not complete its task.",
                        reason=type(exc).__name__,
                        payload={"agent_execution_id": str(execution_id)},
                    )
                    session.commit()
                raise

        with factory() as session:
            assessment = session.get(Assessment, assessment_id)
            if assessment is not None:
                assessment.status = "awaiting_review"

            _event(
                session,
                assessment_id,
                InvestigationEventType.DECISION,
                InvestigationActorType.ORCHESTRATOR,
                "orchestrator",
                "Research completed. Findings are awaiting human review.",
                reason="No recommendation has been approved automatically.",
                payload={
                    "status": "awaiting_review",
                    "agent_reports": completed_reports,
                    "human_approval_required": True,
                },
            )
            _event(
                session,
                assessment_id,
                InvestigationEventType.STATUS,
                InvestigationActorType.ORCHESTRATOR,
                "orchestrator",
                "Investigation is awaiting human review.",
                payload={
                    "status": "awaiting_review",
                    "summary_required": True,
                },
            )

            place_name = (
                assessment.name
                if assessment is not None and assessment.name
                else "Relocation research"
            )
            snapshot = _build_investigation_snapshot(
                place_name,
                completed_reports,
            )
            _event(
                session,
                assessment_id,
                InvestigationEventType.SUMMARY,
                InvestigationActorType.ORCHESTRATOR,
                "orchestrator",
                (
                    "Your initial research snapshot is ready. Review the findings "
                    "and evidence gaps below."
                ),
                reason=(
                    "Generated from completed specialist reports; no recommendation "
                    "was approved automatically."
                ),
                payload={"summary": snapshot},
            )
            session.commit()

    except Exception as exc:
        with factory() as session:
            assessment = session.get(Assessment, assessment_id)
            if assessment is not None:
                assessment.status = "failed"

            _event(
                session,
                assessment_id,
                InvestigationEventType.STATUS,
                InvestigationActorType.SYSTEM,
                "system",
                "Investigation failed before completion.",
                reason=type(exc).__name__,
                payload={"error": str(exc)[:1000]},
            )
            session.commit()
