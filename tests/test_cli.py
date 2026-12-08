import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from conversation_drive.cli import main, folder_id


class CliTests(unittest.TestCase):
    def test_folder_url_extracts_id_and_rejects_bad_url(self):
        self.assertEqual(folder_id('https://drive.google.com/drive/u/0/folders/Abc_123-xyz?usp=sharing'), 'Abc_123-xyz')
        with self.assertRaises(ValueError):
            folder_id('https://example.com/folders/anything')

    def test_local_inspect_requires_neither_credentials_nor_coffre(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sms.xml'
            path.write_text('<sms address="+33600000001" date="1787669406000" type="1" body="contenu confidentiel"/>', encoding='utf-8')
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = main(['inspect', str(path)])
            self.assertEqual(result, 0)
            self.assertIn('1 message', output.getvalue())
            self.assertNotIn('contenu confidentiel', output.getvalue())

    def test_malformed_local_file_returns_failure_without_raw_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sms.xml'
            path.write_bytes(b'<sms secret="confidentiel"')
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = main(['inspect', str(path)])
            self.assertEqual(result, 1)
            self.assertNotIn('confidentiel', output.getvalue())


if __name__ == '__main__':
    unittest.main()
