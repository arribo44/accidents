"""Tests des pages, des téléchargements, des pages d'erreur et des protections de sécurité"""

import csv
import io
import json
import re

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from donnees import requetes
from donnees.filtres import lire_filtres
from tableau.views import cellule_sure

SELECTION = "f=1&annee=2024&annee=2025&dep=69"


class PagesTests(SimpleTestCase):
    def setUp(self):
        cache.clear()  # remet à zéro les compteurs de limite de débit

    def test_pages_principales(self):
        for url in ["/", f"/?{SELECTION}&carte=indice", "/?f=1&annee=2025&grav=1&catr=1&lum=3",
                    "/victimes/", f"/victimes/?{SELECTION}&victimes=usagers", "/accidents/",
                    f"/accidents/?{SELECTION}&tri=date&page=3", "/accidents/202500000001/",
                    "/accidents/200500000001/", "/telechargements/", f"/telechargements/?{SELECTION}",
                    "/explorateur/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_selection_vide(self):
        reponse = self.client.get("/?f=1")
        self.assertContains(reponse, "Sélectionner au moins une année")

    def test_valeurs_inconnues_ignorees(self):
        reponse = self.client.get("/?f=1&annee=1990&annee=2025&dep=ZZ&catr=999&carte=<script>")
        self.assertEqual(reponse.status_code, 200)
        self.assertNotContains(reponse, "<script>alert")

    def test_page_hors_limites(self):
        self.assertEqual(self.client.get(f"/accidents/?{SELECTION}&page=999999").status_code, 200)
        self.assertEqual(self.client.get(f"/accidents/?{SELECTION}&page=abc").status_code, 200)


class CartesTests(SimpleTestCase):
    """Carte de la métropole par défaut, icônes des territoires d'outre-mer"""

    def setUp(self):
        cache.clear()

    @staticmethod
    def specs(reponse):
        html = reponse.content.decode()
        return {i: json.loads(s) for i, s in re.findall(
            r'<script id="spec-carte-([^"]+)" type="application/json">(.*?)</script>', html, re.S)}

    def test_metropole_par_defaut_et_onglets_outre_mer(self):
        reponse = self.client.get("/")
        specs = self.specs(reponse)
        self.assertEqual(list(specs), ["metropole", "971", "972", "973", "974", "976", "975", "977", "978",
                                       "988", "987", "986"])
        self.assertContains(reponse, 'id="onglet-metropole" aria-controls="panneau-metropole"')
        self.assertRegex(reponse.content.decode(), r'id="onglet-metropole"[^>]*aria-selected="true"')
        self.assertRegex(reponse.content.decode(), r'id="panneau-974"[^>]*hidden')
        self.assertContains(reponse, "territoire=972")  # lien de repli sans JavaScript

    def test_territoire_choisi_par_l_adresse(self):
        html = self.client.get("/?territoire=974").content.decode()
        self.assertRegex(html, r'id="onglet-974"[^>]*aria-selected="true"')
        self.assertNotRegex(html, r'id="panneau-974"[^>]*hidden')
        html = self.client.get("/?territoire=<x>").content.decode()  # valeur inconnue : métropole
        self.assertRegex(html, r'id="onglet-metropole"[^>]*aria-selected="true"')

    def test_selection_limitee_a_un_territoire(self):
        specs = self.specs(self.client.get("/?f=1&annee=2025&dep=974"))
        self.assertEqual(list(specs), ["974"])

    @staticmethod
    def donnees(spec, couche):
        data = couche.get("data", spec.get("data"))
        return data["values"] if "values" in data else spec["datasets"][data["name"]]

    def test_tous_les_departements_colores(self):
        """Les 96 départements de la métropole ont une valeur ; ceux hors sélection sont en gris"""
        spec = self.specs(self.client.get("/?f=1&annee=2025"))["metropole"]
        self.assertEqual(len(spec["layer"]), 1)
        valeurs = self.donnees(spec, spec["layer"][0])
        self.assertEqual(len(valeurs), 96)
        self.assertTrue(all(v["properties"]["valeur"] is not None for v in valeurs))
        spec = self.specs(self.client.get("/?f=1&annee=2025&dep=22&dep=18"))["metropole"]
        gris, colores = spec["layer"]
        self.assertEqual(len(self.donnees(spec, gris)), 94)
        self.assertEqual({v["properties"]["code"] for v in self.donnees(spec, colores)}, {"22", "18"})


class CartePointsTests(CartesTests):
    """Page « Carte et liste » : mêmes onglets, points chargés depuis /api/points/"""

    def test_onglets_et_points_par_api(self):
        reponse = self.client.get("/accidents/?f=1&annee=2024&annee=2025")
        specs = self.specs(reponse)
        self.assertEqual(list(specs), ["metropole", "971", "972", "973", "974", "976", "975", "977", "978",
                                       "988", "987", "986"])
        self.assertLess(len(reponse.content), 1_500_000)  # points hors de la page
        points = specs["988"]["layer"][-1]["data"]
        self.assertTrue(points["url"].startswith("/api/points/988.json?f=1&annee=2024&annee=2025"))
        donnees = self.client.get(points["url"]).json()
        self.assertGreater(len(donnees), 100)
        self.assertTrue(all(163 < p["lon"] < 169 and p["lien"].startswith("/accidents/") for p in donnees))
        self.assertContains(reponse, "hors du cadre de la carte (Tuamotu, Marquises, Australes et Gambier)")

    def test_cartes_zoomables(self):
        """Emprise transmise au navigateur (zoom) ; lien suivi par le script, pas d'encodage href"""
        specs = self.specs(self.client.get("/accidents/?f=1&annee=2025&dep=69&dep=988"))
        for code, spec in specs.items():
            with self.subTest(territoire=code):
                x0, y0, x1, y1 = spec["usermeta"]["zoom"]["emprise"]
                self.assertTrue(x0 < x1 and y0 < y1)
                self.assertNotIn("href", spec["layer"][-1]["encoding"])
        self.assertTrue(4.2 < specs["metropole"]["usermeta"]["zoom"]["emprise"][0] < 4.4)  # Rhône

    def test_cadre_de_la_polynesie(self):
        """Points de la Polynésie limités aux îles de la Société"""
        donnees = self.client.get("/api/points/987.json?f=1&annee=2024&annee=2025").json()
        self.assertTrue(donnees)
        self.assertTrue(all(-152.5 <= p["lon"] <= -148.5 and -18 <= p["lat"] <= -16 for p in donnees))

    def test_api_points_controlee(self):
        self.assertEqual(self.client.get("/api/points/999.json").status_code, 404)
        self.assertEqual(self.client.get("/api/points/abc.json").status_code, 404)
        self.assertEqual(self.client.get("/api/points/972.json?f=1").json(), [])  # aucune année

    def test_fiche_outre_mer(self):
        from donnees.base import requete_lignes
        num = requete_lignes("SELECT num_acc FROM accidents WHERE dep = '988' AND lat IS NOT NULL LIMIT 1")[0][0]
        spec = json.loads(re.search(r'<script id="spec-carte" type="application/json">(.*?)</script>',
                                    self.client.get(f"/accidents/{num}/").content.decode(), re.S).group(1))
        self.assertEqual(len(spec["layer"]), 2)  # communes voisines et point


class TuilesTests(SimpleTestCase):
    """Fond de carte : tuiles relayées par /tuiles/, limitées aux territoires, gardées en cache"""

    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        cache.clear()
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        reglages = override_settings(TUILES_DIR=Path(dossier.name))
        reglages.enable()
        self.addCleanup(reglages.disable)
        correctif = mock.patch("donnees.tuiles._telecharger", return_value=b"\x89PNG tuile")
        self.telecharger = correctif.start()
        self.addCleanup(correctif.stop)

    def test_tuile_relayee_puis_en_cache(self):
        for _ in range(2):
            reponse = self.client.get("/tuiles/12/2105/1461.png")  # Lyon
            self.assertEqual(reponse.status_code, 200)
            self.assertEqual(reponse["Content-Type"], "image/png")
            self.assertEqual(reponse.content, b"\x89PNG tuile")
        self.assertEqual(self.telecharger.call_count, 1)
        self.assertEqual(self.client.get("/tuiles/10/86/562.png").status_code, 200)  # Tahiti

    def test_tuiles_hors_territoires_refusees(self):
        for url in ["/tuiles/12/0/0.png", "/tuiles/2/9/9.png", "/tuiles/19/266000/180000.png", "/tuiles/x/1/1.png"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.telecharger.assert_not_called()

    def test_serveur_injoignable(self):
        from donnees.tuiles import TuileIndisponible
        self.telecharger.side_effect = TuileIndisponible("injoignable")
        self.assertEqual(self.client.get("/tuiles/12/2105/1461.png").status_code, 502)

    def test_fond_annonce_aux_cartes(self):
        spec = CartesTests.specs(self.client.get("/accidents/?f=1&annee=2025&dep=69"))["metropole"]
        self.assertIn("OpenStreetMap", spec["usermeta"]["zoom"]["fond"]["attribution"])
        with override_settings(TUILES_URL=""):
            spec = CartesTests.specs(self.client.get("/accidents/?f=1&annee=2025&dep=69"))["metropole"]
            self.assertNotIn("fond", spec["usermeta"]["zoom"])


class VersionTests(SimpleTestCase):
    def test_version_en_pied_de_page(self):
        import tomllib

        from django.conf import settings
        with open(settings.BASE_DIR / "pyproject.toml", "rb") as f:
            version = tomllib.load(f)["project"]["version"]
        self.assertEqual(settings.VERSION, version)
        for url in ["/telechargements/", "/explorateur/", "/nexistepas/"]:
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), f'class="version" title="Numéro de release">v{version}<',
                                    status_code=404 if url == "/nexistepas/" else 200)


