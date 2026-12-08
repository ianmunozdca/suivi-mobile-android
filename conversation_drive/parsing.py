"""Lecteurs stricts : un fichier invalide n'est jamais traite partiellement."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from defusedxml.ElementTree import fromstring

MAX_BYTES = 25 * 1024 * 1024


class ParseError(ValueError):
    """Message volontairement depourvu du contenu prive du fichier."""


@dataclass(frozen=True)
class Message:
    at: datetime
    sender: str
    text: str
    direction: str = 'conversation'
    number: str = ''


@dataclass(frozen=True)
class Backup:
    kind: str
    messages: tuple[Message, ...]


def phone(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r'\+?[\d\s().-]+', value):
        raise ParseError('Numero de telephone invalide.')
    value = re.sub(r'[\s().-]', '', value)
    if value.startswith('00'):
        value = '+' + value[2:]
    if re.fullmatch(r'0[1-9]\d{8}', value):
        value = '+33' + value[1:]
    if not re.fullmatch(r'\+?\d{3,15}', value):
        raise ParseError('Numero de telephone invalide.')
    return value


def parse_backup(data: bytes, tz: str = 'Europe/Paris') -> Backup:
    if len(data) > MAX_BYTES:
        raise ParseError('Fichier trop volumineux (maximum 25 Mio).')
    try:
        text = data.decode('utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
    except UnicodeError:
        raise ParseError('Encodage illisible : utilisez UTF-8 ou UTF-16 avec BOM.') from None
    if not text.strip() or '\x00' in text or '\ufffd' in text:
        raise ParseError('Fichier vide ou endommage.')
    zone = ZoneInfo(tz)
    if text.lstrip().startswith('<'):
        return _sms(text.strip(), zone)
    return _whatsapp(text, zone)


def _sms(text: str, zone: ZoneInfo) -> Backup:
    try:
        # Also accept consecutive <sms/> fragments, as in the supplied example.
        if re.match(r'^<sms\s', text):
            text = '<smses>' + text + '</smses>'
        root = fromstring(text, forbid_dtd=True, forbid_entities=True, forbid_external=True)
        if root.tag != 'smses':
            raise ValueError()
        rows = list(root)
        if 'count' in root.attrib and int(root.attrib['count']) != len(rows):
            raise ValueError()
        messages = []
        for row in rows:
            if row.tag != 'sms' or list(row):
                raise ValueError()
            number = phone(row.attrib['address'])
            kind = row.attrib['type']
            if kind not in ('1', '2'):
                raise ValueError()
            stamp = int(row.attrib['date'])
            if stamp < 0:
                raise ValueError()
            at = datetime.fromtimestamp(stamp / 1000, timezone.utc).astimezone(zone)
            messages.append(Message(at, number if kind == '1' else 'Moi',
                                    row.attrib['body'], 'recu' if kind == '1' else 'envoye', number))
    except Exception:
        raise ParseError('SMS XML invalide, tronque ou non pris en charge (SMS recus/envoyes uniquement).') from None
    if not messages:
        raise ParseError('Aucun SMS dans ce fichier.')
    return Backup('sms', tuple(messages))


_DATE = r'(?:\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2})'
_HEADER = re.compile(r'^\[?(' + _DATE + r')[,\s]+(\d{1,2}:\d{2}(?::\d{2})?)\]?\s*(?:-\s*)?(.*)$')
_DATE_START = re.compile(r'^\[?\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}')


def _whatsapp(text: str, zone: ZoneInfo) -> Backup:
    messages: list[Message] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        clean = line.lstrip('\u200e\u200f\ufeff').replace('\u202f', ' ').replace('\u00a0', ' ')
        match = _HEADER.match(clean)
        if match:
            day, clock, body = match.groups()
            try:
                fmt = '%Y-%m-%d' if '-' in day else ('%d/%m/%Y' if len(day.split('/')[-1]) == 4 else '%d/%m/%y')
                at = datetime.strptime(day + ' ' + clock, fmt + (' %H:%M:%S' if clock.count(':') == 2 else ' %H:%M')).replace(tzinfo=zone)
            except ValueError:
                raise ParseError(f'Date ou heure invalide a la ligne {lineno}.') from None
            if ': ' in body:
                sender, body = body.split(': ', 1)
                sender = sender.strip().lstrip('\u200e\u200f')
            else:
                sender = ''  # WhatsApp system notice, kept in its conversation.
            messages.append(Message(at, sender, body))
        elif _DATE_START.match(clean):
            raise ParseError(f'Entete de message invalide a la ligne {lineno}.')
        elif messages:
            messages[-1] = replace(messages[-1], text=messages[-1].text + '\n' + line)
        elif line.strip():
            raise ParseError(f'Format texte non reconnu a la ligne {lineno}.')
    if not messages:
        raise ParseError('Aucun message reconnu.')
    return Backup('whatsapp', tuple(messages))


def group_messages(backup: Backup, start: date, conversation_phone: str = '') -> dict[str, list[Message]]:
    if backup.kind == 'whatsapp' and not conversation_phone:
        raise ParseError('Attribuez explicitement la conversation WhatsApp a un numero client.')
    groups: dict[str, list[Message]] = defaultdict(list)
    for message in backup.messages:
        if message.at.date() >= start:
            number = message.number if backup.kind == 'sms' else phone(conversation_phone)
            groups[number].append(message)
    return dict(groups)


def render(messages: list[Message]) -> bytes:
    return ''.join(f'[{m.at.isoformat(timespec="seconds")}] {m.direction} | {m.sender or "Systeme"}: {m.text}\n'
                   for m in sorted(messages, key=lambda x: x.at)).encode('utf-8')
