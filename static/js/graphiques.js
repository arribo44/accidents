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

  // --- Cartes zoomables (usermeta.zoom posé côté serveur : cartes des accidents) ---------------
  // Vega-Lite n'offre pas de zoom sur une projection : la spécification est compilée en Vega et le
  // cadrage automatique (fit) remplacé par une échelle et un centre pilotés par des signaux.
  // Molette : zoom autour du pointeur ; glisser : déplacement ; double-clic : cadrage initial.
  const ZOOM_MAX = 80;
  const RAD = Math.PI / 180;
  const mercator = function (lat) { return Math.log(Math.tan(Math.PI / 4 + lat * RAD / 2)); };

  function specZoomable(spec, config) {
    const zoom = spec.usermeta && spec.usermeta.zoom;
    if (!zoom || !window.vegaLite || !zoom.emprise) return null;
    const e = zoom.emprise;  // [lon min, lat min, lon max, lat max]
    const fond = zoom.fond;  // fond de carte en tuiles (rues, villes), relayé par le serveur
    const vg = window.vegaLite.compile(spec, { config: config }).spec;
    if (!vg.projections || vg.projections.length !== 1) return null;
    const initial = { z: 1, lon: (e[0] + e[2]) / 2, ym: (mercator(e[1]) + mercator(e[3])) / 2 };
    const litteral = function (v) { return '{z: ' + v.z + ', lon: ' + v.lon + ', ym: ' + v.ym + '}'; };
    const nouveauZ = 'clamp(vue.z * pow(1.002, -event.deltaY), 1, zmax)';
    vg.signals = (vg.signals || []).concat([
      // pixels par radian au zoom 1 : l'emprise tient dans la carte
      { name: 'k0', update: 'min(width / ' + (e[2] - e[0]) * RAD + ', height / ' + (mercator(e[3]) - mercator(e[1])) + ')' },
      // zoom maximal : jusqu'au niveau de détail le plus fin des tuiles du fond de carte, s'il y en a un
      { name: 'zmax', update: fond ? 'max(' + ZOOM_MAX + ', pow(2, ' + fond.zoom_max + ') * 256 / (2 * PI * k0))' : '' + ZOOM_MAX },
      { name: 'debut', value: null, on: [{ events: 'mousedown', update: '{x: x(), y: y(), lon: vue.lon, ym: vue.ym}' }] },
      { name: 'vue', value: initial, on: [
        { events: 'wheel!', force: true, update:
          '{z: ' + nouveauZ + ', lon: vue.lon + (x() - width / 2) / k0 * (1 / vue.z - 1 / ' + nouveauZ + ') / PI * 180,' +
          ' ym: vue.ym - (y() - height / 2) / k0 * (1 / vue.z - 1 / ' + nouveauZ + ')}' },
        { events: '[mousedown, window:mouseup] > window:mousemove!', update:
          '{z: vue.z, lon: debut.lon - (x() - debut.x) / (k0 * vue.z) / PI * 180, ym: debut.ym + (y() - debut.y) / (k0 * vue.z)}' },
        { events: 'dblclick!', update: litteral(initial) },
      ] },
      { name: 'centre_lat', update: '(2 * atan(exp(vue.ym)) - PI / 2) / PI * 180' },
    ]);
    vg.projections = [{
      name: vg.projections[0].name, type: 'mercator',
      scale: { signal: 'k0 * vue.z' }, center: { signal: '[vue.lon, centre_lat]' },
      translate: { signal: '[width / 2, height / 2]' },
    }];
    if (fond) ajouterFond(vg, fond);
    vg.marks.forEach(function (m) { m.clip = true; });  // rien ne déborde du cadre en zoomant
    return { spec: vg, initial: initial };
  }

  // Fond de carte en tuiles Web Mercator (/tuiles/z/x/y.png) sous les autres calques. La projection
  // (Mercator, échelle k0 * vue.z en pixels par radian, centrée sur vue) est celle des tuiles :
  // le niveau de tuiles est celui dont la taille à l'écran est la plus proche de 256 pixels.
  function ajouterFond(vg, fond) {
    vg.signals.push(
      { name: 'tuile_z', update: 'clamp(round(log(2 * PI * k0 * vue.z / 256) / LN2), 0, ' + fond.zoom_max + ')' },
      { name: 'tuile_n', update: 'pow(2, tuile_z)' },
      { name: 'tuile_px', update: '2 * PI * k0 * vue.z / tuile_n' },
      // position à l'écran du coin nord-ouest du monde (longitude -180°, haut de la projection)
      { name: 'tuile_ox', update: 'width / 2 - k0 * vue.z * (PI + vue.lon * PI / 180)' },
      { name: 'tuile_oy', update: 'height / 2 - k0 * vue.z * (PI - vue.ym)' },
      { name: 'tuile_x0', update: 'floor(-tuile_ox / tuile_px)' },
      { name: 'tuile_y0', update: 'max(0, floor(-tuile_oy / tuile_px))' },
      { name: 'tuile_nx', update: 'floor((width - tuile_ox) / tuile_px) - tuile_x0 + 1' },
      { name: 'tuile_ny', update: 'max(0, min(tuile_n - 1, floor((height - tuile_oy) / tuile_px)) - tuile_y0 + 1)' }
    );
    vg.data = (vg.data || []).concat([{ name: 'tuiles', transform: [
      { type: 'sequence', start: 0, stop: { signal: 'tuile_nx * tuile_ny' }, as: 'k' },
      { type: 'formula', as: 'tx', expr: 'tuile_x0 + floor(datum.k / tuile_ny)' },
      { type: 'formula', as: 'ty', expr: 'tuile_y0 + datum.k % tuile_ny' },
      { type: 'formula', as: 'url', expr: "'/tuiles/' + tuile_z + '/' + ((datum.tx % tuile_n) + tuile_n) % tuile_n + '/' + datum.ty + '.png'" },
    ] }]);
    vg.marks.unshift({ type: 'image', name: 'fond_tuiles', from: { data: 'tuiles' }, interactive: false, encode: { update: {
      url: { field: 'url' }, aspect: { value: false },
      x: { signal: 'tuile_ox + datum.tx * tuile_px' }, y: { signal: 'tuile_oy + datum.ty * tuile_px' },
      // un demi-pixel de plus : pas de liseré entre deux tuiles voisines
      width: { signal: 'tuile_px + 0.5' }, height: { signal: 'tuile_px + 0.5' },
    } } });
    // Mention obligatoire de la source du fond de carte, en bas à droite
    vg.marks.push(
      { type: 'rect', interactive: false, encode: { update: {
        x: { signal: 'width - ' + (fond.attribution.length * 5.2 + 8) }, x2: { signal: 'width' },
        y: { signal: 'height - 15' }, y2: { signal: 'height' }, fill: { value: '#ffffff' }, opacity: { value: 0.75 },
      } } },
      { type: 'text', interactive: false, encode: { update: {
        x: { signal: 'width - 4' }, y: { signal: 'height - 3' }, align: { value: 'right' }, baseline: { value: 'bottom' },
        text: { value: fond.attribution }, fontSize: { value: 10 }, fill: { value: '#333333' },
      } } }
    );
  }

  function bouton(texte, titre, action) {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = texte;
    b.title = titre;
    b.setAttribute('aria-label', titre);
    b.addEventListener('click', action);
    return b;
  }

  function activerZoom(element, view, initial) {
    const regler = function (v) { view.signal('vue', v).runAsync(); };
    const facteur = function (f) {
      const v = view.signal('vue');
      regler({ z: Math.min(view.signal('zmax'), Math.max(1, v.z * f)), lon: v.lon, ym: v.ym });
    };
    const commandes = document.createElement('div');
    commandes.className = 'zoom-carte';
    commandes.append(bouton('+', 'Zoomer', function () { facteur(1.6); }),
                     bouton('−', 'Dézoomer', function () { facteur(1 / 1.6); }),
                     bouton('⟲', 'Revenir au cadrage initial', function () { regler(initial); }));
    element.classList.add('zoomable');
    element.append(commandes);

    // Un clic sur un point ouvre sa fiche, sauf à la fin d'un glisser-déplacer
    let depart = null;
    view.addEventListener('mousedown', function (event) { depart = [event.clientX, event.clientY]; });
    view.addEventListener('click', function (event, item) {
      const glisse = depart && Math.hypot(event.clientX - depart[0], event.clientY - depart[1]) > 4;
      const lien = item && item.datum && item.datum.lien;
      if (!glisse && typeof lien === 'string' && /^\/accidents\/20[0-9]{10}\/$/.test(lien)) {
        window.location.assign(lien);
      }
    });
  }

  function afficher(element, config) {
    const source = document.getElementById(element.dataset.spec);
    if (!source) return;
    const spec = JSON.parse(source.textContent);
    const options = {
      renderer: 'canvas',
      actions: false,
      ast: true,
      expr: window.vegaExpressionInterpreter,
      defaultStyle: false,
      formatLocale: LOCALE_FR,
      tooltip: { disableDefaultStyle: true },
      config: config,
    };
    let zoom = null;
    try { zoom = specZoomable(spec, config); } catch (erreur) { console.error(erreur); }
    if (zoom) {  // spécification Vega déjà compilée avec la configuration du thème
      options.mode = 'vega';
      delete options.config;
    }
    vegaEmbed(element, zoom ? zoom.spec : spec, options).then(function (resultat) {
      vues.set(element, resultat);
      if (zoom) activerZoom(element, resultat.view, zoom.initial);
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
