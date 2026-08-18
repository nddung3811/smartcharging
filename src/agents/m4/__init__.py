"""M4.1 Agent Foundation plus the M4.2 grounded recommendation surface.

No vendor adapter is imported here, so this package stays provider-agnostic and needs no
SDK, API key or network at import time.
"""

from src.agents.m4.authoritative_state import (
    AgentStateError,
    AuthoritativeNetworkState,
    AuthoritativeNetworkStateProvider,
)
from src.agents.m4.contracts import (
    ActionProposal,
    AgentWorkingState,
    EvidenceKind,
    GroundedMessage,
    NetworkRecommendationEventPayload,
    OperationsEvent,
    RuntimeTransitionEventPayload,
)
from src.agents.m4.grounding import (
    REQUEST_ID_MAX_LENGTH,
    AgentGroundingError,
    ClarificationRequest,
    GroundedIntent,
    GroundingOutcome,
    GroundingProposal,
    IntentKind,
    ProposedConstraint,
    ProposedStationMention,
    StationHardness,
    adjudicate_station_hardness,
    ground_intent,
    is_safe_request_id,
    validate_request_id,
)
from src.agents.m4.notifications import (
    ConsoleNotificationAdapter,
    InMemoryNotificationAdapter,
    NotificationDispatcher,
    NotificationPolicy,
)
from src.agents.m4.policy import ToolPolicy
from src.agents.m4.provider import (
    GroundingProvider,
    GroundingRequest,
    ScriptedGroundingLLM,
    ScriptedLLM,
)
from src.agents.m4.recommendation import (
    READ_STATE_TOOL,
    RECOMMEND_TOOL,
    AgentSettingsError,
    RecommendationSettings,
    RecommendationToolResult,
    RecommendationToolset,
    ResultCoherenceError,
)
from src.agents.m4.recommendation_flow import (
    AgentWorkflowError,
    RecommendationAgent,
    RecommendationOutcomeKind,
    RecommendationStage,
    RecommendationTurnInput,
    RecommendationTurnResult,
)
from src.agents.m4.reply_notes import (
    REPLY_NOTE_TEXTS,
    ReplyNote,
    ReplyNoteError,
    reply_note_text,
)
from src.agents.m4.verdict import (
    AgentVerdictError,
    GroundedAgentReply,
    NetworkVerdict,
    build_grounded_reply,
    derive_verdict,
)

__all__ = [
    "READ_STATE_TOOL",
    "RECOMMEND_TOOL",
    "REPLY_NOTE_TEXTS",
    "REQUEST_ID_MAX_LENGTH",
    "ActionProposal",
    "AgentGroundingError",
    "AgentSettingsError",
    "AgentStateError",
    "AgentVerdictError",
    "AgentWorkflowError",
    "AgentWorkingState",
    "AuthoritativeNetworkState",
    "AuthoritativeNetworkStateProvider",
    "ClarificationRequest",
    "ConsoleNotificationAdapter",
    "EvidenceKind",
    "GroundedAgentReply",
    "GroundedIntent",
    "GroundedMessage",
    "GroundingOutcome",
    "GroundingProposal",
    "GroundingProvider",
    "GroundingRequest",
    "InMemoryNotificationAdapter",
    "IntentKind",
    "NetworkRecommendationEventPayload",
    "NetworkVerdict",
    "NotificationDispatcher",
    "NotificationPolicy",
    "OperationsEvent",
    "ProposedConstraint",
    "ProposedStationMention",
    "RecommendationAgent",
    "RecommendationOutcomeKind",
    "RecommendationSettings",
    "RecommendationStage",
    "RecommendationToolResult",
    "RecommendationToolset",
    "RecommendationTurnResult",
    "RecommendationTurnInput",
    "ResultCoherenceError",
    "ReplyNote",
    "ReplyNoteError",
    "RuntimeTransitionEventPayload",
    "ScriptedGroundingLLM",
    "ScriptedLLM",
    "StationHardness",
    "ToolPolicy",
    "adjudicate_station_hardness",
    "build_grounded_reply",
    "derive_verdict",
    "ground_intent",
    "is_safe_request_id",
    "reply_note_text",
    "validate_request_id",
]
