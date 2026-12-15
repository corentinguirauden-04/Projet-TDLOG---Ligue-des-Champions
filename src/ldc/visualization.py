"""Visualisations de la simulation (style "plateau télé", décliné par compétition).

Zones de classement :
  - Ligue des Champions : dégradé bleu nuit, Top 8 (vert-cyan), barrages (ambre), élimination (rose-rouge).
  - Europa League : dégradé noir/charbon ambré avec vagues énergétiques obliques et filet orange officiel,
    Top 8 (émeraude), barrages (orange UEL), élimination (rubis-framboise).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import numpy.typing as npt
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon, Rectangle

from ldc import data as ldc_data
from ldc import simulation as s

SUPPORTED_LANGUAGES = ("fr", "en")

_FR_MONTHS = (
    "",
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
_EN_MONTHS = (
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

# Palette historique Ligue des Champions (conservée telle quelle pour la rétrocompatibilité).
BG_TOP = "#14217a"  # bleu foncé (haut du dégradé)
BG = "#060b33"  # bleu nuit (bas du dégradé)
INK = "#060b33"  # texte sombre posé sur les barres claires
PANEL = "#ffffff16"  # panneaux translucides
TXT = "#ffffff"
MUTED = "#a9b7ee"
C_TOP8 = "#2de2c5"  # vert-cyan : 8es de finale directs / moyenne
C_PLAY = "#ffc857"  # ambre : barrages / plage probable 80 %
C_OUT = "#ff5d8f"  # rose-rouge : éliminé
C_TAIL = "#5d73cc"  # bleu-indigo doux : scénarios extrêmes (20 %)
C_NEUTRAL = "#8da4ff"  # bleu-lavande neutre : indicateurs informatifs


@dataclass(frozen=True)
class ChartTheme:
    """Charte graphique complète appliquée aux graphiques d'une compétition."""

    id: str
    bg_top: str
    bg_bottom: str
    ink: str
    panel: str
    panel_edge: str
    txt: str
    muted: str
    c_top8: str
    c_play: str
    c_out: str
    c_tail: str
    c_neutral: str
    threshold_kpi_colors: tuple[str, str, str]
    title_fr: str
    title_en: str
    accent: str | None = None
    energy_waves: bool = False
    brand_tag: str | None = None


LDC_THEME = ChartTheme(
    id="champions_league",
    bg_top=BG_TOP,
    bg_bottom=BG,
    ink=INK,
    panel=PANEL,
    panel_edge="none",
    txt=TXT,
    muted=MUTED,
    c_top8=C_TOP8,
    c_play=C_PLAY,
    c_out=C_OUT,
    c_tail=C_TAIL,
    c_neutral=C_NEUTRAL,
    threshold_kpi_colors=(C_NEUTRAL, "#b6c7ff", "#eef2ff"),
    title_fr="LIGUE DES CHAMPIONS",
    title_en="CHAMPIONS LEAGUE",
    accent=None,
    energy_waves=False,
    brand_tag=None,
)

# Charte UEFA Europa League (2024-2027) : noir profond, braise sombre, orange signature et argent trophée.
UEL_THEME = ChartTheme(
    id="europa_league",
    bg_top="#241207",
    bg_bottom="#070607",
    ink="#090809",
    panel="#ffffff14",
    panel_edge="#ffffff1c",
    txt="#ffffff",
    muted="#c4bcb5",
    c_top8="#27e3a8",
    c_play="#ff781f",
    c_out="#e83b68",
    c_tail="#6b6562",
    c_neutral="#b8c4c8",
    threshold_kpi_colors=("#b8c4c8", "#f2a063", "#f6f4f1"),
    title_fr="EUROPA LEAGUE",
    title_en="EUROPA LEAGUE",
    accent="#ff6b00",
    energy_waves=True,
    brand_tag="UEFA EUROPA LEAGUE · 2026–27",
)

THEMES: dict[str, ChartTheme] = {
    "champions_league": LDC_THEME,
    "europa_league": UEL_THEME,
}

_THEME_CMAPS: dict[str, LinearSegmentedColormap] = {
    theme_id: LinearSegmentedColormap.from_list(f"{theme_id}_bg", [th.bg_top, th.bg_bottom])
    for theme_id, th in THEMES.items()
}

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "text.color": TXT,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
    }
)


def get_theme(theme_or_competition: ChartTheme | str | None = None) -> ChartTheme:
    """Résout le `ChartTheme` associé à une compétition (LDC par défaut)."""
    if isinstance(theme_or_competition, ChartTheme):
        return theme_or_competition
    if not theme_or_competition:
        return LDC_THEME
    key = str(theme_or_competition).strip().lower().replace("-", "_")
    if key in ("uel", "el", "europa", "europa_league"):
        return UEL_THEME
    return THEMES.get(key, LDC_THEME)


def _resolve_theme(sim: dict[str, Any] | None, theme: ChartTheme | str | None) -> ChartTheme:
    """Détermine la charte à utiliser : argument explicite, sinon compétition portée par `sim`."""
    if theme is not None:
        return get_theme(theme)
    if sim and sim.get("competition"):
        return get_theme(str(sim["competition"]))
    return LDC_THEME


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
    suffix = "th" if 11 <= (number % 100) <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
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


def _resolve_matchday_dates(sim: dict[str, Any] | None) -> dict[int, tuple[dt.date, dt.date]] | None:
    """Retourne les dates de journées propres à la compétition de `sim` (ou None)."""
    if not sim:
        return None
    raw_dates = sim.get("matchday_dates")
    if isinstance(raw_dates, dict):
        return raw_dates
    comp_id = sim.get("competition")
    if comp_id:
        from ldc.competitions import get_competition

        return get_competition(str(comp_id)).matchday_dates
    return None


def _matchday_date_label(
    sim: dict[str, Any] | None = None,
    elo_date: str | None = None,
    lang: str = "fr",
    capitalize: bool = False,
) -> str:
    """Construit le repère temporel dynamique (journée complète ou en cours + date Elo)."""
    lang = _normalize_lang(lang)
    n_played = sim.get("n_played") if sim else None
    n_remaining = len(sim["remaining"]) if sim and "remaining" in sim else None
    n_teams = len(sim["teams"]) if sim and "teams" in sim else None
    matchday_dates = _resolve_matchday_dates(sim)
    progress = ldc_data.matchday_progress(
        n_played=n_played,
        n_remaining=n_remaining,
        matchday_dates=matchday_dates,
        n_teams=n_teams,
    )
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


def _draw_uel_energy_waves(bg_ax: Axes, theme: ChartTheme, compact: bool = False) -> None:
    """Dessine les rubans géométriques obliques (vagues énergétiques UEL) en arrière-plan."""
    accent = theme.accent or theme.c_play
    if compact:
        # Pour la vue d'ensemble haute, les rubans restent confinés aux coins libres.
        bands = [
            ([(0.77, 1.00), (0.83, 1.00), (1.00, 0.915), (1.00, 0.895)], accent, 0.14),
            ([(0.85, 1.00), (0.91, 1.00), (1.00, 0.955), (1.00, 0.932)], accent, 0.09),
            ([(0.93, 1.00), (0.97, 1.00), (1.00, 0.985), (1.00, 0.968)], theme.c_neutral, 0.10),
            ([(0.80, 0.00), (0.86, 0.00), (1.00, 0.055), (1.00, 0.035)], accent, 0.12),
            ([(0.89, 0.00), (0.95, 0.00), (1.00, 0.025), (1.00, 0.008)], accent, 0.07),
        ]
    else:
        bands = [
            ([(0.68, 1.00), (0.76, 1.00), (1.00, 0.78), (1.00, 0.70)], accent, 0.14),
            ([(0.79, 1.00), (0.86, 1.00), (1.00, 0.87), (1.00, 0.80)], accent, 0.09),
            ([(0.89, 1.00), (0.94, 1.00), (1.00, 0.94), (1.00, 0.89)], accent, 0.05),
            ([(0.745, 1.00), (0.753, 1.00), (1.00, 0.775), (1.00, 0.767)], theme.c_neutral, 0.10),
            ([(0.76, 0.00), (0.83, 0.00), (1.00, 0.16), (1.00, 0.09)], accent, 0.13),
            ([(0.86, 0.00), (0.92, 0.00), (1.00, 0.08), (1.00, 0.025)], accent, 0.07),
        ]

    for coords, color, alpha in bands:
        bg_ax.add_patch(Polygon(coords, closed=True, facecolor=color, edgecolor="none", alpha=alpha, zorder=1))


