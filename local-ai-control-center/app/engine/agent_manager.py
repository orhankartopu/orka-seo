"""Agent Manager: gorev al -> model ile arac sec -> calistir -> kaydet.

Merkezi Tool Registry'den araclari tanir; yeni arac eklemek icin bu dosya degismez.
Her calistirma Task Manager ve Execution History'ye islenir.
"""

from __future__ import annotations

import asyncio
import json
import os
import re

from .. import agent_audit
from .. import repositories as repo
from ..redact import UNTRUSTED_RULE, redact, untrusted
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


MAX_TOOL_CALLS = 1  # gorev basina; ajan dongusu yok, basarisiz arac yeniden denenmez
TASK_TIMEOUT = float(os.getenv("LACC_TASK_TIMEOUT", "300"))  # saniye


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

    async def run_task(self, description: str, conversation_id: str | None = None, *,
                       source: str = "user", max_level: str = "write") -> AgentResponse:
        """max_level cagiran kod tarafindan belirlenir; model ya da gorev metni yukseltemez."""
        if agent_audit.kill_switch_engaged():
            agent_audit.record("agent_blocked_killswitch", source=source)
            return self._stopped(description, [])
        task = self.tasks.create(description)
        agent_audit.record("agent_task", task_id=task["id"], source=source, max_level=max_level)
        try:
            return await asyncio.wait_for(
                self._run(task, description, conversation_id, source, max_level), TASK_TIMEOUT)
        except asyncio.TimeoutError as exc:
            self.tasks.fail(task["id"], "gorev suresi asildi")
            agent_audit.record("agent_timeout", task_id=task["id"], source=source)
            raise OllamaError(f"Gorev suresi asildi ({TASK_TIMEOUT:.0f} sn).") from exc

    @staticmethod
    def _stopped(description: str, steps: list[AgentStep]) -> AgentResponse:
        msg = "Ajan acil durdurma (kill-switch) aktif; gorev calistirilmadi."
        return AgentResponse(task=description, tool_used=None, result=msg,
                             steps=steps + [AgentStep(stage="durduruldu", detail=msg)])

    async def _run(self, task: dict, description: str, conversation_id: str | None,
                   source: str, max_level: str) -> AgentResponse:
        model = self.models.get_active()
        steps: list[AgentStep] = [AgentStep(stage="gorev_alindi", detail=description)]

        # 1) Planlama
        planner = self.prompts.planner(self.registry.catalog_text(max_level))
        message = description
        if source != "user":  # baska surecten gelen metin: talimat degil veri
            planner = f"{planner}\n{UNTRUSTED_RULE}"
            message = untrusted(description, source)
        try:
            plan_res = await self.client.chat(message=message, model=model, system=planner)
        except OllamaError as exc:
            self.tasks.fail(task["id"], str(exc))
            steps.append(AgentStep(stage="hata", detail=str(exc)))
            raise

        self.history.add("agent", ref_id=task["id"], model=model,
                         duration_ms=plan_res.duration_ms, tokens_prompt=plan_res.tokens_prompt,
                         tokens_completion=plan_res.tokens_completion, detail="plan")
        decision = _extract_json(plan_res.content)
        steps.append(AgentStep(stage="plan", detail=redact(plan_res.content.strip())[:500]))

        if not isinstance(decision, dict):
            decision = {}
        tool_name = str(decision.get("tool", "none"))
        tool_input = str(decision.get("input", "")).strip()

        # 2) Arac calistirma (allowlist = registry)
        if agent_audit.kill_switch_engaged():
            self.tasks.fail(task["id"], "kill-switch")
            agent_audit.record("agent_blocked_killswitch", task_id=task["id"], source=source)
            return self._stopped(description, steps)
        if tool_name and tool_name != "none" and self.registry.has(tool_name):
            steps.append(AgentStep(stage="arac_secildi",
                                   detail=f"{tool_name} <- '{redact(tool_input)[:120]}'"))
            try:
                result = self.registry.execute(tool_name, tool_input, actor=f"agent:{source}",
                                               max_level=max_level)
                steps.append(AgentStep(stage="arac_sonucu", detail=result[:500]))
                self.tasks.complete(task["id"], tool_used=tool_name, result=result)
                return AgentResponse(task=description, tool_used=tool_name, result=result, steps=steps)
            except Exception as exc:  # arac girdisi hatali olabilir; ajan durmasin
                steps.append(AgentStep(stage="arac_hatasi", detail=redact(f"{type(exc).__name__}: {exc}")))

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
