"""Visualisations de la simulation (style "plateau télé" : fond dégradé bleu nuit, trois zones).

Zones de classement : Top 8 = qualification directe (vert-cyan), 9-24 = barrages (ambre),
25-36 = élimination (rose-rouge).
"""
from __future__ import annotations

import datetime as dt

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Rectangle
import numpy as np

from ldc import data as ldc_data
from ldc import simulation as s

SUPPORTED_LANGUAGES = ("fr", "en")

_FR_MONTHS = (
    "",
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)
_EN_MONTHS = (
    "",
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

BG_TOP = "#14217a"    # bleu foncé (haut du dégradé)
BG = "#060b33"        # bleu nuit (bas du dégradé)
INK = "#060b33"       # texte sombre posé sur les barres claires
PANEL = "#ffffff16"   # panneaux translucides
TXT = "#ffffff"
MUTED = "#a9b7ee"
C_TOP8 = "#2de2c5"    # vert-cyan : 8es de finale directs / moyenne
C_PLAY = "#ffc857"    # ambre : barrages / plage probable 80 %
C_OUT = "#ff5d8f"     # rose-rouge : éliminé
C_TAIL = "#5d73cc"    # bleu-indigo doux : scénarios extrêmes (20 %)
C_NEUTRAL = "#8da4ff" # bleu-lavande neutre : indicateurs informatifs

_BG_CMAP = LinearSegmentedColormap.from_list("ldc_bg", [BG_TOP, BG])

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "text.color": TXT,
    "axes.labelcolor": MUTED,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
})


def _normalize_lang(lang: str) -> str:
    """Valide et normalise le code langue des graphiques (`'fr'` ou `'en'`, alias `'eng'`)."""
    resolved = str(lang or "fr").strip().lower()
    if resolved == "eng":
        resolved = "en"
    if resolved not in SUPPORTED_LANGUAGES:
        raise ValueError(f"Langue de graphique inconnue : {lang!r} (attendu : {', '.join(SUPPORTED_LANGUAGES)}).")
    return resolved


