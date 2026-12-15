function readStoredChartLang() {
  try {
    const saved = window.localStorage.getItem("ldc_chart_lang");
    return saved === "en" ? "en" : "fr";
  } catch (_err) {
    return "fr";
  }
}

function saveStoredChartLang(lang) {
  try {
    window.localStorage.setItem("ldc_chart_lang", lang);
  } catch (_err) {
    // Ignore storage errors (navigation privée / restrictions navigateur).
  }
}

function readStoredCompetition() {
  try {
    const saved = window.localStorage.getItem("ldc_active_competition");
    return saved === "europa_league" ? "europa_league" : "champions_league";
  } catch (_err) {
    return "champions_league";
  }
}

function saveStoredCompetition(competitionId) {
  try {
    window.localStorage.setItem("ldc_active_competition", competitionId);
  } catch (_err) {
    // Ignore storage errors (navigation privée / restrictions navigateur).
  }
}

const COMPETITION_CONFIG = {
  champions_league: {
    id: "champions_league",
    badge: "LDC",
    title: "OBSERVATOIRE LIGUE DES CHAMPIONS",
    docTitle: "Ligue des Champions 2026-27 — Observatoire & Projections",
    labelFr: "Ligue des Champions",
    defaultTeam: "PSG",
    defaultDuelA: "PSG",
    defaultDuelB: "Bayern",
    frenchClubs: ["PSG", "Lille", "Lens"],
    frenchDesc: "Situation et perspectives de qualification pour le PSG, Lille et Lens.",
    eloScaleHtml:
      "<strong>Repères d'échelle :</strong> environ <strong>1 550</strong> pour un petit club européen, " +
      "<strong>1 800</strong> pour un club régulier de Ligue des Champions, et <strong>2 000 à 2 150</strong> pour les grands favoris au titre.",
    zoneColors: { top8: "vert", play: "jaune", out: "rose" },
  },
  europa_league: {
    id: "europa_league",
    badge: "UEL",
    title: "OBSERVATOIRE EUROPA LEAGUE",
    docTitle: "Europa League 2026-27 — Observatoire & Projections",
    labelFr: "Europa League",
    defaultTeam: "Lyon",
    defaultDuelA: "Lyon",
    defaultDuelB: "Juventus",
    frenchClubs: ["Lyon", "Marseille", "Rennes"],
    frenchDesc: "Situation et perspectives de qualification pour Lyon, Marseille et Rennes.",
    eloScaleHtml:
      "<strong>Repères d'échelle :</strong> environ <strong>1 450</strong> pour un petit club européen, " +
      "<strong>1 700</strong> pour un club régulier d'Europa League, et <strong>1 840 à 1 900</strong> pour les grands favoris au titre.",
    zoneColors: { top8: "émeraude", play: "orange", out: "rubis" },
  },
};

const perCompetitionMemory = {
  champions_league: {
    selectedTeam: "PSG",
    duelA: "PSG",
    duelB: "Bayern",
    calMatchday: null,
    calClub: "",
  },
  europa_league: {
    selectedTeam: "Lyon",
    duelA: "Lyon",
    duelB: "Juventus",
    calMatchday: null,
    calClub: "",
  },
};

const initialComp = readStoredCompetition();
const initialMeta = COMPETITION_CONFIG[initialComp] || COMPETITION_CONFIG.champions_league;

const state = {
  competitions: [],
  activeCompetition: initialMeta.id,
  frenchClubs: new Set(initialMeta.frenchClubs),
  sources: [],
  activeSource: "clubelo",
  outputFolder: `${initialMeta.id}/clubelo`,
  chartLang: readStoredChartLang(),
  available: true,
  matchday: 4,
  matchdayInProgress: null,
  playedInCurrentMd: 0,
  matchesPerDay: 18,
  matchdayLabel: "",
  totalMatchdays: 8,
  teams: [],
  played: [],
  remaining: [],
  defaultElo: {},
  manualElo: {},
  selectedTeam: initialMeta.defaultTeam,
  selectedRankPos: 8,
  duelA: initialMeta.defaultDuelA,
  duelB: initialMeta.defaultDuelB,
  activeChart: "classement",
  activeKeyMetric: "rank",
  tableFilter: "all",
  sortKey: "exp_pts",
  sortDesc: true,
  calMatchday: null,
  calSort: "order",
  calClub: "",
  cacheBust: Date.now(),
  projectionVersion: null,
  liveSync: null,
};

function getCompMeta(compId = state.activeCompetition) {
  return COMPETITION_CONFIG[compId] || COMPETITION_CONFIG.champions_league;
}

function getChartDescriptions() {
  const { top8, play, out } = getCompMeta().zoneColors;
  return {
    classement: `Probabilité pour le club de terminer à chacune des 36 places finales, de la 36e place à gauche jusqu'à la 1re place à droite (${out} : élimination, ${play} : barrages, ${top8} : Top 8 direct).`,
    points: `Distribution du total de points en fin de phase de ligue. Le trait pointillé ${top8} indique la moyenne attendue et les barres ${play} représentent la plage probable (80 % des scénarios).`,
    seuils_points: `Pour chaque total de points atteignable par ce club (en tenant compte de sa différence de buts actuelle), probabilité de finir directement en Top 8 (${top8}), en barrages (${play}) ou éliminé (${out}).`,
    matchs_cles: "Les 10 rencontres à venir qui créent le plus grand écart de classement final moyen (en places) pour le club selon leur issue (1 / N / 2).",
    matchs_cles_top8: "Les 10 rencontres à venir qui font le plus varier la probabilité du club de terminer dans le Top 8 (qualification directe) selon leur issue (1 / N / 2).",
    matchs_cles_top24: "Les 10 rencontres à venir qui font le plus varier la probabilité du club de terminer dans le Top 24 (qualification en barrages ou mieux) selon leur issue (1 / N / 2).",
    calendrier: "Affiches restantes du club avec les probabilités (Domicile / Nul / Extérieur) et l'écart de classement final moyen en jeu pour chacune des deux équipes.",
    all: "Vue complète réunissant les 4 graphiques analytiques du club (classement, points, seuils de points et matchs décisifs selon l'indicateur choisi).",
  };
}

function applyCompetitionBranding(compId = state.activeCompetition) {
  const meta = getCompMeta(compId);
  document.documentElement.dataset.competition = meta.id;
  document.title = meta.docTitle;

  const badge = document.getElementById("brand-badge");
  if (badge) badge.textContent = meta.badge;

  const title = document.getElementById("brand-title");
  if (title) title.textContent = meta.title;

  const frDesc = document.getElementById("french-focus-desc");
  if (frDesc) frDesc.textContent = meta.frenchDesc;

  const eloRule = document.getElementById("elo-scale-rule");
  if (eloRule) eloRule.innerHTML = meta.eloScaleHtml;

  const ovCap = document.getElementById("overview-chart-caption");
  if (ovCap) {
    ovCap.textContent =
      `Vue synthétique des 36 équipes : probabilité de qualification directe en 8es (${meta.zoneColors.top8}), ` +
      `de passage par les barrages (${meta.zoneColors.play}) ou d'élimination (${meta.zoneColors.out}).`;
  }

  const thCap = document.getElementById("thresholds-chart-caption");
  if (thCap) {
    thCap.textContent =
      `Combien de points faut-il viser ? Pour chaque total final de points, ce graphique empilé indique la probabilité de terminer directement en 8es (${meta.zoneColors.top8}), ` +
      `en barrages (${meta.zoneColors.play}) ou éliminé (${meta.zoneColors.out}).`;
  }

  const aboutHero = document.getElementById("about-hero-desc");
  if (aboutHero) {
    const prep = meta.id === "europa_league" ? "de l'Europa League" : "de la Ligue des Champions";
    aboutHero.textContent =
      `Cette application combine les résultats réels ${prep} avec une modélisation statistique ` +
      `de toutes les rencontres restantes afin d'estimer les chances de chaque club.`;
  }

  const aboutSim = document.getElementById("about-sim-intro");
  if (aboutSim && (state.played.length > 0 || state.remaining.length > 0)) {
    aboutSim.textContent =
      `Pour chaque scénario simulé, les ${state.played.length} matchs déjà joués sont conservés tels quels, ` +
      `puis les ${state.remaining.length} matchs restants sont joués virtuellement :`;
  }

  const aboutKey = document.getElementById("about-key-matches-intro");
  if (aboutKey && state.remaining.length > 0) {
    aboutKey.innerHTML =
      `Sur la fiche de chaque club, le graphique des <strong>Matchs clés</strong> classe les ` +
      `${state.remaining.length} rencontres restantes selon leur impact sur le classement final du club :`;
  }

  document.querySelectorAll("#competition-switcher .comp-switch-btn").forEach(btn => {
    const isActive = btn.dataset.competition === meta.id;
    btn.classList.toggle("active", isActive);
    btn.setAttribute("aria-pressed", String(isActive));
  });
}

