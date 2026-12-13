"""
Graphiques : spécifications Vega-Lite produites avec Altair côté serveur,
affichées dans le navigateur par vega-embed (static/js/graphiques.js).
Couleurs et polices viennent du thème actif (configuration posée par graphiques.js).
"""

import json
from functools import lru_cache

import altair as alt
import geopandas as gpd
import shapely
from django.conf import settings

HAUTEUR = 320
# Mortel, grave non mortel, léger : lisibles sur fond clair comme sombre
COULEURS_GRAVITE = ["#d62728", "#f59e0b", "#8a8f98"]
alt.data_transformers.disable_max_rows()


def _spec(chart):
    return chart.properties(width="container").to_dict()


def courbe(df, y, y_titre, couleur=None, titre_couleur="Série", hauteur=HAUTEUR, x="annee", x_titre="Année",
           format_y=",.0f", ordre_couleur=None):
    """Courbe (par année par défaut), éventuellement une courbe par série"""
    encodage = {
        "x": alt.X(f"{x}:O", title=x_titre, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
        "y": alt.Y(f"{y}:Q", title=y_titre),
        "tooltip": [alt.Tooltip(f"{x}:O", title=x_titre), alt.Tooltip(f"{y}:Q", title=y_titre, format=format_y)],
    }
    if couleur:
        encodage["color"] = alt.Color(f"{couleur}:N", title=None, sort=ordre_couleur,
                                      legend=alt.Legend(orient="bottom", columns=3, labelLimit=260))
        encodage["tooltip"].insert(1, alt.Tooltip(f"{couleur}:N", title=titre_couleur))
    return _spec(alt.Chart(df).mark_line(point=True).encode(**encodage).properties(height=hauteur))


def mini_courbe(valeurs):
    """Petite courbe sans axes pour les indicateurs clés"""
    df = valeurs.reset_index()
    df.columns = ["x", "y"]
    return _spec(alt.Chart(df).mark_area(line=True, opacity=0.25).encode(
        x=alt.X("x:O", axis=None), y=alt.Y("y:Q", axis=None),
        tooltip=[alt.Tooltip("x:O", title="Année"), alt.Tooltip("y:Q", title="Valeur", format=",.0f")],
    ).properties(height=48).configure_view(strokeWidth=0))


def barres(df, x, y, x_titre, y_titre=None, format_x=",.0f", hauteur=HAUTEUR, trier=True):
    """Barres horizontales, triées par valeur décroissante (ou dans l'ordre du tableau)"""
    return _spec(alt.Chart(df).mark_bar().encode(
        x=alt.X(f"{x}:Q", title=x_titre),
        y=alt.Y(f"{y}:N", title=y_titre, sort="-x" if trier else None, axis=alt.Axis(labelLimit=300)),
        tooltip=[alt.Tooltip(f"{y}:N", title=y_titre or "Libellé"),
                 alt.Tooltip(f"{x}:Q", title=x_titre, format=format_x)],
    ).properties(height=hauteur))


def colonnes(df, x, y, x_titre, y_titre, ordre=None, hauteur=HAUTEUR, format_y=",.0f", couleur=None,
             ordre_couleur=None, titre_couleur="Série"):
    """Colonnes verticales (empilées si `couleur`), dans l'ordre donné"""
    encodage = {
        "x": alt.X(f"{x}:N", title=x_titre, sort=ordre, axis=alt.Axis(labelAngle=0, labelLimit=120,
                                                                      labelOverlap=True)),
        "y": alt.Y(f"{y}:Q", title=y_titre),
        "tooltip": [alt.Tooltip(f"{x}:N", title=x_titre), alt.Tooltip(f"{y}:Q", title=y_titre, format=format_y)],
    }
    if couleur:
        encodage["color"] = alt.Color(f"{couleur}:N", title=None, sort=ordre_couleur,
                                      legend=alt.Legend(orient="bottom", columns=4, labelLimit=260))
        encodage["order"] = alt.Order(f"{couleur}_rang:Q") if f"{couleur}_rang" in df else alt.Undefined
        encodage["tooltip"].insert(1, alt.Tooltip(f"{couleur}:N", title=titre_couleur))
    return _spec(alt.Chart(df).mark_bar().encode(**encodage).properties(height=hauteur))


def barres_empilees(df, x, y, couleur, x_titre, y_titre=None, ordre_couleur=None, hauteur=HAUTEUR,
                    normaliser=False, titre_couleur="Série"):
    """Barres horizontales empilées (en valeur ou en part de 100 %)"""
    return _spec(alt.Chart(df).mark_bar().encode(
        x=alt.X(f"{x}:Q", title=x_titre, stack="normalize" if normaliser else True,
                axis=alt.Axis(format="%" if normaliser else ",.0f")),
        y=alt.Y(f"{y}:N", title=y_titre, sort="-x", axis=alt.Axis(labelLimit=300)),
        color=alt.Color(f"{couleur}:N", title=None, sort=ordre_couleur,
                        legend=alt.Legend(orient="bottom", columns=4, labelLimit=260)),
        order=alt.Order(f"{couleur}_rang:Q"),
        tooltip=[alt.Tooltip(f"{y}:N", title=y_titre or "Libellé"), alt.Tooltip(f"{couleur}:N", title=titre_couleur),
                 alt.Tooltip(f"{x}:Q", title="Nombre", format=",.0f")],
    ).properties(height=hauteur))


def anneau(df, categorie, valeur, titre_categorie, titre_valeur, ordre=None):
    return _spec(alt.Chart(df).mark_arc(innerRadius=60).encode(
        theta=alt.Theta(f"{valeur}:Q"),
        color=alt.Color(f"{categorie}:N", title=titre_categorie, sort=ordre),
        order=alt.Order(f"{categorie}_rang:Q") if f"{categorie}_rang" in df else alt.Undefined,
        tooltip=[alt.Tooltip(f"{categorie}:N", title=titre_categorie),
                 alt.Tooltip(f"{valeur}:Q", title=titre_valeur, format=",.0f"),
                 alt.Tooltip("part:Q", title="Part", format=".1%")],
    ).transform_joinaggregate(total=f"sum({valeur})").transform_calculate(
        part=f"datum.{valeur} / datum.total").properties(height=280))


def carte_chaleur(df, x, y, valeur, x_titre, y_titre, titre_valeur, ordre_x=None, ordre_y=None, hauteur=260):
    return _spec(alt.Chart(df).mark_rect().encode(
        x=alt.X(f"{x}:O", title=x_titre, sort=ordre_x, axis=alt.Axis(labelAngle=0)),
        y=alt.Y(f"{y}:O", title=y_titre, sort=ordre_y),
        color=alt.Color(f"{valeur}:Q", title=titre_valeur),  # dégradé : config du thème
        tooltip=[alt.Tooltip(f"{y}:O", title=y_titre), alt.Tooltip(f"{x}:O", title=x_titre),
                 alt.Tooltip(f"{valeur}:Q", title=titre_valeur, format=",.0f")],
    ).properties(height=hauteur))


def pyramide(df, titre_valeur):
    """Pyramide des âges : df avec tranche_age, sexe (« Masculin »/« Féminin ») et valeur"""
    base = alt.Chart(df).transform_calculate(
        signe="datum.sexe == 'Masculin' ? -datum.valeur : datum.valeur")
    return _spec(base.mark_bar().encode(
        y=alt.Y("tranche_age:O", title=None, sort="descending"),
        x=alt.X("signe:Q", title=f"{titre_valeur} (hommes à gauche, femmes à droite)",
                axis=alt.Axis(labelExpr="format(abs(datum.value), ',.0f')")),
        color=alt.Color("sexe:N", title=None, legend=alt.Legend(orient="bottom")),
        tooltip=[alt.Tooltip("tranche_age:O", title="Âge"), alt.Tooltip("sexe:N", title="Sexe"),
                 alt.Tooltip("valeur:Q", title=titre_valeur, format=",.0f")],
    ).properties(height=HAUTEUR))


@lru_cache(maxsize=1)
def _contours_departements():
    """Contours simplifiés des départements métropolitains (GeoJSON, mis en cache)"""
    gdf = gpd.read_file(settings.DEPARTEMENTS_GEOJSON)
    # Simplification puis arrondi à 0,001° (~100 m) : page bien plus légère, rendu identique
    gdf["geometry"] = shapely.set_precision(gdf["geometry"].simplify(0.005, preserve_topology=True).values, 0.001)
    gdf["code"] = gdf["code"].astype(str).str.zfill(2)
    return json.loads(gdf[["code", "nom", "geometry"]].to_json())["features"]


GRIS_HORS_SELECTION = "#8a8f98"


@lru_cache(maxsize=1)
def contours_outre_mer():
    """Contours des communes d'outre-mer (plan, coordonnées écran) et icônes des territoires"""
    with open(settings.CONTOURS_OUTRE_MER, encoding="utf-8") as fichier:
        return json.load(fichier)


def _choroplethe(contours, valeurs, champ, titre, format_valeur, libelle_zone, projection, hauteur,
                 infos=None):
    """Carte choroplèthe générique. contours : features GeoJSON (properties code, nom) ;
    valeurs : DataFrame indexé par code (colonnes accidents, tues et `champ`) ;
    infos : colonne -> titre d'infobulle supplémentaire (ex. région)."""
    infos = infos or {}
    avec, sans = [], []
    for feature in contours:
        props = dict(feature["properties"])
        code = props["code"]
        if code in valeurs.index:
            ligne = valeurs.loc[code]
            v = ligne[champ]
            props.update(accidents=int(ligne["accidents"]), tues=int(ligne["tues"]),
                         valeur=None if v != v else round(float(v), 3),
                         **{c: ligne[c] for c in infos})
        else:
            props.update(accidents=None, tues=None, valeur=None)
        cible = avec if props["valeur"] is not None else sans
        cible.append({"type": "Feature", "geometry": feature["geometry"], "properties": props})

    couches = []
    if sans:
        # Hors sélection ou sans accident : gris neutre, distinct du dégradé
        couches.append(alt.Chart(alt.Data(values=sans)).mark_geoshape(
            fill=GRIS_HORS_SELECTION, fillOpacity=0.25).encode(
            tooltip=[alt.Tooltip("properties.nom:N", title=libelle_zone),
                     alt.Tooltip("properties.accidents:Q", title="Accidents", format=",.0f")]))
    if avec:
        couches.append(alt.Chart(alt.Data(values=avec)).mark_geoshape().encode(  # contours et dégradé : thème
            color=alt.Color("properties.valeur:Q", title=titre),
            tooltip=[alt.Tooltip("properties.nom:N", title=libelle_zone)]
            + [alt.Tooltip(f"properties.{c}:N", title=t) for c, t in infos.items()]
            + [alt.Tooltip("properties.valeur:Q", title=titre, format=format_valeur),
               alt.Tooltip("properties.accidents:Q", title="Accidents", format=",.0f"),
               alt.Tooltip("properties.tues:Q", title="Tués", format=",.0f")],
        ))
    return _spec(alt.layer(*couches).project(**projection).properties(height=hauteur))


def carte_departements(par_dep, champ, titre, format_valeur=",.0f"):
    """Carte choroplèthe de la métropole : par_dep est indexé par code département
    (colonnes nom_region, accidents, tues et la colonne `champ`)."""
    return _choroplethe(_contours_departements(), par_dep.rename(columns={"nom_region": "region"}),
                        champ, titre, format_valeur, "Département", {"type": "conicConformal"}, 520,
                        infos={"region": "Région"})


def carte_communes_outre_mer(territoire, par_com, champ, titre, format_valeur=",.0f"):
    """Carte choroplèthe des communes d'un territoire d'outre-mer : par_com est indexé par code
    commune (colonnes accidents, tues et `champ`). Les contours sont déjà projetés."""
    contours = contours_outre_mer()["territoires"][territoire]["communes"]
    points = [p for f in contours for poly in f["geometry"]["coordinates"] for anneau in poly for p in anneau]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    rapport = (max(ys) - min(ys)) / (max(xs) - min(xs))
    # Hauteur selon les proportions du territoire (largeur utile d'environ 420 px)
    hauteur = int(min(520, max(260, 420 * rapport)))
    # Projection identité : coordonnées écran (axe y vers le bas), ajustées à la taille du graphique
    return _choroplethe(contours, par_com, champ, titre, format_valeur, "Commune",
                        {"type": "identity"}, hauteur)


def carte_points(df, deps, ordre_gravite):
    """Accidents géolocalisés (df : lat, lon, gravite_libelle, …) sur fond des départements choisis"""
    couches = []
    contours = [f for f in _contours_departements() if f["properties"]["code"] in deps]
    if contours:
        # Contour explicite : le thème trace les contours dans la couleur du fond
        couches.append(alt.Chart(alt.Data(values=contours)).mark_geoshape(
            fill="#8a8f98", fillOpacity=0.08, stroke="#8a8f98", strokeWidth=1.2))
    df = df.assign(date=df["date"].astype(str))
    couches.append(alt.Chart(df).mark_circle(size=22, opacity=0.75).encode(
        longitude="lon:Q", latitude="lat:Q",
        color=alt.Color("gravite_libelle:N", title="Gravité",
                        scale=alt.Scale(domain=ordre_gravite[:3], range=COULEURS_GRAVITE),
                        legend=alt.Legend(orient="bottom")),
        order=alt.Order("gravite:Q", sort="descending"),  # les accidents mortels dessinés au-dessus
        href="lien:N",
        tooltip=[alt.Tooltip("date:N", title="Date"), alt.Tooltip("nom_commune:N", title="Commune"),
                 alt.Tooltip("gravite_libelle:N", title="Gravité"),
                 alt.Tooltip("nb_tues:Q", title="Tués"), alt.Tooltip("nb_blesses_hosp:Q", title="Blessés hospitalisés"),
                 alt.Tooltip("nb_blesses_legers:Q", title="Blessés légers")],
    ))
    return _spec(alt.layer(*couches).project(type="mercator").properties(height=560))