def _new_fig(size: tuple[float, float], theme: ChartTheme = LDC_THEME, compact_waves: bool = False) -> Figure:
    """Crée une figure Matplotlib au fond dégradé et motifs géométriques propres au thème."""
    fig = plt.figure(figsize=size, facecolor=theme.bg_bottom)
    bg = fig.add_axes((0.0, 0.0, 1.0, 1.0), zorder=-10)
    cmap = _THEME_CMAPS.get(theme.id)
    if cmap is None:
        cmap = LinearSegmentedColormap.from_list(f"{theme.id}_bg", [theme.bg_top, theme.bg_bottom])
    bg.imshow(np.linspace(0, 1, 256)[:, None], aspect="auto", cmap=cmap, extent=(0.0, 1.0, 0.0, 1.0), zorder=0)
    bg.set_xlim(0, 1)
    bg.set_ylim(0, 1)
    if theme.energy_waves:
        _draw_uel_energy_waves(bg, theme, compact=compact_waves)
    bg.axis("off")

    if theme.accent:
        fig.patches.append(
            Rectangle(
                (0, 0.992), 1.0, 0.008, transform=fig.transFigure, facecolor=theme.accent, edgecolor="none", zorder=-8
            )
        )
    return fig


def _zone_color(place: int, theme: ChartTheme = LDC_THEME) -> str:
    return theme.c_top8 if place <= 8 else (theme.c_play if place <= 24 else theme.c_out)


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


def _draw_kpi_boxes(
    fig: Figure,
    boxes: list[tuple[str, str, str, str]],
    theme: ChartTheme = LDC_THEME,
) -> None:
    """Dessine la rangée de 3 panneaux KPI dans le style plateau télé."""
    x0, w, gap = 0.07, 0.285, 0.0225
    edge = theme.panel_edge if theme.panel_edge else "none"
    lw = 0.7 if edge != "none" else 0.0
    for k, (title, sub, val_text, col) in enumerate(boxes):
        x = x0 + k * (w + gap)
        fig.patches.append(
            Rectangle(
                (x, 0.67),
                w,
                0.14,
                transform=fig.transFigure,
                facecolor=theme.panel,
                edgecolor=edge,
                linewidth=lw,
                zorder=1,
            )
        )
        fig.patches.append(
            Rectangle((x, 0.67), 0.006, 0.14, transform=fig.transFigure, facecolor=col, edgecolor="none", zorder=2)
        )
        title_size = 10 if len(title) <= 22 else 8.5
        val_size = 24 if len(val_text) <= 8 else 19
        sub_size = 7.3 if len(sub) > 30 else 8.5
        fig.text(x + 0.02, 0.785, title, fontsize=title_size, color=theme.muted, fontweight="bold", va="center")
        fig.text(x + 0.02, 0.732, val_text, fontsize=val_size, color=col, fontweight="bold", va="center")
        if sub:
            fig.text(x + w - 0.014, 0.688, sub, fontsize=sub_size, color=theme.muted, ha="right", va="center")


def _style_bar_axes(ax: Axes, theme: ChartTheme = LDC_THEME) -> None:
    """Applique le style commun des axes (grille horizontale discrète, épines épurées)."""
    ax.grid(axis="y", color=theme.txt, alpha=0.12, linewidth=0.7, zorder=0)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.spines["left"].set_color(theme.muted)
    ax.spines["bottom"].set_color(theme.muted)
    ax.tick_params(axis="x", length=0, labelsize=10, colors=theme.muted)
    ax.tick_params(axis="y", length=0, colors=theme.muted)


def _draw_footer(fig: Figure, n_sims: int, lang: str = "fr", theme: ChartTheme = LDC_THEME) -> None:
    """Ajoute le pied de page méthodologique standard (et le marqueur de compétition)."""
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
        color=theme.muted,
        va="center",
    )
    if theme.brand_tag:
        fig.text(
            0.95,
            0.025,
            theme.brand_tag,
            fontsize=8.2,
            fontweight="bold",
            color=theme.accent or theme.c_play,
            ha="right",
            va="center",
        )


def _draw_points_histogram(
    fig: Figure,
    sample_pts: npt.NDArray[np.integer[Any]],
    xlabel: str,
    lang: str = "fr",
    theme: ChartTheme = LDC_THEME,
) -> tuple[npt.NDArray[np.float64], float, float, float, float]:
    """Trace l'histogramme de distribution de points avec moyenne et plage probable 80 %.

    Helper partagé (DRY) par `team_points_card` et `position_points_card`.
    Retourne `(dist, mean_p, std_p, p10, p90)`.
    """
    lang = _normalize_lang(lang)
    n_sims = len(sample_pts)
    dist = np.asarray(np.bincount(sample_pts, minlength=25) / n_sims, dtype=np.float64)
    nonzero = np.where(dist > 0)[0]
    p_min = max(0, int(nonzero[0]) - 1) if len(nonzero) else 0
    p_max = min(24, int(nonzero[-1]) + 1) if len(nonzero) else 24
    pts_range = np.arange(p_min, p_max + 1)
    vals = 100.0 * dist[p_min : p_max + 1]

    mean_p = float(np.mean(sample_pts))
    std_p = float(np.std(sample_pts))
    p10, p90 = (float(x) for x in np.percentile(sample_pts, [10, 90]))

    bar_colors = [theme.c_play if (p10 <= p <= p90) else theme.c_tail for p in pts_range]

    ax = fig.add_axes((0.07, 0.15, 0.88, 0.45), facecolor="none")
    ax.axvspan(p10 - 0.45, p90 + 0.45, color=theme.c_play, alpha=0.11, lw=0, zorder=1)
    ax.bar(pts_range, vals, color=bar_colors, width=0.72, zorder=3)
    ax.axvline(mean_p, color=theme.c_top8, linestyle="--", linewidth=2.0, zorder=4)
    for p, v in zip(pts_range, vals, strict=True):
        if v >= 2.5:
            # Fond discret uniquement si la ligne pointillée verticale coupe l'étiquette.
            text_kwargs: dict[str, Any] = (
                {"bbox": {"facecolor": theme.bg_bottom, "edgecolor": "none", "alpha": 0.78, "pad": 1.0}}
                if abs(p - mean_p) < 0.45
                else {}
            )
            ax.text(
                float(p),
                float(v) + 0.6,
                f"{v:.1f}",
                ha="center",
                va="bottom",
                fontsize=8.5,
                color=theme.txt,
                zorder=5,
                **text_kwargs,
            )

    ax.set_xlim(p_min - 0.6, p_max + 0.6)
    y_max = max(float(vals.max()) * 1.25, 10.0)
    ax.set_ylim(0, y_max)
    ax.set_xticks(pts_range)
    y_step = 5 if y_max <= 25 else 10
    y_ticks = np.arange(0, y_max + 0.001, y_step)
    ax.set_yticks(y_ticks)
    pct_suffix = " %" if lang == "fr" else "%"
    ax.set_yticklabels([f"{v:.0f}{pct_suffix}" for v in y_ticks], fontsize=8, color=theme.muted)
    _style_bar_axes(ax, theme=theme)
    ax.set_xlabel(xlabel, fontsize=10, labelpad=8, color=theme.muted)
    ax.set_ylabel("Probability" if lang == "en" else "Probabilité", fontsize=10, labelpad=8, color=theme.muted)

    # Légende alignée entre les encadrés KPI et le graphe (couleurs strictement cohérentes).
    fig.lines.append(
        Line2D(
            [0.07, 0.095], [0.630, 0.630], transform=fig.transFigure, color=theme.c_top8, linestyle="--", linewidth=2.0
        )
    )
    if lang == "en":
        mean_legend = f"Mean: {mean_p:.1f} pts (σ = {std_p:.1f})"
        range_legend = f"80% likely range ({p10:.0f}-{p90:.0f} pts)"
        tail_legend = "Extreme scenarios (20%)"
    else:
        mean_legend = f"Moyenne : {mean_p:.1f} pts (σ = {std_p:.1f})"
        range_legend = f"Plage probable 80 % ({p10:.0f}-{p90:.0f} pts)"
        tail_legend = "Scénarios extrêmes (20 %)"

    fig.text(0.102, 0.630, mean_legend, fontsize=9, color=theme.txt, va="center")
    fig.patches.append(Rectangle((0.365, 0.623), 0.012, 0.014, transform=fig.transFigure, facecolor=theme.c_play))
    fig.text(0.383, 0.630, range_legend, fontsize=9, color=theme.txt, va="center")
    fig.patches.append(Rectangle((0.685, 0.623), 0.012, 0.014, transform=fig.transFigure, facecolor=theme.c_tail))
    fig.text(0.703, 0.630, tail_legend, fontsize=9, color=theme.txt, va="center")

    return dist, mean_p, std_p, p10, p90


