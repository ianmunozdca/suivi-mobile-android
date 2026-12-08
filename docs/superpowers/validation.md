# Validation de livraison — 8 décembre 2026

- Installation dans un environnement virtuel Windows depuis pyproject.toml.
- 36 tests unittest passent après correction des points de relecture.
- Vérification pip check : aucune dépendance incompatible.
- Démonstration locale SMS XML : 3 messages, 2 correspondants ; WhatsApp :
  2 messages à partir du 20 mai, attribution client explicitement requise.
- Relecture indépendante : empêcher une mise à jour si un export a été déplacé
  manuellement et recontrôler le contenu/version d'un original avant déplacement.
- Tests de régression ajoutés ; limites de concurrence décrites dans le README.
- Une intention persistée permet également de reprendre un déplacement d'archive
  dont la réponse réseau a été perdue, sans accepter un autre emplacement manuel.
- Aucune connexion au Drive de l'utilisateur ni déplacement de données réelles.
- Aucun identifiant réel fourni dans la conversation n'est utilisé dans les fixtures.
- Contrôles OAuth, coffre natif et Google Drive réels à effectuer lors du paramétrage.

Décisions de réalisation : exécution locale, aperçus par défaut, pas de suppression,
aucune publication de secrets. L'utilisateur a choisi le dépôt public existant
`ianmunozdca/suivi-mobile-android` pour la publication du code.
