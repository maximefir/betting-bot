"""Mathématiques d'un surebet. Aucun accès réseau ici."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Offre:
    """Une cote proposée par un bookmaker sur une issue."""

    cote: float
    bookmaker: str
    lien: str = ""
    change_le: str = ""
    mise_max: float | None = None


@dataclass(frozen=True)
class Mise:
    issue: str
    offre: Offre
    montant: float


def marge(cotes):
    """Gain garanti par euro misé : 0.02 = 2 %. Négatif : pas de surebet."""
    cotes = list(cotes)
    if len(cotes) < 2 or any(c <= 1 for c in cotes):
        return -1.0
    return 1 / sum(1 / c for c in cotes) - 1


def meilleures_offres(offres_par_issue):
    """La meilleure cote de chaque issue ; None si une issue n'est pas couverte."""
    if not offres_par_issue or any(not o for o in offres_par_issue.values()):
        return None
    return {i: max(o, key=lambda x: x.cote) for i, o in offres_par_issue.items()}


def repartir(meilleures, total, pas=0.10):
    """Répartit `total` pour toucher pareil quelle que soit l'issue.

    Les mises sont arrondies à `pas` ; le gain rendu est celui de la PIRE
    issue après arrondi, pas le gain théorique.
    """
    inverse = sum(1 / o.cote for o in meilleures.values())
    mises = [
        Mise(issue, o, round(round(total / (o.cote * inverse) / pas) * pas, 2))
        for issue, o in meilleures.items()
    ]
    mise_totale = round(sum(m.montant for m in mises), 2)
    pire_retour = min(m.montant * m.offre.cote for m in mises)
    return mises, mise_totale, round(pire_retour - mise_totale, 2)
