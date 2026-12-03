import pathlib, unittest
class TestFixture(unittest.TestCase):
    def test_html_exists(self):
        self.assertTrue(pathlib.Path('ui/bad_aporia.html').is_file())
