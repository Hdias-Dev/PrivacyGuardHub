"""Переиспользуемые элементы главного окна."""
from __future__ import annotations
from typing import Any, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
from tkinter import ttk, messagebox
from time import monotonic
from .motion import Wheel
import customtkinter as c
from .theme import PANEL, RISK, TEXT, SOFT, EDGE, ACCENT


def row(parent: Any) -> c.CTkFrame:
    """Горизонтальная строка действий."""
    r = c.CTkFrame(parent, fg_color="transparent")
    r.pack(fill="x", pady=5)
    return r


def label(parent: Any, text: str="", size: int=14, color: str | tuple[str, str]=TEXT, **kwargs: Any) -> c.CTkLabel:
    """Текстовый блок."""
    w = c.CTkLabel(parent, text=text, text_color=color, font=c.CTkFont(size=size, weight="bold" if size>=16 else "normal"),
                   anchor="w", justify="left", **kwargs)
    w.pack(fill="x", pady=2)
    return w


def button(parent: Any, text: str, cmd: Callable[[], Any], primary: bool=False, **kwargs: Any) -> c.CTkButton:
    """Компактное действие."""
    b = c.CTkButton(parent, text=text, command=cmd, width=kwargs.pop("width", 74), height=34,
                    fg_color="#107664" if primary else EDGE, text_color="white" if primary else TEXT,
                    hover_color="#285751", **kwargs)
    b.pack(side="left", padx=3, pady=3)
    return b


def entry(parent: Any, hint: str="", value: Any="", secret: bool=False, width: int=190) -> c.CTkEntry:
    """Поле с необязательной маской."""
    w = c.CTkEntry(parent, width=width, placeholder_text=hint, show="•" if secret else "", height=34)
    if value:
        w.insert(0, str(value))
    w.pack(side="left", fill="x", expand=True, padx=4)
    return w


def menu(parent: Any, values: list[str], callback: Callable[..., Any] | None=None, width: int=165) -> c.CTkOptionMenu:
    """Выпадающее меню."""
    w = c.CTkOptionMenu(parent, values=values, command=callback, width=width, dynamic_resizing=False)
    w.pack(side="left", padx=4)
    return w


class AnimatedSwitch(c.CTkSwitch):
    """Логическое состояние меняется сразу, ручка плавно догоняет его."""
    _slide_job = None

    def set(self, state: bool, from_variable_callback: bool = False) -> None:
        old = getattr(self,"_shown_pos",float(self.get()))
        if self._slide_job:
            self.after_cancel(self._slide_job)
            self._slide_job = None
        super().set(bool(state), from_variable_callback)
        self._shown_pos = float(state)
        cfg = getattr(self.winfo_toplevel(), "cfg", None)
        if old == float(state) or not self.winfo_ismapped() or not getattr(cfg, "animations", False):
            return
        start = monotonic()
        scale = self._apply_widget_scaling
        def step() -> None:
            t = min(1., (monotonic()-start)/.17)
            if t >= 1:
                self._slide_job = None
                self._shown_pos = float(state)
                self._draw()
                return
            pos = old + (float(state)-old)*(1-(1-t)**3)
            self._shown_pos = pos
            self._draw_engine.draw_rounded_slider_with_border_and_button(
                scale(self._switch_width), scale(self._switch_height), scale(self._corner_radius),
                scale(self._border_width), scale(self._button_length), scale(self._corner_radius), pos, "w")
            for tag, color in (("slider_parts",self._button_color),("progress_parts",self._progress_color)):
                shade = self._apply_appearance_mode(color)
                self._canvas.itemconfig(tag,fill=shade,outline=shade)
            self._slide_job = self.after(16,step)
        step()


def check(parent: Any, text: str, selected: bool=False, command: Callable[[], None] | None=None) -> AnimatedSwitch:
    """Переключатель с анимацией."""
    w = AnimatedSwitch(parent, text=text, command=command)
    w.pack(side="left", padx=7, pady=5)
    if selected:
        w.select()
    return w


def show(box: c.CTkTextbox, text: str) -> None:
    """Обновить read-only вывод."""
    box.configure(state="normal")
    box.delete("1.0", "end")
    box.insert("1.0", text)
    box.configure(state="disabled")


