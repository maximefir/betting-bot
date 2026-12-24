"""Commandes : python -m surebets {compte,tournois,scan,historique}"""

import argparse
import math
import statistics
import sys
from datetime import datetime, timedelta, timezone

from . import analyse, journal
from .calcul import repartir
from .oddspapi import BOOKMAKERS, DONNEES, ErreurApi, OddsPapi, charger_env, un_par_groupe

FOOTBALL = 10


def nom(match):
    return f"{match.get('participant1Name', '?')} - {match.get('participant2Name', '?')}"


def compte(api, args):
    a = api.abonnement()
    print(f"Requêtes : {a['request_count']} utilisées sur {a['request_limit']}")
    ouverts = a.get("bookmakers") or {}
    print("Bookmakers belges ouverts à cette clé :")
    for b in BOOKMAKERS:
        print(f"  {'oui' if b in ouverts else 'NON'}  {b}")


def tournois(api, args):
    lignes = [t for t in api.tournois(args.sport)
              if args.filtre.lower() in f"{t['categoryName']} {t['tournamentName']}".lower()]
    for t in sorted(lignes, key=lambda t: -(t["upcomingFixtures"] + t["futureFixtures"]))[:40]:
        print(f"{t['tournamentId']:>7}  {t['categoryName']} / {t['tournamentName']}"
              f"  ({t['upcomingFixtures'] + t['futureFixtures']} matchs à venir)")


def exiger(api, besoin):
    a = api.abonnement()
    reste = a["request_limit"] - a["request_count"]
    print(f"Coût : {besoin} requêtes au plus, il en reste {reste}.")
    if besoin > reste:
        raise ErreurApi("Quota insuffisant pour cette commande")


def scan(api, args):
    livres = un_par_groupe(args.bookmakers)
    lots = [args.tournois[i:i + 5] for i in range(0, len(args.tournois), 5)]
    # +2 : le catalogue des marchés (une fois par mois) et les noms des équipes.
    exiger(api, len(livres) * len(lots) + 2)
    marches, reponses = api.marches(), []
    for livre in livres:
        recus = []
        for lot in lots:
            try:
                recus += api.cotes_tournois(livre, lot)
            except ErreurApi as e:
                print(f"  {livre} ignoré : {e}")
        print(f"  {livre} : {len(recus)} matchs")
        reponses += recus
    maintenant = datetime.now(timezone.utc)
    trouves = analyse.surebets_actuels(reponses, marches, args.marge_min / 100, maintenant)
    print(f"{len({r['fixtureId'] for r in reponses})} matchs comparés, {len(trouves)} surebets")
    if not trouves:
        return
    noms = {}
    for f in api.matchs(sportId=args.sport, statusId=0,
                        **{"from": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"),
                           "to": (maintenant + timedelta(days=9)).strftime("%Y-%m-%dT%H:%M:%SZ")}):
        noms[f["fixtureId"]] = nom(f)
    base = journal.ouvrir(DONNEES / "surebets.db")
    for s in trouves:
        match, marche = noms.get(s.match, s.match), analyse.nom_marche(s.marche)
        journal.noter(base, s, match, marche)
        mises, total, gain = repartir(s.meilleures, args.mise)
        texte = [f"{'⚠️ À VÉRIFIER, ' if s.suspect else ''}{s.marge:.2%} | {match} | {marche}",
                 f"Début : {s.debut}"]
        texte += [f"  {m.issue} : {m.montant:.2f} € à {m.offre.cote} chez {m.offre.bookmaker}"
                  f" {m.offre.lien}" for m in mises]
        texte.append(f"  Mise {total:.2f} €, gain au pire {gain:+.2f} €")
        print("\n" + "\n".join(texte))
        if gain > 0 and not s.suspect:
            journal.prevenir("\n".join(texte))


