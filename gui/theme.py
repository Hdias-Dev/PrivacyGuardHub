"""Цвета и стиль системной таблицы."""
import sys
from tkinter import ttk

BG = ("#EFF4FA", "#08090B")
PANEL = ("#FFFFFF", "#121316")
EDGE = ("#D2DEED", "#24262B")
TEXT = ("#102440", "#F3F4F6")
SOFT = ("#46607D", "#A3A6B0")
ACCENT = ("#087262", "#5EEAD4")
RISK = {"Critical": "#DC425C", "Warning": "#CD8126", "Info": "#379FCF", "OK": "#18A285"}


def style() -> None:
    """Обновить все экземпляры ttk.Treeview."""
    s = ttk.Style()
    s.theme_use("clam")
    s.configure("Treeview", background=PANEL[1], fieldbackground=PANEL[1],
                foreground=TEXT[1], rowheight=32, borderwidth=0)
    s.configure("Treeview.Heading", background=EDGE[1], foreground=TEXT[1], relief="flat", padding=8)
    s.map("Treeview", background=[("selected", "#19554E")], foreground=[("selected", "white")])
    s.map("Treeview.Heading", background=[("active", "#19554E")])


def palette() -> None:
    """Единые нейтральные поверхности и мятный акцент для штатных виджетов."""
    from customtkinter import ThemeManager
    if sys.platform.startswith(("win","linux")):
        # Контуры не зависят от загрузки и округления глифов специального шрифта.
        from customtkinter.windows.widgets.core_rendering import DrawEngine
        DrawEngine.preferred_drawing_method = "polygon_shapes"
    colors = ThemeManager.theme
    colors["CTkFrame"].update(fg_color=PANEL, top_fg_color=("#F5F7FA","#191B1E"),border_color=EDGE)
    colors["CTkEntry"].update(fg_color=BG,border_width=1,border_color=EDGE,corner_radius=9)
    colors["CTkSwitch"].update(progress_color="#159E89",fg_color=("#B7C2C9","#393D42"),button_color="#F3FFFC")
    colors["CTkButton"].update(fg_color="#107664",hover_color="#155C52",corner_radius=9)
    colors["CTkOptionMenu"].update(fg_color=EDGE,button_color=EDGE,button_hover_color=("#B0DAD2","#245149"),text_color=TEXT)
    colors["CTkSegmentedButton"].update(fg_color=EDGE,unselected_color=EDGE,selected_color=("#A7E6DB","#18594F"),
        unselected_hover_color=("#B8D7D5","#2D3839"),selected_hover_color=("#9BCFC6","#226D62"),text_color=TEXT)
    colors["CTkSlider"].update(progress_color="#159E89",button_color=ACCENT,button_hover_color="#159E89",fg_color=EDGE)
