"""Registre chiffre et secrets exclusivement dans le coffre natif."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet


class SecurityError(RuntimeError):
    pass


def profile_dir() -> Path:
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local'))) / 'ConversationsDrive'
    return Path.home() / 'Library' / 'Application Support' / 'ConversationsDrive'


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        path.parent.chmod(0o700)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class NativeSecrets:
    def __init__(self):
        import keyring
        backend = keyring.get_keyring()
        expected = {'win32': 'keyring.backends.Windows', 'darwin': 'keyring.backends.macOS'}.get(sys.platform)
        if expected is None or type(backend).__module__ != expected:
            raise SecurityError('Coffre natif Windows/macOS indisponible : aucun stockage en clair autorise.')
        self.backend = backend

    def get_password(self, service, key):
        try:
            return self.backend.get_password(service, key)
        except Exception:
            raise SecurityError('Impossible de lire le coffre du systeme. Deverrouillez votre session.') from None

    def set_password(self, service, key, value):
        try:
            self.backend.set_password(service, key, value)
        except Exception:
            raise SecurityError('Impossible de mettre a jour le coffre du systeme.') from None


class Vault:
    def __init__(self, directory: Path, secrets=None):
        self.directory = directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.secrets = secrets if secrets is not None else NativeSecrets()
        self.service = 'ConversationsDrive-' + hashlib.sha256(str(self.directory).encode()).hexdigest()[:16]
        self.path = self.directory / 'registry.enc'
        key = self.secrets.get_password(self.service, 'vault-key')
        if not key:
            if self.path.exists():
                raise SecurityError('Cle du registre absente : ne supprimez pas le registre. Utilisez le profil et le coffre d origine.')
            key = Fernet.generate_key().decode('ascii')
            self.secrets.set_password(self.service, 'vault-key', key)
        try:
            self.cipher = Fernet(key.encode('ascii'))
            self.data = json.loads(self.cipher.decrypt(self.path.read_bytes())) if self.path.exists() else {
                'contacts': {}, 'clients': {}, 'conversations': {}, 'operations': {}}
            if not all(isinstance(self.data.get(k), dict) for k in ('contacts', 'clients', 'conversations', 'operations')):
                raise ValueError()
        except Exception:
            raise SecurityError('Registre illisible ou cle incorrecte : aucune modification effectuee.') from None

    def save(self):
        atomic_write(self.path, self.cipher.encrypt(json.dumps(self.data, ensure_ascii=False).encode('utf-8')))

    def token(self):
        return self.secrets.get_password(self.service, 'google-oauth')

    def save_token(self, value):
        self.secrets.set_password(self.service, 'google-oauth', value)


@contextmanager
def exclusive_run(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / 'running.lock'
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise SecurityError('Une execution est deja en cours. Apres un arret brutal, fermez le programme puis retirez running.lock du profil.') from None
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(str(os.getpid()))
        yield
    finally:
        path.unlink(missing_ok=True)