function pct(val) {
  const p = val * 100;
  if (p === 0) return "0.0 %";
  if (p < 0.05) return "<0.1 %";
  if (p === 100) return "100.0 %";
  if (p > 99.95) return ">99.9 %";
  return `${p.toFixed(1)} %`;
}

function setStatus(msg, kind = "") {
  const el = document.getElementById("status-bar");
  el.textContent = msg;
  el.className = "toast-status" + (kind ? ` ${kind}` : "");
}

function renderLiveSyncStatus() {
  const el = document.getElementById("live-sync-status");
  if (!el) return;
  const sync = state.liveSync;
  const provider = sync && sync.provider ? sync.provider : "UEFA.com";
  if (!sync || !sync.configured) {
    el.textContent = `Synchronisation des scores (${provider}) désactivée : configuration manquante.`;
    el.className = "brand-sub live-sync-status muted";
    return;
  }
  if (!sync.connected) {
    el.textContent = `Flux ${provider} indisponible — dernier état conservé.${sync.error ? " " + sync.error : ""}`;
    el.className = "brand-sub live-sync-status warning";
    return;
  }
  if (sync.projection_error) {
    el.textContent = sync.projection_error;
    el.className = "brand-sub live-sync-status warning";
    return;
  }
  const checkedAt = sync.last_checked_at
    ? new Date(sync.last_checked_at).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : "—";
  const liveLabel = sync.live_matches > 0 ? ` · ${sync.live_matches} match(s) en cours` : "";
  const coverageLabel = sync.total_fixtures
    ? ` · ${sync.matched_fixtures}/${sync.total_fixtures} matchs reconnus`
    : "";
  el.textContent = `Sync ${provider} vérifiée à ${checkedAt} · contrôle toutes les ${sync.poll_seconds || 300} s${liveLabel}${coverageLabel}`;
  el.className = "brand-sub live-sync-status ok";
}

function openLightbox(src) {
  const lb = document.getElementById("lightbox");
  document.getElementById("lightbox-img").src = src;
  lb.classList.add("open");
}

function navigateTo(pageId) {
  document.querySelectorAll("#main-nav .nav-tab").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.page === pageId);
  });
  document.querySelectorAll(".page-view").forEach(sec => {
    sec.classList.toggle("active", sec.id === pageId);
  });
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function selectClubAndOpen(teamName) {
  state.selectedTeam = teamName;
  renderClubExplorer();
  navigateTo("page-club");
}

function formatHomeHeroDescription() {
  const meta = getCompMeta();
  const total = state.totalMatchdays || 8;
  const inProg = state.matchdayInProgress;
  const completed = state.matchday ?? 0;
  const effectiveMd = inProg ?? completed;

  let detail;
  if (inProg) {
    detail = `journée ${inProg} sur ${total} en cours, ${state.playedInCurrentMd}/${state.matchesPerDay} matchs disputés`;
  } else {
    const unit = completed > 1 ? "journées disputées" : "journée disputée";
    detail = `${completed} ${unit} sur ${total}`;
  }

  let stage;
  if (effectiveMd <= 0) {
    stage = "Avant le coup d'envoi de la phase de ligue";
  } else if (effectiveMd <= 2) {
    stage = "En début de phase de ligue";
  } else if (effectiveMd === 3) {
    stage = "Dans la première moitié de la phase de ligue";
  } else if (effectiveMd === 4) {
    stage = "À mi-parcours de la phase de ligue";
  } else if (effectiveMd < total - 1) {
    stage = "À l'approche de la fin de la phase de ligue";
  } else if (effectiveMd === total - 1) {
    stage = "Dans la dernière ligne droite de la phase de ligue";
  } else if (inProg) {
    stage = "Lors de l'ultime journée de la phase de ligue";
  } else {
    stage = "Au terme de la phase de ligue";
  }

  const compLabel = meta.id === "europa_league" ? "d'Europa League" : "de Ligue des Champions";
  return `${stage} (${detail}), explorez les chances de qualification de chacun des 36 clubs ${compLabel}, le nombre de points nécessaires à chaque palier et les affiches les plus décisives.`;
}

async function loadState(source = null, competition = state.activeCompetition) {
  const params = new URLSearchParams();
  if (competition) params.set("competition", competition);
  if (source) params.set("source", source);
  const query = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`/api/state${query}`);
  const data = await res.json();

  if (!res.ok) {
    setStatus(data.error || "Impossible de charger l'état de la compétition.", "err");
    return;
  }

  const prevComp = state.activeCompetition;
  state.competitions = data.competitions || [];
  state.activeCompetition = data.active_competition || competition || "champions_league";
  saveStoredCompetition(state.activeCompetition);

  if (Array.isArray(data.french_clubs)) {
    state.frenchClubs = new Set(data.french_clubs);
  } else {
    state.frenchClubs = new Set(getCompMeta().frenchClubs);
  }

  if (prevComp !== state.activeCompetition || state.projectionVersion !== data.projection_version) {
    state.cacheBust = Date.now();
  }
  state.projectionVersion = data.projection_version ?? null;
  state.liveSync = data.live_sync || null;
  renderLiveSyncStatus();

  state.sources = data.sources;
  state.activeSource = data.active_source;
  state.outputFolder = data.output_folder;
  state.available = data.available;
  state.matchday = data.matchday ?? 4;
  state.matchdayInProgress = data.matchday_in_progress ?? null;
  state.playedInCurrentMd = data.played_in_current_md ?? 0;
  state.matchesPerDay = data.matches_per_day ?? 18;
  state.matchdayLabel = data.matchday_label || `après la ${state.matchday}e journée`;
  state.totalMatchdays = data.total_matchdays ?? 8;
  state.teams = data.teams || [];
  state.played = data.played || [];
  state.remaining = data.remaining || [];
  state.defaultElo = data.default_elo || {};
  state.manualElo = { ...(data.manual_elo || {}) };

  applyCompetitionBranding(state.activeCompetition);

  const brandSub = document.getElementById("brand-matchday-sub");
  if (brandSub) {
    brandSub.textContent = state.matchdayInProgress
      ? `Saison 2026-2027 · Projections — Journée ${state.matchdayInProgress} en cours (${state.playedInCurrentMd}/${state.matchesPerDay})`
      : `Saison 2026-2027 · Projections après la ${state.matchday}e journée`;
  }
  const thRank = document.getElementById("th-cur-rank");
  if (thRank) {
    thRank.textContent = state.matchdayInProgress
      ? `Rang (J${state.matchdayInProgress} en cours)`
      : `Rang J${state.matchday}`;
  }
  const homeHeroDesc = document.getElementById("home-hero-desc");
  if (homeHeroDesc) {
    homeHeroDesc.textContent = formatHomeHeroDescription();
  }

  const teamNames = new Set(state.teams.map(t => t.team));
  const compMeta = getCompMeta();
  if (state.teams.length > 0 && !teamNames.has(state.selectedTeam)) {
    state.selectedTeam = teamNames.has(compMeta.defaultTeam) ? compMeta.defaultTeam : state.teams[0].team;
  }
  if (state.teams.length > 0 && !teamNames.has(state.duelA)) {
    state.duelA = teamNames.has(compMeta.defaultDuelA) ? compMeta.defaultDuelA : state.teams[0].team;
  }
  if (state.teams.length > 1 && (!teamNames.has(state.duelB) || state.duelB === state.duelA)) {
    state.duelB = teamNames.has(compMeta.defaultDuelB)
      ? compMeta.defaultDuelB
      : state.teams.find(t => t.team !== state.duelA)?.team || state.teams[0].team;
  }
  if (state.calClub && !teamNames.has(state.calClub)) {
    state.calClub = "";
  }

  const toggleBtn = document.getElementById("toggle-manual-editor");
  const drawer = document.getElementById("manual-editor-drawer");
  if (state.activeSource === "manual") {
    toggleBtn.style.display = "inline-block";
  } else {
    toggleBtn.style.display = "none";
    drawer.classList.remove("open");
  }

  if (state.calMatchday === null) {
    state.calMatchday = state.matchdayInProgress ?? Math.min(state.matchday + 1, state.totalMatchdays);
  }

  renderSourceButtons();
  renderChartLangButtons();
  checkChartLangAvailability();
  renderManualEditor();
  renderHomeTiers();
  renderFrenchFocus();
  renderClubExplorer();
  renderStandingsPage();
  renderDuelSelectors();
  renderDuelPage();
  renderCalendarFilter();
  renderCalendarMatchdays();
  renderCalendar();
}

