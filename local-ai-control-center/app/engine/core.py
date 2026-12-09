"""Engine cekirdegi: tum yoneticileri tek yerde kurar ve paylasir."""

from __future__ import annotations

from ..ollama_client import OllamaClient
from ..tools import registry as tool_registry
from .agent_manager import AgentManager
from .memory_manager import MemoryManager
from .model_manager import ModelManager
from .prompt_manager import PromptManager
from .task_manager import TaskManager


class Engine:
    def __init__(self) -> None:
        self.client = OllamaClient()
        self.models = ModelManager(self.client)
        self.prompts = PromptManager()
        self.memory = MemoryManager()
        self.tasks = TaskManager()
        self.tools = tool_registry
        self.agent = AgentManager(self.client, self.models, self.prompts, self.memory, self.tasks)


engine = Engine()
