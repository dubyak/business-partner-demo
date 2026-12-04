"""
Document Intelligence Agent - KITA-powered document parsing and fraud detection.

This agent uses the KITA SDK to:
- Parse borrower documents (bank statements, payslips, utility bills, tax forms)
- Extract structured financial data (transactions, balances, income metrics)
- Detect document fraud (tampering, inconsistencies, authenticity scoring)
- Generate risk signals that feed into the underwriting agent's assessment

Supported document types:
- bank_statement: Full transaction history + financial metrics + fraud checks
- payslip: Income verification
- bill: Utility bill for address/identity verification
- credit_report: Credit history analysis
- bir_2303: Philippine tax registration certificate
- generic: Catch-all for unstructured documents
"""

import os
import tempfile
import base64
from typing import Dict, Optional, List, Any
from langfuse.decorators import observe, langfuse_context

from state import BusinessPartnerState
from langfuse_config import get_langfuse_client

# KITA SDK import
try:
    from kita import KitaClient
    KITA_AVAILABLE = True
except ImportError:
    KITA_AVAILABLE = False
    print("[DOCUMENT-AGENT] ⚠️  KITA SDK not installed. Run: pip install kita")


# Supported document types mapped to KITA document types
SUPPORTED_DOCUMENT_TYPES = {
    "bank_statement": "bank_statement",
    "payslip": "payslip",
    "utility_bill": "bill",
    "bill": "bill",
    "credit_report": "credit_report",
    "tax_form": "bir_2303",
    "bir_2303": "bir_2303",
    "generic": "generic",
}

# Configurable per-session document limit to protect API quota
MAX_DOCUMENTS_PER_SESSION = int(os.getenv("KITA_MAX_DOCUMENTS_PER_SESSION", "5"))


