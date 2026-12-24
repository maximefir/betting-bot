"""Garde chaque surebet vu (SQLite) et prévient sur Telegram."""

import json
import os
import sqlite3
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def ouvrir(chemin):
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    base = sqlite3.connect(chemin)
    base.execute(
        """CREATE TABLE IF NOT EXISTS surebets (
            id INTEGER PRIMARY KEY, vu_le TEXT NOT NULL, match TEXT NOT NULL,
            debut TEXT NOT NULL, marche TEXT NOT NULL, marge REAL NOT NULL,
            suspect INTEGER NOT NULL, offres TEXT NOT NULL)"""
    )
    return base


def noter(base, surebet, nom_match, nom_du_marche):
    offres = {i: [o.bookmaker, o.cote] for i, o in surebet.meilleures.items()}
    with base:
        base.execute(
            "INSERT INTO surebets (vu_le, match, debut, marche, marge, suspect, offres)"
            " VALUES (?,?,?,?,?,?,?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), nom_match,
             surebet.debut, nom_du_marche, surebet.marge, int(surebet.suspect),
             json.dumps(offres)),
        )


def prevenir(texte):
    """Envoie sur Telegram si c'est configuré ; rend False sinon."""
    jeton, salon = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not jeton or not salon:
        return False
    corps = urllib.parse.urlencode({"chat_id": salon, "text": texte}).encode()
    try:
        urllib.request.urlopen(
            f"https://api.telegram.org/bot{jeton}/sendMessage", corps, timeout=20
        ).close()
        return True
    except OSError as e:
        # Jamais l'adresse dans le message : elle contient le jeton.
        print(f"Telegram : échec de l'envoi ({type(e).__name__})")
        return False
