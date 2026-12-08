import unittest
from datetime import date

from conversation_drive.organizer import Config, Organizer


XML = b'<smses><sms address="+33600000001" date="1787669406000" type="1" body="Bonjour"/></smses>'


class MemoryVault:
    def __init__(self):
        self.data = {'contacts': {}, 'clients': {}, 'conversations': {}, 'operations': {}}

    def save(self):
        pass


class MemoryDrive:
    def __init__(self, sources=None):
        self.sources = sources or {'source1': XML}
        self.writes = []
        self.contents = {}

    def validate_folder(self, file_id, writable=False):
        pass

    def list_children(self, parent):
        return [{'id': key, 'name': key + '.xml'} for key in self.sources]

    def read(self, file):
        return self.sources[file['id']]

    def folder(self, parent, name, key):
        self.writes.append(('folder', parent, name))
        return parent + '/' + name

    def publish(self, parent, name, data, key, operations, save):
        self.contents[key] = (parent, name, data)
        self.writes.append(('publish', parent))

    def move(self, file_id, parent, expected_parent, expected_snapshot=None):
        self.writes.append(('move', file_id, parent))


def known(vault, status='actif'):
    vault.data['contacts']['+33600000001'] = 'client1'
    vault.data['clients']['client1'] = {'name': 'Client fictif', 'status': status}


class OrganizerTests(unittest.TestCase):
    def run_tool(self, drive, vault, answers=(), apply=False, move=False):
        answers = iter(answers)
        output = []
        cfg = Config('source', 'target', date(2026, 5, 20))
        org = Organizer(drive, vault, ask=lambda _: next(answers), tell=output.append,
                        today=date(2026, 12, 8))
        failures = org.run(cfg, apply, move)
        return failures, output

    def test_preview_has_no_remote_writes(self):
        vault, drive = MemoryVault(), MemoryDrive()
        known(vault)
        failures, output = self.run_tool(drive, vault)
        self.assertEqual(failures, 0)
        self.assertEqual(drive.writes, [])
        self.assertTrue(any('1 message' in line for line in output))

    def test_refusal_prevents_every_remote_write(self):
        vault, drive = MemoryVault(), MemoryDrive()
        known(vault)
        self.run_tool(drive, vault, ['non'], apply=True)
        self.assertEqual(drive.writes, [])

    def test_apply_publishes_only_after_yes(self):
        vault, drive = MemoryVault(), MemoryDrive()
        known(vault)
        self.run_tool(drive, vault, ['oui'], apply=True)
        self.assertEqual(len(drive.contents), 1)
        parent, name, content = next(iter(drive.contents.values()))
        self.assertIn('Conversations', parent)
        self.assertIn(b'Bonjour', content)
        self.assertEqual(sum(w[0] == 'move' for w in drive.writes), 0)

    def test_archive_requires_separate_yes(self):
        vault, drive = MemoryVault(), MemoryDrive()
        known(vault, 'ex-client')
        self.run_tool(drive, vault, ['oui', 'oui'], apply=True)
        self.assertIn('Archives', next(iter(drive.contents.values()))[0])

    def test_declined_archive_still_can_publish_active(self):
        vault, drive = MemoryVault(), MemoryDrive()
        known(vault, 'inactif')
        self.run_tool(drive, vault, ['non', 'oui'], apply=True)
        self.assertIn('Conversations', next(iter(drive.contents.values()))[0])

    def test_original_move_has_independent_confirmation(self):
        vault, drive = MemoryVault(), MemoryDrive()
        known(vault)
        self.run_tool(drive, vault, ['oui', 'non'], apply=True, move=True)
        self.assertFalse(any(w[0] == 'move' for w in drive.writes))
        self.run_tool(drive, vault, ['oui', 'oui'], apply=True, move=True)
        self.assertTrue(any(w[0] == 'move' for w in drive.writes))

    def test_shared_backup_is_never_moved_even_when_one_number_skipped(self):
        vault = MemoryVault()
        known(vault)
        drive = MemoryDrive({'shared': XML.replace(b'</smses>', b'<sms address="+33600000002" date="1" type="2" body="ancien"/></smses>')})
        self.run_tool(drive, vault, ['oui'], apply=True, move=True)
        self.assertFalse(any(w[0] == 'move' for w in drive.writes))

    def test_corrupt_file_does_not_prevent_other_file(self):
        vault, drive = MemoryVault(), MemoryDrive({'broken': b'<sms', 'good': XML})
        known(vault)
        failures, _ = self.run_tool(drive, vault, ['oui'], apply=True)
        self.assertEqual(failures, 1)
        self.assertEqual(len(drive.contents), 1)

    def test_unknown_number_can_be_skipped(self):
        vault, drive = MemoryVault(), MemoryDrive()
        self.run_tool(drive, vault, [''], apply=True)
        self.assertEqual(drive.writes, [])

    def test_unknown_number_saved_as_client(self):
        vault, drive = MemoryVault(), MemoryDrive()
        self.run_tool(drive, vault, ['Client demo', 'actif', 'oui'], apply=True)
        cid = vault.data['contacts']['+33600000001']
        self.assertEqual(vault.data['clients'][cid]['name'], 'Client demo')
        self.assertEqual(len(drive.contents), 1)

    def test_inactivity_uses_latest_across_all_sources(self):
        vault = MemoryVault()
        known(vault)
        # 1 January is old, but 25 August is recent at the session date.
        drive = MemoryDrive({'old': XML.replace(b'1787669406000', b'1767225600000'), 'recent': XML})
        self.run_tool(drive, vault, ['oui'], apply=True)
        self.assertIn('Conversations', next(iter(drive.contents.values()))[0])

    def test_api_failure_does_not_move_original(self):
        class BrokenDrive(MemoryDrive):
            def publish(self, *args):
                raise OSError('private server detail')
        vault, drive = MemoryVault(), BrokenDrive()
        known(vault)
        failures, output = self.run_tool(drive, vault, ['oui'], apply=True, move=True)
        self.assertEqual(failures, 1)
        self.assertFalse(any(w[0] == 'move' for w in drive.writes))
        self.assertNotIn('private server detail', '\n'.join(output))


if __name__ == '__main__':
    unittest.main()