def team_card(
    team: str,
    sim: dict[str, Any],
    table: list[dict[str, Any]],
    path: Path | str,
    n_sims: int | None = None,
    rank_dist: npt.NDArray[np.float64] | None = None,
    qualifications: dict[str, dict[str, float]] | None = None,
    lang: str = "fr",
    theme: ChartTheme | str | None = None,
) -> None:
    """Enregistre la fiche de distribution des places finales (36e à gauche -> 1re à droite)."""
    lang = _normalize_lang(lang)
    active_theme = _resolve_theme(sim, theme)
    if rank_dist is None:
        rank_dist = s.rank_distribution(sim)
    if qualifications is None:
        qualifications = s.qualification_probs(sim, rank_dist=rank_dist)

    teams = sim["teams"]
    n_teams = len(teams)
    team_idx = teams.index(team)
    dist = rank_dist[team_idx]
    q = qualifications[team]
    cur = next(r for r in table if r["team"] == team)
    n_sims = n_sims or int(sim["ranks"].shape[0])

    fig = _new_fig((12, 6.75), theme=active_theme)
    ax = fig.add_axes((0.07, 0.15, 0.88, 0.47), facecolor="none")

    places = np.arange(1, n_teams + 1)
    ax.axvspan(n_teams + 0.5, 24.5, color=active_theme.c_out, alpha=0.16, lw=0, zorder=1)
    ax.axvspan(24.5, 8.5, color=active_theme.c_play, alpha=0.14, lw=0, zorder=1)
    ax.axvspan(8.5, 0.5, color=active_theme.c_top8, alpha=0.16, lw=0, zorder=1)
    ax.axvline(24.5, color=active_theme.c_out, linestyle="--", linewidth=1.1, alpha=0.70, zorder=2)
    ax.axvline(8.5, color=active_theme.c_top8, linestyle="--", linewidth=1.1, alpha=0.70, zorder=2)

    ax.bar(places, 100 * dist, color=[_zone_color(int(p), active_theme) for p in places], width=0.72, zorder=3)
    for p, v in zip(places, dist, strict=True):
        if v >= 0.03:
            ax.text(
                float(p),
                float(100 * v) + 0.6,
                f"{100 * v:.1f}",
                ha="center",
                va="bottom",
                fontsize=7.5,
                color=active_theme.txt,
                zorder=4,
            )

    # Axe inversé : pires classements à gauche (36e), meilleurs à droite (1er).
    ax.set_xlim(n_teams + 0.5, 0.5)
    y_max = max(float(100 * dist.max()) * 1.32, 12.0)
    ax.set_ylim(0, y_max)
    ax.set_xticks([n_teams, 32, 28, 24, 20, 16, 12, 8, 4, 1])

    label_y = y_max * 0.945
    if lang == "en":
        zone_out_txt = f"ELIMINATED (25-{n_teams})"
        zone_play_txt = "PLAY-OFFS (9-24)"
        zone_top8_txt = "TOP 8 (1-8)"
        xlabel = "Final league phase ranking (from 36th to 1st)"
        ylabel = "Probability"
        subtitle = (
            f"Current rank: {_ordinal_en(cur['rank'])}  ·  {cur['pts']} pts  ·  GD {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='en')}"
        )
        boxes = [
            ("ELIMINATION", f"Places 25 to {n_teams}", pct(q["out"], "en"), active_theme.c_out),
            ("KNOCKOUT PLAY-OFFS", f"Places 9 to {min(n_teams, 24)}", pct(q["playoff"], "en"), active_theme.c_play),
            ("DIRECT QUALIFICATION", "Top 8", pct(q["top8"], "en"), active_theme.c_top8),
        ]
    else:
        zone_out_txt = f"ÉLIMINATION (25-{n_teams})"
        zone_play_txt = "BARRAGES (9-24)"
        zone_top8_txt = "TOP 8 (1-8)"
        xlabel = "Place finale au classement de la phase de ligue (de la 36e à la 1re)"
        ylabel = "Probabilité"
        subtitle = (
            f"Classement actuel : {cur['rank']}e  ·  {cur['pts']} pts  ·  diff {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='fr', capitalize=True)}"
        )
        boxes = [
            ("ÉLIMINATION", f"Places 25 à {n_teams}", pct(q["out"], "fr"), active_theme.c_out),
            ("BARRAGES", f"Places 9 à {min(n_teams, 24)}", pct(q["playoff"], "fr"), active_theme.c_play),
            ("QUALIFICATION DIRECTE", "Top 8", pct(q["top8"], "fr"), active_theme.c_top8),
        ]

    ax.text(
        30.5,
        label_y,
        zone_out_txt,
        ha="center",
        va="top",
        fontsize=8.5,
        fontweight="bold",
        color=active_theme.c_out,
        alpha=0.92,
        zorder=4,
    )
    ax.text(
        16.5,
        label_y,
        zone_play_txt,
        ha="center",
        va="top",
        fontsize=8.5,
        fontweight="bold",
        color=active_theme.c_play,
        alpha=0.92,
        zorder=4,
    )
    ax.text(
        4.5,
        label_y,
        zone_top8_txt,
        ha="center",
        va="top",
        fontsize=8.5,
        fontweight="bold",
        color=active_theme.c_top8,
        alpha=0.92,
        zorder=4,
    )

    y_step = 5 if y_max <= 25 else 10
    y_ticks = np.arange(0, y_max + 0.001, y_step)
    ax.set_yticks(y_ticks)
    pct_suffix = " %" if lang == "fr" else "%"
    ax.set_yticklabels([f"{v:.0f}{pct_suffix}" for v in y_ticks], fontsize=8, color=active_theme.muted)
    _style_bar_axes(ax, theme=active_theme)
    ax.set_xlabel(xlabel, fontsize=10, labelpad=8, color=active_theme.muted)
    ax.set_ylabel(ylabel, fontsize=10, labelpad=8, color=active_theme.muted)

    fig.text(0.07, 0.92, team.upper(), fontsize=30, fontweight="bold", color=active_theme.txt, va="center")
    fig.text(0.07, 0.855, subtitle, fontsize=11.5, color=active_theme.muted, va="center")

    # Alignement gauche -> droite sur les 3 zones du graphe (36e à gauche -> 1re à droite) :
    # Élimination (25-36) | Barrages (9-24) | Qualification directe (Top 8).
    _draw_kpi_boxes(fig, boxes, theme=active_theme)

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
    fig.text(0.07, 0.055, summary_line, fontsize=8.8, color=active_theme.muted, va="center")
    _draw_footer(fig, n_sims, lang=lang, theme=active_theme)
    fig.savefig(path, dpi=130, facecolor=active_theme.bg_bottom)
    plt.close(fig)


