"""Cherche les surebets dans les réponses d'OddsPapi. Aucun accès réseau ici."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from .calcul import Offre, marge, meilleures_offres

# Seulement les paris dont les issues se complètent exactement : sur « score
# exact » ou « premier buteur », une issue manquante ferait un faux surebet.
TYPES_SURS = {
    "1x2", "moneyline", "totals", "spreads", "bothteamsscore", "drawnobet", "oddeven",
}

# Au-delà, c'est presque toujours une cote erronée ou périmée.
MARGE_SUSPECTE = 0.08


@dataclass(frozen=True)
class Surebet:
    match: str
    debut: str
    marche: dict
    meilleures: dict  # nom de l'issue -> Offre
    marge: float

    @property
    def suspect(self):
        un_seul = len({o.bookmaker for o in self.meilleures.values()}) == 1
        return un_seul or self.marge > MARGE_SUSPECTE


@dataclass(frozen=True)
class Fenetre:
    """Un surebet du passé : quand il est apparu, combien de temps il a tenu."""

    match: str
    marche: dict
    debut: datetime
    fin: datetime
    marge_max: float
    bookmakers: tuple

    @property
    def duree_s(self):
        return (self.fin - self.debut).total_seconds()

    @property
    def suspect(self):
        return len(set(self.bookmakers)) == 1 or self.marge_max > MARGE_SUSPECTE


def instant(texte):
    return datetime.fromisoformat(texte.replace("Z", "+00:00"))


def nom_marche(m):
    ligne = f" {m['handicap']:g}" if m.get("handicap") else ""
    return f"{m['marketName']}{ligne} ({m['period']})"


def marche_sur(m):
    return bool(m) and not m.get("playerProp") and m.get("marketType") in TYPES_SURS


def _issues(m):
    return {str(o["outcomeId"]): o["outcomeName"] for o in m["outcomes"]}


def surebets_actuels(reponses, marches, marge_min=0.0, maintenant=None):
    """`reponses` : les matchs rendus par odds-by-tournaments, tous bookmakers mêlés."""
    offres = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    debuts = {}
    for match in reponses:
        if match.get("statusId") != 0:
            continue
        if maintenant and instant(match["startTime"]) <= maintenant:
            continue
        ident = match["fixtureId"]
        debuts[ident] = match["startTime"]
        for bookmaker, b in (match.get("bookmakerOdds") or {}).items():
            if not b.get("bookmakerIsActive") or b.get("suspended"):
                continue
            for id_marche, m in b["markets"].items():
                if not m.get("marketActive") or not marche_sur(marches.get(id_marche)):
                    continue
                for issue, o in m["outcomes"].items():
                    p = o["players"].get("0")
                    if p and p.get("active") and p.get("price"):
                        offres[ident][id_marche][issue].append(
                            Offre(p["price"], bookmaker, b.get("fixturePath") or "",
                                  p.get("changedAt") or "", p.get("limit"))
                        )
    trouves = []
    for ident, par_marche in offres.items():
        for id_marche, par_issue in par_marche.items():
            m = marches[id_marche]
            noms = _issues(m)
            meilleures = meilleures_offres({n: par_issue.get(i, []) for i, n in noms.items()})
            if not meilleures:
                continue
            g = marge(o.cote for o in meilleures.values())
            if g > marge_min:
                trouves.append(Surebet(ident, debuts[ident], m, meilleures, g))
    return sorted(trouves, key=lambda s: -s.marge)


def fenetres_passees(match, debut_match, reponses, marches, marge_min=0.0):
    """Rejoue les cotes d'un match terminé, jusqu'au coup d'envoi seulement."""
    coup_envoi = instant(debut_match)
    evenements = defaultdict(list)
    for r in reponses:
        for bookmaker, b in (r.get("bookmakers") or {}).items():
            for id_marche, m in b["markets"].items():
                if not marche_sur(marches.get(id_marche)):
                    continue
                for issue, o in m["outcomes"].items():
                    for p in o["players"].get("0", []):
                        t = instant(p["createdAt"])
                        if t < coup_envoi:
                            cote = p["price"] if p.get("active") else None
                            evenements[id_marche].append((t, issue, bookmaker, cote))

    fenetres = []
    for id_marche, liste in evenements.items():
        m = marches[id_marche]
        issues = list(_issues(m))
        cotes = {i: {} for i in issues}
        ouverte = None  # (début, marge max, bookmakers)
        liste.sort(key=lambda e: e[0])
        for n, (t, issue, bookmaker, cote) in enumerate(liste):
            if issue in cotes:
                cotes[issue][bookmaker] = cote
            if n + 1 < len(liste) and liste[n + 1][0] == t:
                continue  # changements simultanés : on juge une fois tous lus
            meilleures = meilleures_offres(
                {i: [Offre(c, b) for b, c in cotes[i].items() if c] for i in issues}
            )
            g = marge(o.cote for o in meilleures.values()) if meilleures else -1
            if g > marge_min:
                if ouverte is None:
                    ouverte = (t, -1, ())
                if g > ouverte[1]:
                    ouverte = (ouverte[0], g, tuple(o.bookmaker for o in meilleures.values()))
            elif ouverte:
                fenetres.append(Fenetre(match, m, ouverte[0], t, ouverte[1], ouverte[2]))
                ouverte = None
        if ouverte:
            fenetres.append(Fenetre(match, m, ouverte[0], coup_envoi, ouverte[1], ouverte[2]))
    return fenetres
