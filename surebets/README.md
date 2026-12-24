# Détecteur de surebets (Belgique)

Compare les cotes de bookmakers belges et signale les surebets, avec les mises
exactes. **Il ne parie jamais** : on place les paris soi-même.
Python 3.10 ou plus, rien d'autre à installer.

## Installation

1. Créer un compte gratuit sur <https://oddspapi.io/pricing> et copier la clé.
2. Créer un fichier `.env` à la racine du dépôt (ignoré par git) :

```
ODDSPAPI_KEY=...
# Facultatif, pour les alertes :
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

## Commandes (à la racine du dépôt)

| Commande | À quoi elle sert | Coût |
|---|---|---|
| `python -m surebets compte` | Quota restant, bookmakers ouverts | gratuit |
| `python -m surebets tournois belg` | Identifiant d'un championnat | 1 requête par jour |
| `python -m surebets historique 17 8 --jours 30` | Surebets des matchs passés : combien, quelle marge, quelle durée | 1 par championnat, puis gratuit |
| `python -m surebets scan 17 8 --mise 100` | Surebets du moment | 7 pour 5 championnats, +2 au plus |

17 = Premier League, 8 = LaLiga. L'offre gratuite donne 250 requêtes par mois.

## Bookmakers

Unibet, Napoleon, Bingoal, Scooore, betFIRST, Betcenter, Golden Palace,
Starcasino. Selon OddsPapi, ces deux derniers ont les mêmes cotes : un seul est
demandé. Ladbrokes.be, Circus.be et Bwin.be ne sont pas couverts.

## Ce qu'il faut savoir

- Seuls les paris dont les issues se complètent sont comparés (1X2, plus/moins,
  handicap, les deux marquent, remboursé si nul, pair/impair).
- Une marge de plus de 8 % est marquée « À VÉRIFIER » : presque toujours une
  cote erronée, que le bookmaker peut annuler.
- Toujours revérifier **toutes** les cotes sur les sites avant de miser : si l'une
  change après le premier pari, il n'y a plus de gain garanti.
- `historique` suppose qu'on aurait eu chaque cote à temps : c'est un maximum.

Tests : `python -m pytest surebets/tests`