def team_points_card(
    team: str,
    sim: dict[str, Any],
    table: list[dict[str, Any]],
    path: Path | str,
    n_sims: int | None = None,
    qualifications: dict[str, dict[str, float]] | None = None,
    lang: str = "fr",
    theme: ChartTheme | str | None = None,
) -> None:
    """Enregistre la distribution des points finaux d'une équipe."""
    lang = _normalize_lang(lang)
    active_theme = _resolve_theme(sim, theme)
    if qualifications is None:
        qualifications = s.qualification_probs(sim)

    team_idx = sim["teams"].index(team)
    team_pts = sim["pts"][:, team_idx]
    n_sims = n_sims or int(sim["ranks"].shape[0])
    q = qualifications[team]
    cur = next(r for r in table if r["team"] == team)
    max_possible = cur["pts"] + 3 * sum(1 for h, a in sim["remaining"] if team in (h, a))

    fig = _new_fig((12, 6.75), theme=active_theme)
    xlabel = "Final points at end of league phase" if lang == "en" else "Nombre de points en fin de phase de ligue"
    _, mean_p, std_p, p10, p90 = _draw_points_histogram(fig, team_pts, xlabel, lang=lang, theme=active_theme)

    fig.text(
        0.07,
        0.92,
        f"{team.upper()} — POINTS",
        fontsize=28,
        fontweight="bold",
        color=active_theme.txt,
        va="center",
    )
    if lang == "en":
        subtitle = (
            f"Current rank: {_ordinal_en(cur['rank'])}  ·  {cur['pts']} pts  ·  GD {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='en')}"
        )
        boxes = [
            ("CURRENT POINTS", f"Max: {max_possible} pts", f"{cur['pts']} pts", active_theme.c_neutral),
            ("LIKELY RANGE (80% OF SCENARIOS)", "", f"{p10:.0f} - {p90:.0f} pts", active_theme.c_play),
            ("AVERAGE POINTS", f"SD: {std_p:.1f} pts", f"{mean_p:.1f} pts", active_theme.c_top8),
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
            ("POINTS ACTUELS", f"Max : {max_possible} pts", f"{cur['pts']} pts", active_theme.c_neutral),
            ("PLAGE PROBABLE (80 % DES SCÉNARIOS)", "", f"{p10:.0f} - {p90:.0f} pts", active_theme.c_play),
            ("POINTS MOYENS", f"Écart-type : {std_p:.1f} pts", f"{mean_p:.1f} pts", active_theme.c_top8),
        ]
        summary_line = (
            f"Élimination : {pct(q['out'], 'fr')}   ·   Barrages : {pct(q['playoff'], 'fr')}   ·   "
            f"Top 8 : {pct(q['top8'], 'fr')}"
        )

    fig.text(0.07, 0.855, subtitle, fontsize=11.5, color=active_theme.muted, va="center")
    # Progression gauche -> droite cohérente avec l'axe des points (actuel -> plage -> moyenne).
    _draw_kpi_boxes(fig, boxes, theme=active_theme)

    fig.text(0.07, 0.055, summary_line, fontsize=9, color=active_theme.muted, va="center")
    _draw_footer(fig, n_sims, lang=lang, theme=active_theme)
    fig.savefig(path, dpi=130, facecolor=active_theme.bg_bottom)
    plt.close(fig)


def position_points_card(
    position: int,
    sim: dict[str, Any],
    path: Path | str,
    n_sims: int | None = None,
    pts_by_rank: npt.NDArray[np.int32] | None = None,
    lang: str = "fr",
    theme: ChartTheme | str | None = None,
) -> None:
    """Enregistre la distribution du nombre de points du club classé à la place `position` (1..36)."""
    lang = _normalize_lang(lang)
    active_theme = _resolve_theme(sim, theme)
    if pts_by_rank is None:
        pts_by_rank = s.points_by_position(sim)

    n_teams = len(sim["teams"])
    pos_pts = pts_by_rank[:, position - 1]
    n_sims = n_sims or int(sim["ranks"].shape[0])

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
            zone_label = f"Elimination (25th-{_ordinal_en(n_teams)})"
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
            zone_label = f"Élimination (25e-{n_teams}e)"
        xlabel = f"Nombre de points du club classé {pos_label} en fin de phase de ligue"
        title = f"{pos_title} PLACE — DISTRIBUTION DES POINTS"
        subtitle = f"{zone_label}  ·  {_matchday_date_label(sim, lang='fr', capitalize=True)}"

    fig = _new_fig((12, 6.75), theme=active_theme)
    dist, mean_p, std_p, p10, p90 = _draw_points_histogram(fig, pos_pts, xlabel, lang=lang, theme=active_theme)
    mode_p = int(np.argmax(dist))

    fig.text(0.07, 0.92, title, fontsize=25, fontweight="bold", color=active_theme.txt, va="center")
    fig.text(0.07, 0.855, subtitle, fontsize=12, color=active_theme.muted, va="center")

    if lang == "en":
        boxes = [
            ("AVERAGE POINTS", f"SD: {std_p:.1f} pts", f"{mean_p:.1f} pts", active_theme.c_top8),
            ("LIKELY RANGE (80% OF SCENARIOS)", "", f"{p10:.0f} - {p90:.0f} pts", active_theme.c_play),
            (
                "MOST FREQUENT TOTAL",
                f"Probability: {pct(float(dist[mode_p]), 'en')}",
                f"{mode_p} pts",
                active_theme.c_neutral,
            ),
        ]
    else:
        boxes = [
            ("POINTS MOYENS", f"Écart-type : {std_p:.1f} pts", f"{mean_p:.1f} pts", active_theme.c_top8),
            ("PLAGE PROBABLE (80 % DES SCÉNARIOS)", "", f"{p10:.0f} - {p90:.0f} pts", active_theme.c_play),
            (
                "SCORE LE PLUS FRÉQUENT",
                f"Probabilité : {pct(float(dist[mode_p]), 'fr')}",
                f"{mode_p} pts",
                active_theme.c_neutral,
            ),
        ]
    _draw_kpi_boxes(fig, boxes, theme=active_theme)

    _draw_footer(fig, n_sims, lang=lang, theme=active_theme)
    fig.savefig(path, dpi=130, facecolor=active_theme.bg_bottom)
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


