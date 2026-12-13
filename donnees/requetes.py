"""
Requêtes SQL du tableau de bord.

Toutes les valeurs venant de l'utilisateur sont passées en paramètres ($nom) ;
seuls des fragments SQL constants (ou des noms de colonnes pris dans une liste
fermée) sont insérés dans le texte des requêtes.

Définitions (ONISR) :
- accident corporel : au moins un véhicule impliqué et au moins une victime ayant
  nécessité des soins ;
- tué : décédé sur le coup ou dans les 30 jours ;
- blessé hospitalisé : hospitalisé plus de 24 heures ; blessé léger : soins sans
  hospitalisation de plus de 24 heures ;
- victimes : tués et blessés (les indemnes impliqués n'en font pas partie).
"""

import pandas as pd

from .base import cache_par_version, flux, requete, requete_lignes
from .filtres import CRITERES

# Variables de la table accidents que l'on peut répartir (liste fermée : insérées dans le SQL)
VARIABLES_ACCIDENT = ("mois", "jour_semaine", "heure", "lum", "agg", "int", "atm", "col", "catr",
                      "surf", "gravite", "situ", "infra", "prof", "plan", "circ", "vosp")
# Variables de la table usagers que l'on peut croiser
VARIABLES_USAGER = ("annee", "mode", "grav", "catu", "sexe", "tranche_age", "trajet")
# Tables exportables : code -> vue avec libellés
TABLES_EXPORT = {
    "accidents": "accidents_libelles",
    "usagers": "usagers_libelles",
    "vehicules": "vehicules_libelles",
    "lieux": "lieux",
}
TRIS_LISTE = {
    "date": "a.date DESC NULLS LAST, a.heure DESC NULLS LAST",
    "gravite": "a.gravite, a.nb_tues DESC, a.date DESC NULLS LAST",
    "victimes": "(a.nb_tues + a.nb_blesses_hosp + a.nb_blesses_legers) DESC, a.date DESC NULLS LAST",
}

AGREGATS = """
    count(*) AS accidents,
    count(*) FILTER (WHERE {p}gravite = 1) AS accidents_mortels,
    coalesce(sum({p}nb_tues), 0) AS tues,
    coalesce(sum({p}nb_blesses_hosp), 0) AS blesses_hosp,
    coalesce(sum({p}nb_blesses_legers), 0) AS blesses_legers,
    coalesce(sum({p}nb_tues + {p}nb_blesses_hosp + {p}nb_blesses_legers), 0) AS victimes,
    coalesce(sum({p}nb_usagers), 0) AS usagers
"""


def clause_where(f, prefixe=""):
    """Clause WHERE paramétrée sur la table accidents à partir d'un objet Filtres"""
    p = prefixe
    clauses = [f"list_contains($annees, {p}annee)"]
    params = {"annees": [int(a) for a in f.annees]}
    if f.deps:
        clauses.append(f"list_contains($deps, {p}dep)")
        params["deps"] = list(f.deps)
    elif f.regions:
        clauses.append(f"list_contains($regions, {p}region)")
        params["regions"] = list(f.regions)
    for parametre, codes in f.criteres:
        colonne = CRITERES[parametre][0]  # liste fermée
        clauses.append(f'list_contains($c_{parametre}, {p}"{colonne}")')
        params[f"c_{parametre}"] = [int(c) for c in codes]
    return " AND ".join(clauses), params


def ajouter_mesures(df):
    """Indice de gravité (tués pour 100 accidents) à partir des sommes"""
    df["indice"] = (100 * df["tues"] / df["accidents"].replace(0, float("nan"))).astype(float)
    return df


# ---------------------------------------------------------------------------
# Métadonnées et options des filtres
# ---------------------------------------------------------------------------

@cache_par_version(maxsize=2)
def metadonnees():
    """Informations sur la construction de la base (date, nombre de lignes…)"""
    try:
        return dict(requete_lignes("SELECT cle, valeur FROM metadonnees"))
    except Exception:  # base incomplète ou construite par une ancienne version du script
        return {}


@cache_par_version(maxsize=2)
def fichiers_sources():
    """Fichiers data.gouv.fr ayant servi à construire la base (un par année et rubrique)"""
    return requete("SELECT * FROM fichiers_sources ORDER BY annee, rubrique")