async function switchCompetition(targetCompId) {
  if (!COMPETITION_CONFIG[targetCompId] || targetCompId === state.activeCompetition) return;

  perCompetitionMemory[state.activeCompetition] = {
    selectedTeam: state.selectedTeam,
    duelA: state.duelA,
    duelB: state.duelB,
    calMatchday: state.calMatchday,
    calClub: state.calClub,
  };

  const targetMem = perCompetitionMemory[targetCompId] || {};
  const targetMeta = getCompMeta(targetCompId);
  state.activeCompetition = targetCompId;
  state.selectedTeam = targetMem.selectedTeam || targetMeta.defaultTeam;
  state.duelA = targetMem.duelA || targetMeta.defaultDuelA;
  state.duelB = targetMem.duelB || targetMeta.defaultDuelB;
  state.calMatchday = targetMem.calMatchday ?? null;
  state.calClub = targetMem.calClub || "";
  state.projectionVersion = null;
  state.cacheBust = Date.now();

  setStatus("");
  applyCompetitionBranding(targetCompId);
  await loadState(state.activeSource, targetCompId);
}

function chartUrl(relativePath) {
  const langFolder = state.chartLang === "en" ? "eng" : "fr";
  return `/outputs/${state.outputFolder}/${langFolder}/${relativePath}?t=${state.cacheBust}`;
}

function activeSourceMeta() {
  return state.sources.find(src => src.id === state.activeSource) || null;
}

function renderChartLangButtons() {
  document.querySelectorAll("#chart-lang-buttons .pill-btn").forEach(btn => {
    const isActive = btn.dataset.chartLang === state.chartLang;
    btn.classList.toggle("active", isActive);
    btn.setAttribute("aria-pressed", String(isActive));
  });
}

function checkChartLangAvailability() {
  const src = activeSourceMeta();
  if (!src) return;
  if (state.chartLang === "en" && src.en_available === false) {
    setStatus(
      "Les graphiques en anglais ne sont pas encore générés pour ce modèle. Cliquez sur « Recalculer les projections ».",
      "err"
    );
  } else if (state.chartLang === "fr" && src.fr_available === false) {
    setStatus(
      "Les graphiques en français ne sont pas encore générés pour ce modèle. Cliquez sur « Recalculer les projections ».",
      "err"
    );
  }
}

function setChartLang(lang) {
  const normalized = lang === "en" ? "en" : "fr";
  if (state.chartLang === normalized) return;
  state.chartLang = normalized;
  saveStoredChartLang(normalized);
  renderChartLangButtons();
  setStatus("");
  checkChartLangAvailability();
  renderClubExplorer();
  renderStandingsPage();
  renderDuelPage();
}

function renderSourceButtons() {
  const box = document.getElementById("source-buttons");
  box.innerHTML = "";
  for (const src of state.sources) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pill-btn" + (src.id === state.activeSource ? " active" : "");
    btn.textContent = src.label;
    btn.onclick = () => {
      setStatus("");
      loadState(src.id, state.activeCompetition);
    };
    box.appendChild(btn);
  }
}

function renderManualEditor() {
  const grid = document.getElementById("elo-inputs-grid");
  const filter = (document.getElementById("elo-editor-search").value || "").toLowerCase();
  const clubs = Object.keys(state.defaultElo).sort((a, b) => a.localeCompare(b, "fr"));

  grid.innerHTML = clubs
    .filter(c => c.toLowerCase().includes(filter))
    .map(club => {
      const val = state.manualElo[club] ?? state.defaultElo[club];
      const isMod = val !== state.defaultElo[club];
      return `
        <div class="elo-input-item ${isMod ? "modified" : ""}" data-club-box="${club}">
          <label title="${club} (Défaut : ${state.defaultElo[club]})">${club}</label>
          <input type="number" min="500" max="3000" step="1" value="${val}" data-club-elo="${club}">
        </div>
      `;
    })
    .join("");

  grid.querySelectorAll("input[data-club-elo]").forEach(inp => {
    inp.oninput = () => {
      const club = inp.dataset.clubElo;
      const num = parseInt(inp.value, 10);
      if (!Number.isNaN(num)) {
        state.manualElo[club] = num;
      }
      const box = inp.closest(".elo-input-item");
      box.classList.toggle("modified", num !== state.defaultElo[club]);
    };
  });
}

function renderHomeTiers() {
  const box = document.getElementById("tiers-container");
  if (!state.available || state.teams.length === 0) {
    box.innerHTML = "";
    return;
  }

  const byTop1 = [...state.teams].sort((a, b) => b.top1 - a.top1).slice(0, 3);
  const byTop8Border = [...state.teams]
    .sort((a, b) => Math.abs(a.top8 - 0.5) - Math.abs(b.top8 - 0.5))
    .slice(0, 3);
  const byTop16Border = [...state.teams]
    .sort((a, b) => Math.abs(a.top16 - 0.5) - Math.abs(b.top16 - 0.5))
    .slice(0, 3);
  const byTop24Border = [...state.teams]
    .sort((a, b) => Math.abs(a.top24 - 0.5) - Math.abs(b.top24 - 0.5))
    .slice(0, 3);

  const cards = [
    {
      cls: "",
      badge: "1re place",
      title: "Les grands favoris",
      explain: "Les clubs ayant la plus forte probabilité de terminer en tête de la phase de ligue.",
      items: byTop1.map(t => ({
        team: t.team,
        meta: `Actuel : ${t.cur_rank}e (${t.cur_pts} pts) · Proj. : ${t.exp_pts.toFixed(1)} pts`,
        stat: pct(t.top1),
      })),
    },
    {
      cls: "",
      badge: "Top 8 — Qualification directe",
      title: "La bataille pour le Top 8",
      explain: "Les équipes au coude-à-coude autour de la 8e place qualificative directe (~16 pts).",
      items: byTop8Border.map(t => ({
        team: t.team,
        meta: `Actuel : ${t.cur_rank}e (${t.cur_pts} pts) · Proj. : ${t.exp_pts.toFixed(1)} pts`,
        stat: pct(t.top8),
      })),
    },
    {
      cls: "play",
      badge: "Top 16 — Milieu de tableau",
      title: "Au cœur du peloton",
      explain: "Les équipes à la lutte autour de la 16e place (~12 pts).",
      items: byTop16Border.map(t => ({
        team: t.team,
        meta: `Actuel : ${t.cur_rank}e (${t.cur_pts} pts) · Proj. : ${t.exp_pts.toFixed(1)} pts`,
        stat: pct(t.top16),
      })),
    },
    {
      cls: "out",
      badge: "Top 24 — Qualification aux barrages",
      title: "Sur le fil du rasoir",
      explain: "Les clubs dont le destin bascule entre la qualification en barrages (24e) et l'élimination (~10 pts).",
      items: byTop24Border.map(t => ({
        team: t.team,
        meta: `Actuel : ${t.cur_rank}e (${t.cur_pts} pts) · Proj. : ${t.exp_pts.toFixed(1)} pts`,
        stat: pct(t.top24),
      })),
    },
  ];

  box.innerHTML = cards
    .map(c => `
      <div class="tier-card ${c.cls}">
        <div class="tier-head">
          <span class="tier-badge">${c.badge}</span>
          <div class="tier-title">${c.title}</div>
        </div>
        <p class="tier-explain">${c.explain}</p>
        <div class="club-mini-list">
          ${c.items
            .map(it => `
              <button type="button" class="club-mini-item" data-team="${it.team}">
                <div>
                  <div class="club-mini-name">${it.team}</div>
                  <div class="club-mini-meta">${it.meta}</div>
                </div>
                <div class="club-mini-stat">${it.stat}</div>
              </button>
            `)
            .join("")}
        </div>
      </div>
    `)
    .join("");

  box.querySelectorAll(".club-mini-item").forEach(btn => {
    btn.onclick = () => selectClubAndOpen(btn.dataset.team);
  });
}