def _team_match_scenario_value(entry: dict[str, Any], outcome: str, metric: str) -> float | None:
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
    team: str,
    sim: dict[str, Any],
    table: list[dict[str, Any]],
    path: Path | str,
    n_sims: int | None = None,
    importance: dict[str, list[dict[str, Any]]] | None = None,
    metric: str = "rank",
    lang: str = "fr",
    theme: ChartTheme | str | None = None,
) -> None:
    """Dessine les 10 matchs les plus influents, avec les trois issues conditionnelles.

    metric='top8' ou 'top24' affiche P(qualification | issue) en pourcentage.
    metric='rank' affiche le rang final moyen conditionnel à chaque issue.
    Le Top 10 est sélectionné globalement, puis réparti en deux tableaux :
    matchs de l'équipe et matchs des autres équipes.
    """
    lang = _normalize_lang(lang)
    active_theme = _resolve_theme(sim, theme)
    if importance is None:
        importance = s.match_importance(sim)
    if metric not in {"rank", "top8", "top24"}:
        raise ValueError(f"Métrique inconnue : {metric}")

    n_sims = n_sims or int(sim["ranks"].shape[0])
    current = next(row for row in table if row["team"] == team)
    impact_key = {"rank": "importance", "top8": "top8_importance", "top24": "top24_importance"}[metric]

    # Sélection du Top 10 global avant séparation en matchs de l'équipe / autres matchs.
    ranked = sorted(
        importance[team],
        key=lambda item: (-item[impact_key], not item["is_own"], item["home"], item["away"]),
    )[:10]
    own_matches = [(rank, item) for rank, item in enumerate(ranked, start=1) if item["is_own"]]
    other_matches = [(rank, item) for rank, item in enumerate(ranked, start=1) if not item["is_own"]]

    wrap_own = len(team) >= 12
    team_upper = team.upper()
    if lang == "en":
        own_headers = (
            (f"{team_upper}\nWIN", "DRAW", f"{team_upper}\nLOSS")
            if wrap_own
            else (f"{team_upper} WIN", "DRAW", f"{team_upper} LOSS")
        )
        other_headers = ("HOME WIN", "DRAW", "AWAY WIN")
        if metric == "top24":
            title = f"{team_upper} — TOP 10 KEY MATCHES (TOP 24)"
            description = f"Probability of {team} finishing in the Top 24 depending on each match result"
            impact_label = "Impact: maximum spread between conditional Top 24 probabilities (percentage points)."
        elif metric == "top8":
            title = f"{team_upper} — TOP 10 KEY MATCHES (TOP 8)"
            description = f"Probability of {team} finishing in the Top 8 depending on each match result"
            impact_label = "Impact: maximum spread between conditional Top 8 probabilities (percentage points)."
        else:
            title = f"{team_upper} — TOP 10 KEY MATCHES (RANKING)"
            description = f"Average final rank of {team} depending on each match result"
            impact_label = "Impact: maximum spread between conditional average final ranks (in places)."
        subtitle = (
            f"Current rank: {_ordinal_en(current['rank'])} ({current['pts']} pts)  ·  "
            f"{_matchday_date_label(sim, lang='en')}  ·  {_format_int(n_sims, 'en')} simulations"
        )
        own_section_title = f"1. {team_upper} MATCHES"
        other_section_title = "2. OTHER TEAMS' MATCHES"
        empty_section_text = "No matches in the Top 10."
        dash_note = "— : outcome observed in fewer than 1% of simulations (insufficient sample)."
        footer_text = f"Monte Carlo: {_format_int(n_sims, 'en')} simulations · Elo model + Poisson distribution"
        formatter = _format_rank_en if metric == "rank" else _format_percent_en
    else:
        own_headers = (
            (f"VICTOIRE\n{team_upper}", "NUL", f"DÉFAITE\n{team_upper}")
            if wrap_own
            else (f"VICTOIRE {team_upper}", "NUL", f"DÉFAITE {team_upper}")
        )
        other_headers = ("VICTOIRE DOMICILE", "NUL", "VICTOIRE EXTÉRIEUR")
        if metric == "top24":
            title = f"{team_upper} — TOP 10 MATCHS CLÉS (TOP 24)"
            description = f"Probabilité de terminer dans le Top 24 de {team} selon le résultat de chaque match"
            impact_label = "Impact : écart maximal entre les probabilités conditionnelles de Top 24 (points de %)."
        elif metric == "top8":
            title = f"{team_upper} — TOP 10 MATCHS CLÉS (TOP 8)"
            description = f"Probabilité de terminer dans le Top 8 de {team} selon le résultat de chaque match"
            impact_label = "Impact : écart maximal entre les probabilités conditionnelles de Top 8 (points de %)."
        else:
            title = f"{team_upper} — TOP 10 MATCHS CLÉS (CLASSEMENT)"
            description = f"Rang final moyen de {team} selon le résultat de chaque match"
            impact_label = "Impact : écart maximal entre les rangs finaux moyens selon les issues (en places)."
        subtitle = (
            f"Classement actuel : {current['rank']}e ({current['pts']} pts)  ·  "
            f"{_matchday_date_label(sim, lang='fr', capitalize=True)}  ·  {_format_int(n_sims, 'fr')} simulations"
        )
        own_section_title = f"1. MATCHS DE {team_upper}"
        other_section_title = "2. MATCHS DES AUTRES ÉQUIPES"
        empty_section_text = "Aucun match dans le Top 10."
        dash_note = "— : issue observée dans moins de 1 % des simulations (effectif insuffisant)."
        footer_text = f"Monte Carlo : {_format_int(n_sims, 'fr')} simulations · Modèle Elo + loi de Poisson"
        formatter = _format_rank_fr if metric == "rank" else _format_percent_fr

    fig = _new_fig((12.5, 8.25), theme=active_theme)
    fig.text(0.055, 0.952, title, fontsize=19.5, fontweight="bold", color=active_theme.txt, va="center")
    fig.text(0.056, 0.908, subtitle, fontsize=9.2, color=active_theme.muted, va="center")
    fig.text(0.056, 0.866, description, fontsize=10.2, color=active_theme.txt, va="center")

    x_match, x_first, x_draw, x_third, x_impact = 0.072, 0.630, 0.738, 0.846, 0.922
    row_h = 0.0415
    row_box_h = 0.032

    def draw_section(
        y_title: float,
        section_title: str,
        headers: tuple[str, str, str],
        rows: list[tuple[int, dict[str, Any]]],
        own: bool,
    ) -> float:
        fig.text(0.062, y_title, section_title, fontsize=11.0, fontweight="bold", color=active_theme.txt, va="center")
        y_header = y_title - 0.040
        header_font = 6.4 if metric == "rank" else 7.0
        impact_header = "IMPACT"
        for x, label, color in (
            (x_match, "MATCH", active_theme.muted),
            (x_first, headers[0], active_theme.c_top8),
            (x_draw, headers[1], active_theme.c_play),
            (x_third, headers[2], active_theme.c_out),
            (x_impact, impact_header, active_theme.muted),
        ):
            fig.text(
                x,
                y_header,
                label,
                fontsize=header_font,
                fontweight="bold",
                color=color,
                ha="left" if x == x_match else "center",
                va="center",
                linespacing=1.12,
            )

        y = y_header - 0.035
        if not rows:
            fig.text(x_match, y, empty_section_text, fontsize=8.0, color=active_theme.muted, va="center")
            return y - 0.045

        for row_index, (global_rank, original_entry) in enumerate(rows):
            entry = dict(original_entry)
            entry["_team"] = team
            rect_y = y - row_box_h / 2
            fig.patches.append(
                Rectangle(
                    (0.052, rect_y),
                    0.896,
                    row_box_h,
                    transform=fig.transFigure,
                    facecolor=("#ffffff12" if row_index % 2 == 0 else "#ffffff09"),
                    edgecolor="#ffffff18",
                    linewidth=0.45,
                )
            )
            fig.text(
                x_match,
                y,
                f"{global_rank:02d}   {entry['home']} – {entry['away']}",
                fontsize=7.9,
                color=active_theme.txt,
                va="center",
            )

            outcome_keys = ("team_win", "draw", "team_loss") if own else ("home_win", "draw", "away_win")
            values = [_team_match_scenario_value(entry, key, metric) for key in outcome_keys]
            colors = (active_theme.c_top8, active_theme.c_play, active_theme.c_out)
            for x, value, color in zip((x_first, x_draw, x_third), values, colors, strict=True):
                fig.text(x, y, formatter(value), fontsize=8.1, fontweight="bold", color=color, ha="center", va="center")

            raw_impact = float(entry[impact_key])
            impact_value = raw_impact if metric == "rank" else 100.0 * raw_impact
            impact_text = f"+{impact_value:.1f}" if lang == "en" else f"+{impact_value:.1f}".replace(".", ",")
            fig.text(
                x_impact,
                y,
                impact_text,
                fontsize=7.9,
                fontweight="bold",
                color=active_theme.txt,
                ha="center",
                va="center",
            )
            y -= row_h
        return y - 0.045

    y = draw_section(0.810, own_section_title, own_headers, own_matches, own=True)
    draw_section(y, other_section_title, other_headers, other_matches, own=False)

    fig.text(0.056, 0.073, impact_label, fontsize=7.1, color=active_theme.muted, va="center")
    fig.text(0.056, 0.047, dash_note, fontsize=7.0, color=active_theme.muted, va="center")
    fig.text(0.056, 0.022, footer_text, fontsize=7.0, color=active_theme.muted, va="center")
    if active_theme.brand_tag:
        fig.text(
            0.948,
            0.022,
            active_theme.brand_tag,
            fontsize=7.5,
            fontweight="bold",
            color=active_theme.accent or active_theme.c_play,
            ha="right",
            va="center",
        )
    fig.savefig(path, dpi=150, facecolor=active_theme.bg_bottom)
    plt.close(fig)