class DocumentAgent:
    """Agent specialized in document intelligence using KITA for parsing and fraud detection."""

    def __init__(self):
        self.langfuse = get_langfuse_client()
        self.kita_client = None
        self._initialize_kita()

    def _initialize_kita(self):
        """Initialize the KITA client with API key from environment."""
        if not KITA_AVAILABLE:
            print("[DOCUMENT-AGENT] ✗ KITA SDK not available")
            return

        api_key = os.getenv("KITA_API_KEY")
        if not api_key:
            print("[DOCUMENT-AGENT] ✗ KITA_API_KEY not set in environment")
            return

        try:
            self.kita_client = KitaClient(api_key=api_key)
            print("[DOCUMENT-AGENT] ✓ KITA client initialized successfully")
        except Exception as e:
            print(f"[DOCUMENT-AGENT] ✗ Failed to initialize KITA client: {e}")

    @observe(name="document-agent-process-file", as_type="tool")
    def process_document(
        self,
        file_data: bytes,
        filename: str,
        document_type: str = "bank_statement",
    ) -> Dict[str, Any]:
        """
        Process a document using KITA.

        Args:
            file_data: Raw file bytes (PDF, image, etc.)
            filename: Original filename
            document_type: Type of document (bank_statement, payslip, bill, etc.)

        Returns:
            Structured document analysis result
        """
        if not self.kita_client:
            return {
                "status": "error",
                "error": "KITA client not initialized. Check KITA_API_KEY.",
            }

        # Map to KITA document type
        kita_doc_type = SUPPORTED_DOCUMENT_TYPES.get(
            document_type, "generic"
        )

        langfuse_context.update_current_observation(
            input={
                "filename": filename,
                "document_type": document_type,
                "kita_doc_type": kita_doc_type,
                "file_size_bytes": len(file_data),
            },
            metadata={
                "agent": "document",
                "service": "kita",
            },
            tags=["document-processing", f"doc-type:{kita_doc_type}"],
        )

        try:
            # Write file to temp location for KITA processing
            suffix = os.path.splitext(filename)[1] if "." in filename else ".pdf"
            with tempfile.NamedTemporaryFile(
                delete=False, suffix=suffix
            ) as tmp_file:
                tmp_file.write(file_data)
                tmp_path = tmp_file.name

            try:
                # Process with KITA
                print(
                    f"[DOCUMENT-AGENT] Processing {filename} as {kita_doc_type}..."
                )
                result = self.kita_client.process(tmp_path, kita_doc_type)

                if result.status == "completed":
                    parsed = self._parse_kita_result(result, kita_doc_type)
                    print(
                        f"[DOCUMENT-AGENT] ✓ Document processed successfully"
                    )

                    langfuse_context.update_current_observation(
                        output={
                            "status": "completed",
                            "document_id": getattr(result, "document_id", None),
                            "risk_level": parsed.get("fraud_detection", {}).get(
                                "risk_level"
                            ),
                            "authenticity_score": parsed.get(
                                "fraud_detection", {}
                            ).get("authenticity_score"),
                        },
                        tags=[
                            f"risk:{parsed.get('fraud_detection', {}).get('risk_level', 'unknown')}"
                        ],
                    )
                    return parsed

                elif result.status == "processing":
                    # Document is still being processed — poll for result
                    print(
                        f"[DOCUMENT-AGENT] Document still processing, retrieving result..."
                    )
                    doc_id = getattr(result, "document_id", None)
                    if doc_id:
                        import time

                        for attempt in range(10):
                            time.sleep(2)
                            poll_result = self.kita_client.get_result(doc_id)
                            if poll_result.status == "completed":
                                parsed = self._parse_kita_result(
                                    poll_result, kita_doc_type
                                )
                                print(
                                    f"[DOCUMENT-AGENT] ✓ Document processed after {attempt + 1} polls"
                                )
                                return parsed
                            elif poll_result.status == "failed":
                                return {
                                    "status": "failed",
                                    "error": "Document processing failed",
                                }

                    return {
                        "status": "processing",
                        "document_id": doc_id,
                        "message": "Document is still being processed. Try again shortly.",
                    }

                else:
                    return {
                        "status": "failed",
                        "error": f"Document processing returned status: {result.status}",
                    }

            finally:
                # Clean up temp file
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        except Exception as e:
            error_type = type(e).__name__
            print(f"[DOCUMENT-AGENT] ✗ Error processing document: {error_type}: {e}")

            langfuse_context.update_current_observation(
                output={"status": "error", "error": str(e), "error_type": error_type},
                level="ERROR",
            )

            # Handle specific KITA exceptions
            if "AuthenticationError" in error_type:
                return {
                    "status": "error",
                    "error": "Invalid KITA API key. Please check your KITA_API_KEY.",
                }
            elif "RateLimitError" in error_type:
                retry_after = getattr(e, "retry_after", 60)
                return {
                    "status": "rate_limited",
                    "error": f"Rate limited. Retry after {retry_after}s.",
                    "retry_after": retry_after,
                }
            else:
                return {"status": "error", "error": str(e)}

    @observe(name="document-agent-process-url", as_type="tool")
    def process_document_url(
        self,
        file_url: str,
        document_type: str = "bank_statement",
    ) -> Dict[str, Any]:
        """
        Process a document from a URL using KITA.

        Args:
            file_url: URL pointing to the document
            document_type: Type of document

        Returns:
            Structured document analysis result
        """
        if not self.kita_client:
            return {
                "status": "error",
                "error": "KITA client not initialized. Check KITA_API_KEY.",
            }

        kita_doc_type = SUPPORTED_DOCUMENT_TYPES.get(document_type, "generic")

        langfuse_context.update_current_observation(
            input={
                "file_url": file_url,
                "document_type": document_type,
                "kita_doc_type": kita_doc_type,
            },
            metadata={"agent": "document", "service": "kita"},
            tags=["document-processing", "url-upload", f"doc-type:{kita_doc_type}"],
        )

        try:
            print(f"[DOCUMENT-AGENT] Processing URL document as {kita_doc_type}...")
            result = self.kita_client.process_url(file_url, kita_doc_type)

            if result.status == "completed":
                parsed = self._parse_kita_result(result, kita_doc_type)
                print(f"[DOCUMENT-AGENT] ✓ URL document processed successfully")
                return parsed
            elif result.status == "processing":
                doc_id = getattr(result, "document_id", None)
                return {
                    "status": "processing",
                    "document_id": doc_id,
                    "message": "Document is still being processed.",
                }
            else:
                return {
                    "status": "failed",
                    "error": f"Processing returned status: {result.status}",
                }

        except Exception as e:
            print(f"[DOCUMENT-AGENT] ✗ Error processing URL document: {e}")
            return {"status": "error", "error": str(e)}

    def _parse_kita_result(
        self, result: Any, document_type: str
    ) -> Dict[str, Any]:
        """
        Parse a KITA DocumentResult into a standardized dictionary.

        Extracts metadata, transactions, financial metrics, and fraud signals.
        """
        parsed = {
            "status": "completed",
            "document_id": getattr(result, "document_id", None),
            "filename": getattr(result, "filename", None),
            "processing_time_seconds": getattr(
                result, "processing_time_seconds", None
            ),
            "document_type": document_type,
        }

        # Extract metadata (account holder, institution, period, etc.)
        metadata = getattr(result, "metadata", None)
        if metadata:
            parsed["metadata"] = {
                "account_holder_name": getattr(
                    metadata, "account_holder_name", None
                ),
                "account_number": getattr(metadata, "account_number", None),
                "financial_institution": getattr(
                    metadata, "financial_institution", None
                ),
                "statement_period": getattr(
                    metadata, "statement_period", None
                ),
                "country": getattr(metadata, "country", None),
                "currency": getattr(metadata, "currency", None),
                "opening_balance": getattr(
                    metadata, "opening_balance", None
                ),
                "closing_balance": getattr(
                    metadata, "closing_balance", None
                ),
            }

        # Extract transactions
        transactions = getattr(result, "transactions", None)
        if transactions:
            parsed["transactions"] = [
                {
                    "date": getattr(t, "date", None),
                    "description": getattr(t, "description", None),
                    "amount": getattr(t, "amount", None),
                    "balance": getattr(t, "balance", None),
                    "category": getattr(t, "category", None),
                    "subcategory": getattr(t, "subcategory", None),
                }
                for t in transactions
            ]
            parsed["transaction_count"] = len(transactions)

        # Extract financial metrics
        metrics = getattr(result, "metrics", None)
        if metrics:
            parsed["financial_metrics"] = {
                "total_inflow": getattr(metrics, "total_inflow", None),
                "total_outflow": getattr(metrics, "total_outflow", None),
                "net_cash_flow": getattr(metrics, "net_cash_flow", None),
                "average_daily_balance": getattr(
                    metrics, "average_daily_balance", None
                ),
                "monthly_averages": getattr(
                    metrics, "monthly_averages", None
                ),
                "cash_buffer_days": getattr(
                    metrics, "cash_buffer_days", None
                ),
                "gambling_transaction_count": getattr(
                    metrics, "gambling_transaction_count", None
                ),
                "bounced_transaction_count": getattr(
                    metrics, "bounced_transaction_count", None
                ),
                "loan_transaction_count": getattr(
                    metrics, "loan_transaction_count", None
                ),
                "income_transaction_count": getattr(
                    metrics, "income_transaction_count", None
                ),
            }

        # Extract fraud detection signals
        fraud = getattr(result, "fraud_detection", None)
        if fraud:
            parsed["fraud_detection"] = {
                "risk_level": getattr(fraud, "risk_level", None),
                "authenticity_score": getattr(
                    fraud, "authenticity_score", None
                ),
                "tamper_count": getattr(fraud, "tamper_count", None),
                "signals": getattr(fraud, "signals", []),
            }

        return parsed

    @observe(name="document-agent-get-summary", as_type="tool")
    def get_bank_statement_summary(self, document_id: str) -> Dict[str, Any]:
        """
        Get the 48-metric financial summary for a bank statement.

        Only available for bank_statement document types.
        """
        if not self.kita_client:
            return {
                "status": "error",
                "error": "KITA client not initialized.",
            }

        try:
            summary = self.kita_client.get_summary(document_id)
            print(
                f"[DOCUMENT-AGENT] ✓ Bank statement summary retrieved for {document_id}"
            )
            return {
                "status": "completed",
                "document_id": document_id,
                "summary": summary,
            }
        except Exception as e:
            print(f"[DOCUMENT-AGENT] ✗ Error getting summary: {e}")
            return {"status": "error", "error": str(e)}

    def generate_risk_signals(
        self, doc_result: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Generate risk signals from a parsed KITA document result.

        These signals are designed to feed into the underwriting agent's
        risk assessment.

        Returns:
            risk_signals dict with score adjustments, flags, and extracted financials
        """
        signals = {
            "score_adjustments": [],
            "risk_flags": [],
            "verified_financials": {},
            "fraud_flags": [],
        }

        # Fraud detection signals
        fraud = doc_result.get("fraud_detection", {})
        if fraud:
            risk_level = fraud.get("risk_level", "unknown")
            authenticity = fraud.get("authenticity_score", 0)
            tamper_count = fraud.get("tamper_count", 0)

            if risk_level == "high":
                signals["score_adjustments"].append(
                    ("document_fraud_risk", -25)
                )
                signals["risk_flags"].append(
                    "High fraud risk detected in submitted documents"
                )
            elif risk_level == "medium":
                signals["score_adjustments"].append(
                    ("document_fraud_risk", -10)
                )
                signals["risk_flags"].append(
                    "Moderate fraud risk in submitted documents"
                )
            elif risk_level == "low":
                signals["score_adjustments"].append(
                    ("document_verified", +10)
                )

            if authenticity and authenticity < 0.5:
                signals["fraud_flags"].append(
                    f"Low document authenticity score: {authenticity:.2f}"
                )
            if tamper_count and tamper_count > 0:
                signals["fraud_flags"].append(
                    f"Document tampering detected: {tamper_count} signal(s)"
                )
                for signal in fraud.get("signals", []):
                    signals["fraud_flags"].append(f"Fraud signal: {signal}")

        # Financial metrics signals
        metrics = doc_result.get("financial_metrics", {})
        if metrics:
            total_inflow = metrics.get("total_inflow")
            total_outflow = metrics.get("total_outflow")
            net_cash_flow = metrics.get("net_cash_flow")
            avg_daily_balance = metrics.get("average_daily_balance")
            cash_buffer_days = metrics.get("cash_buffer_days")
            gambling_count = metrics.get("gambling_transaction_count", 0)
            bounced_count = metrics.get("bounced_transaction_count", 0)

            # Store verified financials
            if total_inflow is not None:
                signals["verified_financials"]["total_inflow"] = total_inflow
            if total_outflow is not None:
                signals["verified_financials"]["total_outflow"] = total_outflow
            if net_cash_flow is not None:
                signals["verified_financials"]["net_cash_flow"] = net_cash_flow
            if avg_daily_balance is not None:
                signals["verified_financials"][
                    "average_daily_balance"
                ] = avg_daily_balance

            # Cash buffer analysis
            if cash_buffer_days is not None:
                if cash_buffer_days >= 30:
                    signals["score_adjustments"].append(
                        ("strong_cash_buffer", +10)
                    )
                elif cash_buffer_days < 7:
                    signals["score_adjustments"].append(
                        ("weak_cash_buffer", -10)
                    )
                    signals["risk_flags"].append(
                        f"Low cash buffer: only {cash_buffer_days} days"
                    )

            # Red flag: gambling transactions
            if gambling_count and gambling_count > 0:
                signals["risk_flags"].append(
                    f"Gambling transactions detected: {gambling_count}"
                )
                signals["score_adjustments"].append(
                    ("gambling_activity", -15)
                )

            # Red flag: bounced transactions
            if bounced_count and bounced_count > 0:
                signals["risk_flags"].append(
                    f"Bounced transactions: {bounced_count}"
                )
                signals["score_adjustments"].append(
                    ("bounced_transactions", -10)
                )

            # Positive signal: positive net cash flow
            if net_cash_flow and net_cash_flow > 0:
                signals["score_adjustments"].append(
                    ("positive_cash_flow", +5)
                )

        return signals

    @observe(name="document-agent-process", as_type="tool")
    def process(self, state: BusinessPartnerState) -> Dict:
        """
        Main entry point for the Document Agent.

        Processes any pending documents in the state and generates risk signals.
        """
        pending_documents = state.get("pending_documents", [])
        document_results = state.get("document_results", [])
        document_risk_signals = state.get("document_risk_signals", {})

        if not pending_documents:
            print("[DOCUMENT-AGENT] No pending documents to process")
            return {
                "document_results": document_results,
                "document_risk_signals": document_risk_signals,
                "documents_processed": True,
                "next_agent": None,
            }

        # Enforce per-session document limit
        already_processed = len(document_results)
        remaining_quota = max(0, MAX_DOCUMENTS_PER_SESSION - already_processed)
        if remaining_quota == 0:
            print(f"[DOCUMENT-AGENT] ⚠️  Session document limit reached ({MAX_DOCUMENTS_PER_SESSION}). Skipping {len(pending_documents)} pending document(s).")
            return {
                "document_results": document_results,
                "document_risk_signals": document_risk_signals,
                "documents_processed": True,
                "pending_documents": [],
                "next_agent": None,
            }

        docs_to_process = pending_documents[:remaining_quota]
        if len(pending_documents) > remaining_quota:
            print(f"[DOCUMENT-AGENT] ⚠️  Trimming batch to {remaining_quota} document(s) (session limit: {MAX_DOCUMENTS_PER_SESSION})")

        print(
            f"[DOCUMENT-AGENT] Processing {len(docs_to_process)} document(s) ({already_processed} already processed, limit: {MAX_DOCUMENTS_PER_SESSION})..."
        )

        all_signals = {
            "score_adjustments": [],
            "risk_flags": [],
            "verified_financials": {},
            "fraud_flags": [],
        }

        for doc in docs_to_process:
            file_data = doc.get("file_data")
            filename = doc.get("filename", "unknown")
            document_type = doc.get("document_type", "generic")

            if isinstance(file_data, str):
                # Assume base64 encoded
                file_data = base64.b64decode(file_data)

            result = self.process_document(file_data, filename, document_type)
            document_results.append(result)

            # Generate risk signals from this document
            if result.get("status") == "completed":
                signals = self.generate_risk_signals(result)

                # Merge signals
                all_signals["score_adjustments"].extend(
                    signals["score_adjustments"]
                )
                all_signals["risk_flags"].extend(signals["risk_flags"])
                all_signals["fraud_flags"].extend(signals["fraud_flags"])
                all_signals["verified_financials"].update(
                    signals["verified_financials"]
                )

        # Log summary
        total_adjustments = sum(
            adj[1] for adj in all_signals["score_adjustments"]
        )
        print(f"[DOCUMENT-AGENT] ✓ Processing complete:")
        print(
            f"  Documents processed: {len(pending_documents)}"
        )
        print(
            f"  Risk score adjustment: {total_adjustments:+d}"
        )
        print(
            f"  Risk flags: {len(all_signals['risk_flags'])}"
        )
        print(
            f"  Fraud flags: {len(all_signals['fraud_flags'])}"
        )

        langfuse_context.update_current_observation(
            output={
                "documents_processed": len(pending_documents),
                "total_score_adjustment": total_adjustments,
                "risk_flag_count": len(all_signals["risk_flags"]),
                "fraud_flag_count": len(all_signals["fraud_flags"]),
            },
            tags=[
                f"docs-processed:{len(pending_documents)}",
                f"score-adj:{total_adjustments:+d}",
            ],
        )

        return {
            "document_results": document_results,
            "document_risk_signals": all_signals,
            "documents_processed": True,
            "pending_documents": [],  # Clear pending queue
            "next_agent": None,
        }


# Singleton instance
document_agent = None


def initialize_document_agent():
    global document_agent
    if document_agent is None:
        document_agent = DocumentAgent()
