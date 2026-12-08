import tempfile
import unittest
from pathlib import Path

from conversation_drive.security import Vault, SecurityError, exclusive_run


class Secrets:
    def __init__(self):
        self.values = {}

    def get_password(self, service, key):
        return self.values.get((service, key))

    def set_password(self, service, key, value):
        self.values[service, key] = value


class SecurityTests(unittest.TestCase):
    def test_registry_is_encrypted_and_reopens(self):
        with tempfile.TemporaryDirectory() as tmp:
            secrets = Secrets()
            vault = Vault(Path(tmp), secrets)
            vault.data['contacts']['+33600000001'] = 'Client prive'
            vault.save()
            content = (Path(tmp) / 'registry.enc').read_bytes()
            self.assertNotIn(b'33600000001', content)
            self.assertNotIn(b'Client prive', content)
            self.assertEqual(Vault(Path(tmp), secrets).data['contacts']['+33600000001'], 'Client prive')

    def test_lost_key_refuses_to_replace_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Vault(Path(tmp), Secrets())
            vault.save()
            before = (Path(tmp) / 'registry.enc').read_bytes()
            with self.assertRaises(SecurityError):
                Vault(Path(tmp), Secrets())
            self.assertEqual((Path(tmp) / 'registry.enc').read_bytes(), before)

    def test_lock_rejects_second_instance(self):
        with tempfile.TemporaryDirectory() as tmp:
            with exclusive_run(Path(tmp)):
                with self.assertRaises(SecurityError):
                    with exclusive_run(Path(tmp)):
                        self.fail('second process admitted')
            with exclusive_run(Path(tmp)):
                pass


if __name__ == '__main__':
    unittest.main()