def _overview_team_order(
    table: list[dict[str, Any]],
    qualifications: dict[str, dict[str, float]],
) -> list[str]:
    """Retourne les 36 équipes triées par ordre croissant de leur classement actuel (1er -> 36e)."""
    cur = {r["team"]: r for r in table}
    return sorted(
        cur.keys(),
        key=lambda t: (cur[t]["rank"], -qualifications[t]["top8"], -qualifications[t]["exp_pts"]),
    )


def _projected_ranks(sim: dict[str, Any], qualifications: dict[str, dict[str, float]]) -> dict[str, int]:
    """Calcule le rang final projeté (1..36) de chaque équipe selon ses points finaux moyens décroissants."""
    teams: list[str] = sim["teams"]
    mean_gd = {t: float(np.mean(sim["gd"][:, i])) for i, t in enumerate(teams)}
    ranked = sorted(
        teams,
        key=lambda t: (
            -qualifications[t]["exp_pts"],
            -mean_gd[t],
            -qualifications[t]["top8"],
            -qualifications[t]["top24"],
        ),
    )
    return {team: rank for rank, team in enumerate(ranked, start=1)}


def overview(
    sim: dict[str, Any],
    table: list[dict[str, Any]],
    path: Path | str,
    qualifications: dict[str, dict[str, float]] | None = None,
    lang: str = "fr",
    theme: ChartTheme | str | None = None,
) -> None:
    """Vue d'ensemble : les 36 équipes triées par ordre de leur classement actuel."""
    lang = _normalize_lang(lang)
    active_theme = _resolve_theme(sim, theme)
    q = qualifications if qualifications is not None else s.qualification_probs(sim)
    cur = {r["team"]: r for r in table}
    order = _overview_team_order(table, q)
    proj_rank = _projected_ranks(sim, q)
    n_teams = len(order)

    fig = _new_fig((13.6, 13), theme=active_theme, compact_waves=True)
    ax = fig.add_axes((0.18, 0.05, 0.57, 0.84), facecolor="none")
    y = np.arange(n_teams)[::-1]
    for yi, t in zip(y, order, strict=True):
        a, b, c = q[t]["top8"], q[t]["playoff"], q[t]["out"]
        ax.barh(yi, a, color=active_theme.c_top8, height=0.72)
        ax.barh(yi, b, left=a, color=active_theme.c_play, height=0.72)
        ax.barh(yi, c, left=a + b, color=active_theme.c_out, height=0.72)
        if a >= 0.08:
            ax.text(
                a / 2, yi, pct(a, lang), ha="center", va="center", fontsize=8, color=active_theme.ink, fontweight="bold"
            )
        if b >= 0.09:
            ax.text(
                a + b / 2,
                yi,
                pct(b, lang),
                ha="center",
                va="center",
                fontsize=8,
                color=active_theme.ink,
                fontweight="bold",
            )
        if c >= 0.08:
            ax.text(
                a + b + c / 2,
                yi,
                pct(c, lang),
                ha="center",
                va="center",
                fontsize=8,
                color=active_theme.txt,
                fontweight="bold",
            )
        ax.text(-0.015, yi, t, ha="right", va="center", fontsize=11, color=active_theme.txt)
        rank_label = _ordinal_en(cur[t]["rank"]) if lang == "en" else f"{cur[t]['rank']}e"
        ax.text(
            1.018,
            yi,
            f"{rank_label} · {cur[t]['pts']} pts",
            ha="left",
            va="center",
            fontsize=10,
            color=active_theme.muted,
        )
        proj_label = _ordinal_en(proj_rank[t]) if lang == "en" else f"{proj_rank[t]}e"
        ax.text(
            1.21,
            yi,
            f"{proj_label} · {q[t]['exp_pts']:.1f} pts",
            ha="left",
            va="center",
            fontsize=10,
            color=active_theme.txt,
        )
    ax.set_xlim(0, 1)
    ax.set_ylim(-0.7, n_teams - 0.3)
    ax.axis("off")

    if lang == "en":
        title = f"{active_theme.title_en} — SIMULATION"
        subtitle = f"Qualification probabilities · {_matchday_date_label(sim, lang='en')}"
        legend_items = [
            ("Direct Round of 16 (Top 8)", active_theme.c_top8),
            ("Play-offs (9th-24th)", active_theme.c_play),
            (f"Eliminated (25th-{_ordinal_en(n_teams)})", active_theme.c_out),
        ]
        right_header = "Current standings"
        proj_header = "Projected standings"
        footer = "Monte Carlo simulation: fixed Elo during simulation + Poisson distribution."
    else:
        title = f"{active_theme.title_fr} — SIMULATION"
        subtitle = f"Probabilités de qualification {_matchday_date_label(sim, lang='fr')}"
        legend_items = [
            ("8es de finale directs (top 8)", active_theme.c_top8),
            ("Barrages (9e-24e)", active_theme.c_play),
            (f"Éliminé (25e-{n_teams}e)", active_theme.c_out),
        ]
        right_header = "Classement actuel"
        proj_header = "Classement estimé"
        footer = "Simulation Monte Carlo : Elo fixe durant la simulation + loi de Poisson."

    if active_theme.accent:
        fig.patches.append(
            Rectangle(
                (0.030, 0.914),
                0.0055,
                0.054,
                transform=fig.transFigure,
                facecolor=active_theme.accent,
                edgecolor="none",
                zorder=2,
            )
        )
    fig.text(0.045, 0.955, title, fontsize=24, fontweight="bold", color=active_theme.txt, va="center")
    fig.text(0.045, 0.925, subtitle, fontsize=13, color=active_theme.muted, va="center")
    for k, (lab, col) in enumerate(legend_items):
        x = 0.18 + k * 0.195
        fig.patches.append(Rectangle((x, 0.893), 0.011, 0.011, transform=fig.transFigure, facecolor=col))
        fig.text(x + 0.016, 0.8985, lab, fontsize=10, color=active_theme.txt, va="center")
    fig.text(0.760, 0.905, right_header, fontsize=9, color=active_theme.muted, ha="left")
    fig.text(0.870, 0.905, proj_header, fontsize=9, color=active_theme.txt, ha="left")
    fig.text(0.045, 0.02, footer, fontsize=9, color=active_theme.muted)
    if active_theme.brand_tag:
        fig.text(
            0.955,
            0.02,
            active_theme.brand_tag,
            fontsize=8.5,
            fontweight="bold",
            color=active_theme.accent or active_theme.c_play,
            ha="right",
        )
    fig.savefig(path, dpi=110, facecolor=active_theme.bg_bottom)
    plt.close(fig)


