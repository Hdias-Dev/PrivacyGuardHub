"""Нижняя панель, очередь рабочих задач и таймеры Tcl без рабочего стола."""
from queue import Queue
from tkinter import Tcl
from unittest import TestCase
from unittest.mock import MagicMock

from core.package_selection import Selection
from core.task_runner import ErrorEvent, ProgressEvent, ResultEvent, StatusEvent
from gui.app import App
from gui.download_dialog import download
from gui.task_status import ActivityBar, FILE_READY, INFO_READY


class ActivityTests(TestCase):
    def setUp(self):
        app = self.app = MagicMock(closing=False, splash=None, callbacks={})
        app.cfg.animations = True
        app.runner.events = Queue()
        app.runner.submit.side_effect = ["first","second","third"]
        app.after.side_effect = lambda ms,fn: "reset" if ms==2000 else "poll"
        app.activity = ActivityBar(app)

    def start(self, title="Файл", completion=FILE_READY, action="download", quiet=False):
        return App.run(self.app,title,MagicMock(),quiet=quiet,action=action,completion=completion)

    def poll(self,*events):
        for event in events:
            self.app.runner.events.put(event)
        App.poll(self.app)

    def assert_idle(self):
        self.app.status.configure.assert_called_with(text="Загрузок нет")
        self.app.progress.set.assert_called_with(0)
        self.app.cancel_button.configure.assert_called_with(state="disabled")
        self.assertEqual(self.app.activity.current,"")

    def test_file_completion_and_reset(self):
        job = self.start()
        self.app.progress.start.assert_called_once()
        self.app.cancel_button.configure.assert_called_with(state="normal")
        self.poll(StatusEvent(job,"Загружаю"),ProgressEvent(job,.1),ProgressEvent(job,.62))
        self.app.progress.stop.assert_called_once()
        self.app.progress.set.assert_called_with(.62)
        self.app.status.configure.assert_called_with(text="Загружаю")
        self.poll(ResultEvent(job,"result"))
        self.app.status.configure.assert_called_with(text="Загрузка завершена")
        self.app.progress.set.assert_called_with(1)
        self.app.after.assert_called_with(2000,self.app.activity._expire)
        self.app.activity._expire()
        self.assert_idle()

    def test_real_tcl_timer_for_information(self):
        tcl = Tcl()
        self.app.after = tcl.after
        self.app.after_cancel = tcl.after_cancel
        job = self.start("Список",INFO_READY)
        self.app.activity.finish(job,True)
        self.app.status.configure.assert_called_with(text="Информация загружена")
        tcl.after(1000,lambda:tcl.setvar("halfway",1))
        tcl.eval("vwait halfway")
        self.app.status.configure.assert_called_with(text=INFO_READY)
        tcl.after(1100,lambda:tcl.setvar("done",1))
        tcl.eval("vwait done")
        self.assert_idle()

    def test_new_download_supersedes_reset_and_background_tasks_are_silent(self):
        first = self.start()
        self.poll(ResultEvent(first,None))
        second = self.start("Второй")
        self.app.after_cancel.assert_called_once_with("reset")
        quiet = self.start("Настройки",quiet=True)
        self.poll(ProgressEvent(second,.44),ResultEvent(quiet,None))
        self.app.status.configure.assert_called_with(text="Второй")
        self.app.progress.set.assert_called_with(.44)
        self.assertEqual(self.app.activity.current,second)

    def test_parallel_completion_preserves_other_download(self):
        first = self.start("Первый")
        second = self.start("Второй")
        self.poll(ProgressEvent(first,.37),ResultEvent(second,None))
        self.assertEqual(self.app.activity.current,first)
        self.app.progress.set.assert_called_with(.37)
        self.app.status.configure.assert_called_with(text="Первый\nЗагрузка завершена")
        self.app.activity._expire()
        self.app.status.configure.assert_called_with(text="Первый")
        self.poll(ResultEvent(first,None))
        self.app.activity._expire()
        self.assert_idle()

    def test_errors_and_cancellation_do_not_report_success(self):
        for message in ("Отменено","Ошибка HTTPS"):
            job = self.start()
            self.poll(ProgressEvent(job,1),ErrorEvent(job,message))
            self.assert_idle()
            self.assertIsNone(self.app.activity.timer)
            self.app.toast.notify.assert_called_with(message,True)

    def test_installation_keeps_completion_visible(self):
        file = self.start()
        self.poll(ResultEvent(file,None))
        self.start("Установка",completion="")
        self.app.status.configure.assert_called_with(text="Установка\nЗагрузка завершена")
        self.app.activity._expire()
        self.app.status.configure.assert_called_with(text="Установка")

    def test_automatic_selection_requires_real_transfer(self):
        item = MagicMock(id="keepassxc")
        item.name = "KeePassXC"
        download(self.app,item)
        completion = self.app.run.call_args.kwargs["completion"]
        self.assertEqual(completion(Selection([])),INFO_READY)
        self.assertEqual(completion(Selection([],downloaded=True)),FILE_READY)
