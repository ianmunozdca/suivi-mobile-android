# Conversation Organizer Implementation Plan

**Goal:** livrer un outil Python local sûr, testé et publiable sur GitHub.
**Architecture:** parsing pur, registre chiffré, adaptateur Drive et orchestration
avec confirmations. Aucun accès Google requis pour les tests.
**Tech Stack:** Python 3.10+, google-api-python-client, OAuth, keyring,
cryptography, defusedxml, tzdata, unittest.
**Spec:** ../specs/2026-12-08-conversations-design.md

## Global Constraints
- 20 mai 2026 inclus ; dates Europe/Paris.
- Aperçu sans écriture Drive ; confirmations explicites en mode --apply.
- Pas de données réelles dans les exemples ou les logs.
- Windows et macOS ; Python >=3.10.

## Review Focus
- XML tronqué/entités et types SMS inconnus : refuser le fichier.
- Messages envoyés : les rattacher à address, sans perdre la direction.
- Date frontière et changement de fuseau : filtrer en heure locale.
- Réponse de création perdue : reprendre avec le même ID et vérifier l'empreinte.
- Refus, erreurs partielles et sauvegarde multi-clients : aucun déplacement indu.

## Task 1 — Lecture et répartition
Files: conversation_drive/parsing.py, tests/test_parsing.py.
Interface: parse_backup(bytes, timezone) -> Backup ; group_messages(Backup,
start_date, conversation_phone) -> dict[str, list[Message]].
- [x] Écrire et exécuter les tests de formats, sécurité et date frontière.
- [x] Implémenter puis exécuter python -m unittest discover -s tests -v.

## Task 2 — Sécurité, Drive et confirmations
Files: security.py, drive.py, organizer.py, tests/test_organizer.py, test_security.py.
Interfaces: Vault.load/save ; Drive.list_children/read/folder/publish/move ;
Organizer.run(config, apply=False, move_originals=False) -> failure_count.
- [x] Tests : aperçu, refus, archives, multi-clients, reprise, erreurs isolées.
- [x] Implémenter stockage, OAuth et adaptateur avec limites et logs sobres.
- [x] Exécuter la suite complète, vérifier les effets via un Drive en mémoire.

## Task 3 — Livraison
Files: cli.py, pyproject.toml, README.md, examples/, .github/workflows/tests.yml.
- [x] Fournir un assistant de configuration, commandes de lancement et démo locale.
- [x] Vérifier installation, démo, tests, compilation et contenu livré.
- [x] Relecture indépendante puis corrections nécessaires et vérification finale.
- [ ] Publier sur le dépôt existant choisi par l'utilisateur et fournir le ZIP.

Décision de publication : l'utilisateur a explicitement choisi le dépôt public
existant suivi-mobile-android ; cela remplace la proposition initiale de dépôt privé.