def _draw_qualification_by_points_bars(
    fig: Figure,
    by_pts: dict[str, npt.NDArray[np.float64]],
    x_points: npt.NDArray[np.intp],
    xlabel: str,
    lang: str = "fr",
    theme: ChartTheme = LDC_THEME,
) -> None:
    """Trace le graphe empilé à 100 % (Éliminé / Barrages / Top 8) selon le total de points.

    Helper partagé (DRY) par `points_thresholds_card` et `team_points_thresholds_card`.
    """
    lang = _normalize_lang(lang)
    p_top8 = 100.0 * by_pts["top8"][x_points]
    p_play = 100.0 * by_pts["playoff"][x_points]
    p_out = 100.0 * by_pts["out"][x_points]

    ax = fig.add_axes((0.07, 0.14, 0.88, 0.45), facecolor="none")
    bar_w = 0.76
    ax.bar(
        x_points,
        p_top8,
        width=bar_w,
        color=theme.c_top8,
        edgecolor=theme.bg_bottom,
        linewidth=0.8,
        zorder=3,
    )
    ax.bar(
        x_points,
        p_play,
        bottom=p_top8,
        width=bar_w,
        color=theme.c_play,
        edgecolor=theme.bg_bottom,
        linewidth=0.8,
        zorder=3,
    )
    ax.bar(
        x_points,
        p_out,
        bottom=p_top8 + p_play,
        width=bar_w,
        color=theme.c_out,
        edgecolor=theme.bg_bottom,
        linewidth=0.8,
        zorder=3,
    )

    for xi, a, b, c in zip(x_points, p_top8, p_play, p_out, strict=True):
        for val, bottom, text_col in ((a, 0.0, theme.ink), (b, a, theme.ink), (c, a + b, theme.txt)):
            if 4.0 <= val <= 98.5:
                fs = 7.5 if val < 6.5 else 8.5
                ax.text(
                    xi,
                    bottom + val / 2.0,
                    f"{val:.1f}",
                    ha="center",
                    va="center",
                    fontsize=fs,
                    fontweight="bold",
                    color=text_col,
                    zorder=4,
                )

    ax.set_xlim(int(x_points[0]) - 0.65, int(x_points[-1]) + 0.65)
    ax.set_ylim(0, 100)
    ax.set_xticks(x_points)
    y_ticks = np.arange(0, 101, 20)
    ax.set_yticks(y_ticks)
    pct_suffix = " %" if lang == "fr" else "%"
    ax.set_yticklabels([f"{v:.0f}{pct_suffix}" for v in y_ticks], fontsize=8.5, color=theme.muted)
    _style_bar_axes(ax, theme=theme)
    ax.set_xlabel(xlabel, fontsize=10, labelpad=8, color=theme.muted)
    ax.set_ylabel("Probability (%)" if lang == "en" else "Probabilité (%)", fontsize=10, labelpad=8, color=theme.muted)

    legend_items = (
        [
            ("Eliminated (25th-36th)", theme.c_out),
            ("Play-offs (9th-24th)", theme.c_play),
            ("Direct qualification (Top 8)", theme.c_top8),
        ]
        if lang == "en"
        else [
            ("Éliminé (25e-36e)", theme.c_out),
            ("Barrages (9e-24e)", theme.c_play),
            ("Qualification directe (Top 8)", theme.c_top8),
        ]
    )
    for k, (label, col) in enumerate(legend_items):
        lx = 0.07 + k * 0.28
        fig.patches.append(Rectangle((lx, 0.622), 0.012, 0.014, transform=fig.transFigure, facecolor=col))
        fig.text(lx + 0.018, 0.629, label, fontsize=9.5, color=theme.txt, va="center")


def points_thresholds_card(
    sim: dict[str, Any],
    path: Path | str,
    n_sims: int | None = None,
    pts_by_rank: npt.NDArray[np.int32] | None = None,
    lang: str = "fr",
    theme: ChartTheme | str | None = None,
) -> None:
    """Graphe global empilé à 100 % : issue finale (Top 8 / Barrages / Éliminé) selon le total de points."""
    lang = _normalize_lang(lang)
    active_theme = _resolve_theme(sim, theme)
    n_sims = n_sims or int(sim["ranks"].shape[0])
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
    x = np.arange(p_min, p_max + 1, dtype=np.intp)

    fig = _new_fig((12, 6.75), theme=active_theme)
    xlabel = "Final points at end of league phase" if lang == "en" else "Nombre de points en fin de phase de ligue"
    _draw_qualification_by_points_bars(fig, by_pts, x, xlabel, lang=lang, theme=active_theme)

    c_24, c_16, c_8 = active_theme.threshold_kpi_colors
    if lang == "en":
        title = "QUALIFICATION THRESHOLDS — PROBABILITY BY POINTS"
        subtitle = f"Final outcome by points total  ·  {_matchday_date_label(sim, lang='en')}"
        kpi_specs = (
            (24, "TOP 24 THRESHOLD (24TH PLACE)", c_24),
            (16, "TOP 16 THRESHOLD (16TH PLACE)", c_16),
            (8, "TOP 8 THRESHOLD (8TH PLACE)", c_8),
        )
    else:
        title = "SEUILS DE QUALIFICATION — PROBABILITÉ PAR POINTS"
        subtitle = f"Issue finale selon le nombre de points  ·  {_matchday_date_label(sim, lang='fr', capitalize=True)}"
        kpi_specs = (
            (24, "SEUIL TOP 24 (24E PLACE)", c_24),
            (16, "SEUIL TOP 16 (16E PLACE)", c_16),
            (8, "SEUIL TOP 8 (8E PLACE)", c_8),
        )

    fig.text(0.07, 0.92, title, fontsize=24, fontweight="bold", color=active_theme.txt, va="center")
    fig.text(0.07, 0.855, subtitle, fontsize=12, color=active_theme.muted, va="center")

    # Alignement gauche -> droite sur les paliers croissants de l'axe des abscisses :
    # couleurs distinctes de la légende des 3 zones d'issue finale (Éliminé / Barrages / Top 8).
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
    _draw_kpi_boxes(fig, kpis, theme=active_theme)

    _draw_footer(fig, n_sims, lang=lang, theme=active_theme)
    fig.savefig(path, dpi=130, facecolor=active_theme.bg_bottom)
    plt.close(fig)


