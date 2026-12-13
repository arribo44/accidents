// Affichage des graphiques Vega-Lite produits côté serveur.
// Compatible avec la CSP stricte : interpréteur d'expressions (pas d'eval),
// rendu canvas et aucun style injecté par vega-embed.
// Les couleurs et polices viennent du thème actif (variables CSS --graph-*),
// et les graphiques sont redessinés quand l'utilisateur change de thème.
(function () {
  'use strict';
  const LOCALE_FR = { decimal: ',', thousands: ' ', grouping: [3], currency: ['', ' €'] };
  const vues = new Map();

  function configTheme() {
    const style = getComputedStyle(document.documentElement);
    const v = function (nom) { return style.getPropertyValue(nom).trim(); };
    const texte = v('--texte'), discret = v('--discret'), bordure = v('--bordure');
    const surface = v('--surface'), accent = v('--accent');
    const categories = [1, 2, 3, 4, 5, 6, 7, 8].map(function (i) { return v('--graph-' + i); }).filter(Boolean);
    const sequence = v('--graph-sequence') || 'viridis';
    const police = v('--police-texte') || 'system-ui, sans-serif';
    return {
      font: police,
      background: 'transparent',
      autosize: { type: 'fit-x', contains: 'padding' },
      view: { stroke: bordure },
      axis: { labelColor: discret, titleColor: texte, gridColor: bordure, domainColor: discret, tickColor: discret },
      legend: { labelColor: discret, titleColor: texte },
      title: { color: texte },
      mark: { color: accent },
      arc: { stroke: surface, strokeWidth: 1 },
      geoshape: { stroke: surface, strokeWidth: 0.5 },
      // Dégradés privés de leur extrémité la plus pâle : une valeur faible reste visiblement
      // colorée et ne se confond pas avec le fond ni avec une zone hors sélection.
      range: {
        category: categories,
        ramp: { scheme: sequence, extent: [0.18, 1] },
        heatmap: { scheme: sequence, extent: [0.18, 1] },
      },
    };
  }

  function afficher(element, config) {
    const source = document.getElementById(element.dataset.spec);
    if (!source) return;
    const spec = JSON.parse(source.textContent);
    vegaEmbed(element, spec, {
      renderer: 'canvas',
      actions: false,
      ast: true,
      expr: window.vegaExpressionInterpreter,
      defaultStyle: false,
      formatLocale: LOCALE_FR,
      tooltip: { disableDefaultStyle: true },
      config: config,
    }).then(function (resultat) {
      vues.set(element, resultat);
    }).catch(function (erreur) {
      element.textContent = 'Graphique indisponible.';
      console.error(erreur);
    });
  }

  // Un graphique dans un bloc masqué (onglet inactif) n'a pas de largeur : il est dessiné
  // seulement quand son bloc devient visible (événement « graphiques:afficher »).
  function visible(element) { return !element.closest('[hidden]'); }

  function toutAfficher() {
    const config = configTheme();
    document.querySelectorAll('[data-spec]').forEach(function (element) {
      const ancienne = vues.get(element);
      if (ancienne) { ancienne.finalize(); vues.delete(element); }
      if (visible(element)) afficher(element, config);
    });
  }

  toutAfficher();
  document.addEventListener('theme:change', toutAfficher);
  document.addEventListener('graphiques:afficher', function (evenement) {
    const config = configTheme();
    evenement.target.querySelectorAll('[data-spec]').forEach(function (element) {
      if (!vues.has(element) && visible(element)) afficher(element, config);
    });
  });
})();
