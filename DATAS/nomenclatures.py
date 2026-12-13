"""
Libellés des codes des bases annuelles des accidents corporels (BAAC, ONISR).

D'après les notices « Description des bases de données annuelles » publiées avec
le jeu de données. Les codes sont des entiers ; « -1 » (non renseigné) devient NULL
dans la base. Quand un code a changé de sens en 2019, le libellé le précise.

Chargé dans la table `nomenclatures` (variable, code, libelle) par create_duckdb.py.
"""

NOMENCLATURES = {
    # ---------------------------------------------------------------- caractéristiques
    "lum": {
        1: "Plein jour", 2: "Crépuscule ou aube", 3: "Nuit sans éclairage public",
        4: "Nuit avec éclairage public non allumé", 5: "Nuit avec éclairage public allumé",
    },
    "agg": {1: "Hors agglomération", 2: "En agglomération"},
    "int": {
        1: "Hors intersection", 2: "Intersection en X", 3: "Intersection en T", 4: "Intersection en Y",
        5: "Intersection à plus de 4 branches", 6: "Giratoire", 7: "Place", 8: "Passage à niveau",
        9: "Autre intersection",
    },
    "atm": {
        1: "Normale", 2: "Pluie légère", 3: "Pluie forte", 4: "Neige, grêle", 5: "Brouillard, fumée",
        6: "Vent fort, tempête", 7: "Temps éblouissant", 8: "Temps couvert", 9: "Autre",
    },
    "col": {
        1: "Deux véhicules, frontale", 2: "Deux véhicules, par l'arrière", 3: "Deux véhicules, par le côté",
        4: "Trois véhicules et plus, en chaîne", 5: "Trois véhicules et plus, collisions multiples",
        6: "Autre collision", 7: "Sans collision",
    },
    # ---------------------------------------------------------------- lieux
    "catr": {
        1: "Autoroute", 2: "Route nationale", 3: "Route départementale", 4: "Voie communale",
        5: "Hors réseau public", 6: "Parc de stationnement", 7: "Route de métropole urbaine", 9: "Autre",
    },
    "circ": {1: "À sens unique", 2: "Bidirectionnelle", 3: "À chaussées séparées",
             4: "Avec voies d'affectation variable"},
    "vosp": {0: "Sans objet", 1: "Piste cyclable", 2: "Bande cyclable", 3: "Voie réservée"},
    "prof": {1: "Plat", 2: "Pente", 3: "Sommet de côte", 4: "Bas de côte"},
    "plan": {1: "Partie rectiligne", 2: "En courbe à gauche", 3: "En courbe à droite", 4: "En « S »"},
    "surf": {
        1: "Normale", 2: "Mouillée", 3: "Flaques", 4: "Inondée", 5: "Enneigée", 6: "Boue", 7: "Verglacée",
        8: "Corps gras, huile", 9: "Autre",
    },
    "infra": {
        0: "Aucun", 1: "Souterrain, tunnel", 2: "Pont, autopont", 3: "Bretelle d'échangeur",
        4: "Voie ferrée", 5: "Carrefour aménagé", 6: "Zone piétonne", 7: "Zone de péage", 8: "Chantier",
        9: "Autre",
    },
    "situ": {
        0: "Aucun", 1: "Sur chaussée", 2: "Sur bande d'arrêt d'urgence", 3: "Sur accotement",
        4: "Sur trottoir", 5: "Sur piste cyclable", 6: "Sur autre voie spéciale", 8: "Autre",
    },
    # ---------------------------------------------------------------- véhicules
    "catv": {
        0: "Indéterminable", 1: "Bicyclette", 2: "Cyclomoteur < 50 cm³", 3: "Voiturette",
        4: "Scooter immatriculé (avant 2007)", 5: "Motocyclette (avant 2007)", 6: "Side-car (avant 2007)",
        7: "Véhicule léger seul", 8: "VL + caravane (avant 2007)", 9: "VL + remorque (avant 2007)",
        10: "Véhicule utilitaire seul (1,5 à 3,5 t)", 11: "VU + caravane (avant 2007)",
        12: "VU + remorque (avant 2007)", 13: "Poids lourd seul (3,5 à 7,5 t)", 14: "Poids lourd seul > 7,5 t",
        15: "Poids lourd > 3,5 t + remorque", 16: "Tracteur routier seul", 17: "Tracteur routier + semi-remorque",
        18: "Transport en commun (avant 2007)", 19: "Tramway (avant 2007)", 20: "Engin spécial",
        21: "Tracteur agricole", 30: "Scooter < 50 cm³", 31: "Motocyclette 50 à 125 cm³",
        32: "Scooter 50 à 125 cm³", 33: "Motocyclette > 125 cm³", 34: "Scooter > 125 cm³",
        35: "Quad léger ≤ 50 cm³", 36: "Quad lourd > 50 cm³", 37: "Autobus", 38: "Autocar", 39: "Train",
        40: "Tramway", 41: "3 roues motorisé ≤ 50 cm³", 42: "3 roues motorisé 50 à 125 cm³",
        43: "3 roues motorisé > 125 cm³", 50: "EDP à moteur (trottinette électrique…)",
        60: "EDP sans moteur", 80: "Vélo à assistance électrique", 99: "Autre véhicule",
    },
    "obs": {
        0: "Sans objet", 1: "Véhicule en stationnement", 2: "Arbre", 3: "Glissière métallique",
        4: "Glissière béton", 5: "Autre glissière", 6: "Bâtiment, mur, pile de pont",
        7: "Support de signalisation verticale ou poste d'appel d'urgence", 8: "Poteau", 9: "Mobilier urbain",
        10: "Parapet", 11: "Îlot, refuge, borne haute", 12: "Bordure de trottoir", 13: "Fossé, talus, paroi rocheuse",
        14: "Autre obstacle fixe sur chaussée", 15: "Autre obstacle fixe sur trottoir ou accotement",
        16: "Sortie de chaussée sans obstacle", 17: "Buse, tête d'aqueduc",
    },
    "obsm": {0: "Aucun", 1: "Piéton", 2: "Véhicule", 4: "Véhicule sur rail", 5: "Animal domestique",
             6: "Animal sauvage", 9: "Autre"},
    "choc": {
        0: "Aucun", 1: "Avant", 2: "Avant droit", 3: "Avant gauche", 4: "Arrière", 5: "Arrière droit",
        6: "Arrière gauche", 7: "Côté droit", 8: "Côté gauche", 9: "Chocs multiples (tonneaux)",
    },
    "manv": {
        0: "Inconnue", 1: "Sans changement de direction", 2: "Même sens, même file", 3: "Entre deux files",
        4: "En marche arrière", 5: "À contresens", 6: "En franchissant le terre-plein central",
        7: "Dans le couloir bus, même sens", 8: "Dans le couloir bus, sens inverse", 9: "En s'insérant",
        10: "En faisant demi-tour sur la chaussée", 11: "Changeant de file à gauche",
        12: "Changeant de file à droite", 13: "Déporté à gauche", 14: "Déporté à droite",
        15: "Tournant à gauche", 16: "Tournant à droite", 17: "Dépassant à gauche", 18: "Dépassant à droite",
        19: "Traversant la chaussée", 20: "Manœuvre de stationnement", 21: "Manœuvre d'évitement",
        22: "Ouverture de porte", 23: "Arrêté (hors stationnement)", 24: "En stationnement (avec occupants)",
        25: "Circulant sur trottoir", 26: "Autres manœuvres",
    },
    "motor": {0: "Inconnue", 1: "Hydrocarbures", 2: "Hybride électrique", 3: "Électrique", 4: "Hydrogène",
              5: "Humaine", 6: "Autre"},
    # ---------------------------------------------------------------- usagers
    "catu": {1: "Conducteur", 2: "Passager", 3: "Piéton", 4: "Piéton en roller ou trottinette (avant 2019)"},
    "grav": {1: "Indemne", 2: "Tué", 3: "Blessé hospitalisé", 4: "Blessé léger"},
    "sexe": {1: "Masculin", 2: "Féminin"},
    "trajet": {0: "Non renseigné", 1: "Domicile – travail", 2: "Domicile – école", 3: "Courses – achats",
               4: "Utilisation professionnelle", 5: "Promenade – loisirs", 9: "Autre"},
    "locp": {
        0: "Sans objet", 1: "Sur chaussée, à plus de 50 m du passage piéton",
        2: "Sur chaussée, à moins de 50 m du passage piéton", 3: "Sur passage piéton sans signalisation lumineuse",
        4: "Sur passage piéton avec signalisation lumineuse", 5: "Sur trottoir", 6: "Sur accotement",
        7: "Sur refuge ou BAU", 8: "Sur contre-allée", 9: "Inconnue",
    },
    "etatp": {1: "Seul", 2: "Accompagné", 3: "En groupe"},
    # Équipements de sécurité depuis 2019 (secu1, secu2, secu3)
    "secu": {0: "Aucun équipement", 1: "Ceinture", 2: "Casque", 3: "Dispositif enfants",
             4: "Gilet réfléchissant", 5: "Airbag (2RM/3RM)", 6: "Gants (2RM/3RM)", 7: "Gants + airbag (2RM/3RM)",
             8: "Non déterminable", 9: "Autre"},
    # Champs dérivés (calculés par create_duckdb.py)
    "gravite": {1: "Mortel", 2: "Grave non mortel", 3: "Léger"},
    "jour_semaine": {1: "Lundi", 2: "Mardi", 3: "Mercredi", 4: "Jeudi", 5: "Vendredi", 6: "Samedi", 7: "Dimanche"},
    "mois": {1: "Janvier", 2: "Février", 3: "Mars", 4: "Avril", 5: "Mai", 6: "Juin", 7: "Juillet", 8: "Août",
             9: "Septembre", 10: "Octobre", 11: "Novembre", 12: "Décembre"},
}

