"""Перемешиваемая колода советов."""
import json
import random
from pathlib import Path
from .paths import DATA


class Tips:
    """При сбое JSON использовать локальный резерв."""
    def __init__(self, path: Path = DATA / "privacy_tips.json") -> None:
        self.fallback = False
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(rows, list) or not all(isinstance(s, str) and 0 < len(s.strip()) <= 145 for s in rows):
                raise ValueError
            self.rows = list(dict.fromkeys(s.strip() for s in rows))
            if len(self.rows) < 20:
                raise ValueError
        except (ValueError, OSError):
            self.rows = ["Проверьте метаданные фото.", "Разделяйте профили браузера.", "Используйте уникальные пароли."]
            self.fallback = True
        self.deck: list[str] = []
        self.last = ""

    def next(self) -> str:
        """Исключает повторы и на стыке циклов."""
        if not self.deck:
            self.deck = self.rows.copy()
            random.shuffle(self.deck)
            if self.deck[-1] == self.last:
                self.deck.reverse()
        self.last = self.deck.pop()
        return self.last
