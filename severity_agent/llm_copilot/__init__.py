"""Optional language-model layer, off without a key and barred from treatment.

It explains flags and limits. It gives no dose, drug choice, diagnosis or
treatment-effect estimate, and the output filter withholds a response that
tries. Identifier scrubbing reduces exposure; it is not a privacy guarantee.
"""

from severity_agent.llm_copilot.config import (
    LLMCopilotConfig,
    OpenAIConfig,
    AzureOpenAIConfig,
    GeminiConfig,
    OllamaConfig,
    get_copilot_config,
    mask_key
)
from severity_agent.llm_copilot.safety import (
    PHIScrubber,
    stamp_advisory,
    ADVISORY_WATERMARK
)
from severity_agent.llm_copilot.audit import CopilotAuditLogger
from severity_agent.llm_copilot.client import (
    BaseLLMClient,
    OpenAIClient,
    AzureOpenAIClient,
    GeminiClient,
    OllamaClient,
    AutoClient,
    LLMClient,
    AUTO_FALLBACK_MARKER
)
from severity_agent.llm_copilot.reviewer import ClinicalReviewer
from severity_agent.llm_copilot.chat import BedsideClinicalChat
from severity_agent.llm_copilot.sbar import SBARGenerator
from severity_agent.llm_copilot.what_if import WhatIfSimulator

__all__ = [
    # Config
    "LLMCopilotConfig",
    "OpenAIConfig",
    "AzureOpenAIConfig",
    "GeminiConfig",
    "OllamaConfig",
    "get_copilot_config",
    "mask_key",
    # Safety & Audit
    "PHIScrubber",
    "stamp_advisory",
    "ADVISORY_WATERMARK",
    "CopilotAuditLogger",
    # Clients
    "BaseLLMClient",
    "OpenAIClient",
    "AzureOpenAIClient",
    "GeminiClient",
    "OllamaClient",
    "AutoClient",
    "LLMClient",
    "AUTO_FALLBACK_MARKER",
    # Clinical Tools
    "ClinicalReviewer",
    "BedsideClinicalChat",
    "SBARGenerator",
    "WhatIfSimulator",
]
