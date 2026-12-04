"""
FastAPI backend for Business Partner AI - Multi-Agent LangGraph Demo

This provides a REST API compatible with the existing frontend,
but powered by LangGraph multi-agent orchestration with full Langfuse tracing.
"""

# Load environment variables FIRST - before any imports that need them
from dotenv import load_dotenv
load_dotenv()

import os
from typing import List, Optional, Dict, Any
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from langchain_core.messages import HumanMessage
from langfuse.decorators import observe, langfuse_context
from langfuse import propagate_attributes
import time

from graph import graph
from state import BusinessPartnerState
from db import get_or_create_conversation, save_messages
from personas import get_persona, initialize_state_from_persona
from api.personas import router as personas_router
from langfuse_config import get_langfuse_client, get_trace_metadata, get_standard_tags, should_sample, flush_langfuse, shutdown_langfuse
from agents.document_agent import DocumentAgent

# Initialize FastAPI
app = FastAPI(
    title="Business Partner AI - Multi-Agent Demo",
    description="LangGraph-powered lending assistant with specialist agents",
    version="2.0.0",
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify actual origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include personas router
app.include_router(personas_router, prefix="/api", tags=["personas"])

# Request/Response Models
class Message(BaseModel):
    """Chat message."""

    role: str  # "user" or "assistant"
    content: str | List[Dict[str, Any]]  # String or multimodal content


class ChatRequest(BaseModel):
    """Request body for /api/chat endpoint."""

    messages: List[Message]
    session_id: Optional[str] = None
    sessionId: Optional[str] = None  # Alias for frontend compatibility
    user_id: Optional[str] = "demo-user"
    userId: Optional[str] = None  # Alias for frontend compatibility
    model: Optional[str] = "claude-sonnet-4-20250514"
    max_tokens: Optional[int] = 1024
    system: Optional[str] = None  # Allow system override for testing
    persona_id: Optional[str] = None  # Demo persona ID for demo mode


class ChatResponse(BaseModel):
    """Response body for /api/chat endpoint."""

    content: List[Dict[str, str]]
    model: str
    id: str
    type: str = "message"
    role: str = "assistant"
    stop_reason: Optional[str] = None
    usage: Dict[str, int]


def _sanitize_messages_for_langfuse(messages: List[Message]) -> List[Dict[str, Any]]:
    """
    Return a copy of messages with large/PII-heavy fields (like base64 images) redacted
    before sending to Langfuse.

    - Keeps text content untouched.
    - For multimodal messages, replaces image `source.data` with a small placeholder
      while preserving basic metadata like media_type.
    """
    sanitized: List[Dict[str, Any]] = []

    for msg in messages:
        data = msg.model_dump()
        content = data.get("content")

        # Multimodal content: list of parts (text, image, etc.)
        if isinstance(content, list):
            new_parts = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "image":
                    source = part.get("source") or {}
                    media_type = source.get("media_type") if isinstance(source, dict) else None

                    # Store only lightweight metadata for tracing
                    new_parts.append(
                        {
                            "type": "image",
                            "source": {
                                "type": "redacted",
                                "media_type": media_type,
                                "note": "image data redacted for Langfuse trace (see frontend payload)",
                            },
                        }
                    )
                else:
                    new_parts.append(part)

            data["content"] = new_parts

        sanitized.append(data)

    return sanitized


@app.get("/health")
def health_check():
    """Health check endpoint."""
    return {"status": "ok", "message": "Business Partner AI (Python/LangGraph) is running", "version": "2.0.0"}


# ─── Document Upload Endpoint (KITA Integration) ───────────────────────────

@app.post("/api/documents/upload")
@observe(name="document-upload", as_type="tool")
async def upload_document(
    file: UploadFile = File(None),
    file_url: Optional[str] = Form(None),
    document_type: str = Form("bank_statement"),
    session_id: Optional[str] = Form(None),
):
    """
    Upload a document for KITA parsing and fraud detection.

    Supports two modes:
    - File upload: Attach a PDF/image file
    - URL: Provide a URL to a hosted document

    Supported document_type values:
    - bank_statement (default)
    - payslip
    - utility_bill / bill
    - credit_report
    - tax_form / bir_2303
    - generic
    """
    doc_agent = DocumentAgent()

    langfuse_context.update_current_observation(
        input={
            "document_type": document_type,
            "upload_mode": "url" if file_url else "file",
            "filename": file.filename if file else None,
            "session_id": session_id,
        },
        tags=["document-upload", f"doc-type:{document_type}"],
    )

    try:
        if file_url:
            # Process from URL
            result = doc_agent.process_document_url(file_url, document_type)
        elif file:
            # Process uploaded file
            file_data = await file.read()
            if not file_data:
                raise HTTPException(status_code=400, detail="Empty file uploaded")
            result = doc_agent.process_document(file_data, file.filename, document_type)
        else:
            raise HTTPException(
                status_code=400,
                detail="Either 'file' (upload) or 'file_url' must be provided",
            )

        # Generate risk signals from the result
        risk_signals = None
        if result.get("status") == "completed":
            risk_signals = doc_agent.generate_risk_signals(result)

        langfuse_context.update_current_observation(
            output={
                "status": result.get("status"),
                "document_id": result.get("document_id"),
                "risk_level": result.get("fraud_detection", {}).get("risk_level"),
            }
        )
        flush_langfuse()

        return {
            "status": result.get("status"),
            "document_id": result.get("document_id"),
            "document_type": document_type,
            "result": result,
            "risk_signals": risk_signals,
        }

    except HTTPException:
        raise
    except Exception as e:
        flush_langfuse()
        raise HTTPException(status_code=500, detail=f"Document processing error: {str(e)}")


@app.get("/api/documents/{document_id}/summary")
@observe(name="document-summary", as_type="tool")
async def get_document_summary(document_id: str):
    """
    Get the detailed financial summary for a processed bank statement.

    Returns 48 specific financial metrics from KITA.
    """
    doc_agent = DocumentAgent()
    result = doc_agent.get_bank_statement_summary(document_id)

    if result.get("status") == "error":
        raise HTTPException(status_code=404, detail=result.get("error"))

    flush_langfuse()
    return result


@app.post("/api/chat", response_model=ChatResponse)
@observe(name="business-partner-chat", as_type="generation")
async def chat(request: ChatRequest):
    """
    Main chat endpoint - compatible with existing frontend.

    Processes messages through LangGraph multi-agent workflow with Langfuse tracing.
    Uses propagate_attributes to ensure all nested observations inherit context.
    """
    start_time = time.time()

    # Generate session ID if not provided (check both snake_case and camelCase)
    session_id = request.session_id or request.sessionId or f"session-{int(time.time())}"
    user_id = request.user_id or request.userId or "demo-user"

    # Log session ID for debugging
    print(f"[CHAT] Received request - session_id: {session_id}, user_id: {user_id}")

    # Build trace metadata and tags
    trace_metadata = get_trace_metadata(
        user_id=user_id,
        session_id=session_id,
        flow_name="customer-journey",
        model=request.model,
        architecture="langgraph-multi-agent",
    )

    # Get standard tags (will be enhanced as we process)
    trace_tags = get_standard_tags()

    # Sanitize input for tracing
    sanitized_input = _sanitize_messages_for_langfuse(request.messages)

    # Use propagate_attributes to ensure ALL nested observations inherit these attributes
    # This is the key improvement - now every agent, node, and LLM call will have this context
    with propagate_attributes(
        user_id=user_id,
        session_id=session_id,
        tags=trace_tags,
        metadata=trace_metadata,
    ):
        # Attach initial metadata to root observation
        try:
            langfuse_context.update_current_observation(
                input=sanitized_input,
                metadata=trace_metadata,
                tags=trace_tags,
            )
        except Exception as e:
            print(f"[LANGFUSE] Error attaching metadata to root observation: {e}")

        # Process the request (within the propagate_attributes context)
        try:
            response = await _process_chat_request(request, session_id, user_id, start_time)

            # Attach final response + latency summary to the same root observation
            try:
                end_time = time.time()
                latency_ms = int((end_time - start_time) * 1000)

                langfuse_context.update_current_observation(
                    output=response.model_dump(),
                    metadata={
                        "latency_ms": latency_ms,
                        "usage": response.usage,
                    },
                )
            except Exception as e:
                print(f"[LANGFUSE] Error updating root observation with output: {e}")

            flush_langfuse()
            return response
        except Exception as e:
            # Log error to Langfuse root observation
            try:
                import traceback
                langfuse_context.update_current_observation(
                    level="ERROR",
                    output={
                        "error": str(e),
                        "error_type": type(e).__name__,
                        "traceback": traceback.format_exc(),
                    }
                )
            except:
                pass
            flush_langfuse()
            raise HTTPException(status_code=500, detail=f"Error processing request: {str(e)}")


@observe(name="process-chat-request")
async def _process_chat_request(
    request: ChatRequest,
    session_id: str,
    user_id: str,
    start_time: float,
) -> ChatResponse:
    """Internal function to process chat request with tracing."""
    try:
        # Get or create conversation in database (with tracing)
        conversation = await _get_or_create_conversation_traced(user_id, session_id)
        
        # Extract conversation ID safely
        conversation_id = conversation.get('id')
        if not conversation_id:
            raise HTTPException(
                status_code=500,
                detail="Failed to create or retrieve conversation ID from database"
            )
        
        # Update observation with conversation info
        langfuse_context.update_current_observation(
            metadata={"conversation_id": conversation_id}
        )
        
        # Convert request messages to LangChain format
        langchain_messages = []
        for msg in request.messages:
            if msg.role == "user":
                # Handle multimodal content (text + images)
                if isinstance(msg.content, list):
                    langchain_messages.append(HumanMessage(content=msg.content))
                else:
                    langchain_messages.append(HumanMessage(content=msg.content))
            # Note: We don't add assistant messages to input, they're in state history

        # Build config for LangGraph checkpointing
        config = {"configurable": {"thread_id": session_id}}
        
        # Try to get existing state from checkpoint (for continuing conversations)
        existing_state = await _load_existing_state_traced(config, session_id)
        
        # Required tasks for onboarding phase
        required_tasks = [
            "confirm_eligibility",
            "capture_business_profile",
            "capture_business_financials",
            "capture_business_photos",
            "photo_analysis_complete"
        ]

        # Build initial state - merge with existing state if available
        if existing_state:
            # Continue existing conversation - merge messages properly
            # LangGraph's add_messages reducer will handle merging, but we need to include existing messages
            existing_messages = existing_state.get("messages", [])
            # Combine existing messages with new user message
            combined_messages = existing_messages + langchain_messages[-1:]
            
            # CRITICAL: Explicitly preserve ALL business fields from existing state
            # Don't rely on **existing_state spread alone - explicitly set each field
            initial_state: BusinessPartnerState = {
                **existing_state,  # Keep all existing state
                "messages": combined_messages,  # Include full conversation history + new message
                "conversation_id": conversation_id,  # Update conversation_id if changed
                "system_prompt": request.system if request.system else existing_state.get("system_prompt"),
                # Explicitly preserve business fields to ensure they persist
                "business_type": existing_state.get("business_type"),
                "location": existing_state.get("location"),
                "years_operating": existing_state.get("years_operating"),
                "num_employees": existing_state.get("num_employees"),
                "monthly_revenue": existing_state.get("monthly_revenue"),
                "monthly_expenses": existing_state.get("monthly_expenses"),
                "loan_purpose": existing_state.get("loan_purpose"),
                "business_name": existing_state.get("business_name"),
                "photos": existing_state.get("photos", []),
                "photo_insights": existing_state.get("photo_insights", []),
                "phase": existing_state.get("phase", "onboarding"),
                "completed_tasks": existing_state.get("completed_tasks", []),
                # Preserve document intelligence state
                "pending_documents": existing_state.get("pending_documents", []),
                "document_results": existing_state.get("document_results", []),
                "document_risk_signals": existing_state.get("document_risk_signals"),
                "documents_processed": existing_state.get("documents_processed", False),
            }
            print(f"[STATE] Continuing conversation - preserving existing business data")
            print(f"[STATE] Existing messages: {len(existing_messages)}, Adding: {len(langchain_messages[-1:])}")
            print(f"[STATE] Business type: {existing_state.get('business_type')}, Location: {existing_state.get('location')}")
            print(f"[STATE] Years: {existing_state.get('years_operating')}, Employees: {existing_state.get('num_employees')}")
            print(f"[STATE] Revenue: {existing_state.get('monthly_revenue')}, Expenses: {existing_state.get('monthly_expenses')}")
            print(f"[STATE] Loan purpose: {existing_state.get('loan_purpose')}")
        else:
            # New session - initialize fresh state
            initial_state: BusinessPartnerState = {
                "messages": langchain_messages[-1:],  # Only the latest user message
                "session_id": session_id,
                "user_id": user_id,
                "conversation_id": conversation_id,
                "business_name": None,
                "business_type": None,
                "location": None,
                "years_operating": None,
                "monthly_revenue": None,
                "monthly_expenses": None,
                "num_employees": None,
                "loan_purpose": None,
                "photos": [],
                "photo_insights": [],
                "risk_score": None,
                "risk_tier": None,
                "key_risk_factors": [],
                "key_strengths": [],
                "loan_offer": None,
                "phase": "onboarding",  # Start in onboarding phase
                "onboarding_stage": "info_gathering",
                "info_complete": False,
                "photos_received": False,
                "loan_offered": False,
                "loan_accepted": False,
                "required_tasks": required_tasks,
                "completed_tasks": [],
                "next_agent": None,
                "system_prompt": request.system,  # Allow override for testing
                # Servicing fields (initialize as None)
                "servicing_type": None,
                "disbursement_status": None,
                "disbursement_info": None,
                "repayment_status": None,
                "repayment_info": None,
                "repayment_method": None,
                "payment_schedule": None,
                "repayment_impact_explanation": None,
                "recovery_status": None,
                "recovery_info": None,
                "recovery_response": None,
                "bank_account": None,
                "persona_id": None,
                "coaching_advice": None,
                # Document intelligence fields (KITA)
                "pending_documents": [],
                "document_results": [],
                "document_risk_signals": None,
                "documents_processed": False,
            }
            
            # If persona_id is provided, initialize state from persona (demo mode)
            if request.persona_id:
                persona = get_persona(request.persona_id)
                if persona:
                    initial_state = initialize_state_from_persona(initial_state, persona)
                    print(f"[DEMO] Initialized session with persona: {persona.name} ({persona.persona_id})")
                else:
                    print(f"[DEMO] Warning: Unknown persona_id: {request.persona_id}")

        # Invoke the graph (with tracing)
        result = await _invoke_graph_traced(initial_state, config)
            

        # Save messages to database (with tracing)
        await _save_messages_traced(conversation_id, result["messages"])

        # Extract the assistant's response
        assistant_message = result["messages"][-1]
        response_text = assistant_message.content

        # Build response in Anthropic API format (for frontend compatibility)

        # Mock usage (in production, track actual token usage). The root `chat`
        # handler will attach this to the root observation.
        usage = {"input_tokens": len(str(request.messages)) // 4, "output_tokens": len(response_text) // 4}

        response = ChatResponse(
            content=[{"type": "text", "text": response_text}],
            model=request.model,
            id=f"msg_{session_id}_{int(time.time())}",
            role="assistant",
            stop_reason="end_turn",
            usage={
                "input_tokens": usage["input_tokens"],
                "output_tokens": usage["output_tokens"],
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
            },
        )

        return response

    except Exception as e:
        # Error logging is handled by the caller (`chat`) so we just re-raise.
        raise


@observe(name="get-or-create-conversation")
async def _get_or_create_conversation_traced(user_id: str, session_id: str) -> Dict:
    """Get or create conversation with tracing."""
    langfuse_context.update_current_observation(
        input={"user_id": user_id, "session_id": session_id}
    )
    conversation = await get_or_create_conversation(user_id, session_id)
    langfuse_context.update_current_observation(
        output={"conversation_id": conversation.get('id')}
    )
    return conversation


@observe(name="load-existing-state")
async def _load_existing_state_traced(config: Dict, session_id: str) -> Optional[Dict]:
    """Load existing state from checkpoint with tracing."""
    try:
        state_snapshot = graph.get_state(config)
        if state_snapshot and state_snapshot.values:
            existing_state = state_snapshot.values
            print(f"[STATE] Loaded existing state from checkpoint for session {session_id}")
            langfuse_context.update_current_observation(
                output={
                    "state_loaded": True,
                    "business_type": existing_state.get("business_type"),
                    "phase": existing_state.get("phase"),
                }
            )
            return existing_state
    except Exception as e:
        print(f"[STATE] No existing checkpoint found (new session): {e}")
        langfuse_context.update_current_observation(
            output={"state_loaded": False, "reason": str(e)}
        )
    return None


@observe(name="invoke-graph")
async def _invoke_graph_traced(initial_state: BusinessPartnerState, config: Dict) -> Dict:
    """Invoke LangGraph with tracing."""
    langfuse_context.update_current_observation(
        input={
            "phase": initial_state.get("phase"),
            "business_type": initial_state.get("business_type"),
            "message_count": len(initial_state.get("messages", [])),
        }
    )
    
    try:
        result = graph.invoke(initial_state, config=config)
        
        # Verify state persistence
        try:
            final_state_snapshot = graph.get_state(config)
            if final_state_snapshot and final_state_snapshot.values:
                persisted_state = final_state_snapshot.values
                print(f"[STATE] ✓ State persisted after graph invocation")
                langfuse_context.update_current_observation(
                    metadata={
                        "state_persisted": True,
                        "final_phase": persisted_state.get("phase"),
                    }
                )
        except Exception as e:
            print(f"[STATE] ⚠️  Warning: Could not verify state persistence: {e}")
            langfuse_context.update_current_observation(
                metadata={"state_persisted": False, "error": str(e)}
            )
        
        langfuse_context.update_current_observation(
            output={
                "agents_called": _extract_agents_called(result),
                "final_phase": result.get("phase"),
            }
        )
        return result
    except Exception as e:
        langfuse_context.update_current_observation(
            level="ERROR",
            output={"error": str(e), "error_type": type(e).__name__}
        )
        raise


@observe(name="save-messages")
async def _save_messages_traced(conversation_id: str, messages: List[Any]) -> None:
    """Save messages to database with tracing."""
    langfuse_context.update_current_observation(
        input={"conversation_id": conversation_id, "message_count": len(messages)}
    )
    await save_messages(conversation_id, messages)
    langfuse_context.update_current_observation(
        output={"messages_saved": len(messages)}
    )


def _extract_agents_called(result: Dict) -> List[str]:
    """Extract which specialist agents were called from the result state."""
    agents_called = ["business_partner"]  # Always called

    if result.get("photo_insights"):
        agents_called.append("vision")
    if result.get("loan_offer"):
        agents_called.append("underwriting")
    if result.get("loan_accepted"):
        agents_called.append("coaching")

    return agents_called
handler = app

# Register shutdown handler for graceful termination
@app.on_event("shutdown")
async def shutdown_event():
    """Flush Langfuse traces on application shutdown."""
    shutdown_langfuse()


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", 8000))
    print(f"\n🚀 Starting Business Partner AI (Python/LangGraph)")
    print(f"📍 Server: http://localhost:{port}")
    print(f"🏥 Health: http://localhost:{port}/health")
    print(f"💬 Chat API: http://localhost:{port}/api/chat")
    print("\n")

    try:
        uvicorn.run(app, host="0.0.0.0", port=port)
    finally:
        # Ensure Langfuse is flushed on exit
        shutdown_langfuse()