def output(parent: Any, height: int=160, expand: bool=True) -> c.CTkTextbox:
    """Текстовая область с прокруткой."""
    box = c.CTkTextbox(parent, height=height, wrap="word", fg_color=PANEL, font=c.CTkFont(size=14))
    box.pack(fill="both", expand=expand, pady=6)
    box.wheel = Wheel(box._textbox)
    box.configure(state="disabled")
    return box


def confirm(text: str) -> bool:
    """Явное модальное подтверждение действия."""
    return messagebox.askyesno("PrivacyGuard Hub", text, default="no")


class MetricCard(c.CTkFrame):
    """Один показатель обзора."""
    def __init__(self, parent: Any, title: str, index: int) -> None:
        super().__init__(parent, fg_color=PANEL, corner_radius=14)
        self.grid(row=0, column=index, padx=5, sticky="ew")
        self.value = c.CTkLabel(self, text="—", font=c.CTkFont(size=25, weight="bold"), text_color=ACCENT)
        self.value.pack(anchor="w", padx=16, pady=(18, 0))
        c.CTkLabel(self, text=title, text_color=SOFT).pack(anchor="w", padx=16, pady=(0, 15))


class ToastBanner(c.CTkLabel):
    """Временные сообщения с отменой предыдущего таймера."""
    timer = None

    def notify(self, text: str, error: bool=False) -> None:
        """Показать временное уведомление."""
        if self.timer:
            self.after_cancel(self.timer)
        self.configure(text=text, text_color="white", fg_color="#9F2D48" if error else "#087663")
        self.timer = self.after(8500, lambda: self.configure(text="", fg_color="transparent"))


class SeverityBadge(c.CTkLabel):
    """Цветная метка риска."""
    def __init__(self, parent: Any, severity: str) -> None:
        super().__init__(parent, text=severity, width=85, corner_radius=7, text_color="white", fg_color=RISK[severity])
        self.pack(side="left", padx=8)


class SearchBar(c.CTkEntry):
    """Отложенный поиск."""
    timer = None

    def __init__(self, parent: Any, callback: Callable[[], None]) -> None:
        super().__init__(parent, placeholder_text="Поиск…", height=34)
        self.pack(side="left", fill="x", expand=True, padx=4)
        def schedule(event: Any) -> None:
            if self.timer:
                self.after_cancel(self.timer)
            self.timer = self.after(200, callback)
        self.bind("<KeyRelease>", schedule)


class Table(c.CTkFrame):
    """Таблица с пакетным наполнением, поиском, сортировкой и копированием."""
    def __init__(self, parent: Any, columns: tuple[str, ...], risks: bool=False) -> None:
        super().__init__(parent, fg_color=PANEL)
        self.pack(fill="both", expand=True)
        self.rows, self.generation, self.desc = [], 0, False
        bar = row(self)
        self.search = SearchBar(bar, self.refresh)
        self.only = check(bar, "Только рискованные", command=self.refresh) if risks else None
        button(bar, "Копировать", self.copy)
        self.tree = ttk.Treeview(self, columns=columns, show="headings", height=7)
        for i, name in enumerate(columns):
            self.tree.heading(name, text=name, command=lambda n=i: self.sort(n))
            self.tree.column(name, width=70 if name in ("PID", "Порт", "Тип", "Риск") else 140, minwidth=45)
        for name, color in RISK.items():
            self.tree.tag_configure(name, foreground=color)
        scroll = ttk.Scrollbar(self, command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="both", expand=True)
        self.wheel = Wheel(self.tree)
        self.tree.bind("<Control-c>", lambda e: self.copy())

    def copy(self) -> None:
        """Скопировать выделенную строку по явному действию."""
        for item in self.tree.selection()[:1]:
            self.clipboard_clear()
            self.clipboard_append("\t".join(map(str, self.tree.item(item, "values"))))

    def sort(self, n: int) -> None:
        """Отсортировать по выбранной колонке."""
        def key(item: tuple[Any, ...]) -> tuple[int, int | str]:
            s = str(item[n])
            return (0, int(s)) if s.isdigit() else (1, s.casefold())
        self.rows.sort(key=key, reverse=self.desc)
        self.desc = not self.desc
        self.refresh()

    def update_rows(self, rows: list[tuple[Any, ...]]) -> None:
        """Заменить источник данных и обновить фильтр."""
        self.rows = list(rows)
        self.refresh()

    def refresh(self) -> None:
        """Синхронизировать отображение с текущим состоянием."""
        self.generation += 1
        gen = self.generation
        self.wheel.reset()
        self.tree.delete(*self.tree.get_children())
        q = self.search.get().casefold()
        risky = self.only and self.only.get()
        rows = [r for r in self.rows if q in str(r).casefold() and (not risky or r[-1] in ("Critical", "Warning"))]
        def batch(i: int) -> None:
            if gen != self.generation:
                return
            for values in rows[i:i+150]:
                self.tree.insert("", "end", values=values, tags=(values[-1],))
            if i+150 < len(rows):
                self.after(8, batch, i+150)
        batch(0)


