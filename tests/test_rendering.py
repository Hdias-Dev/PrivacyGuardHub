"""Регрессии старта без подключения к дисплею."""
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock,patch,call

from gui.app import App
from gui.eagle_animator import frames, opaque
from gui.splash_screen import SplashScreen
from gui.theme import BG, palette
from gui.window import LinuxRedraw, WindowBar, _hide_caption, _move_windows, setup_scaling, repaint
from tkinter import Canvas, Label, Tcl, Toplevel
import customtkinter as c


class RenderingTests(unittest.TestCase):
    def test_splash_background(self):
        for size in [(160,120),(200,150),(240,180)]:
            for image in frames(size):
                result = opaque(image,BG[1])
                self.assertEqual(result.size,size)
                self.assertEqual(result.mode,"RGB")
                self.assertEqual(result.getpixel((0,0)),(8,9,11))
                self.assertIsNotNone(result.getbbox())

    def test_vector_widgets(self):
        from customtkinter.windows.widgets.core_rendering import DrawEngine
        for system in ("linux", "win32"):
            with self.subTest(system=system), patch("gui.theme.sys.platform",system), \
                    patch.object(DrawEngine,"preferred_drawing_method","font_shapes"):
                palette()
                self.assertEqual(DrawEngine.preferred_drawing_method,"polygon_shapes")

    def test_no_degenerate_shimmer(self):
        splash = MagicMock(start=0.,last_tip=0.,last_frame=0.,index=0,s=1.,
                           images=[object()],skip=False,current=.1,target=.1,fade=None)
        splash.cfg = SimpleNamespace(splash_min_duration_ms=7000,rotate_tips_on_splash=False)
        with patch("gui.splash_screen.time.monotonic",return_value=1.):
            SplashScreen.tick(splash)
            splash.canvas.itemconfigure.assert_any_call("shine",state="hidden")
            self.assertNotIn("shine",[c.args[0] for c in splash.canvas.coords.call_args_list])
        with patch("gui.splash_screen.time.monotonic",return_value=2.15):
            SplashScreen.tick(splash)
            splash.canvas.itemconfigure.assert_any_call("shine",state="normal")

    def test_reveal_order(self):
        root = MagicMock(closing=False,smoke=False,warnings=[])
        root.cfg.startup_watch = False
        splash = root.splash
        with patch("gui.app.sys.platform","linux"),patch("gui.app.WINDOWS",False), \
                patch("gui.app.repaint") as paint:
            App.reveal(root)
            root.assert_has_calls([call.update_idletasks(),call.appearance(),
                                   call.deiconify(),call.update_idletasks(),call.window_bar.install(),
                                   call.update_idletasks(),call.after_idle(root.prepare_first_frame)])
            root.attributes.assert_not_called()
            App.prepare_first_frame(root)
            paint.assert_called_once_with(root)
            root.after_idle.assert_called_with(root.finish_reveal)
            splash.destroy.assert_not_called()
            App.finish_reveal(root)
            root.appearance.assert_called_once()
            splash.destroy.assert_called_once()
            self.assertIsNone(root.splash)
            self.assertIsInstance(root.window_bar.redraw,LinuxRedraw)
            root.after.call_args.args[1]()
            with patch("gui.window.repaint",paint):
                root.after_idle.call_args.args[0]()
            self.assertEqual(paint.call_count,2)

    def test_xwayland_repaints_internal_canvas_and_text_only_when_visible(self):
        root = MagicMock()
        root.tk.call.return_value = "x11"
        button = MagicMock(spec=c.CTkButton)
        hidden = MagicMock(spec=c.CTkFrame)
        hidden.winfo_ismapped.return_value = False
        dialog = MagicMock(spec=Toplevel)
        root.children = dict(button=button,hidden=hidden,dialog=dialog)
        canvas = MagicMock(spec=Canvas)
        text = MagicMock(spec=Label)
        button.children = dict(canvas=canvas,text=text)
        for item in (canvas,text):
            item.children = {}
            item.winfo_width.return_value = 120
            item.winfo_height.return_value = 36
        with patch("gui.window.WINDOWS",False):
            repaint(root)
        button._draw.assert_called_once_with(no_color_updates=False)
        hidden._draw.assert_not_called()
        dialog.winfo_ismapped.assert_not_called()
        for item in (canvas,text):
            item.event_generate.assert_called_once_with("<Expose>",x=0,y=0,width=120,height=36,when="tail")

    def test_skip_late_repaint_if_closed_or_minimized(self):
        root = MagicMock(closing=True)
        handler = LinuxRedraw(root)
        with patch("gui.window.repaint") as paint:
            handler._paint()
            root.closing = False
            root.winfo_viewable.return_value = False
            handler._paint()
            paint.assert_not_called()

    def test_linux_configure_burst_uses_final_size_and_idle(self):
        # Таймеры и очередь событий обслуживает настоящий Tcl без X-сервера.
        tcl = Tcl()
        root = MagicMock(closing=False)
        root.winfo_width.return_value = 1250
        root.winfo_height.return_value = 800
        root.after,root.after_idle,root.after_cancel = tcl.after,tcl.after_idle,tcl.after_cancel
        with patch("gui.window.repaint") as paint,patch("gui.window._redraw_visible") as expose:
            handler = LinuxRedraw(root)
            root.bind.assert_any_call("<Configure>",handler.resize,add="+")
            root.bind.assert_any_call("<Map>",handler.mapped,add="+")
            for w,h in [(1400,900),(1750,960),(1920,1080)]:
                handler.resize(SimpleNamespace(widget=root,width=w,height=h))
            self.assertEqual(handler.size,(1920,1080))
            pending = handler.pending
            handler.resize(SimpleNamespace(widget=object(),width=180,height=40))
            handler.resize(SimpleNamespace(widget=root,width=1920,height=1080))
            self.assertEqual(pending,handler.pending)
            tcl.update_idletasks()
            expose.assert_called_once_with(root,recolor=False)
            paint.assert_not_called()
            self.assertEqual(len(tcl.call("after","info")),1)
            handler.resize(SimpleNamespace(widget=root,width=1918,height=1078))
            tcl.update_idletasks()
            expose.assert_called_once_with(root,recolor=False)
            tcl.after(160,lambda:tcl.setvar("done",1))
            tcl.eval("vwait done")
            tcl.update_idletasks()
            paint.assert_called_once_with(root)
            self.assertIsNone(handler.pending)
            self.assertFalse(handler.resizing)

    def test_new_size_cancels_previous_idle_redraw(self):
        root = MagicMock(closing=False)
        root.after.return_value = "delay"
        root.after_idle.return_value = "layout"
        handler = LinuxRedraw(root)
        handler._settled()
        handler.resize(SimpleNamespace(widget=root,width=1600,height=900))
        root.after_cancel.assert_called_once_with("layout")
        self.assertEqual(handler.pending,"delay")
        root.closing = True
        with patch("gui.window._redraw_visible") as expose:
            handler._expose()
            handler._paint()
            expose.assert_not_called()

    def test_linux_fullscreen_escape_maximize_and_fallback(self):
        bar = object.__new__(WindowBar)
        bar.app = MagicMock(closing=False)
        bar.max_button = MagicMock()
        bar.app.tk.getboolean.return_value = False
        bar.full = bar.fallback = False
        bar.redraw = MagicMock()
        with patch("gui.window.WINDOWS",False):
            self.assertEqual(bar.fullscreen(),"break")
            bar.app.attributes.assert_called_with("-fullscreen",True)
            bar.escape(None)
            bar.app.attributes.assert_called_with("-fullscreen",False)
            bar.maximize()
            bar.app.attributes.assert_called_with("-zoomed",True)
            bar.fallback = True
            bar.app.geometry.return_value = "1250x800+100+50"
            bar.fullscreen()
            bar.fullscreen()
            bar.app.geometry.assert_called_with("1250x800+100+50")
            self.assertEqual(bar.redraw.request.call_count,5)

    def test_linux_scrollable_repaints_only_visible_rows(self):
        root = MagicMock(spec=c.CTkScrollableFrame)
        root.tk = MagicMock()
        root.tk.call.return_value = "x11"
        root._parent_canvas = MagicMock()
        root._parent_canvas.canvasy.return_value = 100
        root._parent_canvas.winfo_height.return_value = 400
        root.children = {}
        for y in (0,95,250,499,500):
            card = MagicMock(spec=c.CTkFrame)
            card.children = {}
            card.winfo_y.return_value = y
            card.winfo_height.return_value = 30
            root.children[y] = card
        with patch("gui.window.WINDOWS",False):
            repaint(root)
        for y,card in root.children.items():
            self.assertEqual(card._draw.called,y in (95,250,499))

    def test_windows_maps_invisible_until_painted(self):
        root = MagicMock(closing=False,smoke=False,warnings=[])
        root.cfg.startup_watch = False
        splash = root.splash
        with patch("gui.app.WINDOWS",True),patch("gui.app.repaint") as draw:
            App.reveal(root)
            root.assert_has_calls([call.update_idletasks(),call.attributes("-alpha",0.),
                                   call.deiconify(),call.update_idletasks(),call.window_bar.install(),
                                   call.update_idletasks(),call.after_idle(root.prepare_first_frame)])
            App.prepare_first_frame(root)
            draw.assert_called_once_with(root)
            root.appearance.assert_not_called()
            splash.destroy.assert_not_called()
            App.finish_reveal(root)
            self.assertEqual(draw.call_count,2)
            splash.destroy.assert_called_once()

    def test_windows_one_drag_without_geometry_changes(self):
        bar = object.__new__(WindowBar)
        bar.app = MagicMock(closing=False)
        bar.app.state.return_value = "normal"
        bar.full = False
        with patch("gui.window.WINDOWS",True),patch("gui.window._move_windows") as move:
            bar.begin(SimpleNamespace(x_root=90,y_root=43))
            bar.move(SimpleNamespace(x_root=91,y_root=44))
            move.assert_not_called()
            bar.move(SimpleNamespace(x_root=96,y_root=47))
            bar.move(SimpleNamespace(x_root=103,y_root=51))
            move.assert_called_once_with(bar.app,96,47)
            bar.app.tk.call.assert_not_called()
            bar.app.geometry.assert_not_called()
            bar.app.after_idle.assert_called_once_with(repaint,bar.app)

    def test_native_coordinates_and_64_bit_handle(self):
        api = MagicMock()
        hwnd = 0x101010101
        with patch("gui.window._native",return_value=(api,hwnd)):
            _move_windows(MagicMock(),-30,-10)
        api.assert_has_calls([call.ReleaseCapture(),call.SendMessageW(hwnd,0xA1,2,0xfff6ffe2)])

    def test_windows_frame_rebuilt_without_copying_stale_pixels(self):
        app,api = MagicMock(), MagicMock()
        hwnd = 0x101010101
        app.winfo_id.return_value = 12
        api.GetAncestor.return_value = hwnd
        api.GetWindowLongW.side_effect = [0x00CF0000,0x000F0000]
        with patch("gui.window.WINDOWS",True), \
                patch("gui.window.ct.WinDLL",create=True,return_value=api):
            self.assertTrue(_hide_caption(app))
            repaint(app)
        api.GetAncestor.assert_called_with(12,2)
        api.SetWindowLongW.assert_called_once_with(hwnd,-16,0x000F0000)
        api.SetWindowPos.assert_called_once_with(hwnd,None,0,0,0,0,0x0137)
        api.RedrawWindow.assert_called_once_with(hwnd,None,None,0x0581)

    def test_windows_system_scale(self):
        with patch("gui.window.WINDOWS",True),patch("gui.window.ct.windll",create=True) as system, \
                patch("gui.window.c") as toolkit:
            system.user32.GetDpiForSystem.return_value = 144
            setup_scaling()
            toolkit.deactivate_automatic_dpi_awareness.assert_called_once()
            toolkit.set_widget_scaling.assert_called_once_with(1.5)
            toolkit.set_window_scaling.assert_called_once_with(1.5)
