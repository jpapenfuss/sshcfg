"""App.apply() when things go wrong halfway."""
import unittest
from unittest import mock

from helpers import doc, load

m = load()


class ApplyTests(unittest.TestCase):
    def app(self):
        app = m.App.__new__(m.App)
        app.doc, app.store, app.note, app.focus = doc("Host a\n"), mock.Mock(), "", None
        app.problems, app.rows = [], []
        return app

    def test_unexpected_error_undoes_the_edit(self):
        app = self.app()

        def change():
            app.doc.lines.clear()
            raise StopIteration
        self.assertFalse(app.apply(change, None))
        self.assertEqual(app.doc.to_bytes(), b"Host a\n")
        self.assertIn("StopIteration", app.note)

    def test_failed_write_while_reverting(self):
        app = self.app()
        app.checked = True
        app.confirm = lambda *_: "r"
        app.store.write.side_effect = [None, OSError(28, "No space left")]
        with mock.patch.object(m, "validate", return_value=[m.Problem(1, "bad")]):
            self.assertFalse(app.apply(lambda: app.doc.lines.clear(), None))
        self.assertEqual(app.doc.to_bytes(), b"Host a\n")


if __name__ == "__main__":
    unittest.main()
