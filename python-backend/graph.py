"""
LangGraph Definition - Orchestrates the multi-agent flow.

The graph structure:
1. Start with business_partner agent (handles conversation + photo analysis)
2. Conditionally route to specialist agents based on state:
   - Document agent (KITA-powered document parsing & fraud detection)
   - Underwriting agent (generates loan offers)
   - Servicing agent (disbursement, repayments, recovery)
   - Coaching agent (business advice)
3. Return to business_partner agent after specialist processing
4. End when no more agents need to be called
"""

import os
from typing import Literal
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from langfuse.decorators import observe, langfuse_context

# Try to use SqliteSaver for persistent storage, fallback to MemorySaver
try:
    from langgraph.checkpoint.sqlite import SqliteSaver
    USE_SQLITE = True
except ImportError:
    USE_SQLITE = False
    print("[GRAPH] SqliteSaver not available, using MemorySaver (in-memory only)")

from state import BusinessPartnerState
from agents.onboarding_agent import OnboardingAgent
from agents.underwriting_agent import UnderwritingAgent
from agents.servicing_agent import ServicingAgent
from agents.coaching_agent import CoachingAgent
from agents.document_agent import DocumentAgent

# Module-level agent instances - will be initialized in build_graph()
_business_partner_agent = None
_underwriting_agent = None
_servicing_agent = None
_coaching_agent = None
_document_agent = None


@observe(name="graph-node-business-partner", as_type="tool")
def business_partner_node(state: BusinessPartnerState) -> BusinessPartnerState:
    """Business partner agent node - handles conversation, info gathering, and photo analysis."""
    phase = state.get("phase", "onboarding")

    langfuse_context.update_current_observation(
        input={
            "phase": phase,
            "business_type": state.get("business_type"),
            "message_count": len(state.get("messages", [])),
            "has_photos": len(state.get("photos", [])) > 0,
            "completed_tasks": state.get("completed_tasks", []),
        },
        metadata={
            "node": "business_partner",
            "agent_type": "onboarding",
            "phase": phase,
        },
        tags=["langgraph-node", f"phase:{phase}", "agent:business_partner"],
    )

    result = _business_partner_agent.process(state)

    langfuse_context.update_current_observation(
        output={
            "next_agent": result.get("next_agent"),
            "phase": result.get("phase"),
            "info_complete": result.get("info_complete"),
            "tasks_completed_count": len(result.get("completed_tasks", [])),
        },
        metadata={
            "routing_to": result.get("next_agent"),
        }
    )
    return result


@observe(name="graph-node-underwriting", as_type="tool")
def underwriting_node(state: BusinessPartnerState) -> BusinessPartnerState:
    """Underwriting agent node - generates loan offers."""
    monthly_revenue = state.get("monthly_revenue", 0)

    langfuse_context.update_current_observation(
        input={
            "business_type": state.get("business_type"),
            "monthly_revenue": monthly_revenue,
            "has_photo_insights": len(state.get("photo_insights", [])) > 0,
            "years_operating": state.get("years_operating"),
        },
        metadata={
            "node": "underwriting",
            "agent_type": "specialist",
            "revenue_bracket": "high" if monthly_revenue >= 50000 else "medium" if monthly_revenue >= 30000 else "low",
        },
        tags=["langgraph-node", "agent:underwriting", "specialist:underwriting"],
    )

    result = _underwriting_agent.process(state)

    loan_offer = result.get("loan_offer")
    risk_tier = result.get("risk_tier")

    langfuse_context.update_current_observation(
        output={
            "loan_offer_generated": loan_offer is not None,
            "risk_score": result.get("risk_score"),
            "risk_tier": risk_tier,
            "loan_amount": loan_offer.get("amount") if loan_offer else None,
        },
        metadata={
            "risk_assessment": risk_tier,
        },
        tags=[f"risk:{risk_tier}"] if risk_tier else [],
    )
    return result


@observe(name="graph-node-servicing", as_type="tool")
def servicing_node(state: BusinessPartnerState) -> BusinessPartnerState:
    """Servicing agent node - handles disbursement, repayments, and recovery."""
    servicing_type = state.get("servicing_type", "general")
    phase = state.get("phase", "onboarding")

    langfuse_context.update_current_observation(
        input={
            "servicing_type": servicing_type,
            "phase": phase,
            "loan_accepted": state.get("loan_accepted"),
        },
        metadata={
            "node": "servicing",
            "agent_type": "specialist",
            "servicing_type": servicing_type,
        },
        tags=["langgraph-node", "agent:servicing", f"servicing:{servicing_type}", f"phase:{phase}"],
    )

    result = _servicing_agent.process(state)

    langfuse_context.update_current_observation(
        output={
            "disbursement_status": result.get("disbursement_status"),
            "repayment_status": result.get("repayment_status"),
            "recovery_status": result.get("recovery_status"),
        }
    )
    return result


@observe(name="graph-node-coaching", as_type="tool")
def coaching_node(state: BusinessPartnerState) -> BusinessPartnerState:
    """Coaching agent node - provides business advice."""
    phase = state.get("phase", "onboarding")

    langfuse_context.update_current_observation(
        input={
            "business_type": state.get("business_type"),
            "phase": phase,
            "loan_accepted": state.get("loan_accepted"),
            "has_photo_insights": len(state.get("photo_insights", [])) > 0,
        },
        metadata={
            "node": "coaching",
            "agent_type": "specialist",
        },
        tags=["langgraph-node", "agent:coaching", "specialist:coaching", f"phase:{phase}"],
    )

    result = _coaching_agent.process(state)

    langfuse_context.update_current_observation(
        output={
            "coaching_advice_generated": result.get("coaching_advice") is not None,
        }
    )
    return result


