"""
Réglages Django du tableau de bord des accidents corporels de la circulation routière.

Les données sont lues dans une base DuckDB en lecture seule : Django n'utilise
aucune base relationnelle (ni modèles, ni sessions, ni authentification).

Variables d'environnement :
    DJANGO_DEBUG=1              mode développement (jamais en production)
    DJANGO_SECRET_KEY=...       clé secrète (sinon lue ou créée dans .secret_key)
    DJANGO_ALLOWED_HOSTS=a,b    noms d'hôte acceptés (défaut : 127.0.0.1,localhost)
    DJANGO_HTTPS=1              site servi en HTTPS : redirection, cookies sécurisés, HSTS
    DJANGO_DERRIERE_PROXY=1     faire confiance à X-Forwarded-Proto (proxy HTTPS en frontal)
    ACCIDENTS_DUCKDB=chemin     base DuckDB (défaut : DATAS/DUCKDB/accidents.duckdb)
    ACCIDENTS_EXPORTS=chemin    fichiers complets proposés au téléchargement (défaut : DATAS/EXPORTS)
    ACCIDENTS_VERIFIER_DATAGOUV=0   désactive la vérification de fraîcheur auprès de data.gouv.fr
    ACCIDENTS_EXPLORATEUR=0     désactive l'explorateur de tables
    ACCIDENTS_TUILES_URL=modèle serveur du fond de carte (défaut : OpenStreetMap ; vide : pas de fond)
    ACCIDENTS_TUILES=chemin     cache disque des tuiles du fond de carte (défaut : DATAS/TUILES)
    ACCIDENTS_THEME=code        thème par défaut : bitume (Route de nuit), clair, signalisation, institutionnel
"""

import os
import secrets
import tomllib
from pathlib import Path

from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent

# Numéro de release : une seule source, pyproject.toml (même valeur que le tag git « vX.Y.Z »)
with open(BASE_DIR / "pyproject.toml", "rb") as _f:
    VERSION = tomllib.load(_f)["project"]["version"]


def env_bool(nom, defaut=False):
    valeur = os.environ.get(nom)
    if valeur is None:
        return defaut
    return valeur.strip().lower() in ("1", "true", "oui", "yes", "on")


def env_liste(nom, defaut):
    return [v.strip() for v in os.environ.get(nom, defaut).split(",") if v.strip()]


def lire_cle_secrete():
    """Clé fournie par l'environnement, sinon conservée dans .secret_key (droits 600)"""
    cle = os.environ.get("DJANGO_SECRET_KEY")
    if cle:
        return cle
    fichier = BASE_DIR / ".secret_key"
    if fichier.exists():
        return fichier.read_text().strip()
    cle = secrets.token_urlsafe(64)
    descripteur = os.open(fichier, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descripteur, "w") as f:
        f.write(cle)
    return cle


DEBUG = env_bool("DJANGO_DEBUG")
SECRET_KEY = lire_cle_secrete()
# Vérification de l'en-tête Host : protège aussi contre le DNS rebinding
ALLOWED_HOSTS = env_liste("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "donnees",
    "tableau",
    "explorateur",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "config.middleware.EntetesSecuriteMiddleware",
    "config.middleware.LimiteDebitMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "config.context_processors.application",
            ],
        },
    },
]

# Aucune base relationnelle : les données sont dans DuckDB (module donnees.base)
DATABASES = {}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "accidents",
    }
}

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
# WhiteNoise sert les fichiers statiques sans collectstatic (application locale)
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = DEBUG

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Sécurité
# ---------------------------------------------------------------------------

DATA_UPLOAD_MAX_MEMORY_SIZE = 64 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 400

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

CSRF_COOKIE_HTTPONLY = True     # le jeton est lu dans la page, pas dans le cookie
CSRF_COOKIE_SAMESITE = "Strict"
CSRF_FAILURE_VIEW = "tableau.views.echec_csrf"

# Thèmes visuels (static/css/themes.css) : liste fermée ; « Route de nuit » par défaut
THEMES = [
    ("clair", "Clair"),
    ("bitume", "Route de nuit"),
    ("signalisation", "Panneau de chantier"),
    ("institutionnel", "Bleu institutionnel"),
]
THEME_PAR_DEFAUT = os.environ.get("ACCIDENTS_THEME", "bitume")
THEME_COOKIE = "theme"

if env_bool("DJANGO_HTTPS"):
    SECURE_SSL_REDIRECT = True
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS if not h.startswith(".")]
if env_bool("DJANGO_DERRIERE_PROXY"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Content Security Policy stricte : aucun script ni style en ligne, aucune ressource externe.
# Les graphiques Vega utilisent l'interpréteur d'expressions (pas d'eval).
SECURE_CSP = {
    "default-src": [CSP.NONE],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF],
    "img-src": [CSP.SELF, "data:"],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "base-uri": [CSP.NONE],
}

# Limites de débit par adresse IP : préfixe d'URL -> (requêtes, fenêtre en secondes)
LIMITES_DEBIT = {
    "/telechargements/selection/": (5, 60),
    "/telechargements/fichiers/": (20, 60),
    "/api/": (120, 60),
    "/tuiles/": (900, 60),
    "/explorateur/api/": (240, 60),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "%(asctime)s %(levelname)s %(name)s : %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {"django": {"handlers": ["console"], "level": "WARNING", "propagate": False}},
}

# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

DUCKDB_FILE = Path(os.environ.get("ACCIDENTS_DUCKDB", BASE_DIR / "DATAS" / "DUCKDB" / "accidents.duckdb"))
DUCKDB_MEMORY_LIMIT = os.environ.get("ACCIDENTS_DUCKDB_MEMOIRE", "2GB")
DUCKDB_THREADS = int(os.environ.get("ACCIDENTS_DUCKDB_THREADS", "4"))
DUCKDB_TIMEOUT = 20          # secondes par requête
DUCKDB_TIMEOUT_EXPORT = 300  # secondes pour un export complet

# Export de la sélection (CSV en flux) et fichiers complets produits par create_duckdb.py
EXPORT_MAX_LIGNES = 1_500_000
EXPORTS_SIMULTANES = 2
EXPORTS_DIR = Path(os.environ.get("ACCIDENTS_EXPORTS", BASE_DIR / "DATAS" / "EXPORTS"))

DEPARTEMENTS_GEOJSON = BASE_DIR / "DATAS" / "departements_france.geojson"
CONTOURS_OUTRE_MER = BASE_DIR / "DATAS" / "contours_outre_mer.json"  # DATAS/preparer_contours_outre_mer.py

# Fond de carte des accidents : tuiles relayées par le serveur et gardées sur disque (donnees/tuiles.py).
# Le navigateur ne contacte que ce site : la CSP reste fermée aux ressources externes.
TUILES_URL = os.environ.get("ACCIDENTS_TUILES_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
TUILES_DIR = Path(os.environ.get("ACCIDENTS_TUILES", BASE_DIR / "DATAS" / "TUILES"))
TUILES_ZOOM_MAX = 18
TUILES_DUREE = 30 * 86400    # secondes avant de redemander une tuile au serveur d'origine
TUILES_ATTRIBUTION = "© les contributeurs d'OpenStreetMap"

DATAGOUV_API = "https://www.data.gouv.fr/api/1"
DATAGOUV_DATASET_ID = "53698f4ca3a729239d2036df"
DATAGOUV_VERIFIER = env_bool("ACCIDENTS_VERIFIER_DATAGOUV", True)

EXPLORATEUR_ACTIF = env_bool("ACCIDENTS_EXPLORATEUR", True)
