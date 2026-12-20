"""Генератор тестовых данных без связи с внешними сервисами."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING
import customtkinter as c

from core.personas import COUNTRIES, generate
from gui.motion import SmoothFrame
from gui.theme import ACCENT, PANEL, SOFT
from gui.widgets import button, entry, label, menu, row
if TYPE_CHECKING:
    from gui.app import App


class Personas(SmoothFrame):
    """Карточка вымышленного профиля."""
    def __init__(self,parent: Any,app: App) -> None:
        super().__init__(parent,fg_color="transparent")
        self.app = app
        label(self,"Генератор тестовых данных",20)
        label(self,"Выберите страну и при желании задайте возраст. Все данные создаются на устройстве.",14,SOFT)
        controls = row(self)
        self.country = menu(controls,list(COUNTRIES),lambda _:self.create(),220)
        self.age = entry(controls,"Возраст 18–100 · пусто для случайного")
        button(controls,"Сгенерировать",self.create,True)
        card = c.CTkFrame(self,fg_color=PANEL,corner_radius=16)
        card.pack(fill="x",pady=16)
        box = c.CTkFrame(card,fg_color="transparent")
        box.pack(fill="x",padx=24,pady=20)
        label(box,"ВЫМЫШЛЕННЫЙ ПРОФИЛЬ",12,ACCENT)
        self.name = label(box,"",26)
        self.fields = []
        for title in ("Дата рождения","Место рождения","Полных лет"):
            bar = row(box)
            c.CTkLabel(bar,text=title,text_color=SOFT,width=180,anchor="w").pack(side="left")
            self.fields.append(label(bar,"",17))
        button(row(box),"Скопировать профиль",self.copy)
        label(self,"Совпадения с реальными людьми случайны. История не сохраняется. Копирование передаёт данные системному буферу обмена.",14,SOFT,wraplength=790)
        self.create()

    def create(self) -> None:
        """Обновить все строки одновременно."""
        raw = self.age.get().strip()
        try:
            self.data = generate(self.country.get(),None if not raw else
                                 int(raw) if raw.isdecimal() and len(raw)<=3 else -1)
        except ValueError as exc:
            self.app.toast.notify(str(exc),True)
            return
        data = self.data
        self.name.configure(text=data.name)
        for field,value in zip(self.fields,(data.birthday.strftime("%d.%m.%Y"),
                                           data.city+", "+data.country,str(data.age))):
            field.configure(text=value)

    def copy(self) -> None:
        """Копировать только по явной команде."""
        self.app.clipboard_clear()
        self.app.clipboard_append(self.data.summary())
        self.app.toast.notify("Профиль скопирован")