@observe(name="graph-node-document", as_type="tool")
def document_node(state: BusinessPartnerState) -> BusinessPartnerState:
    """Document agent node - KITA-powered document parsing and fraud detection."""
    pending_docs = state.get("pending_documents", [])

    langfuse_context.update_current_observation(
        input={
            "pending_document_count": len(pending_docs),
            "document_types": [d.get("document_type", "unknown") for d in pending_docs],
        },
        metadata={
            "node": "document",
            "agent_type": "specialist",
            "service": "kita",
        },
        tags=["langgraph-node", "agent:document", "specialist:document", "kita"],
    )

    result = _document_agent.process(state)

    langfuse_context.update_current_observation(
        output={
            "documents_processed": len(result.get("document_results", [])),
            "has_risk_signals": result.get("document_risk_signals") is not None,
        }
    )
    return result


@observe(name="graph-routing", as_type="tool")
def route_after_business_partner(state: BusinessPartnerState) -> Literal["document", "underwriting", "servicing", "coaching", "end"]:
    """
    Routing function to determine which agent to call next after business_partner.

    Based on the `next_agent` field set by the business_partner agent.
    Also routes to document agent when pending documents exist.
    """
    next_agent = state.get("next_agent")
    phase = state.get("phase", "onboarding")
    has_pending_docs = len(state.get("pending_documents", [])) > 0

    langfuse_context.update_current_observation(
        input={
            "next_agent": next_agent,
            "phase": phase,
            "info_complete": state.get("info_complete"),
            "loan_offered": state.get("loan_offered"),
            "loan_accepted": state.get("loan_accepted"),
            "has_pending_documents": has_pending_docs,
        },
        metadata={
            "routing_decision": True,
            "phase": phase,
        },
        tags=["langgraph-routing", f"phase:{phase}"],
    )

    routing_result = None
    # Route to document agent first if there are pending documents
    if has_pending_docs and not state.get("documents_processed"):
        routing_result = "document"
    elif next_agent == "document":
        routing_result = "document"
    elif next_agent == "underwriting":
        routing_result = "underwriting"
    elif next_agent == "servicing":
        routing_result = "servicing"
    elif next_agent == "coaching":
        routing_result = "coaching"
    else:
        routing_result = "end"

    langfuse_context.update_current_observation(
        output={"routed_to": routing_result},
        tags=[f"route:{routing_result}"]
    )
    return routing_result


def build_graph() -> StateGraph:
    """
    Build the LangGraph workflow.

    Flow:
    - Start → Business Partner
    - Business Partner → (Document | Underwriting | Servicing | Coaching | End)
    - Document → Underwriting (document signals feed into risk assessment)
    - Specialist Agents → Business Partner (for integration)
    """

    # Initialize agents
    global _business_partner_agent, _underwriting_agent, _servicing_agent, _coaching_agent, _document_agent
    _business_partner_agent = OnboardingAgent()  # Class name stays same, but node is renamed
    _underwriting_agent = UnderwritingAgent()
    _servicing_agent = ServicingAgent()
    _coaching_agent = CoachingAgent()
    _document_agent = DocumentAgent()

    # Create the graph
    workflow = StateGraph(BusinessPartnerState)

    # Add nodes
    workflow.add_node("business_partner", business_partner_node)
    workflow.add_node("document", document_node)
    workflow.add_node("underwriting", underwriting_node)
    workflow.add_node("servicing", servicing_node)
    workflow.add_node("coaching", coaching_node)

    # Set entry point
    workflow.set_entry_point("business_partner")

    # Add conditional edges from business_partner
    workflow.add_conditional_edges(
        "business_partner",
        route_after_business_partner,
        {
            "document": "document",
            "underwriting": "underwriting",
            "servicing": "servicing",
            "coaching": "coaching",
            "end": END,
        },
    )

    # After document processing, go to business_partner to integrate results
    # (underwriting will be triggered on next routing if conditions are met)
    workflow.add_edge("document", "business_partner")

    # After specialist agents, return to business_partner to integrate results
    workflow.add_edge("underwriting", "business_partner")
    workflow.add_edge("servicing", "business_partner")
    workflow.add_edge("coaching", "business_partner")

    # Compile with checkpointer for conversation memory
    # Use SqliteSaver for persistent storage if available, otherwise MemorySaver
    if USE_SQLITE:
        # Use SQLite for persistent checkpoint storage
        # This ensures state persists across server restarts
        db_path = os.getenv("LANGRAPH_CHECKPOINT_DB", "checkpoints.db")
        checkpointer = SqliteSaver.from_conn_string(db_path)
        print(f"[GRAPH] Using SqliteSaver for persistent checkpoints: {db_path}")
    else:
        checkpointer = MemorySaver()
        print("[GRAPH] Using MemorySaver (in-memory only - state lost on restart)")
    
    app = workflow.compile(checkpointer=checkpointer)

    return app


# Create the compiled graph
graph = build_graph()