class ErreursTests(SimpleTestCase):
    def test_404_sur_le_theme_de_la_route(self):
        for url in ["/nexistepas/", "/accidents/209900000001/", "/accidents/12/"]:
            with self.subTest(url=url):
                reponse = self.client.get(url)
                self.assertEqual(reponse.status_code, 404)
                self.assertContains(reponse, "Route sans issue", status_code=404)

    def test_500_et_503(self):
        from django.test import RequestFactory

        from tableau.views import erreur_serveur, page_indisponible
        requete = RequestFactory().get("/", HTTP_HOST="127.0.0.1")
        self.assertContains(erreur_serveur(requete), "Panne", status_code=500)
        self.assertContains(page_indisponible(requete, "base"), "Travaux en cours", status_code=503)
        self.assertContains(page_indisponible(requete, "delai"), "Embouteillage", status_code=503)

    @override_settings(DUCKDB_FILE=__import__("pathlib").Path("/inexistant/base.duckdb"))
    def test_base_absente_donne_503(self):
        reponse = self.client.get("/")
        self.assertEqual(reponse.status_code, 503)
        self.assertIn("Retry-After", reponse)
        self.assertContains(reponse, "Travaux en cours", status_code=503)


class TelechargementsTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_fichier_complet(self):
        reponse = self.client.get("/telechargements/fichiers/nomenclatures.csv.gz")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("attachment", reponse["Content-Disposition"])
        self.assertIn("baac_nomenclatures_2005-2025.csv.gz", reponse["Content-Disposition"])

    def test_pas_de_fichiers_inutilises(self):
        from donnees.datagouv import Ressource
        def pdf(titre):
            return Ressource("x", titre, "pdf", "documentation", 1, "", "", None, None)
        self.assertTrue(pdf("description-des-bases-de-donnees-annuelles.pdf").documente_bases_annuelles)
        self.assertFalse(pdf("description-de-la-liste-des-vehicules-immatricules.pdf").documente_bases_annuelles)
        self.assertFalse(pdf("Description de la base de données agrégée 2006-2011").documente_bases_annuelles)
        reponse = self.client.get("/telechargements/")
        self.assertNotContains(reponse, "immatricul")
        self.assertNotContains(reponse, "agrégée")

    def test_fichier_complet_liste_fermee(self):
        for url in ["/telechargements/fichiers/secret.parquet", "/telechargements/fichiers/accidents.duckdb",
                    "/telechargements/fichiers/..%2Faccidents.parquet"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_export_selection(self):
        reponse = self.client.get(f"/telechargements/selection/accidents.csv?{SELECTION}")
        self.assertEqual(reponse.status_code, 200)
        texte = b"".join(reponse.streaming_content).decode("utf-8-sig")
        lignes = list(csv.reader(io.StringIO(texte)))
        self.assertIn("num_acc", lignes[0])
        self.assertIn("gravite_libelle", lignes[0])
        f = lire_filtres(_get(SELECTION), requetes.options())
        self.assertEqual(len(lignes) - 1, requetes.compter_accidents(f))

    def test_export_usagers_lies_aux_accidents(self):
        reponse = self.client.get(f"/telechargements/selection/usagers.csv?{SELECTION}")
        texte = b"".join(reponse.streaming_content).decode("utf-8-sig")
        lignes = list(csv.DictReader(io.StringIO(texte)))
        self.assertTrue(lignes)
        self.assertEqual({ligne["dep"] for ligne in lignes}, {"69"})

    def test_export_table_inconnue(self):
        self.assertEqual(self.client.get(f"/telechargements/selection/metadonnees.csv?{SELECTION}").status_code, 404)

    def test_neutralisation_formules(self):
        self.assertEqual(cellule_sure("=1+1"), "'=1+1")
        self.assertEqual(cellule_sure("Lyon"), "Lyon")
        self.assertEqual(cellule_sure(-3), -3)


class SecuriteTests(SimpleTestCase):
    def test_entetes(self):
        reponse = self.client.get("/telechargements/")
        self.assertIn("default-src 'none'", reponse["Content-Security-Policy"])
        self.assertEqual(reponse["X-Frame-Options"], "DENY")

    def test_theme_par_defaut_route_de_nuit(self):
        self.client.cookies.clear()
        self.assertContains(self.client.get("/telechargements/"), 'data-theme="bitume"')

    def test_theme_sans_redirection_ouverte(self):
        reponse = self.client.get("/theme/?t=bitume&suivant=//exemple.com/")
        self.assertEqual(reponse["Location"], "/")
        self.assertEqual(reponse.cookies["theme"].value, "bitume")
        reponse = self.client.get("/theme/?t=inconnu&suivant=/victimes/")
        self.assertNotIn("theme", reponse.cookies)


class DonneesTests(SimpleTestCase):
    """Harmonisation des fichiers BAAC"""

    def test_toutes_les_annees(self):
        self.assertEqual(requetes.options()["annees"], list(range(2005, 2026)))

    def test_tues_conformes_aux_fichiers_usagers(self):
        # Tués (grav = 2) relevés dans les fichiers usagers officiels
        attendus = {2005: 5543, 2010: 4172, 2018: 3392, 2019: 3498, 2020: 2780, 2025: 3515}
        f = lire_filtres(_get("f=1&" + "&".join(f"annee={a}" for a in attendus)), requetes.options())
        tues = requetes.agregats(f).groupby("annee")["tues"].sum().to_dict()
        self.assertEqual(tues, attendus)

    def test_departements_harmonises(self):
        from donnees.base import requete_lignes
        inconnus = requete_lignes("SELECT count(*) FROM accidents WHERE nom_dep IS NULL")[0][0]
        self.assertEqual(inconnus, 0)
        # Avant 2019, « 590 » devient « 59 » et « 201 » devient « 2A »
        deps = {r[0] for r in requete_lignes("SELECT DISTINCT dep FROM accidents WHERE annee = 2010")}
        self.assertIn("59", deps)
        self.assertIn("2A", deps)
        self.assertNotIn("590", deps)

    def test_coordonnees_dans_l_emprise(self):
        from donnees.base import requete_lignes
        hors = requete_lignes("""SELECT count(*) FROM accidents WHERE length(dep) = 2 AND lat IS NOT NULL
                                 AND NOT (lat BETWEEN 41 AND 51.5 AND lon BETWEEN -5.5 AND 10)""")[0][0]
        self.assertEqual(hors, 0)


def _get(query):
    from django.http import QueryDict
    return QueryDict(query)
