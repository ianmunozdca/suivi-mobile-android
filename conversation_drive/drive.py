"""Adaptateur Drive v3. Les creations ne sont pas rejouees aveuglement."""
from __future__ import annotations

import hashlib
import io
import json

import google_auth_httplib2
import httplib2
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

from .parsing import MAX_BYTES

SCOPES = ['https://www.googleapis.com/auth/drive']
FOLDER = 'application/vnd.google-apps.folder'
FIELDS = 'id,name,mimeType,parents,trashed,appProperties,md5Checksum,size,capabilities,driveId,version'


class DriveError(RuntimeError):
    pass


def connect(vault, credentials_path):
    token = vault.token()
    try:
        creds = Credentials.from_authorized_user_info(json.loads(token), SCOPES) if token else None
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        if not creds or not creds.valid:
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
            creds = flow.run_local_server(host='localhost', port=0, access_type='offline',
                                          prompt='select_account consent', timeout_seconds=180,
                                          authorization_prompt_message='Connexion Google ouverte dans votre navigateur.',
                                          success_message='Connexion terminee. Vous pouvez fermer cet onglet.')
        if not creds.has_scopes(SCOPES):
            raise DriveError('Autorisation Google incomplete. Relancez la commande login.')
        vault.save_token(creds.to_json())
        http = google_auth_httplib2.AuthorizedHttp(creds, http=httplib2.Http(timeout=60))
        return build('drive', 'v3', http=http, cache_discovery=False)
    except RefreshError:
        raise DriveError('Connexion Google expiree ou revoquee. Utilisez login pour reconnecter le compte professionnel.') from None


def escape(value):
    return value.replace('\\', '\\\\').replace("'", "\\'")


