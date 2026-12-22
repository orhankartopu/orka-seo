"""Memory Manager: oturum/kalici hafiza ve baglam olusturma.

- Konusma gecmisi: messages repository.
- Kalici hafiza: kullanicinin belirledigi anahtar/deger (scope='persistent').
- Oturum hafizasi: konusmaya bagli notlar (scope='session').
Baglam, modele gonderilecek mesaj listesini kurar: kalici hafiza + son mesajlar.
"""

from __future__ import annotations

from .. import repositories as repo
from ..redact import UNTRUSTED_RULE, untrusted

HISTORY_LIMIT = 12  # baglama katilacak son mesaj sayisi


class MemoryManager:
    def __init__(self) -> None:
        self.conversations = repo.conversations
        self.messages = repo.messages
        self.memory = repo.memory

    # --- kalici / oturum hafiza ---
    def remember(self, key: str, value: str) -> dict:
        return self.memory.set(key, value, scope="persistent")

    def forget(self, key: str) -> bool:
        return self.memory.delete(key, scope="persistent")

    def persistent(self) -> list[dict]:
        return self.memory.list(scope="persistent")

    def set_session(self, conversation_id: str, key: str, value: str) -> dict:
        return self.memory.set(key, value, scope="session", conversation_id=conversation_id)

    # --- baglam ---
    def build_messages(self, conversation_id: str | None, user_message: str,
                       system: str | None = None) -> list[dict]:
        messages: list[dict] = []

        persistent = self.persistent()
        sys_parts = [system] if system else []
        if persistent:
            facts = "; ".join(f"{m['key']}={m['value']}" for m in persistent)
            sys_parts.append(f"{UNTRUSTED_RULE}\nKullanici hakkinda kalici bilgiler:\n"
                             f"{untrusted(facts, 'hafiza')}")
        if sys_parts:
            messages.append({"role": "system", "content": "\n".join(sys_parts)})

        if conversation_id:
            for m in self.messages.list(conversation_id, limit=HISTORY_LIMIT):
                messages.append({"role": m["role"], "content": m["content"]})

        messages.append({"role": "user", "content": user_message})
        return messages
