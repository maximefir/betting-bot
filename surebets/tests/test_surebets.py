"""Données inventées, au format de la documentation d'OddsPapi v4."""

import io
import json
import urllib.error
from datetime import datetime, timezone

import pytest

from surebets import __main__ as cli
from surebets import analyse, oddspapi
from surebets.calcul import Offre, marge, repartir

M1X2 = {"marketId": 101, "marketName": "Full Time Result", "marketType": "1x2",
        "period": "fulltime", "handicap": 0, "playerProp": False,
        "outcomes": [{"outcomeId": 101, "outcomeName": "1"},
                     {"outcomeId": 102, "outcomeName": "X"},
                     {"outcomeId": 103, "outcomeName": "2"}]}
SCORE = {**M1X2, "marketId": 900, "marketType": "correctscore"}
MARCHES = {"101": M1X2, "900": SCORE}
DEBUT = "2026-12-27T19:00:00.000Z"


def match(livre, cotes, marche="101", **reglages):
    actif = {"bookmakerIsActive": True, "suspended": False, **reglages}
    return {"fixtureId": "f1", "statusId": 0, "startTime": DEBUT, "bookmakerOdds": {livre: {
        **actif, "fixturePath": "https://exemple", "markets": {marche: {
            "marketActive": True,
            "outcomes": {i: {"players": {"0": {"active": True, "price": c}}}
                         for i, c in cotes.items()}}}}}}


A = {"101": 2.30, "102": 3.40, "103": 3.00}
B = {"101": 2.05, "102": 3.30, "103": 4.10}


def test_marge():
    assert marge([2.1, 2.1]) == pytest.approx(0.05)
    assert marge([1.9, 1.9]) < 0
    assert marge([1.0, 50]) == -1


def test_repartir_donne_le_pire_gain_apres_arrondi():
    m = {"1": Offre(2.30, "a"), "X": Offre(3.40, "a"), "2": Offre(4.10, "b")}
    mises, total, gain = repartir(m, 100, pas=1)
    assert total == sum(x.montant for x in mises)
    assert gain == round(min(x.montant * x.offre.cote for x in mises) - total, 2)


def test_scan_combine_les_bookmakers():
    [s] = analyse.surebets_actuels([match("a", A), match("b", B)], MARCHES)
    assert {i: o.bookmaker for i, o in s.meilleures.items()} == {"1": "a", "X": "a", "2": "b"}
    assert s.marge == pytest.approx(1 / (1 / 2.3 + 1 / 3.4 + 1 / 4.1) - 1)
    assert not s.suspect


@pytest.mark.parametrize("reponses", [
    [match("a", A)],                                                # un seul bookmaker
    [match("a", A), match("b", B, suspended=True)],                 # suspendu
    [match("a", A), match("b", B, bookmakerIsActive=False)],        # cotes périmées
    [match("a", {"101": 9.0, "102": 9.0})],                         # une issue manque
    [match("a", A, "900"), match("b", B, "900")],                   # pari non exhaustif
])
def test_scan_ecarte_les_faux_surebets(reponses):
    assert analyse.surebets_actuels(reponses, MARCHES) == []


def test_scan_ignore_un_match_commence():
    apres = datetime(2026, 12, 27, 20, tzinfo=timezone.utc)
    assert analyse.surebets_actuels([match("a", A), match("b", B)], MARCHES, 0, apres) == []


def test_marge_enorme_suspecte():
    [s] = analyse.surebets_actuels([match("a", A), match("b", {**B, "103": 9.0})], MARCHES)
    assert s.suspect


def passe(livre, lignes):
    issues = {}
    for issue, heure, cote, actif in lignes:
        issues.setdefault(issue, {"players": {"0": []}})["players"]["0"].insert(
            0, {"createdAt": f"2026-12-27T{heure}:00.000+00:00", "price": cote, "active": actif})
    return {"bookmakers": {livre: {"markets": {"101": {"outcomes": issues}}}}}


