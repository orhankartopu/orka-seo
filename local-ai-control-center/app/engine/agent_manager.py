"""Agent Manager: gorev al -> model ile arac sec -> calistir -> kaydet.

Merkezi Tool Registry'den araclari tanir; yeni arac eklemek icin bu dosya degismez.
Her calistirma Task Manager ve Execution History'ye islenir.
"""

from __future__ import annotations

import json
import re

from .. import repositories as repo
from ..ollama_client import OllamaClient, OllamaError
from ..schemas import AgentResponse, AgentStep
from ..tools import registry as tool_registry
from .memory_manager import MemoryManager
from .model_manager import ModelManager
from .prompt_manager import PromptManager
from .task_manager import TaskManager


def _extract_json(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


class AgentManager:
    def __init__(self, client: OllamaClient, models: ModelManager,
                 prompts: PromptManager, memory: MemoryManager, tasks: TaskManager) -> None:
        self.client = client
        self.models = models
        self.prompts = prompts
        self.memory = memory
        self.tasks = tasks
        self.registry = tool_registry
        self.history = repo.history

    async def run_task(self, description: str, conversation_id: str | None = None) -> AgentResponse:
        model = self.models.get_active()
        task = self.tasks.create(description)
        steps: list[AgentStep] = [AgentStep(stage="gorev_alindi", detail=description)]

        # 1) Planlama
        planner = self.prompts.planner(self.registry.catalog_text())
        try:
            plan_res = await self.client.chat(message=description, model=model, system=planner)
        except OllamaError as exc:
            self.tasks.fail(task["id"], str(exc))
            steps.append(AgentStep(stage="hata", detail=str(exc)))
            raise

        self.history.add("agent", ref_id=task["id"], model=model,
                         duration_ms=plan_res.duration_ms, tokens_prompt=plan_res.tokens_prompt,
                         tokens_completion=plan_res.tokens_completion, detail="plan")
        decision = _extract_json(plan_res.content)
        steps.append(AgentStep(stage="plan", detail=plan_res.content.strip()[:500]))

        tool_name = (decision or {}).get("tool", "none")
        tool_input = str((decision or {}).get("input", "")).strip()

        # 2) Arac calistirma (allowlist = registry)
        if tool_name and tool_name != "none" and self.registry.has(tool_name):
            tool = self.registry.get(tool_name)
            steps.append(AgentStep(stage="arac_secildi", detail=f"{tool_name} <- '{tool_input[:120]}'"))
            try:
                result = tool.run(tool_input)
                steps.append(AgentStep(stage="arac_sonucu", detail=result[:500]))
                self.tasks.complete(task["id"], tool_used=tool_name, result=result)
                return AgentResponse(task=description, tool_used=tool_name, result=result, steps=steps)
            except Exception as exc:  # arac girdisi hatali olabilir; ajan durmasin
                steps.append(AgentStep(stage="arac_hatasi", detail=f"{type(exc).__name__}: {exc}"))

        # 3) Uygun arac yok -> dogrudan yanit (konusma baglami ile)
        steps.append(AgentStep(stage="dogrudan_yanit", detail="uygun arac yok, model yanitliyor"))
        try:
            messages = self.memory.build_messages(conversation_id, description,
                                                  system=self.prompts.get("chat_system"))
            res = await self.client.chat_messages(messages, model=model)
        except OllamaError as exc:
            self.tasks.fail(task["id"], str(exc))
            steps.append(AgentStep(stage="hata", detail=str(exc)))
            raise

        self.history.add("agent", ref_id=task["id"], model=model, duration_ms=res.duration_ms,
                         tokens_prompt=res.tokens_prompt, tokens_completion=res.tokens_completion,
                         detail="dogrudan_yanit")
        self.tasks.complete(task["id"], tool_used=None, result=res.content)
        return AgentResponse(task=description, tool_used=None, result=res.content, steps=steps)
