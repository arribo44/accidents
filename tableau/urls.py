from django.urls import path, re_path

from . import views

urlpatterns = [
    path("", views.national, name="national"),
    path("victimes/", views.victimes, name="victimes"),
    path("accidents/", views.accidents, name="accidents"),
    # Numéro d'accident : 12 chiffres
    re_path(r"^accidents/(?P<num_acc>20[0-9]{10})/$", views.accident, name="accident"),
    path("telechargements/", views.telechargements, name="telechargements"),
    re_path(r"^telechargements/fichiers/(?P<nom>[a-z]+)\.(?P<ext>parquet|csv\.gz)$", views.fichier_complet,
            name="fichier_complet"),
    re_path(r"^telechargements/selection/(?P<table>[a-z]+)\.csv$", views.export_csv, name="export_csv"),
    path("theme/", views.choisir_theme, name="choisir_theme"),
    path("api/fraicheur", views.api_fraicheur, name="api_fraicheur"),
    re_path(r"^tuiles/(?P<z>[0-9]{1,2})/(?P<x>[0-9]{1,6})/(?P<y>[0-9]{1,6})\.png$", views.tuile, name="tuile"),
    re_path(r"^api/points/(?P<territoire>metropole|9[78][0-9])\.json$", views.api_points, name="api_points"),
]