class Drive:
    def __init__(self, service, operations, save, managed_root=None):
        self.api = service.files()
        self.operations, self.save = operations, save
        self.managed_root = managed_root

    def _assert_location(self, parent):
        if self.managed_root is None:
            return
        seen = set()
        while parent != self.managed_root:
            if parent in seen or len(seen) > 20:
                raise DriveError('Emplacement Drive ambigu : ecriture refusee.')
            seen.add(parent)
            folder = self._get(parent)
            if not folder or folder.get('trashed') or len(folder.get('parents', [])) != 1:
                raise DriveError('Dossier hors de la destination configuree : ecriture refusee.')
            parent = folder['parents'][0]

    def _get(self, file_id):
        try:
            return self.api.get(fileId=file_id, fields=FIELDS, supportsAllDrives=True).execute(num_retries=2)
        except HttpError as exc:
            if exc.resp.status == 404:
                return None
            raise

    def validate_folder(self, file_id, writable=False):
        item = self._get(file_id)
        if not item or item.get('trashed') or item.get('mimeType') != FOLDER:
            raise DriveError('Dossier Drive absent, supprime ou inaccessible.')
        cap = item.get('capabilities', {})
        if writable and not cap.get('canAddChildren', False):
            raise DriveError('Le compte connecte ne peut pas ecrire dans le dossier destination.')
        if not writable and not cap.get('canListChildren', False):
            raise DriveError('Le compte connecte ne peut pas lire le dossier source.')

    def _list(self, query):
        token = None
        while True:
            result = self.api.list(q=query, fields='nextPageToken,incompleteSearch,files(' + FIELDS + ')',
                                   pageSize=100, pageToken=token, spaces='drive',
                                   includeItemsFromAllDrives=True, supportsAllDrives=True).execute(num_retries=2)
            if result.get('incompleteSearch'):
                raise DriveError('Resultats Drive incomplets : operation interrompue.')
            yield from result.get('files', [])
            token = result.get('nextPageToken')
            if not token:
                break

    def list_children(self, parent):
        return list(self._list("'" + escape(parent) + "' in parents and trashed=false"))

    def read(self, file):
        if int(file.get('size', 0)) > MAX_BYTES:
            raise DriveError('Fichier trop volumineux (maximum 25 Mio).')
        buffer = io.BytesIO()
        request = self.api.get_media(fileId=file['id'], supportsAllDrives=True)
        download = MediaIoBaseDownload(buffer, request, chunksize=1024 * 1024)
        done = False
        while not done:
            _, done = download.next_chunk(num_retries=2)
            if buffer.tell() > MAX_BYTES:
                raise DriveError('Fichier trop volumineux (maximum 25 Mio).')
        return buffer.getvalue()

    def folder(self, parent, name, key):
        identity = hashlib.sha256(('folder|' + parent + '|' + key).encode()).hexdigest()
        return self._upsert(parent, name, None, identity, self.operations, self.save)

    def publish(self, parent, name, data, key, operations, save):
        return self._upsert(parent, name, data, key, operations, save)

    def _upsert(self, parent, name, data, key, operations, save):
        self._assert_location(parent)
        entry = operations.get(key, {})
        item = self._get(entry['id']) if entry.get('id') else None
        if not entry.get('id'):
            found = list(self._list("trashed=false and appProperties has { key='cdKey' and value='" + escape(key) + "' }"))
            if len(found) > 1:
                raise DriveError('Plusieurs exports portent la meme cle. Verifiez les doublons sur Drive.')
            if found:
                item = found[0]
        if item:
            if item.get('trashed') or item.get('appProperties', {}).get('cdKey') != key:
                raise DriveError('Export de suivi modifie ou supprime : verification manuelle requise.')
            if data is None and (item.get('mimeType') != FOLDER or parent not in item.get('parents', [])):
                raise DriveError('Dossier client deplace ou type incorrect : verification manuelle requise.')
            if data is not None and item.get('mimeType') != 'text/plain':
                raise DriveError('Type de fichier export incorrect.')
            if data is not None:
                previous_parent = entry.get('parent', parent)
                allowed = {previous_parent}
                if entry.get('pending_parent'):
                    allowed.add(entry['pending_parent'])
                observed = item.get('parents', [])
                if len(observed) != 1 or observed[0] not in allowed:
                    raise DriveError('Export deplace manuellement : aucune mise a jour effectuee.')
                self._assert_location(observed[0])
            operations[key] = {'id': item['id'], 'parent': item.get('parents', [parent])[0]}
            save()
            if data is not None:
                changed = item.get('md5Checksum') != hashlib.md5(data).hexdigest()
                if changed:
                    media = MediaIoBaseUpload(io.BytesIO(data), mimetype='text/plain', resumable=False)
                    self.api.update(fileId=item['id'], body={'name': name}, media_body=media,
                                    fields='id', supportsAllDrives=True).execute(num_retries=0)
                if parent not in item.get('parents', []):
                    operations[key]['pending_parent'] = parent
                    save()  # Recognize a completed move even if its response is lost.
                    self.move(item['id'], parent, None)
                operations[key] = {'id': item['id'], 'parent': parent}
                save()
            return item['id']
        if not entry.get('id'):
            new_id = self.api.generateIds(count=1, space='drive', type='files').execute(num_retries=2)['ids'][0]
            operations[key] = {'id': new_id, 'parent': parent}
            save()  # Durable reservation before POST, including for folder creation.
        else:
            new_id = entry['id']
        body = {'id': new_id, 'name': name, 'parents': [parent],
                'mimeType': FOLDER if data is None else 'text/plain', 'appProperties': {'cdKey': key}}
        kwargs = {'body': body, 'supportsAllDrives': True, 'fields': 'id'}
        if data is not None:
            kwargs['media_body'] = MediaIoBaseUpload(io.BytesIO(data), mimetype='text/plain', resumable=False)
        self.api.create(**kwargs).execute(num_retries=0)
        return new_id

    def move(self, file_id, parent, expected_parent, expected_snapshot=None):
        self._assert_location(parent)
        item = self._get(file_id)
        if not item or item.get('trashed'):
            raise DriveError('Original absent ou supprime.')
        parents = item.get('parents', [])
        if parent in parents:
            return
        if expected_parent is not None and parents != [expected_parent]:
            raise DriveError('Le dossier source a change : deplacement refuse.')
        if expected_parent is not None:
            if not expected_snapshot or item.get('md5Checksum') != expected_snapshot.get('md5Checksum'):
                raise DriveError('Le contenu original a change depuis l apercu : deplacement refuse.')
            expected_version = expected_snapshot.get('version')
            if expected_version is not None and item.get('version') != expected_version:
                raise DriveError('La version originale a change depuis l apercu : deplacement refuse.')
        self.api.update(fileId=file_id, addParents=parent, removeParents=','.join(parents),
                        fields='id,parents', supportsAllDrives=True).execute(num_retries=0)