BASE = passe("a", [("101", "10:00", 2.30, True), ("102", "10:00", 3.40, True),
                   ("103", "10:00", 3.00, True)])


def test_historique_mesure_la_duree():
    b = passe("b", [("103", "11:00", 4.10, True), ("103", "11:12", 3.20, True)])
    [f] = analyse.fenetres_passees("m", DEBUT, [BASE, b], MARCHES)
    assert f.duree_s == 12 * 60 and set(f.bookmakers) == {"a", "b"}


def test_historique_cote_retiree_ferme_la_fenetre():
    b = passe("b", [("103", "11:00", 4.10, True), ("103", "11:03", 4.10, False)])
    [f] = analyse.fenetres_passees("m", DEBUT, [BASE, b], MARCHES)
    assert f.duree_s == 3 * 60


def test_historique_s_arrete_au_coup_d_envoi():
    b = passe("b", [("103", "18:50", 4.10, True), ("103", "19:30", 1.50, True)])
    [f] = analyse.fenetres_passees("m", DEBUT, [BASE, b], MARCHES)
    assert f.duree_s == 10 * 60
    b = passe("b", [("103", "19:10", 4.10, True)])
    assert analyse.fenetres_passees("m", DEBUT, [BASE, b], MARCHES) == []


def test_un_seul_bookmaker_par_groupe_de_cotes():
    gardes = oddspapi.un_par_groupe(oddspapi.BOOKMAKERS)
    assert len(gardes) == 7 and "starcasino.be" not in gardes


def test_erreur_ne_montre_pas_la_cle(monkeypatch):
    def refuse(adresse, timeout):
        raise urllib.error.HTTPError(adresse, 401, "x", {}, io.BytesIO(
            json.dumps({"error": {"code": "INVALID_API_KEY", "message": "Invalid"}}).encode()))
    monkeypatch.setattr(oddspapi.urllib.request, "urlopen", refuse)
    with pytest.raises(oddspapi.ErreurApi) as e:
        oddspapi.OddsPapi("cle-secrete").abonnement()
    assert "INVALID_API_KEY" in str(e.value) and "cle-secrete" not in str(e.value)


class FausseApi:
    def abonnement(self): return {"request_limit": 250, "request_count": 0}
    def marches(self): return MARCHES
    def cotes_tournois(self, livre, lot):
        return {"unibet.be": [match("unibet.be", A)],
                "bingoal.be": [match("bingoal.be", B)]}.get(livre, [])
    def matchs(self, **f):
        return [{"fixtureId": "f1", "startTime": DEBUT, "participant1Name": "Genk",
                 "participant2Name": "Gand"}]
    def historique(self, ident, lot):
        b = {"unibet.be": BASE["bookmakers"]["a"], "bingoal.be": passe(
            "b", [("103", "11:00", 4.10, True), ("103", "11:12", 3.20, True)])["bookmakers"]["b"]}
        return {"bookmakers": {x: b[x] for x in lot if x in b}}


def test_commandes_de_bout_en_bout(monkeypatch, tmp_path, capsys):
    class Horloge(datetime):
        @classmethod
        def now(cls, tz=None): return cls(2026, 12, 26, tzinfo=tz)
    monkeypatch.setattr(cli, "datetime", Horloge)
    monkeypatch.setattr(cli, "OddsPapi", FausseApi)
    monkeypatch.setattr(cli, "charger_env", lambda: None)
    monkeypatch.setattr(cli, "DONNEES", tmp_path)
    envois = []
    monkeypatch.setattr(cli.journal, "prevenir", envois.append)
    cli.main(["scan", "1"])
    assert "Genk - Gand" in envois[0]
    base = cli.journal.ouvrir(tmp_path / "surebets.db")
    assert base.execute("SELECT count(*) FROM surebets").fetchone() == (1,)
    cli.main(["historique", "1"])
    assert "1 jouables" in capsys.readouterr().out