function renderFrenchFocus() {
  const box = document.getElementById("french-container");
  const frTeams = state.teams.filter(t => state.frenchClubs.has(t.team));
  const rankLabel = state.matchdayInProgress
    ? `Classement (J${state.matchdayInProgress} en cours)`
    : `Classement J${state.matchday}`;
  box.innerHTML = frTeams
    .map(t => `
      <div class="fr-card" data-team="${t.team}">
        <div class="fr-card-top">
          <div>
            <div class="fr-club-name">${t.team}</div>
            <div class="club-mini-meta">${rankLabel} : ${t.cur_rank}e (${t.cur_pts} pts, diff. ${t.cur_gd >= 0 ? "+" : ""}${t.cur_gd})</div>
          </div>
          <span class="tier-badge">${t.exp_pts.toFixed(1)} pts attendus</span>
        </div>
        <div class="fr-kpis">
          <div>
            <div class="fr-kpi-val" style="color: var(--top8);">${pct(t.top8)}</div>
            <div class="fr-kpi-lab">Top 8 direct</div>
          </div>
          <div>
            <div class="fr-kpi-val" style="color: var(--play);">${pct(t.playoff)}</div>
            <div class="fr-kpi-lab">Barrages</div>
          </div>
          <div>
            <div class="fr-kpi-val" style="color: var(--out);">${pct(t.out)}</div>
            <div class="fr-kpi-lab">Élimination</div>
          </div>
        </div>
      </div>
    `)
    .join("");

  box.querySelectorAll(".fr-card").forEach(card => {
    card.onclick = () => selectClubAndOpen(card.dataset.team);
  });
}

function renderClubExplorer() {
  const searchVal = (document.getElementById("club-search").value || "").toLowerCase();
  const sideList = document.getElementById("club-sidebar-list");

  const visibleTeams = state.teams.filter(t => t.team.toLowerCase().includes(searchVal));
  sideList.innerHTML = visibleTeams
    .map(t => `
      <button type="button" class="club-side-btn ${t.team === state.selectedTeam ? "active" : ""}" data-team="${t.team}">
        <span>${t.team}</span>
        <span style="opacity: 0.78; font-size: 0.8rem;">${t.exp_pts.toFixed(1)} pts</span>
      </button>
    `)
    .join("");

  sideList.querySelectorAll(".club-side-btn").forEach(btn => {
    btn.onclick = () => {
      state.selectedTeam = btn.dataset.team;
      renderClubExplorer();
    };
  });

  const club = state.teams.find(t => t.team === state.selectedTeam) || state.teams[0];
  if (!club) return;

  document.getElementById("club-title").textContent = club.team;
  const gdSign = club.cur_gd >= 0 ? "+" : "";
  const mdPrefix = state.matchdayInProgress
    ? `Situation en cours de J${state.matchdayInProgress}`
    : `Situation après ${state.matchday} journée${state.matchday > 1 ? "s" : ""}`;
  document.getElementById("club-subtitle").textContent =
    `${mdPrefix} : ${club.cur_rank}e place · ${club.cur_pts} points · Différence de buts ${gdSign}${club.cur_gd} (${club.cur_gf} BP, ${club.cur_ga} BC)`;

  document.getElementById("club-kpis").innerHTML = `
    <div class="stat-tile">
      <div class="stat-tile-label">8es de finale directs (Top 8)</div>
      <div class="stat-tile-val" style="color: var(--top8);">${pct(club.top8)}</div>
    </div>
    <div class="stat-tile play">
      <div class="stat-tile-label">Barrages (Places 9 à 24)</div>
      <div class="stat-tile-val" style="color: var(--play);">${pct(club.playoff)}</div>
    </div>
    <div class="stat-tile out">
      <div class="stat-tile-label">Élimination (25e à 36e)</div>
      <div class="stat-tile-val" style="color: var(--out);">${pct(club.out)}</div>
    </div>
    <div class="stat-tile">
      <div class="stat-tile-label">Total de points projeté</div>
      <div class="stat-tile-val">${club.exp_pts.toFixed(1)} pts</div>
    </div>
  `;

  const captionEl = document.getElementById("club-chart-caption");
  const zoomHint = document.getElementById("club-zoom-hint");
  const metricBar = document.getElementById("club-key-metric-bar");
  const teamPath = `equipes/${club.slug}`;
  const display = document.getElementById("club-chart-display");
  const chartDescs = getChartDescriptions();

  const keyMetricFile = state.activeKeyMetric === "top8"
    ? "matchs_cles_top8"
    : (state.activeKeyMetric === "top24" ? "matchs_cles_top24" : "matchs_cles");

  if (metricBar) {
    metricBar.style.display = (state.activeChart === "matchs_cles" || state.activeChart === "all") ? "flex" : "none";
  }

  if (state.activeChart === "calendrier") {
    if (zoomHint) zoomHint.style.display = "none";
    renderClubUpcomingTab(club.team, captionEl, display);
  } else if (state.activeChart === "all") {
    if (zoomHint) zoomHint.style.display = "";
    captionEl.textContent = chartDescs.all;
    display.innerHTML = `
      <div class="quad-chart-grid">
        <img src="${chartUrl(`${teamPath}/classement.png`)}" alt="Classement ${club.team}" onclick="openLightbox(this.src)">
        <img src="${chartUrl(`${teamPath}/points.png`)}" alt="Points ${club.team}" onclick="openLightbox(this.src)">
        <img src="${chartUrl(`${teamPath}/seuils_points.png`)}" alt="Seuils de points ${club.team}" onclick="openLightbox(this.src)">
        <img src="${chartUrl(`${teamPath}/${keyMetricFile}.png`)}" alt="Matchs clés ${club.team}" onclick="openLightbox(this.src)">
      </div>
    `;
  } else {
    if (zoomHint) zoomHint.style.display = "";
    const fileKey = state.activeChart === "matchs_cles" ? keyMetricFile : state.activeChart;
    captionEl.textContent = chartDescs[fileKey] || chartDescs[state.activeChart];
    const src = chartUrl(`${teamPath}/${fileKey}.png`);
    display.innerHTML = `
      <div class="single-chart-wrap">
        <img src="${src}" alt="${fileKey} ${club.team}" onclick="openLightbox(this.src)">
      </div>
    `;
  }
}

