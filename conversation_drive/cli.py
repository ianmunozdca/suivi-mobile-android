"""Commandes utilisateur ; les erreurs brutes ne sont jamais affichees."""
from __future__ import annotations

import argparse
import json
import logging
import re
from datetime import date, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from .drive import Drive, DriveError, connect
from .organizer import Config, Organizer, label, report_error
from .parsing import MAX_BYTES, ParseError, group_messages, parse_backup, phone
from .security import SecurityError, Vault, atomic_write, exclusive_run, profile_dir


def folder_id(value):
    value = value.strip()
    if value.startswith('https://'):
        parsed = urlparse(value)
        if parsed.hostname != 'drive.google.com':
            raise ValueError('Utilisez une URL de dossier Google Drive.')
        match = re.fullmatch(r'/drive/(?:u/\d+/)?folders/([A-Za-z0-9_-]+)', parsed.path.rstrip('/'))
        if not match:
            raise ValueError('URL de dossier Google Drive invalide.')
        value = match.group(1)
    if not re.fullmatch(r'[A-Za-z0-9_-]{5,}', value):
        raise ValueError('Identifiant de dossier Drive invalide.')
    return value


def configure_logs(directory):
    directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(directory / 'errors.log', maxBytes=256_000, backupCount=2, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    logger = logging.getLogger('conversation_drive')
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    # External libraries must not print raw HTTP bodies or OAuth responses.
    for name in ('googleapiclient', 'google.auth', 'google_auth_httplib2', 'oauthlib', 'requests_oauthlib'):
        logging.getLogger(name).handlers = [logging.NullHandler()]
        logging.getLogger(name).propagate = False
        logging.getLogger(name).setLevel(logging.CRITICAL)


def initialize(directory):
    print('Configuration locale. Aucun fichier ne sera deplace pendant cette etape.')
    print('Les exports heriteront des droits du dossier destination : choisissez un dossier professionnel confidentiel.')
    expected_email = input('Adresse Google professionnelle a utiliser : ').strip()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', expected_email):
        raise ValueError('Adresse e-mail invalide.')
    credentials = Path(input('Chemin du JSON OAuth de type Application de bureau : ').strip().strip('"')).expanduser()
    raw = credentials.read_bytes()
    info = json.loads(raw)
    installed = info.get('installed', {})
    if not installed.get('client_id') or installed.get('auth_uri') != 'https://accounts.google.com/o/oauth2/auth' or installed.get('token_uri') != 'https://oauth2.googleapis.com/token':
        raise ValueError('Le fichier doit etre un JSON OAuth Desktop Google officiel.')
    source = folder_id(input('Dossier source des backups (URL ou ID) : '))
    target = folder_id(input('Dossier destination des clients (URL ou ID) : '))
    if source == target:
        raise ValueError('Source et destination doivent etre differentes.')
    config = {'source': source, 'target': target, 'start': '2026-05-20',
              'timezone': 'Europe/Paris', 'inactive_days': 180, 'expected_email': expected_email}
    if (directory / 'config.json').exists():
        if input('Remplacer la configuration locale existante ? [oui/NON] : ').strip().casefold() != 'oui':
            print('Configuration conservee.')
            return 0
    # Initialize the secure vault before saving configuration; never fall back to plaintext.
    Vault(directory).save()
    atomic_write(directory / 'credentials.json', raw)
    atomic_write(directory / 'config.json', json.dumps(config, indent=2).encode('utf-8'))
    print('Configuration enregistree. Lancez : python -m conversation_drive login')
    return 0


def load_config(directory, args):
    path = directory / 'config.json'
    if not path.exists():
        raise ValueError('Configuration absente. Lancez d abord : python -m conversation_drive init')
    raw = json.loads(path.read_text(encoding='utf-8'))
    start = date.fromisoformat(getattr(args, 'start_date', None) or raw['start'])
    days = getattr(args, 'inactive_days', None)
    days = raw['inactive_days'] if days is None else days
    if not isinstance(days, int) or days < 1:
        raise ValueError('Le delai d inactivite doit etre un entier positif.')
    ZoneInfo(raw['timezone'])
    return Config(folder_id(raw['source']), folder_id(raw['target']), start, raw['timezone'], days), raw['expected_email']


def checked_connection(vault, directory, expected_email):
    service = connect(vault, directory / 'credentials.json')
    actual = service.about().get(fields='user(emailAddress)').execute(num_retries=2)['user']['emailAddress']
    if actual.casefold() != expected_email.casefold():
        raise DriveError('Le compte Google connecte ne correspond pas au compte professionnel configure. Relancez login.')
    return service


def inspect_local(args):
    with Path(args.file).open('rb') as stream:
        data = stream.read(MAX_BYTES + 1)
    backup = parse_backup(data, args.timezone)
    print(f'Format {backup.kind} : {len(backup.messages)} message(s) au total.')
    if backup.kind == 'whatsapp' and not args.phone:
        count = sum(m.at.date() >= args.start_date for m in backup.messages)
        print(f'{count} message(s) depuis le {args.start_date.isoformat()}. Attribution client requise sur Drive.')
    else:
        groups = group_messages(backup, args.start_date, args.phone or '')
        print(f'{sum(map(len, groups.values()))} message(s) depuis le {args.start_date.isoformat()}, {len(groups)} correspondant(s).')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Classement des conversations SMS XML et WhatsApp dans Google Drive.')
    parser.add_argument('--profile', type=Path, default=None, help='Dossier de configuration locale (option avant la commande).')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('init', help='Configurer les dossiers et le compte professionnel.')
    sub.add_parser('login', help='Connecter/reconnecter le compte Google.')
    run = sub.add_parser('run', help='Apercu ; --apply demande les confirmations avant ecriture.')
    run.add_argument('--apply', action='store_true')
    run.add_argument('--move-originals', action='store_true')
    run.add_argument('--start-date', help='Date incluse au format YYYY-MM-DD (2026-05-20 par defaut).')
    run.add_argument('--inactive-days', type=int, help='Delai avant proposition d archive (180 par defaut).')
    clients = sub.add_parser('clients', help='Lister les clients ou modifier un statut local.')
    clients.add_argument('--number', help='Numero connu du client a modifier.')
    clients.add_argument('--status', choices=['actif', 'inactif', 'ex-client'])
    inspect = sub.add_parser('inspect', help='Verifier un fichier local sans connexion ni sauvegarde de son contenu.')
    inspect.add_argument('file')
    inspect.add_argument('--phone', help='Numero du client pour une conversation WhatsApp.')
    inspect.add_argument('--start-date', type=date.fromisoformat, default=date(2026, 5, 20))
    inspect.add_argument('--timezone', default='Europe/Paris')
    args = parser.parse_args(argv)
    directory = (args.profile or profile_dir()).expanduser().resolve()
    try:
        if args.command == 'inspect':
            return inspect_local(args)
        configure_logs(directory)
        with exclusive_run(directory):
            if args.command == 'init':
                return initialize(directory)
            config, expected_email = load_config(directory, args)
            vault = Vault(directory)
            if args.command == 'clients':
                if args.number or args.status:
                    if not args.number or not args.status:
                        raise ValueError('Precisez ensemble --number et --status.')
                    cid = vault.data['contacts'].get(phone(args.number))
                    if not cid:
                        raise ValueError('Numero absent du registre local.')
                    vault.data['clients'][cid]['status'] = args.status
                    vault.save()
                    print('Statut local mis a jour. Les deplacements necessitent encore run --apply et vos confirmations.')
                else:
                    for cid, client in vault.data['clients'].items():
                        print(f'{cid[:8]} : {label(client["name"])} ({client["status"]})')
                return 0
            if args.command == 'login':
                vault.save_token('')
                checked_connection(vault, directory, expected_email)
                print('Compte professionnel connecte ; jeton sauvegarde dans le coffre du systeme.')
                return 0
            if args.move_originals and not args.apply:
                raise ValueError('--move-originals requiert --apply. Les confirmations restent obligatoires.')
            service = checked_connection(vault, directory, expected_email)
            drive = Drive(service, vault.data['operations'], vault.save, managed_root=config.target)
            today = datetime.now(ZoneInfo(config.timezone)).date()
            print(f'Compte professionnel verifie. Filtre : depuis le {config.start.isoformat()} inclus.')
            failures = Organizer(drive, vault, today=today).run(config, args.apply, args.move_originals)
            print(f'Traitement termine ; {failures} fichier(s)/operation(s) en erreur. Journal : {directory / "errors.log"}')
            return 1 if failures else 0
    except (EOFError, KeyboardInterrupt):
        print('\nOperation arretee. Les operations Drive deja confirmees restent appliquees.')
        return 130
    except (SecurityError, DriveError, ParseError, ValueError) as exc:
        report_error('commande', exc)
        # ValueError may contain JSON snippets, dates or paths: display only our known types.
        if isinstance(exc, (SecurityError, DriveError, ParseError)):
            print('Erreur : ' + str(exc))
        else:
            print('Erreur : configuration ou parametre invalide. Verifiez les chemins, dossiers, dates et le JSON OAuth.')
        return 1
    except Exception as exc:
        report_error('commande', exc)
        print('Erreur : operation impossible. Verifiez la connexion, les droits Google et le journal errors.log.')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
