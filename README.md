# Organisateur de conversations Google Drive

Classe vos sauvegardes **SMS XML** et vos exports **WhatsApp texte** par client
dans votre Google Drive professionnel. Fonctionne localement en Python sur
Windows et macOS Intel. Le code est public ; vos conversations et vos accès
Google restent en dehors du dépôt.

## Ce que fait le programme

- Lit les fichiers `.txt` et `.xml` placés directement dans un dossier Drive source.
- Comprend les SMS Backup & Restore en XML, même enregistrés en `.txt`, avec
  `address`, `date` Unix en millisecondes, `type="1"` reçu, `type="2"` envoyé,
  et `body`. Les retours à la ligne `&#10;` sont conservés.
- Comprend les exports WhatsApp Android/iOS français :
  `20/05/2026, 09:00 - Nom: Message` et `[20/05/26 09:00:00] Nom: Message`.
  Accepte aussi une date ISO `2026-05-20`. Messages sur plusieurs lignes acceptés.
- Ne retient que les messages du **20 mai 2026 à 00:00, heure de Paris, et après**.
- Demande le nom associé aux numéros inconnus. Vous pouvez relier plusieurs
  numéros au même client en choisissant `#1`, `#2`, etc. dans la liste proposée.
- Demande à quel numéro client attribuer chaque export WhatsApp : cela évite de
  prendre vos propres messages pour ceux d'un autre client. Pour un groupe,
  choisissez explicitement le client propriétaire de cette conversation ou ignorez-la.
- Propose d'archiver un export si le client est inactif/ex-client ou si son dernier
  message disponible dans cette session remonte à plus de 180 jours.
- Affiche un aperçu par défaut ; exige `oui` avant chaque export, actualisation,
  archivage et déplacement d'original. Appuyer sur Entrée signifie **non**.
- Signale les fichiers illisibles sans empêcher le traitement des autres fichiers.

Exemple de résultat sur Drive :

```text
Dossier destination choisi/
  Client Exemple - 12ab34cd/
    Conversations/
      Conversation-...-depuis-2026-05-20.txt
    Archives/
      Conversation-...-depuis-2026-05-20.txt
    Originaux/                  (déplacement optionnel)
```

Un export filtré est créé par fichier source et par client. Il conserve les
messages reçus **et** envoyés, leur date, heure et expéditeur.
Un même fichier source relancé actualise le même export grâce au registre local.
Deux sauvegardes source différentes restent deux exports distincts ; les messages
communs à plusieurs sauvegardes ne sont pas dédoublonnés entre ces exports.

## 1. Installer Python et le programme

Utilisez **Python 3.10 ou plus récent** ; Python 3.13 est conseillé. Vérifiez la
version de macOS acceptée par l'installateur Python choisi pour votre MacBook Air
2017. Le programme n'exige pas de processeur Apple Silicon.

Téléchargez le dépôt GitHub avec **Code → Download ZIP**, puis décompressez-le.
Ouvrez un terminal dans le dossier contenant ce README.

**Windows (PowerShell)** :

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m conversation_drive --help
```

**macOS (Terminal)** :

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install .
./.venv/bin/python -m conversation_drive --help
```

La suite utilise `python` pour alléger les exemples : remplacez-le par
`.\.venv\Scripts\python.exe` sous Windows ou `./.venv/bin/python` sous macOS.
Aucune activation PowerShell ni modification de la politique des scripts n'est nécessaire.
L'installation initiale télécharge les bibliothèques depuis PyPI.

## 2. Préparer l'accès Google professionnel

Cette étape peut nécessiter l'aide de votre administrateur informatique.

1. Dans un projet Google Cloud autorisé par votre entreprise, activez **Google Drive API**.
2. Configurez l'écran de consentement OAuth, de préférence **Interne** pour un
   projet Google Workspace appartenant à votre entreprise.
3. Créez un client OAuth de type **Application de bureau** et téléchargez son JSON.
   Suivez les recommandations Google pour des clients séparés selon la plateforme.
