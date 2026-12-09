"""大模型接入与推理加速。全部只用标准库。"""
from .accelerate import AcceleratedModel, deterministic_only
from .batching import MicroBatcher
from .cache import ResponseCache, SingleFlight, request_key
from .client import ChatModel, ModelError, OpenAICompatibleModel, Overloaded
from .hedge import Hedger
from .limiter import AdaptiveLimiter
from .mock import FakeModel, rule_answerer
from .policy import LLMPolicy, extract_json

__all__ = [
    "AcceleratedModel", "AdaptiveLimiter", "ChatModel", "FakeModel", "Hedger", "LLMPolicy", "MicroBatcher",
    "ModelError", "OpenAICompatibleModel", "Overloaded", "ResponseCache", "SingleFlight",
    "deterministic_only", "extract_json", "request_key", "rule_answerer",
]