class RouteMenu:
    """Разовый выбор без изменения постоянной матрицы."""
    def __init__(self, parent: Any, app: App) -> None:
        self.app = app
        self.previous: str | None = None
        c.CTkLabel(parent, text="Туннель для этой проверки").pack(side="left")
        self.widget = menu(parent, ["Как в настройках", "Direct"], width=180)
        app.menus.append(self)
        self.refresh(app.profiles)

    def refresh(self, profiles: dict[str, str]) -> None:
        """Синхронизировать отображение с текущим состоянием."""
        self.lookup = {"Как в настройках": "", "Direct": "direct", **{v: k for k, v in profiles.items()}}
        old = self.widget.get()
        active = self.app.guard.hub_proxy
        self.widget.configure(values=list(self.lookup),state="disabled" if active else "normal")
        if active:
            if self.previous is None:
                self.previous = old
            self.widget.set(profiles.get(active,"Заблокировано"))
        else:
            self.widget.set(self.previous or old)
            self.previous = None

    def get(self) -> str:
        """Вернуть ID маршрута либо пустую строку для наследования."""
        return self.lookup.get(self.widget.get(), "missing")


class AnimatedSlider(c.CTkSlider):
    """Фиксировать выбранное значение сразу, интерполировать только отрисовку."""
    _motion: str | None = None
    _shown: float | None = None

    def _update_value(self, value: float) -> None:
        clamped = max(0.,min(1.,value))
        if self._round_to_step_size(self._from_ + clamped*(self._to-self._from_)) == self.get():
            return
        initial = self._value if self._shown is None else self._shown
        if self._motion:
            self.after_cancel(self._motion)
            self._motion = None
        super()._update_value(value)
        target = self._value
        self._shown = None
        cfg = getattr(self.winfo_toplevel(), "cfg", None)
        if not getattr(cfg,"animations",False) or initial == target:
            return
        start = monotonic()

        def move() -> None:
            t = min(1., (monotonic()-start)/.135)
            self._shown = target+(initial-target)*(1-t)**3
            self._value = self._shown
            try:
                self._draw()
            finally:
                self._value = target
            if t < 1:
                self._motion = self.after(16,move)
            else:
                self._motion = self._shown = None

        move()


def telegram_icon() -> c.CTkImage:
    """Нарисовать бумажный самолётик с запасом разрешения для экранов HiDPI."""
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (128, 128))
    draw = ImageDraw.Draw(image)
    draw.ellipse((2, 2, 125, 125), fill="#27A7E7")
    draw.polygon([(24, 61), (99, 32), (101, 34), (87, 100), (83, 101),
                  (56, 76), (52, 94), (44, 69), (24, 63)], fill="white")
    draw.polygon([(44, 69), (88, 43), (56, 76), (52, 94)], fill="#B5E4FA")
    draw.polygon([(52, 94), (56, 76), (66, 84)], fill="#8CCBEC")
    return c.CTkImage(light_image=image, size=(26, 26))


class ChannelLink(c.CTkFrame):
    """Показывать подсказку в свободной части строки без сдвига меню."""
    def __init__(self, parent: Any, command: Callable[[], None]) -> None:
        super().__init__(parent, fg_color="transparent")
        self.icon = c.CTkButton(self, text="", image=telegram_icon(), command=command,
                                width=34, height=34, corner_radius=4, border_spacing=0,
                                fg_color="transparent", hover_color=EDGE)
        self.icon.pack(side="left")
        self.hint = c.CTkLabel(self, text="", anchor="w", text_color=TEXT)
        self.hint.pack(side="left", padx=8)
        self.icon.bind("<Enter>", lambda event: self.hint.configure(text="канал проекта"))
        self.icon.bind("<Leave>", lambda event: self.hint.configure(text=""))
