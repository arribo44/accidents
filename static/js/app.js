// Comportements de l'interface (aucun script en ligne dans les pages : CSP stricte)
(function () {
  'use strict';
  const formulaire = document.getElementById('filtres');

  // Envoi automatique du formulaire de filtres (cases, boutons radio, régions)
  if (formulaire) {
    let minuteur = null;
    const envoyer = function (delai) {
      clearTimeout(minuteur);
      minuteur = setTimeout(function () { formulaire.requestSubmit(); }, delai);
    };
    document.querySelectorAll('[data-auto]').forEach(function (el) {
      el.addEventListener('change', function () { envoyer(700); });
    });
    // Liste des régions : la liste des départements dépend de la sélection
    document.querySelectorAll('[data-auto-select]').forEach(function (el) {
      el.addEventListener('change', function () { envoyer(1200); });
    });
    // Boutons Toutes / Aucune
    document.querySelectorAll('[data-cocher]').forEach(function (bouton) {
      bouton.addEventListener('click', function () {
        const coche = bouton.dataset.valeur === '1';
        formulaire.querySelectorAll('input[name="' + bouton.dataset.cocher + '"]').forEach(function (c) {
          c.checked = coche;
        });
        envoyer(300);
      });
    });
    // Boutons « Tout désélectionner » des listes (régions, départements)
    document.querySelectorAll('[data-vider]').forEach(function (bouton) {
      bouton.addEventListener('click', function () {
        const liste = formulaire.querySelector('select[name="' + bouton.dataset.vider + '"]');
        if (!liste) return;
        Array.from(liste.options).forEach(function (o) { o.selected = false; });
        envoyer(300);
      });
    });
  }

  // Onglets des cartes (métropole, outre-mer) : chaque onglet est aussi un lien
  // ?territoire=… qui fonctionne sans JavaScript ; ici, bascule sans recharger la page.
  document.querySelectorAll('[data-onglets]').forEach(function (groupe) {
    const onglets = Array.from(groupe.querySelectorAll('[role="tab"]'));
    const champ = document.getElementById(groupe.dataset.onglets);  // mémorise le choix dans le formulaire
    const activer = function (onglet, focus) {
      onglets.forEach(function (o) {
        const actif = o === onglet;
        o.setAttribute('aria-selected', actif ? 'true' : 'false');
        o.tabIndex = actif ? 0 : -1;
        const panneau = document.getElementById(o.getAttribute('aria-controls'));
        if (panneau) panneau.hidden = !actif;
      });
      if (focus) onglet.focus();
      if (champ) champ.value = onglet.dataset.valeur;
      const url = new URL(window.location.href);
      url.searchParams.set('territoire', onglet.dataset.valeur);
      history.replaceState(null, '', url);
      const panneau = document.getElementById(onglet.getAttribute('aria-controls'));
      if (panneau) panneau.dispatchEvent(new CustomEvent('graphiques:afficher', { bubbles: true }));
    };
    onglets.forEach(function (onglet, i) {
      onglet.addEventListener('click', function (event) { event.preventDefault(); activer(onglet, false); });
      onglet.addEventListener('keydown', function (event) {
        const pas = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
        if (pas) {
          event.preventDefault();
          activer(onglets[(i + pas + onglets.length) % onglets.length], true);
        } else if (event.key === 'Home' || event.key === 'End') {
          event.preventDefault();
          activer(onglets[event.key === 'Home' ? 0 : onglets.length - 1], true);
        }
      });
    });
  });

  // Bouton « remonter en haut » : visible seulement après un peu de défilement
  const haut = document.getElementById('haut-de-page');
  if (haut) {
    const majVisibilite = function () {
      haut.classList.toggle('cache', window.scrollY < 300);
    };
    majVisibilite();
    window.addEventListener('scroll', majVisibilite, { passive: true });
    haut.addEventListener('click', function (event) {
      event.preventDefault();
      const doux = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      window.scrollTo({ top: 0, behavior: doux ? 'smooth' : 'auto' });
      // Le focus revient en haut pour la navigation au clavier
      document.querySelector('.marque').focus({ preventScroll: true });
    });
  }

  // Choix du thème : appliqué tout de suite, mémorisé dans un cookie lu par le serveur
  // (sans JavaScript, le formulaire passe par /theme/ et le bouton « Appliquer »).
  const choixTheme = document.getElementById('choix-theme');
  if (choixTheme) {
    const liste = choixTheme.querySelector('select');
    const permis = Array.from(liste.options).map(function (o) { return o.value; });
    liste.addEventListener('change', function () {
      const theme = liste.value;
      if (permis.indexOf(theme) === -1) return;
      document.documentElement.dataset.theme = theme;
      document.cookie = 'theme=' + encodeURIComponent(theme) + '; path=/; max-age=31536000; SameSite=Lax' +
        (location.protocol === 'https:' ? '; Secure' : '');
      document.dispatchEvent(new CustomEvent('theme:change', { detail: theme }));
    });
    choixTheme.addEventListener('submit', function (event) {
      event.preventDefault();  // déjà appliqué au changement
    });
  }

  // Fraîcheur des données (comparaison avec data.gouv.fr, faite par le serveur)
  const fraicheur = document.getElementById('fraicheur');
  if (fraicheur) {
    fetch(fraicheur.dataset.url, { headers: { Accept: 'application/json' } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) return;
        const textes = {
          a_jour: 'Données à jour (identiques aux dernières publications sur data.gouv.fr).',
          nouvelle_version: (d.nb_differents || 0) + ' fichier(s) publié(s) ou modifié(s) sur data.gouv.fr depuis ' +
            'la construction de la base : lancer « python DATAS/telecharger.py --construire ».',
          inconnu: 'Fraîcheur des données non vérifiable pour le moment.',
        };
        fraicheur.className = d.statut;
        fraicheur.textContent = textes[d.statut] || '';
      })
      .catch(function () {});
  }
})();