function renderClubUpcomingTab(teamName, captionEl, displayEl) {
  const teamMap = new Map(state.teams.map(t => [t.team, t]));
  const upcoming = state.remaining
    .filter(m => m.home === teamName || m.away === teamName)
    .sort((a, b) => a.matchday - b.matchday);

  const nHome = upcoming.filter(m => m.home === teamName).length;
  const nAway = upcoming.length - nHome;

  if (captionEl) {
    captionEl.textContent = upcoming.length > 0
      ? `${upcoming.length} affiches restantes pour ${teamName} (${nHome} à domicile, ${nAway} à l'extérieur) — probabilités 1 / N / 2 et impact moyen au classement final pour les deux clubs. Cliquez sur un adversaire pour ouvrir sa fiche.`
      : `Aucun match restant pour ${teamName}.`;
  }

  if (upcoming.length === 0) {
    displayEl.innerHTML = `<div class="cal-empty">Aucune affiche restante.</div>`;
    return;
  }

  displayEl.innerHTML = `
    <div class="matches-grid club-matches-grid">
      ${upcoming.map(m => renderMatchCard(m, false, teamMap, teamName)).join("")}
    </div>
  `;

  displayEl.querySelectorAll(".mc-team-btn[data-team]").forEach(btn => {
    btn.onclick = () => selectClubAndOpen(btn.dataset.team);
  });
}

function renderRankPointsChart() {
  const sel = document.getElementById("rank-pos-select");
  if (sel && sel.options.length === 0) {
    sel.innerHTML = Array.from({ length: 36 }, (_, i) => {
      const p = i + 1;
      const label = p === 1 ? "1re place" : `${p}e place`;
      return `<option value="${p}">${label}</option>`;
    }).join("");
  }
  if (sel) sel.value = String(state.selectedRankPos);

  document.querySelectorAll("#rank-pos-shortcuts [data-rank-pos]").forEach(btn => {
    btn.classList.toggle("active", parseInt(btn.dataset.rankPos, 10) === state.selectedRankPos);
  });

  const img = document.getElementById("img-rank-points");
  if (img) {
    img.src = chartUrl(`classements/${state.selectedRankPos}.png`);
    img.onclick = () => openLightbox(img.src);
  }
}

