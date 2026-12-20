"""Сравнение локальных снимков автозагрузки между проверками и сеансами."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from threading import RLock

from .paths import STATE, atomic
from .startup_sources import Entry, Inventory, inventory
from .task_runner import UserError, checkpoint


@dataclass(frozen=True)
class Change:
    """Историческая запись с моментом обнаружения, не запуска."""
    at: str
    event: str
    item: Entry
    previous: str = ""


@dataclass
class Snapshot:
    """Доступные записи и ограниченная история изменений."""
    at: str
    entries: list[Entry]
    history: list[Change]
    alerts: list[Change]
    failures: list[str]
    trusted: dict[str, str]
    first: bool


class StartupMonitor:
    """Снимки и ручные исключения привязаны к определённой регистрации."""
    def __init__(self, path: Path = STATE/"startup.json") -> None:
        self.path = path
        self.lock = RLock()

    def _read(self) -> dict:
        if not self.path.exists():
            return {"version":1,"checked":[],"entries":{},"trusted":{},"history":[]}
        try:
            state = json.loads(self.path.read_bytes())
            if (state["version"]!=1 or not isinstance(state["trusted"],dict)
                    or not isinstance(state["checked"],list) or not isinstance(state["history"],list)
                    or not isinstance(state["entries"],dict)):
                raise ValueError
            for key, fields in state["entries"].items():
                if Entry(**fields).key != key:
                    raise ValueError
            for event in state["history"]:
                Change(**{**event,"item":Entry(**event["item"])})
            return state
        except (ValueError,TypeError,KeyError,AttributeError):
            raise UserError("Повреждён startup.json. Снимок сохранён без изменений") from None

    def _save(self, state: dict) -> None:
        checkpoint()
        atomic(self.path,json.dumps(state,ensure_ascii=False,separators=(",",":")).encode())

    def clear_trusted(self) -> None:
        """Сбросить в том числе исключения удалённых регистраций."""
        with self.lock:
            state = self._read()
            state["trusted"] = {}
            self._save(state)

    def trust(self, item: Entry, enabled: bool) -> None:
        """Подтвердить только показанную версию записи или отозвать разрешение."""
        with self.lock:
            state = self._read()
            if state["entries"].get(item.key,{}).get("fingerprint")!=item.fingerprint:
                raise UserError("Запись изменилась. Выполните проверку повторно")
            if enabled:
                state["trusted"][item.key] = item.fingerprint
            else:
                state["trusted"].pop(item.key,None)
            self._save(state)

    def scan(self, builtins: bool = True, data: Inventory | None = None) -> Snapshot:
        """Не объявлять исчезнувшими записи из временно недоступных источников."""
        with self.lock:
            state = self._read()
            inv = data if data is not None else inventory()
            at = datetime.now().astimezone().isoformat(timespec="seconds")
            checked = set(state["checked"])
            old = {key:Entry(**v) for key,v in state["entries"].items()}
            seen = checked.union(v.source for v in old.values())
            history = [Change(**{**raw,"item":Entry(**raw["item"])}) for raw in state["history"]]
            trusted = state["trusted"]
            alerts, events = [], []
            combined = old.copy()
            for key,row in inv.rows.items():
                previous = old.get(key)
                combined[key] = row
                if previous and previous.fingerprint==row.fingerprint and previous.target==row.target:
                    continue
                if previous or trusted.get(key)!=row.fingerprint:
                    trusted.pop(key,None)
                if row.source not in seen and not previous:
                    continue
                event = Change(at,"Изменено" if previous else "Добавлено",row,previous.target if previous else "")
                events.append(event)
                if previous or (not (builtins and row.known) and trusted.get(key)!=row.fingerprint):
                    alerts.append(event)
            for key,entry in old.items():
                if key not in inv.rows and entry.source in inv.checked:
                    combined.pop(key,None)
                    events.append(Change(at,"Удалено",entry))
            history = (events+history)[:200]
            updated = {"version":1,"checked":sorted(checked.union(inv.checked)),
                       "entries":{key:asdict(v) for key,v in combined.items()},
                       "trusted":trusted,"history":[asdict(event) for event in history]}
            if updated!=state or not self.path.exists():
                self._save(updated)
            return Snapshot(at,list(inv.rows.values()),history,alerts,inv.failures,dict(trusted),not checked)