@cache_par_version(maxsize=2)
def options():
    """Valeurs possibles des filtres et libellés des codes"""
    nomenclatures = {}
    for variable, code, libelle in requete_lignes("SELECT variable, code, libelle FROM nomenclatures ORDER BY 1, 2"):
        nomenclatures.setdefault(variable, {})[code] = libelle
    deps = requete("""
        SELECT DISTINCT a.dep, d.nom_dep, d.region, d.nom_region
        FROM accidents a JOIN departements d USING (dep) ORDER BY a.dep
    """).to_dict("records")
    regions = {}
    for d in deps:
        regions.setdefault(d["region"], d["nom_region"])
    return {
        "annees": [r[0] for r in requete_lignes("SELECT DISTINCT annee FROM accidents ORDER BY 1")],
        "regions": [{"code": c, "nom": n} for c, n in sorted(regions.items(), key=lambda kv: kv[1])],
        "deps": deps,
        "nom_dep": {d["dep"]: d["nom_dep"] for d in deps},
        "nomenclatures": nomenclatures,
        "modes": [r[0] for r in requete_lignes("SELECT DISTINCT mode FROM usagers ORDER BY 1")],
    }


def libelle(options_, variable, code):
    if code is None or pd.isna(code):
        return "Non renseigné"
    return options_["nomenclatures"].get(variable, {}).get(int(code), f"Code {int(code)}")


# ---------------------------------------------------------------------------
# Tableau de bord
# ---------------------------------------------------------------------------

@cache_par_version(maxsize=200)
def agregats(f):
    """Agrégat de base année × département"""
    where, params = clause_where(f)
    return requete(f"""
        SELECT annee, dep, any_value(nom_dep) AS nom_dep, any_value(region) AS region,
               any_value(nom_region) AS nom_region, {AGREGATS.format(p="")}
        FROM accidents WHERE {where} GROUP BY annee, dep ORDER BY annee, dep
    """, params)


@cache_par_version(maxsize=200)
def par_commune(f, deps):
    """Accidents et victimes par commune, limités aux départements `deps` (tuple de codes)"""
    where, params = clause_where(f)
    params["deps_communes"] = list(deps)
    return requete(f"""
        SELECT dep, com, any_value(nom_commune) AS nom_commune, {AGREGATS.format(p="")}
        FROM accidents WHERE {where} AND list_contains($deps_communes, dep) AND com IS NOT NULL
        GROUP BY dep, com ORDER BY dep, com
    """, params)


@cache_par_version(maxsize=400)
def repartition(f, variable, par_annee=False):
    """Accidents et victimes selon une variable de l'accident (éventuellement par année)"""
    if variable not in VARIABLES_ACCIDENT:
        raise ValueError(variable)
    where, params = clause_where(f)
    groupe = f'"{variable}"' + (", annee" if par_annee else "")
    return requete(f"""
        SELECT {groupe}, {AGREGATS.format(p="")}
        FROM accidents WHERE {where} GROUP BY {groupe} ORDER BY {groupe}
    """, params)


@cache_par_version(maxsize=200)
def heure_jour(f):
    """Accidents par jour de la semaine et heure"""
    where, params = clause_where(f)
    return requete(f"""
        SELECT jour_semaine, heure, count(*) AS accidents, coalesce(sum(nb_tues), 0) AS tues
        FROM accidents WHERE {where} AND jour_semaine IS NOT NULL AND heure IS NOT NULL
        GROUP BY ALL ORDER BY ALL
    """, params)


@cache_par_version(maxsize=400)
def usagers_par(f, colonnes):
    """Nombre d'usagers impliqués selon des variables de l'usager, pour les accidents filtrés"""
    if not colonnes or any(c not in VARIABLES_USAGER for c in colonnes):
        raise ValueError(colonnes)
    where, params = clause_where(f, "a.")
    groupe = ", ".join(f"u.{c}" for c in colonnes)
    return requete(f"""
        SELECT {groupe}, count(*) AS usagers,
               count(*) FILTER (WHERE u.grav = 2) AS tues,
               count(*) FILTER (WHERE u.grav = 3) AS blesses_hosp,
               count(*) FILTER (WHERE u.grav = 4) AS blesses_legers,
               count(*) FILTER (WHERE u.grav IN (2, 3, 4)) AS victimes
        FROM usagers u JOIN accidents a USING (num_acc)
        WHERE {where}
        GROUP BY {groupe} ORDER BY {groupe}
    """, params)


# ---------------------------------------------------------------------------
# Liste, carte et fiche des accidents
# ---------------------------------------------------------------------------

def compter_accidents(f):
    where, params = clause_where(f)
    return requete_lignes(f"SELECT count(*) FROM accidents WHERE {where}", params)[0][0]