def team_points_thresholds_card(
    team: str,
    sim: dict[str, Any],
    table: list[dict[str, Any]],
    path: Path | str,
    n_sims: int | None = None,
    qualifications: dict[str, dict[str, float]] | None = None,
    lang: str = "fr",
    theme: ChartTheme | str | None = None,
) -> None:
    """Graphe empilé à 100 % propre à une équipe : issue finale selon son total de points."""
    lang = _normalize_lang(lang)
    active_theme = _resolve_theme(sim, theme)
    if qualifications is None:
        qualifications = s.qualification_probs(sim)

    n_sims = n_sims or int(sim["ranks"].shape[0])
    cur = next(r for r in table if r["team"] == team)
    max_possible = cur["pts"] + 3 * sum(1 for h, a in sim["remaining"] if team in (h, a))
    by_pts = s.team_qualification_by_points(sim, team)

    # Évite d'afficher des barres bruitées sur des totaux de points quasi impossibles (< 0.03 %).
    min_occ = max(15, int(0.0003 * n_sims)) if n_sims >= 1000 else 1
    valid_idx = np.where(by_pts["total"] >= min_occ)[0]
    if len(valid_idx) == 0:
        valid_idx = np.where(by_pts["total"] > 0)[0]
    if len(valid_idx) == 0:
        valid_idx = np.array([cur["pts"]], dtype=np.intp)

    # Garde uniquement les totaux de points effectivement atteignables (au moins 1 occurrence valide).
    x = valid_idx.astype(np.intp)
    p_top24_vec = by_pts["top8"] + by_pts["playoff"]

    def _threshold_kpi(probs_vec: npt.NDArray[np.float64], title: str, col: str) -> tuple[str, str, str, str]:
        if cur["pts"] in x and probs_vec[cur["pts"]] >= 0.995:
            if lang == "en":
                return (title, f"With {cur['pts']} pts: {pct(float(probs_vec[cur['pts']]), 'en')}", "Clinched", col)
            return (title, f"Avec {cur['pts']} pts : {pct(float(probs_vec[cur['pts']]), 'fr')}", "Déjà acquis", col)
        hitting = [int(p) for p in x if probs_vec[p] >= 0.5]
        if hitting:
            p_req = hitting[0]
            if lang == "en":
                return (title, f"Odds at {p_req} pts: {pct(float(probs_vec[p_req]), 'en')}", f"≥ {p_req} pts", col)
            return (title, f"Chances à {p_req} pts : {pct(float(probs_vec[p_req]), 'fr')}", f"≥ {p_req} pts", col)
        best_p = int(x[np.argmax(probs_vec[x])])
        if probs_vec[best_p] < 0.001:
            if lang == "en":
                return (title, f"Max reachable: {max_possible} pts", "Out of reach", col)
            return (title, f"Max atteignable : {max_possible} pts", "Hors portée", col)
        if lang == "en":
            return (title, f"Max at {best_p} pts: {pct(float(probs_vec[best_p]), 'en')}", f"> {best_p} pts", col)
        return (title, f"Max à {best_p} pts : {pct(float(probs_vec[best_p]), 'fr')}", f"> {best_p} pts", col)

    fig = _new_fig((12, 6.75), theme=active_theme)
    xlabel = (
        f"Final points for {team} (reachable totals)"
        if lang == "en"
        else f"Nombre de points final de {team} (totaux atteignables)"
    )
    _draw_qualification_by_points_bars(fig, by_pts, x, xlabel, lang=lang, theme=active_theme)

    c_cur, c_top24, c_top8 = active_theme.threshold_kpi_colors
    if lang == "en":
        title = f"{team.upper()} — POINTS THRESHOLDS"
        subtitle = (
            f"Current rank: {_ordinal_en(cur['rank'])}  ·  {cur['pts']} pts  ·  GD {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='en')}"
        )
        kpis = [
            ("CURRENT POINTS", f"GD {cur['gd']:+d} · Max: {max_possible} pts", f"{cur['pts']} pts", c_cur),
            _threshold_kpi(p_top24_vec, "TOP 24 THRESHOLD (≥ 50%)", c_top24),
            _threshold_kpi(by_pts["top8"], "TOP 8 THRESHOLD (≥ 50%)", c_top8),
        ]
    else:
        title = f"{team.upper()} — SEUILS DE POINTS"
        subtitle = (
            f"Classement actuel : {cur['rank']}e  ·  {cur['pts']} pts  ·  diff {cur['gd']:+d}  ·  "
            f"{_matchday_date_label(sim, lang='fr', capitalize=True)}"
        )
        kpis = [
            ("POINTS ACTUELS", f"Diff. {cur['gd']:+d} · Max : {max_possible} pts", f"{cur['pts']} pts", c_cur),
            _threshold_kpi(p_top24_vec, "SEUIL TOP 24 (≥ 50 %)", c_top24),
            _threshold_kpi(by_pts["top8"], "SEUIL TOP 8 (≥ 50 %)", c_top8),
        ]

    fig.text(0.07, 0.92, title, fontsize=26, fontweight="bold", color=active_theme.txt, va="center")
    fig.text(0.07, 0.855, subtitle, fontsize=11.5, color=active_theme.muted, va="center")
    _draw_kpi_boxes(fig, kpis, theme=active_theme)

    team_pts = sim["pts"][:, sim["teams"].index(team)]
    q = qualifications[team]
    summary_line = (
        f"Expected average points: {q['exp_pts']:.1f} (SD: {float(np.std(team_pts)):.1f})  ·  "
        f"Top 24: {pct(q['top24'], 'en')}  ·  Top 8: {pct(q['top8'], 'en')}"
        if lang == "en"
        else f"Points moyens attendus : {q['exp_pts']:.1f} (écart-type : {float(np.std(team_pts)):.1f})  ·  "
        f"Top 24 : {pct(q['top24'], 'fr')}  ·  Top 8 : {pct(q['top8'], 'fr')}"
    )
    fig.text(0.07, 0.055, summary_line, fontsize=8.8, color=active_theme.muted, va="center")
    _draw_footer(fig, n_sims, lang=lang, theme=active_theme)
    fig.savefig(path, dpi=130, facecolor=active_theme.bg_bottom)
    plt.close(fig)


def objectives_card(
    sim: dict[str, Any],
    objectives: dict[str, int],
    path: Path | str,
    lang: str = "fr",
    theme: ChartTheme | str | None = None,
) -> None:
    """Carte 'scénario' : probabilité de chaque objectif individuel et de tous ensemble."""
    lang = _normalize_lang(lang)
    active_theme = _resolve_theme(sim, theme)
    labels: list[str] = []
    vals: list[float] = []
    for team, rank in objectives.items():
        labels.append(f"{team} in top {rank}" if lang == "en" else f"{team} dans le top {rank}")
        vals.append(s.prob_objectives(sim, {team: rank}))
    joint = s.prob_objectives(sim, objectives)

    fig = _new_fig((12, 6.75), theme=active_theme)
    ax = fig.add_axes((0.30, 0.14, 0.60, 0.48), facecolor="none")
    all_labels = [*labels, "All at once" if lang == "en" else "Tous à la fois"]
    all_vals = [*vals, joint]
    y = np.arange(len(all_labels))[::-1]
    cols = [active_theme.c_top8] * len(vals) + [active_theme.c_play]
    ax.barh(y, all_vals, color=cols, height=0.55)
    for yi, v in zip(y, all_vals, strict=True):
        ax.text(v + 0.015, yi, pct(v, lang), va="center", fontsize=20, fontweight="bold", color=active_theme.txt)
    ax.set_xlim(0, 1.15)
    ax.set_yticks(y)
    ax.set_yticklabels(all_labels, fontsize=13, color=active_theme.txt)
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
        fr_label = _matchday_date_label(sim, lang="fr", capitalize=True)
        subtitle = f"Probabilité de chaque objectif en fin de phase de ligue  ·  {fr_label}"
        footer = (
            "Simulation Monte Carlo, modèle Elo + loi de Poisson. 'Tous à la fois' "
            "tient compte du fait que les résultats des équipes s'influencent."
        )

    fig.text(0.07, 0.90, title, fontsize=30, fontweight="bold", color=active_theme.txt, va="center")
    fig.text(0.07, 0.835, subtitle, fontsize=11.5, color=active_theme.muted, va="center")
    fig.text(0.07, 0.04, footer, fontsize=9, color=active_theme.muted)
    if active_theme.brand_tag:
        fig.text(
            0.95,
            0.04,
            active_theme.brand_tag,
            fontsize=8.2,
            fontweight="bold",
            color=active_theme.accent or active_theme.c_play,
            ha="right",
        )
    fig.savefig(path, dpi=130, facecolor=active_theme.bg_bottom)
    plt.close(fig)
