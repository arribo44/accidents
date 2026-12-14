"""
Fond de carte des accidents : tuiles (OpenStreetMap par défaut) relayées par le serveur.

Le navigateur ne demande les tuiles qu'à ce site (/tuiles/z/x/y.png) : la CSP reste fermée aux
ressources externes et l'adresse des visiteurs n'est pas transmise au serveur de tuiles.
Chaque tuile est gardée sur disque (settings.TUILES_DIR) et redemandée au bout de TUILES_DUREE.
Seules les tuiles qui recouvrent un territoire des données sont servies : le relais ne peut pas
servir à télécharger le monde entier (politique d'usage des tuiles OpenStreetMap).
"""

import logging
import math
import os
import tempfile
import threading
import time
import urllib.error
import urllib.request
from functools import lru_cache

import shapely
from django.conf import settings

from . import graphiques

logger = logging.getLogger(__name__)
# Peu de connexions simultanées vers le serveur d'origine
_telechargements = threading.BoundedSemaphore(4)
DELAI = 10  # secondes
TAILLE_MAX = 2 * 1024 * 1024
MARGE = 0.5  # degrés autour des territoires


class TuileIndisponible(Exception):
    """Tuile hors des territoires, ou serveur d'origine injoignable sans copie en cache"""


def actif():
    return bool(settings.TUILES_URL)


@lru_cache(maxsize=1)
def emprises():
    """Emprises [lon min, lat min, lon max, lat max] des territoires présents dans les données"""
    zones = [graphiques.contours_metropole()]
    zones += [graphiques.contours_territoire(t, None) for t in graphiques.contours_outre_mer()["territoires"]]
    resultat = []
    for features in zones:
        x0, y0, x1, y1 = shapely.union_all([shapely.geometry.shape(f["geometry"]) for f in features]).bounds
        resultat.append((x0 - MARGE, y0 - MARGE, x1 + MARGE, y1 + MARGE))
    return resultat


def emprise_tuile(z, x, y):
    """Emprise [lon min, lat min, lon max, lat max] d'une tuile (projection Web Mercator)"""
    n = 2 ** z
    lat = lambda r: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * r / n))))  # noqa: E731
    return x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)


def autorisee(z, x, y):
    if not (0 <= z <= settings.TUILES_ZOOM_MAX and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        return False
    a0, b0, a1, b1 = emprise_tuile(z, x, y)
    return any(a0 <= x1 and x0 <= a1 and b0 <= y1 and y0 <= b1 for x0, y0, x1, y1 in emprises())


def _telecharger(z, x, y):
    url = settings.TUILES_URL.format(z=z, x=x, y=y)
    if not url.startswith("https://"):  # ni file:, ni autre schéma inattendu
        raise TuileIndisponible(f"adresse de tuiles refusée : {url}")
    requete = urllib.request.Request(url, headers={  # noqa: S310 (schéma vérifié ci-dessus)
        "User-Agent": f"AccidentsRouteFrance/{settings.VERSION} (tableau de bord Django, relais avec cache)",
    })
    with _telechargements, urllib.request.urlopen(requete, timeout=DELAI) as reponse:  # noqa: S310
        if reponse.status != 200 or not reponse.headers.get("Content-Type", "").startswith("image/"):
            raise TuileIndisponible(f"réponse {reponse.status} pour {url}")
        contenu = reponse.read(TAILLE_MAX + 1)
    if len(contenu) > TAILLE_MAX:
        raise TuileIndisponible(f"tuile trop volumineuse : {url}")
    return contenu


def tuile(z, x, y):
    """Contenu PNG d'une tuile : copie en cache si récente, sinon téléchargée puis gardée"""
    if not actif() or not autorisee(z, x, y):
        raise TuileIndisponible("tuile hors des territoires")
    chemin = settings.TUILES_DIR / str(z) / str(x) / f"{y}.png"
    try:
        age = time.time() - chemin.stat().st_mtime
    except FileNotFoundError:
        age = None
    if age is not None and age < settings.TUILES_DUREE:
        return chemin.read_bytes()
    try:
        contenu = _telecharger(z, x, y)
    except (OSError, urllib.error.URLError, TuileIndisponible) as erreur:
        if age is not None:  # copie ancienne plutôt que rien
            return chemin.read_bytes()
        logger.warning("Tuile %s/%s/%s indisponible : %s", z, x, y, erreur)
        raise TuileIndisponible(str(erreur)) from erreur
    chemin.parent.mkdir(parents=True, exist_ok=True)
    # Écriture atomique : un autre fil ne lit jamais une tuile à moitié écrite
    fd, temporaire = tempfile.mkstemp(dir=chemin.parent, suffix=".part")
    with os.fdopen(fd, "wb") as fichier:
        fichier.write(contenu)
    os.replace(temporaire, chemin)
    return contenu
