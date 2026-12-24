"""Client de l'API OddsPapi v4 (https://oddspapi.io/docs).

La clé vient de ODDSPAPI_KEY (variable d'environnement ou fichier .env à la
racine). OddsPapi ne l'accepte que dans l'adresse : aucun message d'erreur
d'ici ne montre donc l'adresse appelée.
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent
DONNEES = RACINE / "donnees"
BASE = "https://api.oddspapi.io/v4"

# Attente minimale entre deux appels, en secondes (doc OddsPapi, avec une marge).
ATTENTES = {"odds": 0.3, "historical-odds": 3.2}
ATTENTE_DEFAUT = 0.6

# Bookmakers belges d'OddsPapi. Même groupe = mêmes cotes selon leur doc :
# pas de surebet possible entre eux, on n'en demande qu'un.
BOOKMAKERS = {
    "unibet.be": "unibet.be",
    "napoleonsports.be": "napoleonsports.be",
    "bingoal.be": "bingoal.be",
    "scooore.be": "scooore.be",
    "betfirst.be": "betsson",
    "betcenter.be": "cashpoint",
    "goldenpalacesports.be": "lottoland",
    "starcasino.be": "lottoland",
}


class ErreurApi(Exception):
    pass


def charger_env(chemin=RACINE.parent / ".env"):
    if chemin.exists():
        for ligne in chemin.read_text(encoding="utf-8").splitlines():
            nom, egal, valeur = ligne.partition("=")
            if egal and not nom.strip().startswith("#"):
                os.environ.setdefault(nom.strip(), valeur.strip().strip("\"'"))


def un_par_groupe(bookmakers):
    """Retire les bookmakers qui ont les mêmes cotes qu'un autre déjà choisi."""
    vus, gardes = set(), []
    for b in bookmakers:
        groupe = BOOKMAKERS.get(b, b)
        if groupe not in vus:
            vus.add(groupe)
            gardes.append(b)
    return gardes


class OddsPapi:
    def __init__(self, cle=None, dossier=DONNEES):
        self.cle = cle or os.environ.get("ODDSPAPI_KEY", "")
        if not self.cle:
            raise ErreurApi("Clé absente : définir ODDSPAPI_KEY (voir surebets/README.md)")
        self.dossier = Path(dossier)
        self._dernier = {}

    def _appel(self, chemin, **params):
        params = {k: v for k, v in params.items() if v is not None}
        adresse = f"{BASE}/{chemin}?" + urllib.parse.urlencode({**params, "apiKey": self.cle})
        attente = ATTENTES.get(chemin, ATTENTE_DEFAUT)
        for essai in range(3):
            reste = self._dernier.get(chemin, 0) + attente - time.monotonic()
            if reste > 0:
                time.sleep(reste)
            try:
                with urllib.request.urlopen(adresse, timeout=60) as reponse:
                    return json.load(reponse)
            except urllib.error.HTTPError as e:
                try:
                    detail = json.loads(e.read()).get("error", {})
                except (ValueError, AttributeError):
                    detail = {}
                code = detail.get("code", "")
                if code == "RATE_LIMITED" and essai < 2:
                    time.sleep(attente * 2)
                    continue
                message = f"{chemin} : HTTP {e.code} {code} {detail.get('message', '')}"
                raise ErreurApi(message.strip()) from None
            except (urllib.error.URLError, TimeoutError) as e:
                raison = getattr(e, "reason", "délai dépassé")
                raise ErreurApi(f"{chemin} : réseau ({raison})") from None
            finally:
                self._dernier[chemin] = time.monotonic()

    def _garde(self, nom, duree_s, lire):
        """Relit le disque si la copie est assez récente (duree_s=None : toujours)."""
        fichier = self.dossier / f"{nom}.json"
        if fichier.exists() and (
            duree_s is None or time.time() - fichier.stat().st_mtime < duree_s
        ):
            return json.loads(fichier.read_text(encoding="utf-8"))
        valeur = lire()
        self.dossier.mkdir(parents=True, exist_ok=True)
        fichier.write_text(json.dumps(valeur), encoding="utf-8")
        return valeur

    def abonnement(self):
        """L'abonnement actif (gratuit : cet appel n'est jamais compté)."""
        compte = self._appel("account")
        for a in compte.get("subscriptions", []):
            if a.get("is_active"):
                return a
        raise ErreurApi("Aucun abonnement actif sur ce compte")

    def marches(self):
        liste = self._garde("marches", 30 * 86400, lambda: self._appel("markets"))
        return {str(m["marketId"]): m for m in liste}

    def tournois(self, sport):
        return self._garde(
            f"tournois_{sport}", 86400, lambda: self._appel("tournaments", sportId=sport)
        )

    def matchs(self, **filtres):
        return self._appel("fixtures", **filtres)

    def cotes_tournois(self, bookmaker, tournois):
        """Tous les matchs à venir d'au plus 5 tournois : 1 requête."""
        r = self._appel(
            "odds-by-tournaments",
            bookmaker=bookmaker,
            tournamentIds=",".join(map(str, tournois)),
        )
        return [r] if isinstance(r, dict) else r

    def historique(self, match, bookmakers):
        """Toutes les cotes d'un match terminé, 3 bookmakers au plus : gratuit."""
        nom = f"historique_{match}_{'_'.join(sorted(bookmakers))}"
        return self._garde(
            nom,
            None,
            lambda: self._appel(
                "historical-odds", fixtureId=match, bookmakers=",".join(bookmakers)
            ),
        )
