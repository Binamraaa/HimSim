"""Plotly figures shared by the apps.

Colour roles (fixed, so a scenario keeps its colour across every chart):
    categorical  CATEGORICAL, in fixed slot order; assign slots per entity, never by rank
    magnitude    ICE_RAMP (one blue hue, light -> dark) for ice thickness
    polarity     DH_DIVERGING (red = thinning, grey = no change, blue = thickening)
    terrain      TERRAIN_GREYS, kept neutral so the ice is the focus (maps and flat charts)
    3D views     TERRAIN_SHADED (sunlit rock, snow above the snowline) and GLACIER_ICE (white snow to deep blue
                 ice by thickness), so the 3D glacier reads like a landscape rather than a chart (Streamlit lab)

The website's 3D view is drawn in the browser with three.js (web/static/glacier3d.js); ``glacier_scene`` gives it the
numbers (heights, ice thickness per year, volume, snowline) as plain JSON, with no Plotly involved.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from himsim.grid import Grid

CATEGORICAL = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948")
ICE_RAMP = [[0.0, "#cde2fb"], [0.25, "#86b6ef"], [0.5, "#3987e5"], [0.75, "#1c5cab"], [1.0, "#0d366b"]]
DH_DIVERGING = [[0.0, "#b3261e"], [0.25, "#e34948"], [0.5, "#d9d8d4"], [0.75, "#3987e5"], [1.0, "#104281"]]
TERRAIN_GREYS = [[0.0, "#4a4945"], [0.5, "#8f8d86"], [1.0, "#e6e5e0"]]
# One scalar per cell: 0-0.5 = bare rock from deep shadow to full sun, 0.5-1 = snow-covered rock, same order.
TERRAIN_SHADED = [[0.0, "#231f1b"], [0.18, "#4e4339"], [0.36, "#86735f"], [0.499, "#b8a68f"],
                  [0.5, "#7d8ba3"], [0.7, "#c3ccdb"], [0.88, "#eef2f7"], [1.0, "#ffffff"]]
GLACIER_ICE = [[0.0, "#f6fbff"], [0.12, "#dcefff"], [0.35, "#a6d4f2"], [0.65, "#5aa9dc"], [1.0, "#1d68ab"]]
SUN_AZIMUTH, SUN_ALTITUDE = 135.0, 35.0  # degrees: morning sun from the south-east, as on a Himalayan photo
INK = "#52514e"  # neutral line for the modelled past and reference lines (not a categorical slot)
GRID = "rgba(128,128,128,0.2)"

_LAYOUT = dict(margin=dict(l=10, r=10, t=50, b=10), font=dict(size=13),
               paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")


# Camera positions for the 3D buttons: looking up the valley, straight down like a map, and from the side.
CAMERAS = {
    "Valley": dict(eye=dict(x=-1.25, y=-1.45, z=0.85), up=dict(x=0, y=0, z=1)),
    "Above": dict(eye=dict(x=0.0, y=-0.01, z=2.3), up=dict(x=0, y=1, z=0)),
    "Side": dict(eye=dict(x=2.0, y=0.1, z=0.45), up=dict(x=0, y=0, z=1)),
}


def hillshade(z: np.ndarray, dx: float, azimuth: float = SUN_AZIMUTH, altitude: float = SUN_ALTITUDE,
              north_up: bool = True) -> np.ndarray:
    """How brightly the sun lights each cell, 0 (in shadow) to 1 (facing the sun). Rows run north to south."""
    zf = np.where(np.isfinite(z), z, np.nanmean(z))
    dz_drow, dz_dcol = np.gradient(zf, dx)
    dz_dy = -dz_drow if north_up else dz_drow  # row index grows southward
    az, alt = np.radians(azimuth), np.radians(altitude)
    # unit vector toward the sun (x east, y north, z up) dotted with the surface normal (-dz/dx, -dz/dy, 1)
    sx, sy, sz = np.sin(az) * np.cos(alt), np.cos(az) * np.cos(alt), np.sin(alt)
    shade = (-dz_dcol * sx - dz_dy * sy + sz) / np.sqrt(1.0 + dz_dcol**2 + dz_dy**2)
    return np.clip(shade, 0.0, 1.0)


def _terrain_colour(z: np.ndarray, dx: float, snowline: float | None, north_up: bool) -> np.ndarray:
    """Scalar for TERRAIN_SHADED: sunlight, plus 0.5 where snow lies (above ``snowline``, slopes under 40°)."""
    shade = hillshade(z, dx, north_up=north_up)
    if snowline is None:
        return 0.5 * shade
    dz_drow, dz_dcol = np.gradient(np.where(np.isfinite(z), z, np.nanmean(z)), dx)
    slope = np.degrees(np.arctan(np.hypot(dz_drow, dz_dcol)))
    snowy = (z >= snowline) & (slope < 40.0)
    return np.round(np.where(snowy, 0.5 + 0.5 * shade, 0.5 * shade), 3)


def glacier_animation(grid: Grid, bed: np.ndarray, frames: Sequence[tuple[str, np.ndarray]], focus: np.ndarray,
                      title: str = "", h_max: float | None = None, vertical_exaggeration: float = 1.5,
                      min_ice: float = 1.0, pad_cells: int = 16, frame_ms: int = 400,
                      snowline: float | None = None) -> go.Figure:
    """3D glacier with a Play button and a time slider. ``frames`` = [(label, thickness), ...].

    The view is cropped to ``focus`` (e.g. the glacier outline) plus any cell that holds ice in
    some frame, with a margin of surrounding mountains. Only the ice surface changes between frames,
    so playback stays smooth in the browser.

    Looks: the rock is shaded by a low morning sun, with snow on gentle slopes above ``snowline``
    (default: the median height of the first frame's ice, roughly where the glacier's snowline sits).
    The ice runs from white (thin, snowy edges) to deep blue (thick ice) and carries 50 m contour lines.

    Interactive: drag to orbit, scroll to zoom, three camera buttons (valley, above, side), and a hover readout of
    the ice surface, the thickness and how much it changed since the first frame. Each frame's title gives the
    glacier's ice volume.
    """
    focus = focus | np.any([h >= min_ice for _, h in frames], axis=0)
    rows, cols = np.nonzero(focus)
    r0, r1 = max(rows.min() - pad_cells, 0), min(rows.max() + pad_cells + 1, grid.ny)
    c0, c1 = max(cols.min() - pad_cells, 0), min(cols.max() + pad_cells + 1, grid.nx)
    # distances (km) from the south-west corner of the view: easier to read than map coordinates
    x = (grid.x[c0:c1] - grid.x[c0:c1].min()) / 1000.0
    y = (grid.y[r0:r1] - grid.y[r0:r1].min()) / 1000.0
    north_up = bool(grid.y[0] > grid.y[-1]) if len(grid.y) > 1 else True
    b = bed[r0:r1, c0:c1]
    h_max = h_max or max(max(float(h.max()) for _, h in frames), 1.0)
    h0 = frames[0][1][r0:r1, c0:c1]
    if snowline is None and (h0 >= min_ice).any():
        snowline = float(np.median((b + h0)[h0 >= min_ice]))

    def ice(h):
        h = h[r0:r1, c0:c1]
        on = h >= min_ice
        return np.round(np.where(on, b + h, np.nan), 1), np.round(np.where(on, h, np.nan), 1)

    def change(h):  # m of ice gained (+) or lost (-) since the first frame, where there is ice now
        hc = h[r0:r1, c0:c1]
        return np.round(np.where(hc >= min_ice, hc - h0, np.nan), 1)

    def label_of(label, h):
        million_m3 = float(h[h >= min_ice].sum()) * grid.dx * grid.dx / 1e6
        return f"{title}{label} · {million_m3:,.0f} million m³ of ice" if title else label

    z_first, c_first = ice(frames[0][1])
    z_low = float(b.min())
    z_top = max(float(np.nanmax(b + h[r0:r1, c0:c1])) for _, h in frames)
    span = max(len(x), len(y)) * grid.dx
    # Plotly's light sits in the scene's unit box; put it to the south-east and high, like the hillshade sun
    sun = dict(x=1.0e5 * np.sin(np.radians(SUN_AZIMUTH)), y=1.0e5 * np.cos(np.radians(SUN_AZIMUTH)), z=8.0e4)
    fig = go.Figure([
        go.Surface(x=x, y=y, z=b, surfacecolor=_terrain_colour(b, grid.dx, snowline, north_up), cmin=0.0, cmax=1.0,
                   colorscale=TERRAIN_SHADED, showscale=False, name="Rock",
                   hovertemplate="Rock %{z:.0f} m<extra></extra>",
                   contours=dict(z=dict(show=True, start=np.ceil(z_low / 100) * 100, end=z_top, size=100,
                                        color="rgba(30,25,20,0.18)", width=1)),
                   lighting=dict(ambient=0.55, diffuse=0.75, specular=0.05, roughness=0.95, fresnel=0.05),
                   lightposition=sun),
        go.Surface(x=x, y=y, z=z_first, surfacecolor=c_first, customdata=change(frames[0][1]), colorscale=GLACIER_ICE,
                   cmin=0, cmax=h_max, name="Ice", colorbar=dict(title="Ice thickness (m)", len=0.6, thickness=14),
                   hovertemplate=("Ice surface %{z:,.0f} m<br>Ice %{surfacecolor:.0f} m thick<br>"
                                  f"%{{customdata:+.0f}} m since {frames[0][0]}<extra></extra>"),
                   contours=dict(z=dict(show=True, start=np.ceil(z_low / 50) * 50, end=z_top, size=50,
                                        color="rgba(255,255,255,0.55)", width=1)),
                   lighting=dict(ambient=0.6, diffuse=0.7, specular=0.45, roughness=0.35, fresnel=0.25),
                   lightposition=sun),
    ])
    frame_list = []
    for label, h in frames:
        z, c = ice(h)
        frame_list.append(go.Frame(name=label, traces=[1], data=[go.Surface(z=z, surfacecolor=c, customdata=change(h))],
                                   layout=dict(title=dict(text=label_of(label, h)))))
    fig.frames = frame_list

    still = dict(mode="immediate", frame=dict(duration=0, redraw=True), transition=dict(duration=0))
    play = dict(mode="immediate", fromcurrent=True, transition=dict(duration=0), frame=dict(duration=frame_ms, redraw=True))
    hidden = dict(visible=False, showbackground=False, showgrid=False, zeroline=False)
    fig.update_layout(
        title=label_of(*frames[0]), height=600, **_LAYOUT,
        scene=dict(
            xaxis=dict(title="Distance east (km)", **hidden), yaxis=dict(title="Distance north (km)", **hidden),
            zaxis=dict(title="Height (m)", range=[z_low, z_top], **hidden), aspectmode="manual",
            aspectratio=dict(x=len(x) * grid.dx / span, y=len(y) * grid.dx / span,
                             z=vertical_exaggeration * (z_top - z_low) / span),
            camera=CAMERAS["Valley"],
        ),
        uirevision="glacier3d",
        updatemenus=[dict(type="buttons", direction="left", x=0.0, y=0.02, xanchor="left", yanchor="top",
                          pad=dict(r=8, t=8), showactive=False, buttons=[
                              dict(label="\u25b6 Play", method="animate", args=[None, play]),
                              dict(label="Pause", method="animate", args=[[None], still]),
                          ]),
                     dict(name="camera", type="buttons", direction="left", x=1.0, y=1.0, xanchor="right", yanchor="top",
                          pad=dict(r=4, t=4), showactive=True, active=0, bgcolor="rgba(255,255,255,0.85)",
                          buttons=[dict(label=k, method="relayout", args=[{"scene.camera": v}])
                                   for k, v in CAMERAS.items()])],
        sliders=[dict(active=0, x=0.18, len=0.82, y=0.02, yanchor="top", pad=dict(t=8),
                      currentvalue=dict(visible=False),
                      steps=[dict(label=f.name, method="animate", args=[[f.name], still]) for f in frame_list])],
    )
    return fig


def glacier_scene(grid: Grid, bed: np.ndarray, frames: Sequence[tuple[str, np.ndarray]], focus: np.ndarray,
                  name: str = "", snowlines: Sequence[float] | None = None, min_ice: float = 1.0,
                  pad_cells: int = 16, max_cells: int = 170) -> dict:
    """Numbers for the website's three.js glacier (web/static/glacier3d.js). ``frames`` = [(label, thickness), ...].

    Cropped like ``glacier_animation`` (the outline, every cell that holds ice in some frame, and a margin of
    mountains), then thinned to at most ``max_cells`` points across so it stays light on phones. Rows run north to
    south (Grid is north-up). Ice is sent only for the cells that hold ice in some frame (``cells``, indices into the cropped grid),
    rounded to whole metres. Volume and area come from the full-resolution grid, so they match the rest of the site.
    ``snowlines`` (m, one per frame) lets the view move the snow up the mountain as the climate warms.
    """
    focus = focus | np.any([h >= min_ice for _, h in frames], axis=0)
    rows, cols = np.nonzero(focus)
    r0, r1 = max(rows.min() - pad_cells, 0), min(rows.max() + pad_cells + 1, grid.ny)
    c0, c1 = max(cols.min() - pad_cells, 0), min(cols.max() + pad_cells + 1, grid.nx)
    step = max(1, int(np.ceil(max(r1 - r0, c1 - c0) / max_cells)))

    def crop(a: np.ndarray) -> np.ndarray:  # Grid is north-up, so row 0 stays the northern edge
        return a[r0:r1:step, c0:c1:step]

    b = crop(bed)
    hs = [crop(h) for _, h in frames]
    ever = np.any([h >= min_ice for h in hs], axis=0).ravel()
    cells = np.flatnonzero(ever)
    cell_m2 = grid.dx * grid.dx
    volume = [float(h[h >= min_ice].sum()) * cell_m2 / 1e6 for _, h in frames]
    area = [float((h >= min_ice).sum()) * cell_m2 / 1e6 for _, h in frames]
    h0 = hs[0]
    if snowlines is None:
        snowlines = [float(np.median((b + h0)[h0 >= min_ice])) if (h0 >= min_ice).any() else float(np.nanmax(b))] * len(frames)
    z0 = float(np.floor(np.nanmin(b)))
    return {
        "name": name,
        "nx": int(b.shape[1]), "ny": int(b.shape[0]), "dx": float(grid.dx * step),
        "z0": z0,
        "bed": np.round(np.nan_to_num(b, nan=z0) - z0).astype(int).ravel().tolist(),  # metres above z0
        "cells": cells.tolist(),
        "labels": [str(label) for label, _ in frames],
        "ice": [np.round(np.where(h >= min_ice, h, 0.0).ravel()[cells]).astype(int).tolist() for h in hs],
        "volume_million_m3": [round(v, 1) for v in volume],
        "area_km2": [round(a, 2) for a in area],
        "snowline_m": [round(float(s)) for s in snowlines],
        "h_max": round(max(float(h.max()) for h in hs), 1),
        "min_ice": min_ice,
        # where this view sits in the model grid, so a ground picture of the whole grid can be laid on it
        "crop": {"row0": int(r0), "col0": int(c0), "step": step, "grid_nx": int(grid.nx), "grid_ny": int(grid.ny)},
    }


def field_map(grid: Grid, values: np.ndarray, title: str, colorbar_title: str, colorscale,
              zmin: float | None = None, zmax: float | None = None, contour_mask: np.ndarray | None = None,
              focus_pad_m: float = 400.0) -> go.Figure:
    """Plan-view map of a 2D field, zoomed to the data plus a margin, with an optional outline.

    Axes are distances (km) from the south-west corner of the model grid, not map coordinates.
    """
    xk, yk = (grid.x - grid.x.min()) / 1000.0, (grid.y - grid.y.min()) / 1000.0
    fig = go.Figure(go.Heatmap(
        x=xk, y=yk, z=values, colorscale=colorscale, zmin=zmin, zmax=zmax,
        colorbar=dict(title=colorbar_title, thickness=14),
        hovertemplate="%{x:.2f} km east, %{y:.2f} km north<br>%{z:.1f}<extra></extra>",
    ))
    if contour_mask is not None:
        fig.add_trace(go.Contour(
            x=xk, y=yk, z=contour_mask.astype(float), showscale=False, hoverinfo="skip",
            contours=dict(start=0.5, end=0.5, coloring="none"), line=dict(color="#0b0b0b", width=1.5),
            name="Glacier outline",
        ))
    focus = np.isfinite(values) | (contour_mask if contour_mask is not None else False)
    if focus.any():
        rows, cols = np.nonzero(focus)
        pad = focus_pad_m / 1000.0
        fig.update_xaxes(range=[xk[cols.min()] - pad, xk[cols.max()] + pad])
        fig.update_yaxes(range=[yk[rows.max()] - pad, yk[rows.min()] + pad])
    fig.update_layout(title=title, height=460, **_LAYOUT)
    fig.update_yaxes(scaleanchor="x", scaleratio=1, title="Distance north (km)", showgrid=False)
    fig.update_xaxes(title="Distance east (km)", showgrid=False)
    return fig


def dh_map(grid: Grid, dh: np.ndarray, title: str, limit: float = 50.0, contour_mask: np.ndarray | None = None) -> go.Figure:
    return field_map(grid, dh, title, "Δh (m)", DH_DIVERGING, -limit, limit, contour_mask)


def smb_profile(z: np.ndarray, profiles: dict[str, np.ndarray], colors: dict[str, str],
                observed_range: tuple[float, float] | None = None) -> go.Figure:
    """SMB against elevation for one or more climates; where each line crosses 0 is its ELA."""
    fig = go.Figure()
    if observed_range:
        fig.add_hrect(y0=observed_range[0], y1=observed_range[1], fillcolor="rgba(128,128,128,0.12)", line_width=0,
                      annotation_text="glacier elevation range", annotation_position="top left")
    fig.add_vline(x=0, line=dict(color="rgba(128,128,128,0.7)", width=1, dash="dot"))
    for name, smb in profiles.items():
        fig.add_trace(go.Scatter(x=smb, y=z, mode="lines", name=name, line=dict(color=colors.get(name, CATEGORICAL[0]), width=2),
                                 hovertemplate=f"{name}<br>%{{y:.0f}} m: %{{x:+.2f}} m ice/yr<extra></extra>"))
    fig.update_layout(height=520, hovermode="y unified", xaxis_title="Surface mass balance (m ice / yr)",
                      yaxis_title="Elevation (m a.s.l.)", legend=dict(orientation="h", y=1.08), **_LAYOUT)
    fig.update_xaxes(gridcolor="rgba(128,128,128,0.2)")
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.2)")
    return fig


def band_comparison(df: pd.DataFrame, title: str) -> go.Figure:
    """Observed vs modelled elevation change by elevation band (validation)."""
    fig = go.Figure()
    fig.add_vline(x=0, line=dict(color="rgba(128,128,128,0.7)", width=1, dash="dot"))
    for col, label, color in (("observed_dh", "Observed (DEM difference)", CATEGORICAL[0]),
                              ("modeled_dh", "Model", CATEGORICAL[1])):
        fig.add_trace(go.Scatter(
            x=df[col], y=df["z_mid"], mode="lines+markers", name=label,
            line=dict(color=color, width=2), marker=dict(size=9),
            customdata=df["cells"], hovertemplate=f"{label}<br>%{{y:.0f}} m: %{{x:+.1f}} m (%{{customdata}} cells)<extra></extra>",
        ))
    fig.update_layout(title=title, height=460, hovermode="y unified", xaxis_title="Elevation change since start (m)",
                      yaxis_title="Elevation band (m a.s.l.)", legend=dict(orientation="h", y=1.1), **_LAYOUT)
    fig.update_xaxes(gridcolor="rgba(128,128,128,0.2)")
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.2)")
    return fig


def climate_annual_chart(annual: pd.DataFrame, trend_start: int, trend_end: int, trend_per_decade: float) -> go.Figure:
    """Yearly mean temperature (with trend line) and yearly precipitation, as two stacked panels."""
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                        subplot_titles=["Average temperature (°C)", "Total precipitation (mm)"])
    fig.add_trace(go.Scatter(x=annual.index, y=annual["t_c"], mode="lines+markers", name="Yearly mean",
                             line=dict(color=CATEGORICAL[1], width=2), marker=dict(size=5),
                             hovertemplate="%{x}: %{y:.2f} °C<extra></extra>"), row=1, col=1)
    seg = annual.loc[trend_start:trend_end]
    fit = np.polyfit(seg.index.values, seg["t_c"].values, 1)
    fig.add_trace(go.Scatter(x=seg.index, y=np.polyval(fit, seg.index.values), mode="lines",
                             name=f"Trend {trend_start}–{trend_end}: {trend_per_decade:+.2f} °C/decade",
                             line=dict(color="#52514e", width=2, dash="dash"), hoverinfo="skip"), row=1, col=1)
    fig.add_trace(go.Bar(x=annual.index, y=annual["p_mm"], name="Yearly precipitation", marker_color=CATEGORICAL[0],
                         hovertemplate="%{x}: %{y:.0f} mm<extra></extra>", showlegend=False), row=2, col=1)
    fig.update_layout(height=560, hovermode="x unified", legend=dict(orientation="h", y=1.1), bargap=0.15, **_LAYOUT)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.2)")
    fig.update_xaxes(showgrid=False)
    return fig


def climate_monthly_chart(clim: pd.DataFrame, month_names: Sequence[str]) -> go.Figure:
    """Average year: monthly temperature and precipitation as two side-by-side panels."""
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.12,
                        subplot_titles=["Temperature (°C)", "Precipitation (mm)"])
    fig.add_trace(go.Scatter(x=list(month_names), y=clim["t_c"], mode="lines+markers", line=dict(color=CATEGORICAL[1], width=2),
                             marker=dict(size=8), hovertemplate="%{x}: %{y:.1f} °C<extra></extra>", showlegend=False), row=1, col=1)
    fig.add_hline(y=0, line=dict(color="rgba(128,128,128,0.7)", width=1, dash="dot"), row=1, col=1)
    fig.add_trace(go.Bar(x=list(month_names), y=clim["p_mm"], marker_color=CATEGORICAL[0],
                         hovertemplate="%{x}: %{y:.0f} mm<extra></extra>", showlegend=False), row=1, col=2)
    fig.update_layout(height=360, bargap=0.2, **_LAYOUT)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.2)")
    return fig


def volume_story(past: pd.DataFrame, futures: dict[str, pd.DataFrame], colors: dict[str, str],
                 measured: Sequence[tuple[int, float, float, str]] = (), baseline: str | None = None,
                 today: int | None = None) -> go.Figure:
    """Ice volume (million m³) from the first survey to the end of the scenarios, in one chart.

    ``past`` and each future frame come from ``RunResult.to_frame``. ``measured`` adds field
    estimates as (year, value_km3, upper_error_km3, label) markers. ``baseline`` is drawn dashed in INK.

    Every point is the ice at the *start* of the year on the axis. ``today`` is the last year of weather, so the
    past ends, and the futures begin, at the start of ``today + 1``.
    """
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=past["calendar_year"], y=past["volume_km3"] * 1000, mode="lines", name="The past (model)",
                             line=dict(color=INK, width=3), hovertemplate="Start of %{x:.0f}: %{y:.0f} million m³<extra></extra>"))
    for name, df in futures.items():
        is_base = name == baseline
        fig.add_trace(go.Scatter(
            x=df["calendar_year"] + 1, y=df["volume_km3"] * 1000, mode="lines", name=name,
            line=dict(color=INK if is_base else colors.get(name, CATEGORICAL[0]), width=2, dash="dash" if is_base else None),
            hovertemplate=f"{name}<br>Start of %{{x:.0f}}: %{{y:.0f}} million m³<extra></extra>"))
    for year, value, up, label in measured:
        fig.add_trace(go.Scatter(x=[year], y=[value * 1000], mode="markers", name=label,
                                 marker=dict(symbol="diamond", size=12, color=CATEGORICAL[2],
                                             line=dict(color="#ffffff", width=2)),
                                 error_y=dict(type="data", symmetric=False, array=[up * 1000], arrayminus=[0],
                                              color=CATEGORICAL[2], thickness=2, width=6),
                                 hovertemplate=f"{label}<br>%{{x}}: %{{y:.0f}} million m³<extra></extra>"))
    if today is not None:
        fig.add_vline(x=today + 1, line=dict(color="rgba(128,128,128,0.6)", width=1, dash="dot"))
        fig.add_annotation(x=today + 1, y=1.0, yref="paper", text="today", showarrow=False, yshift=10, font=dict(size=12))
    fig.update_layout(height=430, hovermode="x unified", yaxis_title="Ice in the glacier (million m³)",
                      legend=dict(orientation="h", y=-0.15), **_LAYOUT)
    fig.update_yaxes(gridcolor=GRID, rangemode="tozero")
    fig.update_xaxes(showgrid=False)
    return fig


def yearly_mass_balance_chart(df: pd.DataFrame) -> go.Figure:
    """Measured (with error bars) vs modelled glacier-wide mass balance for each year."""
    fig = go.Figure()
    fig.add_hline(y=0, line=dict(color="rgba(128,128,128,0.7)", width=1, dash="dot"))
    fig.add_trace(go.Scatter(x=df["year"] - 0.12, y=df["measured"], mode="markers", name="Measured (stakes)",
                             marker=dict(size=11, color=CATEGORICAL[0]),
                             error_y=dict(type="data", array=df["uncertainty"], color=CATEGORICAL[0], thickness=2),
                             hovertemplate="%{y:+.2f} m w.e. (measured)<extra></extra>"))
    fig.add_trace(go.Scatter(x=df["year"] + 0.12, y=df["model"], mode="markers", name="Model",
                             marker=dict(size=11, color=CATEGORICAL[1], symbol="square"),
                             hovertemplate="%{y:+.2f} m w.e. (model)<extra></extra>"))
    fig.update_layout(height=380, hovermode="x unified", yaxis_title="Mass balance (m of water per year)",
                      legend=dict(orientation="h", y=1.12), **_LAYOUT)
    fig.update_xaxes(dtick=1, showgrid=False)
    fig.update_yaxes(gridcolor=GRID)
    return fig


def station_check_chart(df: pd.DataFrame, month_names: Sequence[str]) -> go.Figure:
    """Average year at a weather station: measured vs model vs uncorrected reanalysis temperature.

    ``df`` comes from ``validation.station_comparison``; each calendar month is averaged over
    the months the station measured.
    """
    t = df.dropna(subset=["station_t_c"])
    clim = t.groupby(t.index.month)[["station_t_c", "model_t_c", "reanalysis_t_c"]].mean()
    names = [month_names[m - 1] for m in clim.index]
    fig = go.Figure()
    fig.add_hline(y=0, line=dict(color="rgba(128,128,128,0.7)", width=1, dash="dot"))
    for col, label, color, dash in (("station_t_c", "Measured (weather station)", CATEGORICAL[0], None),
                                    ("model_t_c", "Model", CATEGORICAL[1], None),
                                    ("reanalysis_t_c", "Reanalysis, uncorrected", "rgba(128,128,128,0.9)", "dot")):
        fig.add_trace(go.Scatter(x=names, y=clim[col], mode="lines+markers", name=label,
                                 line=dict(color=color, width=2, dash=dash), marker=dict(size=8),
                                 hovertemplate=f"{label}<br>%{{x}}: %{{y:.1f}} °C<extra></extra>"))
    fig.update_layout(height=380, hovermode="x unified", yaxis_title="Air temperature at Kyanjin (°C)",
                      legend=dict(orientation="h", y=1.12), **_LAYOUT)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor=GRID)
    return fig


def station_bias_chart(rows: pd.DataFrame) -> go.Figure:
    """Model minus measured temperature at each station (whole year and monsoon), stations ordered by height.

    ``rows`` has columns ``station`` (label), ``year`` and ``monsoon`` (°C).
    """
    fig = go.Figure()
    fig.add_hline(y=0, line=dict(color="rgba(128,128,128,0.7)", width=1, dash="dot"))
    for col, label, color, symbol in (("year", "Whole year", CATEGORICAL[0], "circle"),
                                      ("monsoon", "Monsoon (Jun–Sep), when Yala melts", CATEGORICAL[1], "square")):
        fig.add_trace(go.Scatter(x=rows["station"], y=rows[col], mode="markers", name=label,
                                 marker=dict(size=14, color=color, symbol=symbol, line=dict(color="#ffffff", width=1)),
                                 hovertemplate=f"{label}<br>%{{x}}: model %{{y:+.1f}} °C vs measured<extra></extra>"))
    fig.update_layout(height=360, hovermode="x unified", yaxis_title="Model minus measured (°C)",
                      legend=dict(orientation="h", y=1.15), **_LAYOUT)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    return fig


def assign_colors(names: Sequence[str], existing: dict[str, str] | None = None) -> dict[str, str]:
    """Give each new name the next free categorical slot; names already coloured keep theirs."""
    colors = dict(existing or {})
    for name in names:
        if name not in colors:
            used = set(colors.values())
            free = [c for c in CATEGORICAL if c not in used]
            colors[name] = free[0] if free else CATEGORICAL[len(colors) % len(CATEGORICAL)]
    return colors