def historique(api, args):
    livres = un_par_groupe(args.bookmakers)
    exiger(api, len(args.tournois) + 1)
    marches = api.marches()
    fin = datetime.now(timezone.utc)
    debut = fin - timedelta(days=args.jours)
    matchs = []
    for t in args.tournois:
        matchs += api.matchs(tournamentId=t, statusId=2,
                             **{"from": debut.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                "to": fin.strftime("%Y-%m-%dT%H:%M:%SZ")})
    matchs = sorted(matchs, key=lambda m: m["startTime"], reverse=True)[:args.max_matchs]
    lots = [livres[i:i + 3] for i in range(0, len(livres), 3)]
    print(f"{len(matchs)} matchs terminés, environ "
          f"{math.ceil(len(matchs) * len(lots) * 3.2 / 60)} min (gratuit)")
    fenetres, lus, vus = [], 0, dict.fromkeys(livres, 0)
    for m in matchs:
        reponses = []
        for lot in lots:
            try:
                reponses.append(api.historique(m["fixtureId"], lot))
            except ErreurApi as e:
                print(f"  {nom(m)} : {e}")
        presents = {b for r in reponses for b, v in (r.get("bookmakers") or {}).items()
                    if v.get("markets")}
        for b in presents & vus.keys():
            vus[b] += 1
        # Un seul bookmaker n'est pas comparable : le compter fausserait la moyenne.
        if len(presents) >= 2:
            lus += 1
            fenetres += analyse.fenetres_passees(
                nom(m), m["startTime"], reponses, marches, args.marge_min / 100)
    bilan(fenetres, lus, vus, args.duree_min)


def bilan(fenetres, lus, vus, duree_min):
    print("\nMatchs où chaque bookmaker a des cotes :")
    for b, n in vus.items():
        print(f"  {b} : {n}")
    credibles = [f for f in fenetres if not f.suspect]
    jouables = [f for f in credibles if f.duree_s >= duree_min * 60]
    print(f"\n{lus} matchs comparables")
    print(f"{len(fenetres)} surebets, dont {len(fenetres) - len(credibles)} suspects écartés")
    print(f"{len(jouables)} jouables à la main (ouverts au moins {duree_min:g} min)")
    if not jouables:
        return
    print(f"Marge médiane {statistics.median(f.marge_max for f in jouables):.2%}, "
          f"durée médiane {statistics.median(f.duree_s for f in jouables) / 60:.0f} min")
    for f in sorted(jouables, key=lambda f: -f.marge_max)[:15]:
        print(f"  {f.marge_max:.2%}  {f.duree_s / 60:>5.0f} min  {f.debut:%d/%m %H:%M}  "
              f"{f.match}  {analyse.nom_marche(f.marche)}  [{' / '.join(f.bookmakers)}]")


def main(argv=None):
    p = argparse.ArgumentParser(prog="surebets", description=__doc__)
    sous = p.add_subparsers(dest="commande", required=True)
    sous.add_parser("compte", help="quota et bookmakers ouverts (gratuit)").set_defaults(f=compte)
    t = sous.add_parser("tournois", help="trouver l'identifiant d'un championnat")
    t.add_argument("filtre", nargs="?", default="")
    t.set_defaults(f=tournois)
    s = sous.add_parser("scan", help="les surebets du moment")
    s.add_argument("--mise", type=float, default=100, help="mise totale en euros")
    s.set_defaults(f=scan)
    h = sous.add_parser("historique", help="les surebets des matchs passés")
    h.add_argument("--jours", type=int, default=30)
    h.add_argument("--max-matchs", type=int, default=50)
    h.add_argument("--duree-min", type=float, default=5, help="minutes pour le dire jouable")
    h.set_defaults(f=historique)
    for x in (s, h):
        x.add_argument("tournois", type=int, nargs="+", help="identifiants de championnats")
        x.add_argument("--marge-min", type=float, default=0.5, help="en %% (défaut : 0.5)")
        x.add_argument("--bookmakers", nargs="+", default=list(BOOKMAKERS))
    for x in (t, s):
        x.add_argument("--sport", type=int, default=FOOTBALL)
    args = p.parse_args(argv)
    charger_env()
    try:
        args.f(OddsPapi(), args)
    except ErreurApi as e:
        sys.exit(f"Erreur : {e}")


if __name__ == "__main__":
    main()