# Regroupement des catégories de véhicules en grands modes de déplacement
MODES = {
    "Vélo": [1, 80],
    "EDP (trottinette…)": [50, 60],
    "Cyclomoteur": [2, 30, 41],
    "Moto": [4, 5, 6, 31, 32, 33, 34, 42, 43],
    "Voiture": [3, 7, 8, 9],
    "Utilitaire": [10, 11, 12],
    "Poids lourd": [13, 14, 15, 16, 17],
    "Transport collectif": [18, 19, 37, 38, 39, 40],
    "Autre": [0, 20, 21, 35, 36, 99],
}
MODE_PIETON = "Piéton"

# Départements absents du référentiel INSEE des départements (collectivités d'outre-mer)
COLLECTIVITES = {
    "975": "Saint-Pierre-et-Miquelon", "977": "Saint-Barthélemy", "978": "Saint-Martin",
    "986": "Wallis-et-Futuna", "987": "Polynésie française", "988": "Nouvelle-Calédonie",
}
REGION_COLLECTIVITES = ("COM", "Collectivités d'outre-mer")

# Tranches d'âge des usagers
TRANCHES_AGE = [(0, 14, "0-14 ans"), (15, 17, "15-17 ans"), (18, 24, "18-24 ans"), (25, 34, "25-34 ans"),
                (35, 44, "35-44 ans"), (45, 54, "45-54 ans"), (55, 64, "55-64 ans"), (65, 74, "65-74 ans"),
                (75, 200, "75 ans et plus")]
