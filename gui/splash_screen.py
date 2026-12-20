"""Заставка на единственном Tcl-интерпретаторе приложения."""
from __future__ import annotations
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gui.app import App
from core.config import Config
from core import VERSION
from core.paths import WINDOWS
from gui.window import repaint
from core.tips import Tips
import time
import tkinter as tk
from PIL import ImageTk


class SplashScreen(tk.Toplevel):
    """Окно закрывается только после завершения инициализации."""
    def __init__(self, app: App, config: Config, images: list[Any], tips: Tips) -> None:
        super().__init__(app)
        self.app, self.cfg, self.tips = app, config, tips
        self.withdraw()
        if WINDOWS:
            self.attributes("-alpha",0.)
        self.configure(bg="#08090B")
        self.overrideredirect(True)
        self.title("PrivacyGuard Hub")
        self.s = max(.8, min(2., self.winfo_fpixels("1i")/96))
        w,h = round(560*self.s), round(390*self.s)
        self.geometry(f"{w}x{h}+{(self.winfo_screenwidth()-w)//2}+{(self.winfo_screenheight()-h)//2}")
        self.canvas = cv = tk.Canvas(self, bg="#08090B", highlightthickness=1, highlightbackground="#24262B")
        cv.place(relx=.5,rely=.5,anchor="center",width=w,height=h)
        for tag,color,width in (("rail","#24262B",8),("fill","#5EEAD4",8),("shine","#98F7FF",4)):
            cv.create_line(70*self.s,232*self.s,490*self.s,232*self.s,fill=color,width=width*self.s,
                           capstyle="round",tags=tag,state="normal" if tag=="rail" else "hidden")
        self.images = [ImageTk.PhotoImage(im, master=self) for im in images]
        self.logo = cv.create_image(w/2, 70*self.s, image=self.images[0])
        def text(y: int, string: str, size: int, color: str | tuple[str, str], bold: bool=False) -> int:
            return cv.create_text(w/2,y*self.s,text=string,fill=color,width=495*self.s,justify="center",
                                  font=("Arial",-round(size*self.s),"bold" if bold else "normal"))
        text(142,"PrivacyGuard Hub",26,"#F1F7FF",True)
        text(168,"Local Privacy & Anonymity Suite",13,"#94A3B8")
        self.stage = text(207,"Загрузка конфигурации…",14,"#BAE6FD")
        text(263,"СОВЕТ ПО ПРИВАТНОСТИ",11,"#5EEAD4",True)
        self.tip = text(304,tips.next(),14,"#94A3B8")
        text(366,f"v{VERSION}     ·     Нажмите, чтобы пропустить",11,"#8294AD")
        self.start = self.last_tip = time.monotonic()
        self.fade = None
        self.index = -1
        self.last_frame = self.start
        self.ready_text = ""
        self.current = self.target = 0.
        self.skip = False
        self.bind("<Escape>", self.fast)
        self.bind("<Button-1>", self.fast)
        self.protocol("WM_DELETE_WINDOW",self.fast)
        self.update_idletasks()
        self.deiconify()
        if WINDOWS:
            self.update_idletasks()
            repaint(self)
            self.attributes("-alpha",1.)
        self.lift()
        self.focus_force()
        self.tick()

    def fast(self, event: Any=None) -> None:
        """Листать советы по клику на текст, иначе пропустить заставку."""
        if event and event.type == tk.EventType.ButtonPress and self.tip in self.canvas.find_withtag("current"):
            self.fade = time.monotonic()
        else:
            self.skip = True

    def tick(self) -> None:
        """Запланировать следующую итерацию."""
        now = time.monotonic()
        duration = self.cfg.splash_min_duration_ms / 1000
        elapsed = now-self.start
        index = int(elapsed*30) % len(self.images)
        if index != self.index:
            self.canvas.itemconfigure(self.logo,image=self.images[index])
            self.index = index
        dt = now-self.last_frame
        self.last_frame = now
        limit = min(1., elapsed / max(.05, duration-.42))
        goal = self.target if self.skip else min(self.target, limit)
        d = goal-self.current
        self.current = goal if abs(d)<.002 or self.skip else self.current+d*(1-.86**(dt/.016))
        if self.target == 1:
            caption = "Подготовка рабочего пространства" if elapsed < duration-.18 and not self.skip else "Готово"
            if self.ready_text != caption:
                self.canvas.itemconfigure(self.stage,text=caption)
                self.ready_text = caption
        cv,s = self.canvas,self.s
        end = 70+420*self.current
        cv.itemconfigure("fill",state="normal" if end>70 else "hidden")
        cv.coords("fill",70*s,232*s,end*s,232*s)
        x = 70+(elapsed*200)%420
        # На X11 линия нулевой длины с круглыми концами рисует яркую точку.
        cv.itemconfigure("shine",state="normal" if x+1<end else "hidden")
        if x+1<end:
            cv.coords("shine",x*s,232*s,min(end,x+30)*s,232*s)
        if self.fade is None and self.cfg.rotate_tips_on_splash and now-self.last_tip>2.6:
            self.fade = now
        if self.fade is not None:
            t = (now-self.fade)/.35
            if t>=1 and self.last_tip<self.fade:
                cv.itemconfigure(self.tip,text=self.tips.next())
                self.last_tip = now
            a = min(1,abs(1-t))
            color = "#%02x%02x%02x"%tuple(round(b+(v-b)*a) for b,v in zip((8,9,11),(148,163,184)))
            cv.itemconfigure(self.tip,fill=color)
            if t>=2:
                self.fade = None
        if self.current>=.999 and (self.skip or (now-self.start)*1000>=self.cfg.splash_min_duration_ms):
            self.app.reveal()
        else:
            self.timer = self.after(16,self.tick)
