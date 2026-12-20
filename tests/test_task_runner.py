import unittest
from core.task_runner import TaskRunner, ProgressEvent,ResultEvent,ErrorEvent


class TaskTests(unittest.TestCase):
    def test_events(self):
        runner = TaskRunner()
        self.addCleanup(runner.close)
        runner.submit(lambda t:(t.progress(.5),42)[1])
        self.assertIsInstance(runner.events.get(timeout=3),ProgressEvent)
        self.assertIsInstance(runner.events.get(timeout=3),ResultEvent)
        runner.submit(lambda t:int("secret"))
        event = runner.events.get(timeout=3)
        self.assertIsInstance(event,ErrorEvent)
        self.assertNotIn("secret",event.message)

    def test_cancel(self):
        runner = TaskRunner()
        self.addCleanup(runner.close)
        key = runner.submit(lambda t:(t.stop.wait(2),t.check()))
        runner.cancel(key)
        self.assertEqual(runner.events.get(timeout=3).message,"Отменено")