function renderStandingsPage() {
  const ovImg = document.getElementById("img-global-overview");
  const thImg = document.getElementById("img-global-thresholds");
  ovImg.src = chartUrl("classement_global.png");
  thImg.src = chartUrl("seuils_points_top_8_16_24.png");
  ovImg.onclick = () => openLightbox(ovImg.src);
  thImg.onclick = () => openLightbox(thImg.src);
  renderRankPointsChart();

  const filtered = state.teams.filter(t => {
    if (state.tableFilter === "top8") return t.top8 >= 0.5;
    if (state.tableFilter === "playoff") return t.playoff >= 0.4;
    if (state.tableFilter === "out") return t.out >= 0.4;
    if (state.tableFilter === "fr") return state.frenchClubs.has(t.team);
    return true;
  });

  const key = state.sortKey;
  const mult = state.sortDesc ? -1 : 1;
  filtered.sort((a, b) => {
    if (key === "team") return mult * a.team.localeCompare(b.team, "fr");
    return mult * ((a[key] || 0) - (b[key] || 0));
  });

  const tbody = document.getElementById("teams-tbody");
  tbody.innerHTML = filtered
    .map(t => {
      const gdSign = t.cur_gd >= 0 ? "+" : "";
      return `
        <tr data-team="${t.team}">
          <td class="num"><strong>${t.cur_rank}e</strong></td>
          <td><strong>${t.team}</strong></td>
          <td class="num">${t.cur_pts} pts <span style="color: var(--muted);">(${gdSign}${t.cur_gd})</span></td>
          <td class="num">${pct(t.top1)}</td>
          <td class="num" style="color: var(--top8); font-weight: 700;">${pct(t.top8)}</td>
          <td class="num" style="color: var(--play); font-weight: 700;">${pct(t.playoff)}</td>
          <td class="num" style="color: var(--out); font-weight: 700;">${pct(t.out)}</td>
          <td class="num"><strong>${t.exp_pts.toFixed(1)} pts</strong></td>
          <td class="num">
            <div class="bar-stack">
              <div class="seg-top8" style="width:${(t.top8 * 100).toFixed(1)}%"></div>
              <div class="seg-play" style="width:${(t.playoff * 100).toFixed(1)}%"></div>
              <div class="seg-out" style="width:${(t.out * 100).toFixed(1)}%"></div>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("tr[data-team]").forEach(row => {
    row.onclick = () => selectClubAndOpen(row.dataset.team);
  });
}

function renderDuelSelectors() {
  const selA = document.getElementById("duel-club-a");
  const selB = document.getElementById("duel-club-b");
  const names = [...state.teams].map(t => t.team).sort((a, b) => a.localeCompare(b, "fr"));
  const opts = names.map(n => `<option value="${n}">${n}</option>`).join("");
  selA.innerHTML = opts;
  selB.innerHTML = opts;
  if (names.includes(state.duelA)) selA.value = state.duelA;
  if (names.includes(state.duelB)) selB.value = state.duelB;
}

function renderDuelPage() {
  const a = state.teams.find(t => t.team === state.duelA) || state.teams[0];
  const b = state.teams.find(t => t.team === state.duelB) || state.teams[1] || state.teams[0];
  if (!a || !b) return;

  const mdTag = state.matchdayInProgress ? `J${state.matchdayInProgress} en cours` : `J${state.matchday}`;
  const tbl = document.getElementById("duel-summary-table");
  tbl.innerHTML = `
    <table class="duel-Comp-table">
      <thead>
        <tr>
          <th>${a.team}</th>
          <th>Indicateur</th>
          <th>${b.team}</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td><strong>${a.cur_rank}e (${a.cur_pts} pts)</strong></td>
          <td style="color: var(--muted);">Classement actuel (${mdTag})</td>
          <td><strong>${b.cur_rank}e (${b.cur_pts} pts)</strong></td>
        </tr>
        <tr>
          <td style="color: var(--top8); font-weight: 700;">${pct(a.top8)}</td>
          <td style="color: var(--muted);">Qualification directe (Top 8)</td>
          <td style="color: var(--top8); font-weight: 700;">${pct(b.top8)}</td>
        </tr>
        <tr>
          <td style="color: var(--play); font-weight: 700;">${pct(a.playoff)}</td>
          <td style="color: var(--muted);">Barrages (Places 9 à 24)</td>
          <td style="color: var(--play); font-weight: 700;">${pct(b.playoff)}</td>
        </tr>
        <tr>
          <td style="color: var(--out); font-weight: 700;">${pct(a.out)}</td>
          <td style="color: var(--muted);">Élimination (Places 25 à 36)</td>
          <td style="color: var(--out); font-weight: 700;">${pct(b.out)}</td>
        </tr>
        <tr>
          <td><strong>${a.exp_pts.toFixed(1)} pts</strong></td>
          <td style="color: var(--muted);">Points finaux attendus</td>
          <td><strong>${b.exp_pts.toFixed(1)} pts</strong></td>
        </tr>
      </tbody>
    </table>
  `;

  document.getElementById("duel-charts").innerHTML = `
    <div>
      <img src="${chartUrl(`equipes/${a.slug}/classement.png`)}" alt="${a.team}" onclick="openLightbox(this.src)">
    </div>
    <div>
      <img src="${chartUrl(`equipes/${b.slug}/classement.png`)}" alt="${b.team}" onclick="openLightbox(this.src)">
    </div>
  `;
}

function renderCalendarFilter() {
  const sel = document.getElementById("calendar-club-filter");
  const names = [...state.teams].map(t => t.team).sort((a, b) => a.localeCompare(b, "fr"));
  sel.innerHTML = `<option value="">Tous les clubs (36)</option>` +
    names.map(n => `<option value="${n}">${n}</option>`).join("");
  sel.value = names.includes(state.calClub) ? state.calClub : "";
}

function renderCalendarMatchdays() {
  const box = document.getElementById("calendar-matchdays");
  if (!box) return;

  const buttons = [];
  for (let md = 1; md <= state.totalMatchdays; md++) {
    const playedCnt = state.played.filter(m => m.matchday === md).length;
    const remCnt = state.remaining.filter(m => m.matchday === md).length;
    const isLive = playedCnt > 0 && remCnt > 0;
    const isPlayed = playedCnt > 0 && remCnt === 0;
    const isActive = state.calMatchday === md;
    const kindCls = isLive ? "live-md" : (isPlayed ? "played-md" : "upcoming-md");
    const cls = `md-pill ${kindCls}${isActive ? " active" : ""}`;
    const tip = isLive
      ? `Journée ${md} (en cours : ${playedCnt}/${playedCnt + remCnt} joués)`
      : (isPlayed ? `Journée ${md} (terminée)` : `Journée ${md} (à venir)`);
    buttons.push(
      `<button type="button" class="${cls}" data-md="${md}" title="${tip}" role="tab" aria-selected="${isActive}">` +
      `<span class="md-dot"></span>J${md}</button>`
    );
    if (md === state.matchday && md < state.totalMatchdays) {
      buttons.push(`<span class="md-sep" aria-hidden="true"></span>`);
    }
  }

  const allActive = state.calMatchday === "all";
  buttons.push(`<span class="md-sep" aria-hidden="true"></span>`);
  buttons.push(
    `<button type="button" class="md-pill all-md${allActive ? " active" : ""}" data-md="all" title="Afficher les ${state.totalMatchdays} journées" role="tab" aria-selected="${allActive}">` +
    `<span class="md-dot"></span>Toutes</button>`
  );

  box.innerHTML = buttons.join("");
  box.querySelectorAll(".md-pill").forEach(btn => {
    btn.onclick = () => {
      state.calMatchday = btn.dataset.md === "all" ? "all" : parseInt(btn.dataset.md, 10);
      renderCalendarMatchdays();
      renderCalendar();
    };
  });

  const prevBtn = document.getElementById("cal-prev-md");
  const nextBtn = document.getElementById("cal-next-md");
  if (prevBtn) prevBtn.disabled = state.calMatchday === "all" || state.calMatchday <= 1;
  if (nextBtn) nextBtn.disabled = state.calMatchday === "all" || state.calMatchday >= state.totalMatchdays;
}

function stakesTier(imp) {
  if (imp >= 6.7) return { cls: "high", label: "Choc décisif" };
  if (imp >= 5.2) return { cls: "med", label: "Enjeu élevé" };
  return { cls: "low", label: "Enjeu modéré" };
}

function zoneDotClass(rank) {
  if (!rank) return "play";
  if (rank <= 8) return "top8";
  if (rank <= 24) return "play";
  return "out";
}

function renderTeamMeta(teamName, teamMap) {
  const info = teamMap.get(teamName);
  if (!info) return "";
  const dot = zoneDotClass(info.cur_rank);
  return `<span class="mc-team-meta"><span class="zone-dot ${dot}"></span>${info.cur_rank}e · ${info.cur_pts} pts</span>`;
}

function renderImpactBox(teamName, imp, bestRank, worstRank, isFocused = false) {
  const tier = stakesTier(imp);
  const rangeText = bestRank > 0 && worstRank > 0
    ? `Rang moyen : ${bestRank.toFixed(1)}e → ${worstRank.toFixed(1)}e`
    : "Impact sur le classement final";
  return `
    <div class="mc-imp-box${isFocused ? " focused" : ""}">
      <div class="mc-imp-top">
        <span class="mc-imp-club" title="Importance pour ${teamName}">Enjeu ${teamName}</span>
        <span class="mc-imp-val ${tier.cls}">±${imp.toFixed(1)} pl.</span>
      </div>
      <div class="mc-imp-range">${rangeText}</div>
    </div>
  `;
}

function renderMatchCard(m, isPlayed, teamMap, focusTeam = null) {
  if (isPlayed) {
    const winner = m.winner || (m.hg > m.ag ? "home" : (m.ag > m.hg ? "away" : "draw"));
    const homeCls = winner === "home" ? "winner" : (winner === "away" ? "loser" : "");
    const awayCls = winner === "away" ? "winner" : (winner === "home" ? "loser" : "");
    const cardCls = winner === "draw" ? "played-draw" : "played-win";
    const statusLabel = winner === "draw"
      ? `<span class="mc-badge med">Match nul</span>`
      : `<span class="mc-badge low">Score final</span>`;

    return `
      <article class="match-card ${cardCls}">
        <div class="mc-head">
          <span class="mc-md-tag">Journée ${m.matchday} · Terminé</span>
          ${statusLabel}
        </div>
        <div class="mc-teams">
          <div class="mc-team home ${homeCls}">
            <button type="button" class="mc-team-btn" data-team="${m.home}">${m.home}</button>
            ${renderTeamMeta(m.home, teamMap)}
          </div>
          <div class="mc-center">
            <span class="match-score ${winner === "draw" ? "draw" : ""}">${m.hg} - ${m.ag}</span>
          </div>
          <div class="mc-team away ${awayCls}">
            <button type="button" class="mc-team-btn" data-team="${m.away}">${m.away}</button>
            ${renderTeamMeta(m.away, teamMap)}
          </div>
        </div>
      </article>
    `;
  }

  const matchStatus = String(m.status || "").toUpperCase();
  if (["IN_PLAY", "PAUSED", "LIVE"].includes(matchStatus)) {
    const hasLiveScore = Number.isInteger(m.score_home) && Number.isInteger(m.score_away);
    const liveScore = hasLiveScore ? `${m.score_home} - ${m.score_away}` : "En cours";
    const liveLabel = matchStatus === "PAUSED" ? "Mi-temps" : "En direct";
    return `
      <article class="match-card live-match">
        <div class="mc-head">
          <span class="mc-md-tag">Journée ${m.matchday} · ${liveLabel}</span>
          <span class="mc-badge high">EN DIRECT</span>
        </div>
        <div class="mc-teams">
          <div class="mc-team home">
            <button type="button" class="mc-team-btn" data-team="${m.home}">${m.home}</button>
            ${renderTeamMeta(m.home, teamMap)}
          </div>
          <div class="mc-center">
            <span class="match-score live-score">${liveScore}</span>
          </div>
          <div class="mc-team away">
            <button type="button" class="mc-team-btn" data-team="${m.away}">${m.away}</button>
            ${renderTeamMeta(m.away, teamMap)}
          </div>
        </div>
      </article>
    `;
  }

  const hasStats = typeof m.p_home === "number" && typeof m.home_imp === "number";
  const avgImp = hasStats ? (m.home_imp + m.away_imp) / 2 : 0;
  const tier = hasStats ? stakesTier(avgImp) : { cls: "neutral", label: "À venir" };
  const cardStakesCls = hasStats ? `stakes-${tier.cls}` : "";

  const fav = hasStats
    ? (m.p_home >= m.p_away && m.p_home >= m.p_draw ? "home" : (m.p_away >= m.p_home && m.p_away >= m.p_draw ? "away" : "draw"))
    : "";

  const probsHtml = hasStats ? `
    <div class="mc-probs">
      <div class="mc-prob-labels">
        <span class="mc-prob-home ${fav === "home" ? "fav" : ""}">Dom. <span class="mc-prob-val">${pct(m.p_home)}</span></span>
        <span class="mc-prob-draw ${fav === "draw" ? "fav" : ""}">Nul <span class="mc-prob-val">${pct(m.p_draw)}</span></span>
        <span class="mc-prob-away ${fav === "away" ? "fav" : ""}">Ext. <span class="mc-prob-val">${pct(m.p_away)}</span></span>
      </div>
      <div class="mc-prob-bar" title="Domicile ${pct(m.p_home)} · Nul ${pct(m.p_draw)} · Extérieur ${pct(m.p_away)}">
        <div class="mc-seg-home" style="width: ${(m.p_home * 100).toFixed(1)}%"></div>
        <div class="mc-seg-draw" style="width: ${(m.p_draw * 100).toFixed(1)}%"></div>
        <div class="mc-seg-away" style="width: ${(m.p_away * 100).toFixed(1)}%"></div>
      </div>
    </div>
  ` : "";

  const impactsHtml = hasStats ? `
    <div class="mc-impacts">
      ${renderImpactBox(m.home, m.home_imp, m.home_best_rank, m.home_worst_rank, focusTeam === m.home)}
      ${renderImpactBox(m.away, m.away_imp, m.away_best_rank, m.away_worst_rank, focusTeam === m.away)}
    </div>
  ` : "";

  const venueTag = focusTeam
    ? (focusTeam === m.home
      ? `<span class="mc-venue-tag home">Domicile</span>`
      : `<span class="mc-venue-tag away">Extérieur</span>`)
    : "";

  const badgeText = hasStats ? tier.label : "À venir";

  return `
    <article class="match-card ${cardStakesCls}">
      <div class="mc-head">
        <span class="mc-md-tag">Journée ${m.matchday}${venueTag}</span>
        <span class="mc-badge ${tier.cls}">${badgeText}</span>
      </div>
      <div class="mc-teams">
        <div class="mc-team home">
          <button type="button" class="mc-team-btn" data-team="${m.home}">${m.home}</button>
          ${renderTeamMeta(m.home, teamMap)}
        </div>
        <div class="mc-center">
          <span class="mc-vs">VS</span>
        </div>
        <div class="mc-team away">
          <button type="button" class="mc-team-btn" data-team="${m.away}">${m.away}</button>
          ${renderTeamMeta(m.away, teamMap)}
        </div>
      </div>
      ${probsHtml}
      ${impactsHtml}
    </article>
  `;
}

function sortUpcomingMatches(list) {
  const copy = [...list];
  if (state.calSort === "stakes") {
    copy.sort((a, b) =>
      ((b.home_imp || 0) + (b.away_imp || 0)) - ((a.home_imp || 0) + (a.away_imp || 0))
    );
  } else if (state.calSort === "balanced") {
    copy.sort((a, b) => Math.abs((a.p_home || 0) - (a.p_away || 0)) - Math.abs((b.p_home || 0) - (b.p_away || 0)));
  }
  return copy;
}

function renderCalendar() {
  const box = document.getElementById("calendar-list");
  const summary = document.getElementById("calendar-summary");
  const sortSel = document.getElementById("calendar-sort");
  if (!box) return;

  const teamMap = new Map(state.teams.map(t => [t.team, t]));
  const clubFilter = state.calClub;
  const matchClub = m => !clubFilter || m.home === clubFilter || m.away === clubFilter;

  const sections = [];
  let totalShown = 0;
  let totalPlayedShown = 0;
  let totalUpcomingShown = 0;

  const matchdaysToShow = state.calMatchday === "all"
    ? Array.from({ length: state.totalMatchdays }, (_, i) => i + 1)
    : [state.calMatchday];

  for (const md of matchdaysToShow) {
    const playedItems = state.played.filter(m => m.matchday === md && matchClub(m));
    const upcomingItems = sortUpcomingMatches(
      state.remaining.filter(m => m.matchday === md && matchClub(m))
    );
    if (playedItems.length === 0 && upcomingItems.length === 0) continue;
    totalPlayedShown += playedItems.length;
    totalUpcomingShown += upcomingItems.length;
    totalShown += playedItems.length + upcomingItems.length;
    sections.push({ md, playedItems, upcomingItems });
  }

  const hasUpcoming = totalUpcomingShown > 0;
  if (sortSel) sortSel.disabled = !hasUpcoming;

  if (summary) {
    let mdLabel;
    if (state.calMatchday === "all") {
      mdLabel = `Toutes les journées (J1–J${state.totalMatchdays})`;
    } else if (totalPlayedShown > 0 && totalUpcomingShown > 0) {
      mdLabel = `Journée ${state.calMatchday} (en cours : ${totalPlayedShown} terminés · ${totalUpcomingShown} à venir)`;
    } else if (totalPlayedShown > 0) {
      mdLabel = `Journée ${state.calMatchday} (terminée)`;
    } else {
      mdLabel = `Journée ${state.calMatchday} (à venir)`;
    }
    const clubLabel = clubFilter ? ` · Filtre : ${clubFilter}` : "";
    const countLabel = `${totalShown} match${totalShown > 1 ? "s" : ""}`;
    const legendHtml = hasUpcoming
      ? `
        <div class="cal-legend">
          <span class="cal-legend-item"><span class="legend-swatch" style="background: var(--top8);"></span>Domicile</span>
          <span class="cal-legend-item"><span class="legend-swatch" style="background: var(--draw);"></span>Nul</span>
          <span class="cal-legend-item"><span class="legend-swatch" style="background: var(--play);"></span>Extérieur</span>
          <span class="cal-legend-item"><span class="legend-swatch" style="background: var(--out);"></span>Choc décisif (≥ 6.7 pl.)</span>
        </div>
      `
      : `
        <div class="cal-legend">
          <span class="cal-legend-item"><span class="legend-swatch" style="background: var(--top8);"></span>Vainqueur / Top 8</span>
          <span class="cal-legend-item"><span class="legend-swatch" style="background: var(--play);"></span>Match nul / Barrages</span>
          <span class="cal-legend-item"><span class="legend-swatch" style="background: var(--out);"></span>Zone élimination</span>
        </div>
      `;
    summary.innerHTML = `<div class="cal-summary-main">${mdLabel}${clubLabel} · ${countLabel}</div>${legendHtml}`;
  }

  if (sections.length === 0) {
    box.innerHTML = `<div class="cal-empty">Aucun match ne correspond à ce filtre.</div>`;
    return;
  }

  // Vue compacte 2 colonnes quand on affiche le parcours complet (J1–J8) d'un seul club.
  if (state.calMatchday === "all" && clubFilter) {
    const flatCards = sections.flatMap(sec => [
      ...sec.playedItems.map(m => renderMatchCard(m, true, teamMap)),
      ...sec.upcomingItems.map(m => renderMatchCard(m, false, teamMap)),
    ]);
    box.innerHTML = `<div class="matches-grid">${flatCards.join("")}</div>`;
  } else {
    box.innerHTML = sections
      .map(sec => {
        const isLive = sec.playedItems.length > 0 && sec.upcomingItems.length > 0;
        const isOnlyPlayed = sec.playedItems.length > 0 && sec.upcomingItems.length === 0;
        const badgeCls = isLive ? "high" : (isOnlyPlayed ? "low" : "med");
        const badgeLabel = isLive
          ? `En cours (${sec.playedItems.length}/${sec.playedItems.length + sec.upcomingItems.length})`
          : (isOnlyPlayed ? "Résultats officiels" : "Affiches à venir");
        const groupHead = state.calMatchday === "all"
          ? `
            <div class="cal-group-header">
              <div class="cal-group-title">Journée ${sec.md}</div>
              <span class="mc-badge ${badgeCls}">${badgeLabel}</span>
            </div>
          `
          : "";

        if (isLive) {
          return `
            <div>
              ${groupHead}
              <div class="cal-sub-block">
                <div class="cal-sub-header"><span>Affiches à venir (${sec.upcomingItems.length})</span></div>
                <div class="matches-grid">
                  ${sec.upcomingItems.map(m => renderMatchCard(m, false, teamMap)).join("")}
                </div>
              </div>
              <div class="cal-sub-block">
                <div class="cal-sub-header"><span>Résultats déjà joués (${sec.playedItems.length})</span></div>
                <div class="matches-grid">
                  ${sec.playedItems.map(m => renderMatchCard(m, true, teamMap)).join("")}
                </div>
              </div>
            </div>
          `;
        }

        const items = isOnlyPlayed ? sec.playedItems : sec.upcomingItems;
        return `
          <div>
            ${groupHead}
            <div class="matches-grid">
              ${items.map(m => renderMatchCard(m, isOnlyPlayed, teamMap)).join("")}
            </div>
          </div>
        `;
      })
      .join("");
  }

  box.querySelectorAll(".mc-team-btn[data-team]").forEach(btn => {
    btn.onclick = () => selectClubAndOpen(btn.dataset.team);
  });
}

/* Écouteurs d'événements */
document.querySelectorAll("#competition-switcher .comp-switch-btn").forEach(btn => {
  btn.onclick = () => switchCompetition(btn.dataset.competition);
});

document.querySelectorAll("#main-nav .nav-tab").forEach(btn => {
  btn.onclick = () => navigateTo(btn.dataset.page);
});

document.querySelectorAll("#chart-lang-buttons .pill-btn").forEach(btn => {
  btn.onclick = () => setChartLang(btn.dataset.chartLang);
});

document.getElementById("toggle-manual-editor").onclick = () => {
  document.getElementById("manual-editor-drawer").classList.toggle("open");
};

document.getElementById("elo-editor-search").oninput = () => renderManualEditor();

document.getElementById("reset-default-elo-btn").onclick = async () => {
  const res = await fetch("/api/reset-manual", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ competition: state.activeCompetition }),
  });
  const data = await res.json();
  if (data.ok) {
    state.manualElo = { ...data.manual_elo };
    renderManualEditor();
    setStatus("Valeurs remises par défaut. Cliquez sur « Appliquer & Recalculer » pour régénérer les graphiques.", "ok");
  }
};

async function triggerSimulation(customElo = null) {
  const btn = document.getElementById("run-sim-btn");
  const saveBtn = document.getElementById("save-manual-elo-btn");
  const nSims = parseInt(document.getElementById("n-sims").value, 10) || 500000;
  btn.disabled = true;
  saveBtn.disabled = true;
  setStatus(`Calcul de ${nSims.toLocaleString("fr-FR")} scénarios en cours...`);

  try {
    const body = {
      competition: state.activeCompetition,
      source: state.activeSource,
      n_sims: nSims,
    };
    if (customElo) body.custom_elo = customElo;

    const res = await fetch("/api/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      setStatus(data.error || "Impossible de recalculer les projections.", "err");
      return;
    }
    state.cacheBust = Date.now();
    await loadState(state.activeSource, state.activeCompetition);
    setStatus(`Projections mises à jour (${nSims.toLocaleString("fr-FR")} scénarios).`, "ok");
  } catch (err) {
    setStatus("Erreur de connexion au serveur.", "err");
  } finally {
    btn.disabled = false;
    saveBtn.disabled = false;
  }
}

document.getElementById("run-sim-btn").onclick = () => triggerSimulation(null);

document.getElementById("save-manual-elo-btn").onclick = () => {
  for (const [club, val] of Object.entries(state.manualElo)) {
    if (!Number.isInteger(val) || val < 500 || val > 3000) {
      setStatus(`Valeur invalide pour ${club} : entrez un nombre entier entre 500 et 3 000.`, "err");
      return;
    }
  }
  triggerSimulation(state.manualElo);
};

document.getElementById("club-search").oninput = () => renderClubExplorer();

document.getElementById("prev-team").onclick = () => {
  if (!state.teams.length) return;
  const idx = state.teams.findIndex(t => t.team === state.selectedTeam);
  state.selectedTeam = state.teams[(idx - 1 + state.teams.length) % state.teams.length].team;
  renderClubExplorer();
};

document.getElementById("next-team").onclick = () => {
  if (!state.teams.length) return;
  const idx = state.teams.findIndex(t => t.team === state.selectedTeam);
  state.selectedTeam = state.teams[(idx + 1) % state.teams.length].team;
  renderClubExplorer();
};

document.querySelectorAll("#club-chart-tabs .pill-btn").forEach(btn => {
  btn.onclick = () => {
    state.activeChart = btn.dataset.chart;
    document.querySelectorAll("#club-chart-tabs .pill-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderClubExplorer();
  };
});

document.querySelectorAll("#club-key-metric-tabs .pill-btn").forEach(btn => {
  btn.onclick = () => {
    state.activeKeyMetric = btn.dataset.keyMetric;
    document.querySelectorAll("#club-key-metric-tabs .pill-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderClubExplorer();
  };
});

document.querySelectorAll("#standings-subtabs .pill-btn").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll("#standings-subtabs .pill-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    for (const id of ["sub-table", "sub-overview", "sub-thresholds", "sub-rank-points"]) {
      document.getElementById(id).style.display = (id === btn.dataset.sub) ? "block" : "none";
    }
  };
});

document.getElementById("rank-pos-select").onchange = (e) => {
  state.selectedRankPos = parseInt(e.target.value, 10) || 1;
  renderRankPointsChart();
};

document.getElementById("prev-rank-pos").onclick = () => {
  state.selectedRankPos = state.selectedRankPos > 1 ? state.selectedRankPos - 1 : 36;
  renderRankPointsChart();
};

document.getElementById("next-rank-pos").onclick = () => {
  state.selectedRankPos = state.selectedRankPos < 36 ? state.selectedRankPos + 1 : 1;
  renderRankPointsChart();
};

document.querySelectorAll("#rank-pos-shortcuts [data-rank-pos]").forEach(btn => {
  btn.onclick = () => {
    state.selectedRankPos = parseInt(btn.dataset.rankPos, 10) || 1;
    renderRankPointsChart();
  };
});

document.querySelectorAll("#sub-table [data-filter]").forEach(btn => {
  btn.onclick = () => {
    state.tableFilter = btn.dataset.filter;
    document.querySelectorAll("#sub-table [data-filter]").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderStandingsPage();
  };
});

document.querySelectorAll("th.sortable").forEach(th => {
  th.onclick = () => {
    const key = th.dataset.sort;
    if (state.sortKey === key) {
      state.sortDesc = !state.sortDesc;
    } else {
      state.sortKey = key;
      state.sortDesc = (key !== "cur_rank" && key !== "team");
    }
    renderStandingsPage();
  };
});

document.getElementById("duel-club-a").onchange = (e) => {
  state.duelA = e.target.value;
  renderDuelPage();
};

document.getElementById("duel-club-b").onchange = (e) => {
  state.duelB = e.target.value;
  renderDuelPage();
};

document.getElementById("calendar-club-filter").onchange = (e) => {
  state.calClub = e.target.value;
  // Quand un club précis est choisi, afficher toutes ses journées (J1–J8) rend la lecture immédiate.
  if (state.calClub && state.calMatchday !== "all") {
    state.calMatchday = "all";
    renderCalendarMatchdays();
  }
  renderCalendar();
};

document.getElementById("calendar-sort").onchange = (e) => {
  state.calSort = e.target.value;
  renderCalendar();
};

document.getElementById("cal-prev-md").onclick = () => {
  if (typeof state.calMatchday === "number" && state.calMatchday > 1) {
    state.calMatchday -= 1;
    renderCalendarMatchdays();
    renderCalendar();
  }
};

document.getElementById("cal-next-md").onclick = () => {
  if (typeof state.calMatchday === "number" && state.calMatchday < state.totalMatchdays) {
    state.calMatchday += 1;
    renderCalendarMatchdays();
    renderCalendar();
  }
};

applyCompetitionBranding(state.activeCompetition);
loadState(null, state.activeCompetition);

// Vérifie régulièrement les nouveaux scores et recharge l'état de l'application.
// Le serveur applique son propre cache : un seul appel fournisseur toutes les cinq minutes,
// quel que soit le nombre de navigateurs ouverts.
let livePollInProgress = false;
window.setInterval(async () => {
  if (document.hidden || livePollInProgress) return;
  const manualDrawer = document.getElementById("manual-editor-drawer");
  if (manualDrawer && manualDrawer.classList.contains("open")) return;
  const runButton = document.getElementById("run-sim-btn");
  if (runButton && runButton.disabled) return;

  livePollInProgress = true;
  try {
    await loadState(state.activeSource, state.activeCompetition);
  } catch (err) {
    console.error("Actualisation automatique impossible :", err);
  } finally {
    livePollInProgress = false;
  }
}, 300_000);