def _ordinal_en(number: int) -> str:
    """Formate un entier en ordinal anglais (`1st`, `2nd`, `3rd`, `11th`, `24th`...)."""
    if 11 <= (number % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def _format_int(value: int, lang: str = "fr") -> str:
    """Formate un entier avec séparateur de milliers adapté à la langue."""
    lang = _normalize_lang(lang)
    formatted = f"{value:,}"
    return formatted.replace(",", " ") if lang == "fr" else formatted


def _format_fr_date(iso_date: str | None) -> str:
    """Formate une date ISO (AAAA-MM-JJ) en français (ex. '22 novembre 2026')."""
    if iso_date:
        try:
            d = dt.date.fromisoformat(iso_date)
        except ValueError:
            d = dt.date.today()
    else:
        d = dt.date.today()
    day_str = "1er" if d.day == 1 else str(d.day)
    return f"{day_str} {_FR_MONTHS[d.month]} {d.year}"


def _format_en_date(iso_date: str | None) -> str:
    """Formate une date ISO (AAAA-MM-JJ) en anglais (ex. '22 November 2026')."""
    if iso_date:
        try:
            d = dt.date.fromisoformat(iso_date)
        except ValueError:
            d = dt.date.today()
    else:
        d = dt.date.today()
    return f"{d.day} {_EN_MONTHS[d.month]} {d.year}"


def _matchday_date_label(
    sim: dict | None = None,
    elo_date: str | None = None,
    lang: str = "fr",
    capitalize: bool = False,
) -> str:
    """Construit le repère temporel dynamique (journée complète ou en cours + date Elo)."""
    lang = _normalize_lang(lang)
    n_played = sim.get("n_played") if sim else None
    n_remaining = len(sim["remaining"]) if sim and "remaining" in sim else None
    progress = ldc_data.matchday_progress(n_played=n_played, n_remaining=n_remaining)
    resolved_date = elo_date or (sim.get("elo_date") if sim else None) or ldc_data.load_elo()[1]

    if lang == "en":
        mpd = progress["matches_per_day"]
        in_progress = progress["in_progress"]
        completed = progress["completed"]
        played_in_current = progress["played_in_current"]
        if in_progress is not None:
            md_text = f"Matchday {in_progress} in progress ({played_in_current}/{mpd})"
        elif completed == 0:
            md_text = "Before Matchday 1"
        elif played_in_current < mpd:
            md_text = f"Matchday {completed} scheduled ({played_in_current}/{mpd} confirmed results)"
        else:
            md_text = f"After Matchday {completed}"
        return f"{md_text}, as of {_format_en_date(resolved_date)}"

    label = f"{progress['label']}, en date du {_format_fr_date(resolved_date)}"
    if capitalize and label:
        return label[0].upper() + label[1:]
    return label


def _new_fig(size: tuple[float, float]):
    """Crée une figure Matplotlib au fond dégradé bleu foncé."""
    fig = plt.figure(figsize=size, facecolor=BG)
    bg = fig.add_axes([0, 0, 1, 1], zorder=-10)
    bg.imshow(np.linspace(0, 1, 256)[:, None], aspect="auto", cmap=_BG_CMAP, extent=[0, 1, 0, 1])
    bg.axis("off")
    return fig


def _zone_color(place: int) -> str:
    return C_TOP8 if place <= 8 else (C_PLAY if place <= 24 else C_OUT)


def pct(x: float, lang: str = "fr") -> str:
    """Formate une probabilité en pourcentage à 1 décimale ('<0.1 %' / '>99.9 %' aux extrêmes)."""
    lang = _normalize_lang(lang)
    suffix = " %" if lang == "fr" else "%"
    p = 100.0 * x
    if p == 0:
        return f"0.0{suffix}"
    if p < 0.05:
        return f"<0.1{suffix}"
    if p == 100:
        return f"100.0{suffix}"
    if p > 99.95:
        return f">99.9{suffix}"
    return f"{p:.1f}{suffix}"


def _draw_kpi_boxes(fig, boxes: list[tuple[str, str, str, str]]) -> None:
    """Dessine la rangée de 3 panneaux KPI dans le style plateau télé."""
    x0, w, gap = 0.07, 0.285, 0.0225
    for k, (title, sub, val_text, col) in enumerate(boxes):
        x = x0 + k * (w + gap)
        fig.patches.append(Rectangle((x, 0.67), w, 0.14, transform=fig.transFigure,
                                     facecolor=PANEL, edgecolor="none", zorder=1))
        fig.patches.append(Rectangle((x, 0.67), 0.006, 0.14, transform=fig.transFigure,
                                     facecolor=col, edgecolor="none", zorder=2))
        title_size = 10 if len(title) <= 22 else 8.5
        val_size = 24 if len(val_text) <= 8 else 19
        sub_size = 7.3 if len(sub) > 30 else 8.5
        fig.text(x + 0.02, 0.785, title, fontsize=title_size, color=MUTED, fontweight="bold", va="center")
        fig.text(x + 0.02, 0.732, val_text, fontsize=val_size, color=col, fontweight="bold", va="center")
        if sub:
            fig.text(x + w - 0.014, 0.688, sub, fontsize=sub_size, color=MUTED, ha="right", va="center")


def _style_bar_axes(ax) -> None:
    """Applique le style commun des axes (grille horizontale discrète, épines épurées)."""
    ax.grid(axis="y", color=TXT, alpha=0.12, linewidth=0.7, zorder=0)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.spines["left"].set_color(MUTED)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(axis="x", length=0, labelsize=10)
    ax.tick_params(axis="y", length=0, colors=MUTED)


def _draw_footer(fig, n_sims: int, lang: str = "fr") -> None:
    """Ajoute le pied de page méthodologique standard."""
    lang = _normalize_lang(lang)
    text = (
        f"Monte Carlo: {_format_int(n_sims, 'en')} simulations · Elo model + Poisson distribution"
        if lang == "en"
        else f"Monte Carlo : {_format_int(n_sims, 'fr')} simulations · Modèle Elo + loi de Poisson"
    )
    fig.text(
        0.07,
        0.025,
        text,
        fontsize=8,
        color=MUTED,
        va="center",
    )


def _draw_points_histogram(
    fig,
    sample_pts: np.ndarray,
    xlabel: str,
    lang: str = "fr",
) -> tuple[np.ndarray, float, float, float, float]:
    """Trace l'histogramme de distribution de points avec moyenne (vert) et plage 80 % (jaune).

    Helper partagé (DRY) par `team_points_card` et `position_points_card`.
    Retourne `(dist, mean_p, std_p, p10, p90)`.
    """
    lang = _normalize_lang(lang)
    n_sims = len(sample_pts)
    dist = np.bincount(sample_pts, minlength=25) / n_sims
    nonzero = np.where(dist > 0)[0]
    p_min = max(0, int(nonzero[0]) - 1) if len(nonzero) else 0
    p_max = min(24, int(nonzero[-1]) + 1) if len(nonzero) else 24
    pts_range = np.arange(p_min, p_max + 1)
    vals = 100.0 * dist[p_min:p_max + 1]

    mean_p = float(np.mean(sample_pts))
    std_p = float(np.std(sample_pts))
    p10, p90 = (float(x) for x in np.percentile(sample_pts, [10, 90]))

    bar_colors = [C_PLAY if (p10 <= p <= p90) else C_TAIL for p in pts_range]

    ax = fig.add_axes([0.07, 0.15, 0.88, 0.45], facecolor="none")
    ax.axvspan(p10 - 0.45, p90 + 0.45, color=C_PLAY, alpha=0.11, lw=0, zorder=1)
    ax.bar(pts_range, vals, color=bar_colors, width=0.72, zorder=3)
    ax.axvline(mean_p, color=C_TOP8, linestyle="--", linewidth=2.0, zorder=4)
    for p, v in zip(pts_range, vals):
        if v >= 2.5:
            # Fond discret uniquement si la ligne pointillée verticale coupe l'étiquette.
            text_kwargs = (
                dict(bbox=dict(facecolor=BG, edgecolor="none", alpha=0.72, pad=1.0))
                if abs(p - mean_p) < 0.45
                else {}
            )
            ax.text(p, v + 0.6, f"{v:.1f}", ha="center", va="bottom",
                    fontsize=8.5, color=TXT, zorder=5, **text_kwargs)

    ax.set_xlim(p_min - 0.6, p_max + 0.6)
    y_max = max(float(vals.max()) * 1.25, 10.0)
    ax.set_ylim(0, y_max)
    ax.set_xticks(pts_range)
    y_step = 5 if y_max <= 25 else 10
    y_ticks = np.arange(0, y_max + 0.001, y_step)
    ax.set_yticks(y_ticks)
    pct_suffix = " %" if lang == "fr" else "%"
    ax.set_yticklabels([f"{v:.0f}{pct_suffix}" for v in y_ticks], fontsize=8)
    _style_bar_axes(ax)
    ax.set_xlabel(xlabel, fontsize=10, labelpad=8)
    ax.set_ylabel("Probability" if lang == "en" else "Probabilité", fontsize=10, labelpad=8)

    # Légende alignée entre les encadrés KPI et le graphe (couleurs strictement cohérentes).
    fig.lines.append(
        plt.Line2D([0.07, 0.095], [0.630, 0.630], transform=fig.transFigure,
                   color=C_TOP8, linestyle="--", linewidth=2.0)
    )
    if lang == "en":
        mean_legend = f"Mean: {mean_p:.1f} pts (σ = {std_p:.1f})"
        range_legend = f"80% likely range ({p10:.0f}-{p90:.0f} pts)"
        tail_legend = "Extreme scenarios (20%)"
    else:
        mean_legend = f"Moyenne : {mean_p:.1f} pts (σ = {std_p:.1f})"
        range_legend = f"Plage probable 80 % ({p10:.0f}-{p90:.0f} pts)"
        tail_legend = "Scénarios extrêmes (20 %)"

    fig.text(0.102, 0.630, mean_legend, fontsize=9, color=TXT, va="center")
    fig.patches.append(Rectangle((0.365, 0.623), 0.012, 0.014, transform=fig.transFigure, facecolor=C_PLAY))
    fig.text(0.383, 0.630, range_legend, fontsize=9, color=TXT, va="center")
    fig.patches.append(Rectangle((0.685, 0.623), 0.012, 0.014, transform=fig.transFigure, facecolor=C_TAIL))
    fig.text(0.703, 0.630, tail_legend, fontsize=9, color=TXT, va="center")

    return dist, mean_p, std_p, p10, p90


def team_card(team, sim, table, path, n_sims=None, rank_dist=None, qualifications=None, lang: str = "fr"):
    """Enregistre la fiche de distribution des places finales (36e à gauche -> 1re à droite)."""
    lang = _normalize_lang(lang)
    if rank_dist is None:
        rank_dist = s.rank_distribution(sim)
    if qualifications is None:
        qualifications = s.qualification_probs(sim, rank_dist=rank_dist)

    team_idx = s.IDX[team]
    dist = rank_dist[team_idx]
    q = qualifications[team]
    cur = next(r for r in table if r["team"] == team)
    n_sims = n_sims or sim["ranks"].shape[0]

    fig = _new_fig((12, 6.75))
    ax = fig.add_axes([0.07, 0.15, 0.88, 0.47], facecolor="none")

    places = np.arange(1, s.N_TEAMS + 1)
    ax.axvspan(s.N_TEAMS + 0.5, 24.5, color=C_OUT, alpha=0.17, lw=0, zorder=1)
    ax.axvspan(24.5, 8.5, color=C_PLAY, alpha=0.14, lw=0, zorder=1)
    ax.axvspan(8.5, 0.5, color=C_TOP8, alpha=0.17, lw=0, zorder=1)
    ax.axvline(24.5, color=C_OUT, linestyle="--", linewidth=1.1, alpha=0.70, zorder=2)
    ax.axvline(8.5, color=C_TOP8, linestyle="--", linewidth=1.1, alpha=0.70, zorder=2)

    ax.bar(places, 100 * dist, color=[_zone_color(p) for p in places], width=0.72, zorder=3)
    for p, v in zip(places, dist):
        if v >= 0.03:
            ax.text(p, 100 * v + 0.6, f"{100 * v:.1f}", ha="center", va="bottom",
                    fontsize=7.5, color=TXT, zorder=4)

    # Axe inversé : pires classements à gauche (36e), meilleurs à droite (1er).
    ax.set_xlim(s.N_TEAMS + 0.5, 0.5)
    y_max = max(float(100 * dist.max()) * 1.32, 12.0)
    ax.set_ylim(0, y_max)
    ax.set_xticks([s.N_TEAMS, 32, 28, 24, 20, 16, 12, 8, 4, 1])

    label_y = y_max * 0.945
    if lang == "en":
        zone_out_txt = f"ELIMINATED (25-{s.N_TEAMS})"
        zone_play_txt = "PLAY-OFFS (9-24)"
        zone_top8_txt = "TOP 8 (1-8)"
        xlabel = "Final league phase ranking (from 36th to 1st)"
        ylabel = "Probability"
        subtitle = (
            f"Current rank: {_ordinal_en(cur['rank'])}  ·  {cur['pts']} pts  ·  GD {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='en')}"
        )
        boxes = [
            ("ELIMINATION", f"Places 25 to {s.N_TEAMS}", pct(q["out"], "en"), C_OUT),
            ("KNOCKOUT PLAY-OFFS", f"Places 9 to {min(s.N_TEAMS, 24)}", pct(q["playoff"], "en"), C_PLAY),
            ("DIRECT QUALIFICATION", "Top 8", pct(q["top8"], "en"), C_TOP8),
        ]
    else:
        zone_out_txt = f"ÉLIMINATION (25-{s.N_TEAMS})"
        zone_play_txt = "BARRAGES (9-24)"
        zone_top8_txt = "TOP 8 (1-8)"
        xlabel = "Place finale au classement de la phase de ligue (de la 36e à la 1re)"
        ylabel = "Probabilité"
        subtitle = (
            f"Classement actuel : {cur['rank']}e  ·  {cur['pts']} pts  ·  diff {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='fr', capitalize=True)}"
        )
        boxes = [
            ("ÉLIMINATION", f"Places 25 à {s.N_TEAMS}", pct(q["out"], "fr"), C_OUT),
            ("BARRAGES", f"Places 9 à {min(s.N_TEAMS, 24)}", pct(q["playoff"], "fr"), C_PLAY),
            ("QUALIFICATION DIRECTE", "Top 8", pct(q["top8"], "fr"), C_TOP8),
        ]

    ax.text(30.5, label_y, zone_out_txt, ha="center", va="top",
            fontsize=8.5, fontweight="bold", color=C_OUT, alpha=0.92, zorder=4)
    ax.text(16.5, label_y, zone_play_txt, ha="center", va="top",
            fontsize=8.5, fontweight="bold", color=C_PLAY, alpha=0.92, zorder=4)
    ax.text(4.5, label_y, zone_top8_txt, ha="center", va="top",
            fontsize=8.5, fontweight="bold", color=C_TOP8, alpha=0.92, zorder=4)

    y_step = 5 if y_max <= 25 else 10
    y_ticks = np.arange(0, y_max + 0.001, y_step)
    ax.set_yticks(y_ticks)
    pct_suffix = " %" if lang == "fr" else "%"
    ax.set_yticklabels([f"{v:.0f}{pct_suffix}" for v in y_ticks], fontsize=8)
    _style_bar_axes(ax)
    ax.set_xlabel(xlabel, fontsize=10, labelpad=8)
    ax.set_ylabel(ylabel, fontsize=10, labelpad=8)

    fig.text(0.07, 0.92, team.upper(), fontsize=30, fontweight="bold", color=TXT, va="center")
    fig.text(0.07, 0.855, subtitle, fontsize=11.5, color=MUTED, va="center")

    # Alignement gauche -> droite sur les 3 zones du graphe (36e à gauche -> 1re à droite) :
    # Élimination (25-36) | Barrages (9-24) | Qualification directe (Top 8).
    _draw_kpi_boxes(fig, boxes)

    mean_rank = float(np.mean(sim["ranks"][:, team_idx]))
    std_rank = float(np.std(sim["ranks"][:, team_idx]))
    std_pts = float(np.std(sim["pts"][:, team_idx]))
    summary_line = (
        f"Average rank: {mean_rank:.1f} (SD: {std_rank:.1f})  ·  "
        f"Average points: {q['exp_pts']:.1f} (SD: {std_pts:.1f})  ·  "
        f"Top 24 qualification: {pct(q['top24'], 'en')}"
        if lang == "en"
        else f"Rang moyen : {mean_rank:.1f}e (écart-type : {std_rank:.1f})  ·  "
        f"Points moyens : {q['exp_pts']:.1f} (écart-type : {std_pts:.1f})  ·  "
        f"Qualification Top 24 : {pct(q['top24'], 'fr')}"
    )
    fig.text(0.07, 0.055, summary_line, fontsize=8.8, color=MUTED, va="center")
    _draw_footer(fig, n_sims, lang=lang)
    fig.savefig(path, dpi=130, facecolor=BG)
    plt.close(fig)


def team_points_card(team, sim, table, path, n_sims=None, qualifications=None, lang: str = "fr"):
    """Enregistre la distribution des points finaux d'une équipe."""
    lang = _normalize_lang(lang)
    if qualifications is None:
        qualifications = s.qualification_probs(sim)

    team_pts = sim["pts"][:, s.IDX[team]]
    n_sims = n_sims or sim["ranks"].shape[0]
    q = qualifications[team]
    cur = next(r for r in table if r["team"] == team)
    max_possible = cur["pts"] + 3 * sum(1 for h, a in sim["remaining"] if team in (h, a))

    fig = _new_fig((12, 6.75))
    xlabel = (
        "Final points at end of league phase"
        if lang == "en"
        else "Nombre de points en fin de phase de ligue"
    )
    _, mean_p, std_p, p10, p90 = _draw_points_histogram(fig, team_pts, xlabel, lang=lang)

    fig.text(0.07, 0.92, f"{team.upper()} — POINTS", fontsize=28, fontweight="bold", color=TXT, va="center")
    if lang == "en":
        subtitle = (
            f"Current rank: {_ordinal_en(cur['rank'])}  ·  {cur['pts']} pts  ·  GD {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='en')}"
        )
        boxes = [
            ("CURRENT POINTS", f"Max: {max_possible} pts", f"{cur['pts']} pts", C_NEUTRAL),
            ("LIKELY RANGE (80% OF SCENARIOS)", "", f"{p10:.0f} - {p90:.0f} pts", C_PLAY),
            ("AVERAGE POINTS", f"SD: {std_p:.1f} pts", f"{mean_p:.1f} pts", C_TOP8),
        ]
        summary_line = (
            f"Eliminated: {pct(q['out'], 'en')}   ·   Play-offs: {pct(q['playoff'], 'en')}   ·   "
            f"Top 8: {pct(q['top8'], 'en')}"
        )
    else:
        subtitle = (
            f"Classement actuel : {cur['rank']}e  ·  {cur['pts']} pts  ·  diff {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='fr', capitalize=True)}"
        )
        boxes = [
            ("POINTS ACTUELS", f"Max : {max_possible} pts", f"{cur['pts']} pts", C_NEUTRAL),
            ("PLAGE PROBABLE (80 % DES SCÉNARIOS)", "", f"{p10:.0f} - {p90:.0f} pts", C_PLAY),
            ("POINTS MOYENS", f"Écart-type : {std_p:.1f} pts", f"{mean_p:.1f} pts", C_TOP8),
        ]
        summary_line = (
            f"Élimination : {pct(q['out'], 'fr')}   ·   Barrages : {pct(q['playoff'], 'fr')}   ·   "
            f"Top 8 : {pct(q['top8'], 'fr')}"
        )

    fig.text(0.07, 0.855, subtitle, fontsize=11.5, color=MUTED, va="center")
    # Progression gauche -> droite cohérente avec l'axe des points (actuel -> plage -> moyenne).
    _draw_kpi_boxes(fig, boxes)

    fig.text(0.07, 0.055, summary_line, fontsize=9, color=MUTED, va="center")
    _draw_footer(fig, n_sims, lang=lang)
    fig.savefig(path, dpi=130, facecolor=BG)
    plt.close(fig)


def position_points_card(position: int, sim, path, n_sims=None, pts_by_rank=None, lang: str = "fr"):
    """Enregistre la distribution du nombre de points du club classé à la place `position` (1..36)."""
    lang = _normalize_lang(lang)
    if pts_by_rank is None:
        pts_by_rank = s.points_by_position(sim)

    pos_pts = pts_by_rank[:, position - 1]
    n_sims = n_sims or sim["ranks"].shape[0]

    if lang == "en":
        pos_label = _ordinal_en(position)
        pos_title = pos_label.upper()
        if position <= 8:
            zone_label = "Direct qualification (Top 8)"
        elif position <= 16:
            zone_label = "Knockout play-offs — Seeded (9th-16th)"
        elif position <= 24:
            zone_label = "Knockout play-offs — Unseeded (17th-24th)"
        else:
            zone_label = f"Elimination (25th-{_ordinal_en(s.N_TEAMS)})"
        xlabel = f"Final points of the team finishing {pos_label} in the league phase"
        title = f"{pos_title} PLACE — POINTS DISTRIBUTION"
        subtitle = f"{zone_label}  ·  {_matchday_date_label(sim, lang='en')}"
    else:
        pos_label = "1re" if position == 1 else f"{position}e"
        pos_title = "1RE" if position == 1 else f"{position}E"
        if position <= 8:
            zone_label = "Qualification directe (Top 8)"
        elif position <= 16:
            zone_label = "Barrages — Tête de série (9e-16e)"
        elif position <= 24:
            zone_label = "Barrages — Non tête de série (17e-24e)"
        else:
            zone_label = f"Élimination (25e-{s.N_TEAMS}e)"
        xlabel = f"Nombre de points du club classé {pos_label} en fin de phase de ligue"
        title = f"{pos_title} PLACE — DISTRIBUTION DES POINTS"
        subtitle = f"{zone_label}  ·  {_matchday_date_label(sim, lang='fr', capitalize=True)}"

    fig = _new_fig((12, 6.75))
    dist, mean_p, std_p, p10, p90 = _draw_points_histogram(fig, pos_pts, xlabel, lang=lang)
    mode_p = int(np.argmax(dist))

    fig.text(0.07, 0.92, title, fontsize=25, fontweight="bold", color=TXT, va="center")
    fig.text(0.07, 0.855, subtitle, fontsize=12, color=MUTED, va="center")

    if lang == "en":
        boxes = [
            ("AVERAGE POINTS", f"SD: {std_p:.1f} pts", f"{mean_p:.1f} pts", C_TOP8),
            ("LIKELY RANGE (80% OF SCENARIOS)", "", f"{p10:.0f} - {p90:.0f} pts", C_PLAY),
            ("MOST FREQUENT TOTAL", f"Probability: {pct(dist[mode_p], 'en')}", f"{mode_p} pts", C_NEUTRAL),
        ]
    else:
        boxes = [
            ("POINTS MOYENS", f"Écart-type : {std_p:.1f} pts", f"{mean_p:.1f} pts", C_TOP8),
            ("PLAGE PROBABLE (80 % DES SCÉNARIOS)", "", f"{p10:.0f} - {p90:.0f} pts", C_PLAY),
            ("SCORE LE PLUS FRÉQUENT", f"Probabilité : {pct(dist[mode_p], 'fr')}", f"{mode_p} pts", C_NEUTRAL),
        ]
    _draw_kpi_boxes(fig, boxes)

    _draw_footer(fig, n_sims, lang=lang)
    fig.savefig(path, dpi=130, facecolor=BG)
    plt.close(fig)


def _format_percent_fr(value: float | None) -> str:
    """Formate une probabilité conditionnelle ; None signifie un effectif insuffisant."""
    if value is None or not np.isfinite(value):
        return "—"
    return f"{100.0 * value:.1f}".replace(".", ",") + " %"


def _format_percent_en(value: float | None) -> str:
    """Formats a conditional probability in English; None means insufficient sample size."""
    if value is None or not np.isfinite(value):
        return "—"
    return f"{100.0 * value:.1f}%"


def _format_rank_fr(value: float | None) -> str:
    """Formate un rang moyen conditionnel (ex. 12,4e)."""
    if value is None or not np.isfinite(value):
        return "—"
    return f"{value:.1f}".replace(".", ",") + "e"


def _format_rank_en(value: float | None) -> str:
    """Formats a conditional average rank in English (e.g. 12.4)."""
    if value is None or not np.isfinite(value):
        return "—"
    return f"{value:.1f}"


def _team_match_scenario_value(entry: dict, outcome: str, metric: str) -> float | None:
    """Retourne la valeur conditionnelle pour une issue, du point de vue de l'équipe."""
    prefix = "rank" if metric == "rank" else metric
    if outcome == "draw":
        return entry.get(f"{prefix}_draw")

    home_value = entry.get(f"{prefix}_home_win")
    away_value = entry.get(f"{prefix}_away_win")
    if outcome == "home_win":
        return home_value
    if outcome == "away_win":
        return away_value
    if outcome == "team_win":
        return home_value if entry["home"] == entry.get("_team") else away_value
    if outcome == "team_loss":
        return away_value if entry["home"] == entry.get("_team") else home_value
    raise ValueError(f"Issue inconnue : {outcome}")


def team_important_matches_card(
    team,
    sim,
    table,
    path,
    n_sims=None,
    importance=None,
    metric: str = "rank",
    lang: str = "fr",
):
    """Dessine les 10 matchs les plus influents, avec les trois issues conditionnelles.

    metric='top8' ou 'top24' affiche P(qualification | issue) en pourcentage.
    metric='rank' affiche le rang final moyen conditionnel à chaque issue.
    Le Top 10 est sélectionné globalement, puis réparti en deux tableaux :
    matchs de l'équipe et matchs des autres équipes.
    """
    lang = _normalize_lang(lang)
    if importance is None:
        importance = s.match_importance(sim)
    if metric not in {"rank", "top8", "top24"}:
        raise ValueError(f"Métrique inconnue : {metric}")

    n_sims = n_sims or sim["ranks"].shape[0]
    current = next(row for row in table if row["team"] == team)
    impact_key = {"rank": "importance", "top8": "top8_importance", "top24": "top24_importance"}[metric]

    # Sélection du Top 10 global avant séparation en matchs de l'équipe / autres matchs.
    ranked = sorted(
        importance[team],
        key=lambda item: (-item[impact_key], not item["is_own"], item["home"], item["away"]),
    )[:10]
    own_matches = [(rank, item) for rank, item in enumerate(ranked, start=1) if item["is_own"]]
    other_matches = [(rank, item) for rank, item in enumerate(ranked, start=1) if not item["is_own"]]

    if lang == "en":
        own_headers = (f"{team.upper()} WIN", "DRAW", f"{team.upper()} LOSS")
        other_headers = ("HOME WIN", "DRAW", "AWAY WIN")
        if metric == "top24":
            title = f"{team.upper()} — TOP 10 KEY MATCHES (TOP 24)"
            description = f"Probability of {team} finishing in the Top 24 depending on each match result"
            impact_label = "Impact: maximum spread between conditional Top 24 probabilities (percentage points)."
        elif metric == "top8":
            title = f"{team.upper()} — TOP 10 KEY MATCHES (TOP 8)"
            description = f"Probability of {team} finishing in the Top 8 depending on each match result"
            impact_label = "Impact: maximum spread between conditional Top 8 probabilities (percentage points)."
        else:
            title = f"{team.upper()} — TOP 10 KEY MATCHES (RANKING)"
            description = f"Average final rank of {team} depending on each match result"
            impact_label = "Impact: maximum spread between conditional average final ranks (in places)."
        subtitle = (
            f"Current rank: {_ordinal_en(current['rank'])} ({current['pts']} pts)  ·  "
            f"{_matchday_date_label(sim, lang='en')}  ·  {_format_int(n_sims, 'en')} simulations"
        )
        own_section_title = f"1. {team.upper()} MATCHES"
        other_section_title = "2. OTHER TEAMS' MATCHES"
        empty_section_text = "No matches in the Top 10."
        dash_note = "— : outcome observed in fewer than 1% of simulations (insufficient sample)."
        footer_text = f"Monte Carlo: {_format_int(n_sims, 'en')} simulations · Elo model + Poisson distribution"
        formatter = _format_rank_en if metric == "rank" else _format_percent_en
    else:
        own_headers = (f"VICTOIRE {team.upper()}", "NUL", f"DÉFAITE {team.upper()}")
        other_headers = ("VICTOIRE DOMICILE", "NUL", "VICTOIRE EXTÉRIEUR")
        if metric == "top24":
            title = f"{team.upper()} — TOP 10 MATCHS CLÉS (TOP 24)"
            description = f"Probabilité de terminer dans le Top 24 de {team} selon le résultat de chaque match"
            impact_label = "Impact : écart maximal entre les probabilités conditionnelles de Top 24 (points de %)."
        elif metric == "top8":
            title = f"{team.upper()} — TOP 10 MATCHS CLÉS (TOP 8)"
            description = f"Probabilité de terminer dans le Top 8 de {team} selon le résultat de chaque match"
            impact_label = "Impact : écart maximal entre les probabilités conditionnelles de Top 8 (points de %)."
        else:
            title = f"{team.upper()} — TOP 10 MATCHS CLÉS (CLASSEMENT)"
            description = f"Rang final moyen de {team} selon le résultat de chaque match"
            impact_label = "Impact : écart maximal entre les rangs finaux moyens selon les issues (en places)."
        subtitle = (
            f"Classement actuel : {current['rank']}e ({current['pts']} pts)  ·  "
            f"{_matchday_date_label(sim, lang='fr', capitalize=True)}  ·  {_format_int(n_sims, 'fr')} simulations"
        )
        own_section_title = f"1. MATCHS DE {team.upper()}"
        other_section_title = "2. MATCHS DES AUTRES ÉQUIPES"
        empty_section_text = "Aucun match dans le Top 10."
        dash_note = "— : issue observée dans moins de 1 % des simulations (effectif insuffisant)."
        footer_text = f"Monte Carlo : {_format_int(n_sims, 'fr')} simulations · Modèle Elo + loi de Poisson"
        formatter = _format_rank_fr if metric == "rank" else _format_percent_fr

    fig = _new_fig((12.5, 8.25))
    fig.text(0.055, 0.952, title, fontsize=19.5, fontweight="bold", color=TXT, va="center")
    fig.text(0.056, 0.908, subtitle, fontsize=9.2, color=MUTED, va="center")
    fig.text(0.056, 0.866, description, fontsize=10.2, color=TXT, va="center")

    x_match, x_first, x_draw, x_third, x_impact = 0.075, 0.645, 0.755, 0.865, 0.935
    row_h = 0.0415
    row_box_h = 0.032

    def draw_section(
        y_title: float,
        section_title: str,
        headers: tuple[str, str, str],
        rows: list[tuple[int, dict]],
        own: bool,
    ) -> float:
        fig.text(0.062, y_title, section_title, fontsize=11.0, fontweight="bold", color=TXT, va="center")
        y_header = y_title - 0.040
        header_font = 6.4 if metric == "rank" else 7.0
        impact_header = "IMPACT"
        for x, label, color in (
            (x_match, "MATCH", MUTED),
            (x_first, headers[0], C_TOP8),
            (x_draw, headers[1], C_PLAY),
            (x_third, headers[2], C_OUT),
            (x_impact, impact_header, MUTED),
        ):
            fig.text(
                x, y_header, label, fontsize=header_font, fontweight="bold", color=color,
                ha="left" if x == x_match else "center", va="center",
            )

        y = y_header - 0.035
        if not rows:
            fig.text(x_match, y, empty_section_text, fontsize=8.0, color=MUTED, va="center")
            return y - 0.045

        for row_index, (global_rank, original_entry) in enumerate(rows):
            entry = dict(original_entry)
            entry["_team"] = team
            rect_y = y - row_box_h / 2
            fig.patches.append(Rectangle(
                (0.052, rect_y), 0.896, row_box_h,
                transform=fig.transFigure,
                facecolor=("#ffffff12" if row_index % 2 == 0 else "#ffffff09"),
                edgecolor="#ffffff18", linewidth=0.45,
            ))
            fig.text(
                x_match, y, f"{global_rank:02d}   {entry['home']} – {entry['away']}",
                fontsize=7.9, color=TXT, va="center",
            )

            if own:
                outcome_keys = ("team_win", "draw", "team_loss")
            else:
                outcome_keys = ("home_win", "draw", "away_win")
            values = [_team_match_scenario_value(entry, key, metric) for key in outcome_keys]
            for x, value, color in zip((x_first, x_draw, x_third), values, (C_TOP8, C_PLAY, C_OUT)):
                fig.text(x, y, formatter(value), fontsize=8.1, fontweight="bold", color=color,
                         ha="center", va="center")

            raw_impact = float(entry[impact_key])
            impact_value = raw_impact if metric == "rank" else 100.0 * raw_impact
            impact_text = f"+{impact_value:.1f}" if lang == "en" else f"+{impact_value:.1f}".replace(".", ",")
            fig.text(x_impact, y, impact_text, fontsize=7.9, fontweight="bold", color=TXT,
                     ha="center", va="center")
            y -= row_h
        return y - 0.045

    y = draw_section(0.810, own_section_title, own_headers, own_matches, own=True)
    draw_section(y, other_section_title, other_headers, other_matches, own=False)

    fig.text(0.056, 0.073, impact_label, fontsize=7.1, color=MUTED, va="center")
    fig.text(0.056, 0.047, dash_note, fontsize=7.0, color=MUTED, va="center")
    fig.text(0.056, 0.022, footer_text, fontsize=7.0, color=MUTED, va="center")
    fig.savefig(path, dpi=150, facecolor=BG)
    plt.close(fig)


def _overview_team_order(table: list[dict], qualifications: dict[str, dict[str, float]]) -> list[str]:
    """Retourne les 36 équipes triées par ordre croissant de leur classement actuel (1er -> 36e)."""
    cur = {r["team"]: r for r in table}
    return sorted(
        s.TEAMS,
        key=lambda t: (cur[t]["rank"], -qualifications[t]["top8"], -qualifications[t]["exp_pts"]),
    )


def _projected_ranks(sim: dict, qualifications: dict[str, dict[str, float]]) -> dict[str, int]:
    """Calcule le rang final projeté (1..36) de chaque équipe selon ses points finaux moyens décroissants."""
    mean_gd = {t: float(np.mean(sim["gd"][:, s.IDX[t]])) for t in s.TEAMS}
    ranked = sorted(
        s.TEAMS,
        key=lambda t: (
            -qualifications[t]["exp_pts"],
            -mean_gd[t],
            -qualifications[t]["top8"],
            -qualifications[t]["top24"],
        ),
    )
    return {team: rank for rank, team in enumerate(ranked, start=1)}


def overview(sim, table, path, qualifications=None, lang: str = "fr"):
    """Vue d'ensemble : les 36 équipes triées par ordre de leur classement actuel."""
    lang = _normalize_lang(lang)
    q = qualifications if qualifications is not None else s.qualification_probs(sim)
    cur = {r["team"]: r for r in table}
    order = _overview_team_order(table, q)
    proj_rank = _projected_ranks(sim, q)

    fig = _new_fig((13.6, 13))
    ax = fig.add_axes([0.18, 0.05, 0.57, 0.84], facecolor="none")
    y = np.arange(len(order))[::-1]
    for yi, t in zip(y, order):
        a, b, c = q[t]["top8"], q[t]["playoff"], q[t]["out"]
        ax.barh(yi, a, color=C_TOP8, height=0.72)
        ax.barh(yi, b, left=a, color=C_PLAY, height=0.72)
        ax.barh(yi, c, left=a + b, color=C_OUT, height=0.72)
        if a >= 0.08:
            ax.text(a / 2, yi, pct(a, lang), ha="center", va="center", fontsize=8, color=INK, fontweight="bold")
        if b >= 0.09:
            ax.text(a + b / 2, yi, pct(b, lang), ha="center", va="center", fontsize=8, color=INK, fontweight="bold")
        if c >= 0.08:
            ax.text(a + b + c / 2, yi, pct(c, lang), ha="center", va="center", fontsize=8, color=TXT, fontweight="bold")
        ax.text(-0.015, yi, t, ha="right", va="center", fontsize=11, color=TXT)
        rank_label = _ordinal_en(cur[t]["rank"]) if lang == "en" else f"{cur[t]['rank']}e"
        ax.text(1.018, yi, f"{rank_label} · {cur[t]['pts']} pts", ha="left", va="center",
                fontsize=10, color=MUTED)
        proj_label = _ordinal_en(proj_rank[t]) if lang == "en" else f"{proj_rank[t]}e"
        ax.text(1.21, yi, f"{proj_label} · {q[t]['exp_pts']:.1f} pts", ha="left", va="center",
                fontsize=10, color=TXT)
    ax.set_xlim(0, 1)
    ax.set_ylim(-0.7, len(order) - 0.3)
    ax.axis("off")

    if lang == "en":
        title = "CHAMPIONS LEAGUE — SIMULATION"
        subtitle = f"Qualification probabilities · {_matchday_date_label(sim, lang='en')}"
        legend_items = [
            ("Direct Round of 16 (Top 8)", C_TOP8),
            ("Play-offs (9th-24th)", C_PLAY),
            ("Eliminated (25th-36th)", C_OUT),
        ]
        right_header = "Current standings"
        proj_header = "Projected standings"
        footer = "Monte Carlo simulation: fixed Elo during simulation + Poisson distribution."
    else:
        title = "LIGUE DES CHAMPIONS — SIMULATION"
        subtitle = f"Probabilités de qualification {_matchday_date_label(sim, lang='fr')}"
        legend_items = [
            ("8es de finale directs (top 8)", C_TOP8),
            ("Barrages (9e-24e)", C_PLAY),
            ("Éliminé (25e-36e)", C_OUT),
        ]
        right_header = "Classement actuel"
        proj_header = "Classement estimé"
        footer = "Simulation Monte Carlo : Elo fixe durant la simulation + loi de Poisson."

    fig.text(0.045, 0.955, title, fontsize=24, fontweight="bold", va="center")
    fig.text(0.045, 0.925, subtitle, fontsize=13, color=MUTED, va="center")
    for k, (lab, col) in enumerate(legend_items):
        x = 0.18 + k * 0.195
        fig.patches.append(Rectangle((x, 0.893), 0.011, 0.011, transform=fig.transFigure, facecolor=col))
        fig.text(x + 0.016, 0.8985, lab, fontsize=10, color=TXT, va="center")
    fig.text(0.760, 0.905, right_header, fontsize=9, color=MUTED, ha="left")
    fig.text(0.870, 0.905, proj_header, fontsize=9, color=TXT, ha="left")
    fig.text(0.045, 0.02, footer, fontsize=9, color=MUTED)
    fig.savefig(path, dpi=110, facecolor=BG)
    plt.close(fig)


def _draw_qualification_by_points_bars(
    fig,
    by_pts: dict[str, np.ndarray],
    x_points: np.ndarray,
    xlabel: str,
    lang: str = "fr",
) -> None:
    """Trace le graphe empilé à 100 % (Éliminé / Barrages / Top 8) selon le total de points.

    Helper partagé (DRY) par `points_thresholds_card` et `team_points_thresholds_card`.
    """
    lang = _normalize_lang(lang)
    p_top8 = 100.0 * by_pts["top8"][x_points]
    p_play = 100.0 * by_pts["playoff"][x_points]
    p_out = 100.0 * by_pts["out"][x_points]

    ax = fig.add_axes([0.07, 0.14, 0.88, 0.45], facecolor="none")
    bar_w = 0.76
    ax.bar(x_points, p_top8, width=bar_w, color=C_TOP8, edgecolor=BG, linewidth=0.8, zorder=3)
    ax.bar(x_points, p_play, bottom=p_top8, width=bar_w, color=C_PLAY, edgecolor=BG, linewidth=0.8, zorder=3)
    ax.bar(x_points, p_out, bottom=p_top8 + p_play, width=bar_w, color=C_OUT, edgecolor=BG, linewidth=0.8, zorder=3)

    for xi, a, b, c in zip(x_points, p_top8, p_play, p_out):
        for val, bottom, text_col in ((a, 0.0, INK), (b, a, INK), (c, a + b, TXT)):
            if 4.0 <= val <= 98.5:
                fs = 7.5 if val < 6.5 else 8.5
                ax.text(xi, bottom + val / 2.0, f"{val:.1f}", ha="center", va="center",
                        fontsize=fs, fontweight="bold", color=text_col, zorder=4)

    ax.set_xlim(int(x_points[0]) - 0.65, int(x_points[-1]) + 0.65)
    ax.set_ylim(0, 100)
    ax.set_xticks(x_points)
    y_ticks = np.arange(0, 101, 20)
    ax.set_yticks(y_ticks)
    pct_suffix = " %" if lang == "fr" else "%"
    ax.set_yticklabels([f"{v:.0f}{pct_suffix}" for v in y_ticks], fontsize=8.5)
    _style_bar_axes(ax)
    ax.set_xlabel(xlabel, fontsize=10, labelpad=8)
    ax.set_ylabel("Probability (%)" if lang == "en" else "Probabilité (%)", fontsize=10, labelpad=8)

    legend_items = (
        [
            ("Eliminated (25th-36th)", C_OUT),
            ("Play-offs (9th-24th)", C_PLAY),
            ("Direct qualification (Top 8)", C_TOP8),
        ]
        if lang == "en"
        else [
            ("Éliminé (25e-36e)", C_OUT),
            ("Barrages (9e-24e)", C_PLAY),
            ("Qualification directe (Top 8)", C_TOP8),
        ]
    )
    for k, (label, col) in enumerate(legend_items):
        lx = 0.07 + k * 0.28
        fig.patches.append(Rectangle((lx, 0.622), 0.012, 0.014, transform=fig.transFigure, facecolor=col))
        fig.text(lx + 0.018, 0.629, label, fontsize=9.5, color=TXT, va="center")


def points_thresholds_card(sim, path, n_sims=None, pts_by_rank=None, lang: str = "fr"):
    """Graphe global empilé à 100 % : issue finale (Top 8 / Barrages / Éliminé) selon le total de points."""
    lang = _normalize_lang(lang)
    n_sims = n_sims or sim["ranks"].shape[0]
    thresholds = s.points_thresholds(sim, positions=(8, 16, 24), pts_by_rank=pts_by_rank)
    by_pts = s.qualification_by_points(sim)
    pts_axis = np.arange(len(by_pts["total"]))

    valid = by_pts["total"] > 0
    mixed = valid & (
        ((by_pts["top8"] > 0.005) & (by_pts["top8"] < 0.995))
        | ((by_pts["playoff"] > 0.005) & (by_pts["playoff"] < 0.995))
        | ((by_pts["out"] > 0.005) & (by_pts["out"] < 0.995))
    )
    mixed_idx = np.where(mixed)[0]
    valid_idx = np.where(valid)[0]
    if len(mixed_idx):
        p_min = max(int(valid_idx[0]), int(mixed_idx[0]) - 2)
        p_max = min(int(valid_idx[-1]), int(mixed_idx[-1]) + 3)
    else:
        p_min, p_max = 6, 19
    x = np.arange(p_min, p_max + 1)

    fig = _new_fig((12, 6.75))
    xlabel = (
        "Final points at end of league phase"
        if lang == "en"
        else "Nombre de points en fin de phase de ligue"
    )
    _draw_qualification_by_points_bars(fig, by_pts, x, xlabel, lang=lang)

    if lang == "en":
        title = "QUALIFICATION THRESHOLDS — PROBABILITY BY POINTS"
        subtitle = f"Final outcome by points total  ·  {_matchday_date_label(sim, lang='en')}"
        kpi_specs = (
            (24, "TOP 24 THRESHOLD (24TH PLACE)", C_NEUTRAL),
            (16, "TOP 16 THRESHOLD (16TH PLACE)", "#b6c7ff"),
            (8, "TOP 8 THRESHOLD (8TH PLACE)", "#eef2ff"),
        )
    else:
        title = "SEUILS DE QUALIFICATION — PROBABILITÉ PAR POINTS"
        subtitle = f"Issue finale selon le nombre de points  ·  {_matchday_date_label(sim, lang='fr', capitalize=True)}"
        kpi_specs = (
            (24, "SEUIL TOP 24 (24E PLACE)", C_NEUTRAL),
            (16, "SEUIL TOP 16 (16E PLACE)", "#b6c7ff"),
            (8, "SEUIL TOP 8 (8E PLACE)", "#eef2ff"),
        )

    fig.text(0.07, 0.92, title, fontsize=24, fontweight="bold", color=TXT, va="center")
    fig.text(0.07, 0.855, subtitle, fontsize=12, color=MUTED, va="center")

    # Alignement gauche -> droite sur les paliers croissants de l'axe des abscisses :
    # couleurs neutres froides (distinctes de rose/jaune/vert) pour éviter toute confusion
    # avec la légende des 3 zones d'issue finale (Éliminé / Barrages / Top 8).
    kpis = []
    for pos, label, col in kpi_specs:
        dist = thresholds[pos]
        mean_p = float(np.sum(pts_axis * dist))
        std_p = float(np.sqrt(np.sum(dist * (pts_axis - mean_p) ** 2)))
        mode_p = int(np.argmax(dist))
        sub = (
            f"SD: {std_p:.1f} · Mode: {mode_p} pts"
            if lang == "en"
            else f"Écart-type : {std_p:.1f} · Mode : {mode_p} pts"
        )
        kpis.append((label, sub, f"{mean_p:.1f} pts", col))
    _draw_kpi_boxes(fig, kpis)

    _draw_footer(fig, n_sims, lang=lang)
    fig.savefig(path, dpi=130, facecolor=BG)
    plt.close(fig)


def team_points_thresholds_card(team, sim, table, path, n_sims=None, qualifications=None, lang: str = "fr"):
    """Graphe empilé à 100 % propre à une équipe : issue finale selon son total de points."""
    lang = _normalize_lang(lang)
    if qualifications is None:
        qualifications = s.qualification_probs(sim)

    n_sims = n_sims or sim["ranks"].shape[0]
    cur = next(r for r in table if r["team"] == team)
    max_possible = cur["pts"] + 3 * sum(1 for h, a in sim["remaining"] if team in (h, a))
    by_pts = s.team_qualification_by_points(sim, team)

    # Évite d'afficher des barres bruitées sur des totaux de points quasi impossibles (< 0.03 %).
    min_occ = max(15, int(0.0003 * n_sims)) if n_sims >= 1000 else 1
    valid_idx = np.where(by_pts["total"] >= min_occ)[0]
    if len(valid_idx) == 0:
        valid_idx = np.where(by_pts["total"] > 0)[0]
    if len(valid_idx) == 0:
        valid_idx = np.array([cur["pts"]], dtype=int)

    # Garde uniquement les totaux de points effectivement atteignables (au moins 1 occurrence valide).
    x = valid_idx
    p_top24_vec = by_pts["top8"] + by_pts["playoff"]

    def _threshold_kpi(probs_vec: np.ndarray, title: str, col: str) -> tuple[str, str, str, str]:
        if cur["pts"] in x and probs_vec[cur["pts"]] >= 0.995:
            if lang == "en":
                return (title, f"With {cur['pts']} pts: {pct(probs_vec[cur['pts']], 'en')}", "Clinched", col)
            return (title, f"Avec {cur['pts']} pts : {pct(probs_vec[cur['pts']], 'fr')}", "Déjà acquis", col)
        hitting = [int(p) for p in x if probs_vec[p] >= 0.5]
        if hitting:
            p_req = hitting[0]
            if lang == "en":
                return (title, f"Odds at {p_req} pts: {pct(probs_vec[p_req], 'en')}", f"≥ {p_req} pts", col)
            return (title, f"Chances à {p_req} pts : {pct(probs_vec[p_req], 'fr')}", f"≥ {p_req} pts", col)
        best_p = int(x[np.argmax(probs_vec[x])])
        if probs_vec[best_p] < 0.001:
            if lang == "en":
                return (title, f"Max reachable: {max_possible} pts", "Out of reach", col)
            return (title, f"Max atteignable : {max_possible} pts", "Hors portée", col)
        if lang == "en":
            return (title, f"Max at {best_p} pts: {pct(probs_vec[best_p], 'en')}", f"> {best_p} pts", col)
        return (title, f"Max à {best_p} pts : {pct(probs_vec[best_p], 'fr')}", f"> {best_p} pts", col)

    fig = _new_fig((12, 6.75))
    xlabel = (
        f"Final points for {team} (reachable totals)"
        if lang == "en"
        else f"Nombre de points final de {team} (totaux atteignables)"
    )
    _draw_qualification_by_points_bars(fig, by_pts, x, xlabel, lang=lang)

    if lang == "en":
        title = f"{team.upper()} — POINTS THRESHOLDS"
        subtitle = (
            f"Current rank: {_ordinal_en(cur['rank'])}  ·  {cur['pts']} pts  ·  GD {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='en')}"
        )
        kpis = [
            ("CURRENT POINTS", f"GD {cur['gd']:+d} · Max: {max_possible} pts", f"{cur['pts']} pts", C_NEUTRAL),
            _threshold_kpi(p_top24_vec, "TOP 24 THRESHOLD (≥ 50%)", "#b6c7ff"),
            _threshold_kpi(by_pts["top8"], "TOP 8 THRESHOLD (≥ 50%)", "#eef2ff"),
        ]
    else:
        title = f"{team.upper()} — SEUILS DE POINTS"
        subtitle = (
            f"Classement actuel : {cur['rank']}e  ·  {cur['pts']} pts  ·  diff {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='fr', capitalize=True)}"
        )
        kpis = [
            ("POINTS ACTUELS", f"Diff. {cur['gd']:+d} · Max : {max_possible} pts", f"{cur['pts']} pts", C_NEUTRAL),
            _threshold_kpi(p_top24_vec, "SEUIL TOP 24 (≥ 50 %)", "#b6c7ff"),
            _threshold_kpi(by_pts["top8"], "SEUIL TOP 8 (≥ 50 %)", "#eef2ff"),
        ]

    fig.text(0.07, 0.92, title, fontsize=26, fontweight="bold", color=TXT, va="center")
    fig.text(0.07, 0.855, subtitle, fontsize=11.5, color=MUTED, va="center")
    _draw_kpi_boxes(fig, kpis)

    team_pts = sim["pts"][:, s.IDX[team]]
    q = qualifications[team]
    summary_line = (
        f"Expected average points: {q['exp_pts']:.1f} (SD: {float(np.std(team_pts)):.1f})  ·  "
        f"Top 24: {pct(q['top24'], 'en')}  ·  Top 8: {pct(q['top8'], 'en')}"
        if lang == "en"
        else f"Points moyens attendus : {q['exp_pts']:.1f} (écart-type : {float(np.std(team_pts)):.1f})  ·  "
        f"Top 24 : {pct(q['top24'], 'fr')}  ·  Top 8 : {pct(q['top8'], 'fr')}"
    )
    fig.text(0.07, 0.055, summary_line, fontsize=8.8, color=MUTED, va="center")
    _draw_footer(fig, n_sims, lang=lang)
    fig.savefig(path, dpi=130, facecolor=BG)
    plt.close(fig)


def objectives_card(sim, objectives, path, lang: str = "fr"):
    """Carte 'scénario' : probabilité de chaque objectif individuel et de tous ensemble."""
    lang = _normalize_lang(lang)
    labels, vals = [], []
    for team, rank in objectives.items():
        labels.append(f"{team} in top {rank}" if lang == "en" else f"{team} dans le top {rank}")
        vals.append(s.prob_objectives(sim, {team: rank}))
    joint = s.prob_objectives(sim, objectives)

    fig = _new_fig((12, 6.75))
    ax = fig.add_axes([0.30, 0.14, 0.60, 0.48], facecolor="none")
    all_labels = labels + ["All at once" if lang == "en" else "Tous à la fois"]
    all_vals = vals + [joint]
    y = np.arange(len(all_labels))[::-1]
    cols = [C_TOP8] * len(vals) + [C_PLAY]
    ax.barh(y, all_vals, color=cols, height=0.55)
    for yi, v in zip(y, all_vals):
        ax.text(v + 0.015, yi, pct(v, lang), va="center", fontsize=20, fontweight="bold", color=TXT)
    ax.set_xlim(0, 1.15)
    ax.set_yticks(y)
    ax.set_yticklabels(all_labels, fontsize=13, color=TXT)
    ax.set_xticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.tick_params(length=0)

    if lang == "en":
        title = "THE SCENARIO"
        subtitle = f"Probability of each objective at end of league phase  ·  {_matchday_date_label(sim, lang='en')}"
        footer = (
            "Monte Carlo simulation, Elo model + Poisson distribution. 'All at once' "
            "accounts for correlations between teams' results."
        )
    else:
        title = "LE SCÉNARIO"
        subtitle = f"Probabilité de chaque objectif en fin de phase de ligue  ·  {_matchday_date_label(sim, lang='fr', capitalize=True)}"
        footer = (
            "Simulation Monte Carlo, modèle Elo + loi de Poisson. 'Tous à la fois' "
            "tient compte du fait que les résultats des équipes s'influencent."
        )

    fig.text(0.07, 0.90, title, fontsize=30, fontweight="bold", va="center")
    fig.text(0.07, 0.835, subtitle, fontsize=11.5, color=MUTED, va="center")
    fig.text(0.07, 0.04, footer, fontsize=9, color=MUTED)
    fig.savefig(path, dpi=130, facecolor=BG)
    plt.close(fig)