4. Préparez un dossier contenant vos exports SMS/WhatsApp et un dossier destination
   distinct. Vérifiez que le dossier destination est réservé aux personnes autorisées :
   les fichiers créés **héritent de ses droits**.
5. Lancez :

```bash
python -m conversation_drive init
python -m conversation_drive login
```

L'assistant demande l'adresse du compte professionnel, le chemin du JSON OAuth
et les liens des deux dossiers Drive. Le navigateur vous permet de sélectionner
le compte professionnel. Le programme vérifie que l'adresse connectée correspond
à celle configurée.

L'application demande le scope Google `https://www.googleapis.com/auth/drive`,
qui autorise techniquement l'accès à l'ensemble du Drive du compte. Il est
nécessaire ici pour parcourir et déplacer des fichiers déjà présents sans Picker.
Le programme limite ses traitements aux dossiers configurés. Votre administrateur
peut refuser cette autorisation ; aucun contournement n'est prévu.

Référence : [guide officiel OAuth et Python pour Google Drive](https://developers.google.com/workspace/drive/api/quickstart/python).

## 3. Vérifier puis classer

Pour un essai **local sans connexion Google**, les exemples sont fictifs :

```bash
python -m conversation_drive inspect examples/sms-fictifs.xml
python -m conversation_drive inspect examples/whatsapp-fictif.txt
```

Pour afficher l'aperçu du Drive :

```bash
python -m conversation_drive run
```

L'aperçu ne modifie aucun fichier sur Google Drive. Il peut mémoriser localement,
dans le registre chiffré, les noms et associations que vous saisissez.
L'application ignore les noms de contacts intégrés au XML et vous demande
l'association commerciale : un nom de contact ne prouve pas l'identité du client.

Pour enregistrer les exports, avec confirmation pour chacun :

```bash
python -m conversation_drive run --apply
```

Pour proposer **aussi** de déplacer les originaux mono-client :

```bash
python -m conversation_drive run --apply --move-originals
```

Le déplacement d'original a une confirmation distincte et intervient après
l'enregistrement de l'export. Le fichier original entier garde les messages
antérieurs au 20 mai. Un fichier SMS contenant plusieurs correspondants reste
dans la source, même si un seul correspondant passe le filtre de date.
Le programme ne supprime jamais les originaux.

Pour changer le seuil de suggestion ou la date :

```bash
python -m conversation_drive run --inactive-days 90 --start-date 2026-05-20
```

Une suggestion d'archive n'est pas une décision commerciale : elle repose sur
les fichiers disponibles dans cette session. Si vous refusez l'archive, vous
pouvez confirmer un export dans Conversations. Les autres exports déjà présents
sur Drive ne sont pas déplacés en bloc ; les fichiers traités sont proposés un à un.

## 4. Clients inactifs et ex-clients

```bash
python -m conversation_drive clients
python -m conversation_drive clients --number +33600000001 --status ex-client
python -m conversation_drive run --apply
```

Le numéro de cet exemple est fictif. Statuts possibles : `actif`, `inactif`, `ex-client`.
Changer un statut modifie seulement le registre local. Le classement sur Drive
nécessite toujours une exécution et une confirmation.

## Sécurité et données locales

- Le jeton OAuth et la clé de chiffrement sont conservés dans le gestionnaire
  d'identifiants Windows ou le trousseau macOS. Un coffre indisponible provoque
  l'arrêt ; aucun repli sur un fichier de secrets en clair.
- Le registre noms/numéros/état de reprise est chiffré avec Fernet. La perte du
  coffre ou de sa clé empêche sa lecture ; ne supprimez pas un registre illisible.
- Les conversations sont téléchargées et mises en forme en mémoire ; elles ne
  sont pas sauvegardées dans un fichier temporaire local par l'application.
- Les exports sur Drive restent du **texte lisible** par les personnes autorisées
  sur le dossier. Le nom du client est visible dans le nom du dossier.
- Les logs contiennent uniquement une étape, une catégorie d'erreur, un statut HTTP
  et une référence technique. Ils n'incluent ni noms, numéros, messages, jetons
  ni réponse HTTP brute. L'écran local montre les noms/numéros pour l'attribution.
- Aucune conversation n'est transmise à GitHub ou à un service d'IA par ce programme.

Profil par défaut :

| Système | Emplacement |
| --- | --- |
| Windows | `%LOCALAPPDATA%\ConversationsDrive` |
| macOS | `~/Library/Application Support/ConversationsDrive` |

Ce dossier contient `config.json`, `credentials.json`, `registry.enc` et
`errors.log` (rotation à 256 Ko, deux anciens journaux). Gardez-le hors des
dossiers publics et des dépôts Git. Les jetons restent dans le coffre natif.
Un autre profil peut être choisi avec `--profile CHEMIN` **avant** la commande.

Les profils sont locaux à chaque ordinateur et chaque compte système. Le registre
du PC n'est pas automatiquement partagé avec le Mac. Pour éviter des dossiers
clients doublonnés, utilisez un ordinateur principal pour classer un même ensemble
de sauvegardes. Ne lancez pas deux machines sur les mêmes fichiers simultanément.

## Erreurs et reprise

| Problème | Action |
| --- | --- |
| Connexion Google expirée/révoquée | Relancer `login` avec le compte professionnel. |
| Accès refusé / API désactivée | Vérifier les droits des dossiers, l'API et les règles Workspace avec l'informatique. |
| Coupure réseau / quota | Attendre puis relancer ; les identifiants réservés permettent de reprendre une création dont la réponse a été perdue. |
| Fichier XML/TXT illisible | Conserver l'original et refaire un export ; consulter la référence dans `errors.log`. |
| Coffre absent ou verrouillé | Déverrouiller la session/le trousseau ; ne pas effacer le registre. |
| Export ou dossier déplacé manuellement | Replacer l'élément à son emplacement géré avant de relancer. L'outil refuse d'écrire hors de son emplacement prévu. |
| Original modifié pendant les confirmations | Le déplacement est refusé si son empreinte ou sa version a changé. Refaire un aperçu. |
| Verrou après arrêt brutal | Fermer toutes les instances, puis retirer uniquement `running.lock` du profil. |

Arrêtez l'écriture des sauvegardes et les déplacements manuels pendant le traitement.
Drive ne fournit pas ici de verrou transactionnel : la vérification d'empreinte
est effectuée juste avant le déplacement, sans garantir l'absence de toute course
avec un autre programme. Une erreur peut survenir après une opération déjà
confirmée ; il n'y a pas d'annulation globale du lot.

## Formats et limites

UTF-8 ou UTF-16 avec BOM ; 25 Mio maximum par fichier. Les dossiers imbriqués ne
sont pas parcourus. Les SMS courts et numéros internationaux sont acceptés ;
les numéros français `06…`/`07…` sont normalisés en `+33…`.

Ne traite pas les MMS, pièces jointes, brouillons SMS, appels ou sauvegardes
WhatsApp chiffrées (`crypt14`, `crypt15`, espace caché WhatsApp sur Drive).
Le XML incomplet, les entités XML, les types SMS inconnus et les dates mal formées
font refuser le fichier entier pour éviter un export partiel silencieux.
Les dates WhatsApp ambiguës sont lues en **jour/mois/année**.

## Validation et développement

```bash
python -m unittest discover -s tests -v
python -m pip check
```

Les tests utilisent des données fictives et un Drive simulé. La configuration
GitHub Actions prévoit Windows et macOS Intel, Python 3.10/3.13/3.14.
La livraison a été vérifiée localement sur Windows ; les accès OAuth/Drive réels,
le trousseau macOS et votre MacBook Air 2017 restent à vérifier sur vos comptes et machines.

Les choix techniques sont dans `docs/superpowers/specs/` ; le plan et le journal
de validation sont dans `docs/superpowers/`.
