# Classement des conversations dans Google Drive

## Demande
Programme Python local Windows/macOS, source sur GitHub, lecture Google Drive,
association des numéros inconnus à un client, exports par client depuis le
20 mai 2026 inclus, proposition d'archives et confirmation avant écriture.
L'exemple fourni est du SMS Backup & Restore XML : adresse du correspondant,
horodatage Unix en millisecondes, type 1 reçu / type 2 envoyé et corps XML échappé.
Aucune donnée réelle de cet exemple ne doit entrer dans le dépôt.

## Choix de réalisation
Application en ligne de commande française, Python >=3.10, OAuth Desktop.
Une application web ajouterait un serveur contenant des conversations ; le
programme local permet de garder les secrets dans le coffre du système.
Une synchronisation automatique est écartée : la demande impose des confirmations.
Ces choix sont des choix de réalisation, pas des préférences exprimées par l'utilisateur.

## Traitement
- Lire seulement les enfants directs du dossier source choisi, .txt et .xml.
- SMS XML complet ou fragments : un export par client, les deux directions conservées.
- WhatsApp Android/iOS .txt : un export représente une conversation ; demander
  explicitement le numéro du client auquel attribuer ce fichier (pas de déduction
  à partir de l'expéditeur, qui peut être l'utilisateur ou un groupe).
- Dates texte françaises jour/mois/année et ISO ; fuseau Europe/Paris configurable.
- Fichier mal formé : le signaler et le laisser entièrement intact.
- Aperçu par défaut ; --apply requiert encore une confirmation pour chaque export.
- Créer des dossiers client identifiés par un identifiant stable, sans téléphone
  dans le nom. Un seul dossier client ; sous-dossier Conversations ou Archives.
- Inactivité configurable (180 jours par défaut), calculée sur le dernier message
  disponible de ce client dans les fichiers de la session ; simple proposition.
- Statut actif/inactif/ex-client choisi par l'utilisateur, modifiable via commande.
- Générer un export filtré, sans supprimer ni modifier le contenu original.
- Déplacement optionnel d'un original mono-client vers Originaux, confirmation
  distincte. Un backup SMS multi-clients reste dans la source.
- Les archives concernent chaque export confirmé, pas tous les anciens fichiers
  du Drive. L'application n'invente pas de classement commercial automatique.
- Réexécution : empreinte du contenu et clé logique dans appProperties Drive,
  identifiant Drive préalloué enregistré avant création pour reprendre après erreur.
- Refuser plusieurs exécutions simultanées depuis le même profil ; ne pas lancer
  deux machines simultanément sur les mêmes dossiers.

## Sécurité et limites
OAuth avec scope drive nécessaire pour lire et déplacer des fichiers existants
sans Picker ; ce scope donne techniquement accès au Drive entier. Le code se
limite aux deux dossiers configurés. L'administrateur Workspace peut le bloquer.
Chiffrement Fernet du registre ; clé et jeton OAuth en keyring natif exclusivement.
Pas de messages, noms, numéros, chemins ou erreurs HTTP brutes dans les logs.
Téléchargements et exports en mémoire ; taille maximale 25 Mio.
Le contenu sur Drive est un export texte lisible, soumis aux droits hérités du
dossier destination : vérifier ce dossier au paramétrage. Aucun partage ajouté.
Pas de sauvegarde WhatsApp chiffrée, MMS ou pièces jointes ; pas de récupération
automatique dans l'espace caché de WhatsApp. XML ambigu ou corrompu refusé.
Validation locale sur Windows ; macOS et Google réels nécessitent une connexion
sur la machine de l'utilisateur. Le coffre doit rester disponible et déverrouillé.
