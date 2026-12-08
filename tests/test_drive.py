import hashlib
import unittest

from googleapiclient.errors import HttpError
from httplib2 import Response

from conversation_drive.drive import Drive, DriveError


class Request:
    def __init__(self, fn):
        self.fn = fn

    def execute(self, num_retries=0):
        return self.fn()


class Files:
    def __init__(self):
        self.items = {}
        self.next_id = 0
        self.fail_after_creation = False
        self.fail_after_move = False
        self.create_count = 0
        self.calls = []

    def generateIds(self, **kwargs):
        self.next_id += 1
        return Request(lambda: {'ids': [f'id{self.next_id}']})

    def get(self, **kwargs):
        def result():
            if kwargs['fileId'] not in self.items:
                raise HttpError(Response({'status': '404'}), b'not found')
            return self.items[kwargs['fileId']].copy()
        return Request(result)

    def list(self, **kwargs):
        self.calls.append(kwargs)
        return Request(lambda: {'files': []})

    def create(self, **kwargs):
        def result():
            self.create_count += 1
            data = kwargs['body'].copy()
            if 'media_body' in kwargs:
                data['md5Checksum'] = hashlib.md5(kwargs['media_body'].getbytes(0, kwargs['media_body'].size())).hexdigest()
            self.items[data['id']] = data
            if self.fail_after_creation:
                self.fail_after_creation = False
                raise TimeoutError('response lost')
            return data
        return Request(result)

    def update(self, **kwargs):
        def result():
            data = self.items[kwargs['fileId']]
            data.update(kwargs.get('body', {}))
            if 'media_body' in kwargs:
                media = kwargs['media_body']
                data['md5Checksum'] = hashlib.md5(media.getbytes(0, media.size())).hexdigest()
            if 'addParents' in kwargs:
                data['parents'] = [kwargs['addParents']]
                if self.fail_after_move:
                    self.fail_after_move = False
                    raise TimeoutError('move response lost')
            return data.copy()
        self.calls.append(kwargs)
        return Request(result)


class Service:
    def __init__(self):
        self.api = Files()

    def files(self):
        return self.api


class DriveTests(unittest.TestCase):
    def test_lost_creation_response_reuses_reserved_id(self):
        service, operations = Service(), {}
        drive = Drive(service, operations, lambda: None)
        service.api.fail_after_creation = True
        with self.assertRaises(TimeoutError):
            drive.publish('parent', 'export.txt', b'bonjour', 'key', operations, lambda: None)
        drive.publish('parent', 'export.txt', b'bonjour', 'key', operations, lambda: None)
        self.assertEqual(service.api.create_count, 1)
        self.assertEqual(len(service.api.items), 1)

    def test_changed_export_updates_existing_file(self):
        service, operations = Service(), {}
        drive = Drive(service, operations, lambda: None)
        drive.publish('parent', 'export.txt', b'avant', 'key', operations, lambda: None)
        drive.publish('archive', 'export.txt', b'apres', 'key', operations, lambda: None)
        self.assertEqual(service.api.create_count, 1)
        item = next(iter(service.api.items.values()))
        self.assertEqual(item['parents'], ['archive'])
        self.assertEqual(item['md5Checksum'], hashlib.md5(b'apres').hexdigest())

    def test_move_refuses_if_source_parent_changed(self):
        service = Service()
        service.api.items['source'] = {'id': 'source', 'parents': ['unexpected']}
        drive = Drive(service, {}, lambda: None)
        with self.assertRaises(DriveError):
            drive.move('source', 'destination', 'expected')
        self.assertEqual(service.api.items['source']['parents'], ['unexpected'])

    def test_refuses_update_when_export_was_moved_elsewhere(self):
        service, operations = Service(), {}
        drive = Drive(service, operations, lambda: None)
        drive.publish('parent', 'export.txt', b'old', 'key', operations, lambda: None)
        item = next(iter(service.api.items.values()))
        item['parents'] = ['public-shared']
        with self.assertRaises(DriveError):
            drive.publish('parent', 'export.txt', b'new secret', 'key', operations, lambda: None)
        self.assertEqual(item['md5Checksum'], hashlib.md5(b'old').hexdigest())
        self.assertEqual(item['parents'], ['public-shared'])

    def test_refuses_original_move_after_content_changed(self):
        service = Service()
        service.api.items['source'] = {'id': 'source', 'parents': ['expected'],
                                       'md5Checksum': hashlib.md5(b'new').hexdigest(), 'version': '2'}
        drive = Drive(service, {}, lambda: None)
        with self.assertRaises(DriveError):
            drive.move('source', 'destination', 'expected',
                       {'md5Checksum': hashlib.md5(b'old').hexdigest(), 'version': '1'})
        self.assertEqual(service.api.items['source']['parents'], ['expected'])

    def test_lost_archive_move_response_can_resume(self):
        service, operations = Service(), {}
        drive = Drive(service, operations, lambda: None)
        drive.publish('private', 'export.txt', b'old', 'key', operations, lambda: None)
        service.api.fail_after_move = True
        with self.assertRaises(TimeoutError):
            drive.publish('archive', 'export.txt', b'new', 'key', operations, lambda: None)
        drive.publish('archive', 'export.txt', b'new', 'key', operations, lambda: None)
        self.assertEqual(next(iter(service.api.items.values()))['parents'], ['archive'])
        self.assertEqual(operations['key']['parent'], 'archive')
        self.assertEqual(service.api.create_count, 1)

    def test_lists_all_pages_and_includes_shared_drives(self):
        service = Service()
        def pages(**kwargs):
            service.api.calls.append(kwargs)
            if kwargs.get('pageToken'):
                return Request(lambda: {'files': [{'id': 'b', 'name': 'b.xml'}]})
            return Request(lambda: {'files': [{'id': 'a', 'name': 'a.txt'}], 'nextPageToken': 'page2'})
        service.api.list = pages
        drive = Drive(service, {}, lambda: None)
        self.assertEqual([x['id'] for x in drive.list_children('source')], ['a', 'b'])
        self.assertTrue(all(c['includeItemsFromAllDrives'] and c['supportsAllDrives'] for c in service.api.calls))


if __name__ == '__main__':
    unittest.main()
