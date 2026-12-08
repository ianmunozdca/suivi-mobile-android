"""Apercu, attribution humaine et confirmations avant chaque operation Drive."""
from __future__ import annotations

import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import date

from .parsing import group_messages, parse_backup, phone, render

LOG = logging.getLogger('conversation_drive')


def label(value: str) -> str:
    return ''.join(c for c in value if c.isprintable())[:100]


def folder_label(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]', '_', label(value)).strip(' .')[:60]
    return cleaned or 'Client'


def digest(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def report_error(stage, exc, file_id=''):
    status = getattr(getattr(exc, 'resp', None), 'status', 0)
    LOG.error('stage=%s ref=%s category=%s http=%s', stage, digest(file_id)[:10],
              type(exc).__name__, status if isinstance(status, int) else 0)


@dataclass(frozen=True)
class Config:
    source: str
    target: str
    start: date = date(2026, 5, 20)
    timezone: str = 'Europe/Paris'
    inactive_days: int = 180


class Organizer:
    def __init__(self, drive, vault, ask=input, tell=print, today=None):
        self.drive, self.vault, self.ask, self.tell = drive, vault, ask, tell
        self.today = today or date.today()

    def yes(self, prompt):
        return self.ask(prompt + ' [oui/NON] : ').strip().casefold() == 'oui'

    def resolve(self, number):
        data = self.vault.data
        if number in data['contacts']:
            return data['contacts'][number]
        self.tell(f'Numero inconnu : {number}')
        choices = list(data['clients'])
        for i, cid in enumerate(choices, 1):
            self.tell(f'  #{i} : {label(data["clients"][cid]["name"])}')
        answer = self.ask('Nom du client, #numero pour un client existant, ou Entree pour ignorer : ').strip()
        if not answer:
            return None
        if answer.startswith('#'):
            try:
                index = int(answer[1:])
                if index < 1:
                    raise ValueError()
                cid = choices[index - 1]
            except (ValueError, IndexError):
                self.tell('Choix invalide : numero ignore pour cette session.')
                return None
        else:
            if len(answer) > 100 or not all(c.isprintable() for c in answer):
                self.tell('Nom invalide : 100 caracteres imprimables maximum.')
                return None
            cid = uuid.uuid4().hex
            status = self.ask('Statut [actif/inactif/ex-client ; actif par defaut] : ').strip().casefold() or 'actif'
            if status not in ('actif', 'inactif', 'ex-client'):
                self.tell('Statut invalide : numero ignore pour cette session.')
                return None
            data['clients'][cid] = {'name': answer, 'status': status}
        data['contacts'][number] = cid
        self.vault.save()
        return cid

    def run(self, config: Config, apply=False, move_originals=False):
        if config.source == config.target:
            raise ValueError('Les dossiers source et destination doivent etre differents.')
        self.drive.validate_folder(config.source)
        self.drive.validate_folder(config.target, writable=True)
        failures, jobs, latest = 0, [], {}
        skipped_numbers = set()
        for file in self.drive.list_children(config.source):
            if not file['name'].lower().endswith(('.txt', '.xml')):
                continue
            try:
                raw = self.drive.read(file)
                file['_snapshot'] = {'md5Checksum': hashlib.md5(raw).hexdigest(), 'version': file.get('version')}
                backup = parse_backup(raw, config.timezone)
                if not any(m.at.date() >= config.start for m in backup.messages):
                    self.tell(f'{label(file["name"])} : aucun message depuis le {config.start.isoformat()}.')
                    continue
                assigned = ''
                if backup.kind == 'whatsapp':
                    assigned = self.vault.data['conversations'].get(file['id'], '')
                    if not assigned:
                        assigned = self.ask(f'WhatsApp {label(file["name"])} : numero du client (Entree = ignorer) : ').strip()
                        if not assigned:
                            continue
                        assigned = phone(assigned)
                        self.vault.data['conversations'][file['id']] = assigned
                        self.vault.save()
                groups = group_messages(backup, config.start, assigned)
                by_client = {}
                for number, messages in groups.items():
                    if number in skipped_numbers:
                        continue
                    cid = self.resolve(number)
                    if cid is None:
                        skipped_numbers.add(number)
                        continue
                    by_client.setdefault(cid, []).extend(messages)
                    last = max(m.at.date() for m in messages)
                    latest[cid] = max(last, latest.get(cid, last))
                original_numbers = {m.number for m in backup.messages} if backup.kind == 'sms' else {assigned}
                movable = len(original_numbers) == 1 and len(by_client) == 1
                for cid, messages in by_client.items():
                    jobs.append((file, cid, messages, movable))
            except (EOFError, KeyboardInterrupt):
                raise
            except Exception as exc:
                failures += 1
                report_error('lecture', exc, file['id'])
                self.tell(f'Fichier {label(file["name"])} ignore : format illisible ou acces impossible. Voir le journal (ref {digest(file["id"])[:10]}).')
        for file, cid, messages, movable in jobs:
            client = self.vault.data['clients'][cid]
            stale = (self.today - latest[cid]).days > config.inactive_days
            candidate = client['status'] != 'actif' or stale
            reason = client['status'] if client['status'] != 'actif' else f'aucun echange depuis plus de {config.inactive_days} jours'
            self.tell(f'{label(client["name"])} : {len(messages)} message(s), dernier echange {latest[cid].isoformat()} ; source {label(file["name"])}.')
            if not apply:
                if candidate:
                    self.tell(f'  Archive proposee : {reason}.')
                continue
            archive = candidate and self.yes(f'Archiver cet export ({reason}) ?')
            action = 'Archives' if archive else 'Conversations'
            if not self.yes(f'Creer/actualiser l export de {label(client["name"])} dans {action} ?'):
                continue
            try:
                parent = self.drive.folder(config.target, folder_label(client['name']) + ' - ' + cid[:8], 'client:' + cid)
                destination = self.drive.folder(parent, action, action)
                key = digest('|'.join((config.target, file['id'], cid, config.start.isoformat())))
                name = 'Conversation-' + digest(file['id'])[:10] + '-depuis-' + config.start.isoformat() + '.txt'
                self.drive.publish(destination, name, render(messages), key,
                                   self.vault.data['operations'], self.vault.save)
                self.tell('  Export enregistre sur Drive.')
                if move_originals and movable:
                    if self.yes('Deplacer aussi le fichier ORIGINAL entier (y compris les anciens messages) vers Originaux ?'):
                        originals = self.drive.folder(parent, 'Originaux', 'Originaux')
                        self.drive.move(file['id'], originals, config.source, file['_snapshot'])
                        self.tell('  Original deplace.')
                elif move_originals:
                    self.tell('  Original multi-clients conserve dans la source.')
            except (EOFError, KeyboardInterrupt):
                raise
            except Exception as exc:
                failures += 1
                report_error('ecriture', exc, file['id'])
                self.tell('  Operation Drive interrompue. Aucun nouvel essai automatique de deplacement ; relancez apres verification du journal.')
        if not apply:
            self.tell('Apercu termine : aucune ecriture sur Google Drive. Utilisez --apply pour confirmer les operations.')
        return failures