@cache_par_version(maxsize=200)
def liste_accidents(f, tri, offset, limite):
    where, params = clause_where(f, "a.")
    ordre = TRIS_LISTE.get(tri, TRIS_LISTE["date"])
    return requete(f"""
        SELECT a.num_acc, a.date, a.heure, a.minute, a.dep, a.nom_dep, a.com, a.nom_commune, a.adr,
               a.agg, a.catr, a.lum, a.atm, a.col, a.gravite, a.nb_vehicules,
               a.nb_tues, a.nb_blesses_hosp, a.nb_blesses_legers
        FROM accidents a WHERE {where}
        ORDER BY {ordre}, a.num_acc
        LIMIT {int(limite)} OFFSET {int(offset)}
    """, params)


@cache_par_version(maxsize=100)
def _clause_territoire(f, territoire, cadre):
    """Clause WHERE des accidents géolocalisés d'un territoire : « metropole » (départements à deux
    caractères) ou code d'un territoire d'outre-mer, éventuellement limité à un cadre [lon min, lat min,
    lon max, lat max]."""
    where, params = clause_where(f)
    clauses = [where, "lat IS NOT NULL"]
    if territoire == "metropole":
        clauses.append("length(dep) = 2")
    else:
        clauses.append("dep = $territoire")
        params["territoire"] = territoire
    if cadre:
        clauses.append("lon BETWEEN $lon_min AND $lon_max AND lat BETWEEN $lat_min AND $lat_max")
        params.update(lon_min=cadre[0], lat_min=cadre[1], lon_max=cadre[2], lat_max=cadre[3])
    return " AND ".join(clauses), params


def points(f, limite, territoire="metropole", cadre=None):
    """Accidents géolocalisés d'un territoire, les plus graves d'abord (pour la carte)"""
    where, params = _clause_territoire(f, territoire, cadre)
    return requete(f"""
        SELECT num_acc, lat, lon, gravite, date, nb_tues, nb_blesses_hosp, nb_blesses_legers, nom_commune, dep
        FROM accidents WHERE {where}
        ORDER BY gravite, date DESC NULLS LAST, num_acc
        LIMIT {int(limite)}
    """, params)


def compter_points(f, territoire="metropole", cadre=None):
    where, params = _clause_territoire(f, territoire, cadre)
    return requete_lignes(f"SELECT count(*) FROM accidents WHERE {where}", params)[0][0]


def geolocalises_par_dep(f):
    """Nombre d'accidents géolocalisés par département (pour savoir quels territoires cartographier)"""
    where, params = clause_where(f)
    return dict(requete_lignes(f"""
        SELECT dep, count(lat) FROM accidents WHERE {where} GROUP BY dep HAVING count(lat) > 0
    """, params))


def compter_geolocalises(f):
    where, params = clause_where(f)
    return requete_lignes(f"SELECT count(*), count(lat) FROM accidents WHERE {where}", params)[0]


def accident(num_acc):
    df = requete("SELECT * FROM accidents WHERE num_acc = $n", {"n": num_acc})
    return None if df.empty else df.iloc[0].to_dict()


def lieux_de(num_acc):
    return requete("SELECT * FROM lieux WHERE num_acc = $n ORDER BY rang", {"n": num_acc})


def vehicules_de(num_acc):
    return requete("SELECT * FROM vehicules WHERE num_acc = $n ORDER BY num_veh", {"n": num_acc})


def usagers_de(num_acc):
    return requete("SELECT * FROM usagers WHERE num_acc = $n ORDER BY num_veh, catu, place", {"n": num_acc})


# ---------------------------------------------------------------------------
# Export de la sélection
# ---------------------------------------------------------------------------

def _source_export(f, table):
    vue = TABLES_EXPORT[table]  # KeyError si table inconnue
    where, params = clause_where(f)
    if table == "accidents":
        return f"SELECT * FROM {vue} WHERE {where} ORDER BY annee, dep, date, num_acc", params
    # Semi-jointure : les critères portent sur l'accident
    return (f"SELECT * FROM {vue} WHERE num_acc IN (SELECT num_acc FROM accidents WHERE {where}) "
            "ORDER BY annee, num_acc", params)


def compter_export(f, table):
    sql, params = _source_export(f, table)
    return requete_lignes(f"SELECT count(*) FROM ({sql})", params)[0][0]


def flux_export(f, table):
    """Toutes les lignes filtrées, par lots (l'export est produit en flux)"""
    sql, params = _source_export(f, table)
    return flux(sql, params)
