"""The website as a multi-glacier platform: the glacier list, the picker's address parameter, and the 3D view."""

import json

import numpy as np
import pytest

from himsim import viz
from himsim.glacier.sites import SITES
from himsim.grid import Grid
from web import browser, core


def test_every_glacier_has_a_site_and_a_slug():
    assert core.DEFAULT_GLACIER == "yala" and list(core.GLACIERS)[0] == "yala"
    for slug, g in core.GLACIERS.items():
        assert g.slug == slug and g.site in SITES
        assert g.name and g.short and g.place and g.weather_place
        lo, hi = g.smb_range
        assert lo < hi
    assert core.GLACIERS["yala"].data_note is None  # the well-measured glacier needs no caveat
    note = core.GLACIERS["rikha-samba"].data_note
    assert "open" in note["body"] and note["link"].startswith("https://")


def test_glacier_lookup_and_list():
    assert core.glacier(None).slug == "yala" and core.glacier(" Rikha-Samba ").slug == "rikha-samba"
    with pytest.raises(ValueError):
        core.glacier("everest")
    d = core.glaciers()
    assert d["default"] == "yala" and [g["slug"] for g in d["glaciers"]] == list(core.GLACIERS)
    assert all(isinstance(g["available"], bool) for g in d["glaciers"])


def test_browser_door_checks_the_glacier():
    out = json.loads(browser.handle("/api/overview?glacier=everest"))
    assert out["status"] == 422 and "unknown glacier" in out["error"]
    assert json.loads(browser.handle("/api/glaciers"))["status"] == 200


def test_bundles_for_other_glaciers_sit_beside_yalas(monkeypatch, tmp_path):
    monkeypatch.setenv("HIMSIM_WEB_BUNDLE", str(tmp_path / "yala_bundle.pkl.gz"))
    assert core._bundle_path("yala") == tmp_path / "yala_bundle.pkl.gz"
    assert core._bundle_path("rikha-samba") == tmp_path / "rikha_samba_bundle.pkl.gz"
    assert not core.glacier_available("rikha-samba")
    (tmp_path / "rikha_samba_bundle.pkl.gz").write_bytes(b"")
    assert core.glacier_available("rikha-samba")


def _bowl(n=40, dx=50.0):
    grid = Grid.from_bounds(0.0, 0.0, n * dx, n * dx, dx=dx, crs="EPSG:32645")
    yy, xx = np.mgrid[0:n, 0:n]
    bed = 5000.0 + 8.0 * yy + 0.4 * (xx - n / 2) ** 2  # a valley rising to the south (row 0 = north)
    h0 = np.clip(60.0 - 0.15 * ((xx - n / 2) ** 2 + (yy - n / 2) ** 2), 0, None)
    return grid, bed, h0, h0 > 0


def test_3d_view_is_interactive_and_readable():
    grid, bed, h0, mask = _bowl()
    fig = viz.glacier_animation(grid, bed, [("2000", h0), ("2010", 0.6 * h0)], mask, title="Test Glacier in ")
    rock, ice = fig.data
    assert rock.surfacecolor is not None and np.nanmax(rock.surfacecolor) <= 1.0  # sunlit, snowy rock
    assert "since 2000" in ice.hovertemplate and ice.customdata is not None
    assert fig.frames[1].data[0].customdata is not None  # the change readout moves with the animation
    assert np.nanmin(np.asarray(fig.frames[1].data[0].customdata, dtype=float)) < 0  # thinner than at the start
    assert "million m³ of ice" in fig.layout.title.text and "million m³" in fig.frames[1].layout.title.text
    menus = {m.name or "play": m for m in fig.layout.updatemenus}
    assert [b.label for b in menus["camera"].buttons] == list(viz.CAMERAS)
    assert all(b.method == "relayout" for b in menus["camera"].buttons)


def test_3d_scene_for_the_browser():
    """The website's three.js view gets plain numbers: heights, ice per year (only where ice ever is), volume, snowline."""
    grid, bed, h0, mask = _bowl()
    frames = [("2000", h0), ("2010", 0.6 * h0)]
    scene = viz.glacier_scene(grid, bed, frames, mask, name="Test Glacier", snowlines=[5200.0, 5260.0])
    json.dumps(scene)  # plain JSON, no numpy types
    assert scene["labels"] == ["2000", "2010"] and scene["snowline_m"] == [5200, 5260]
    assert len(scene["bed"]) == scene["nx"] * scene["ny"] and min(scene["bed"]) == 0  # metres above z0
    assert scene["crop"]["grid_nx"] == grid.nx and scene["crop"]["step"] == 1  # to lay a ground picture on it
    assert all(len(f) == len(scene["cells"]) for f in scene["ice"]) and max(scene["ice"][1]) < max(scene["ice"][0])
    v0 = float(h0[h0 >= 1].sum()) * grid.dx ** 2 / 1e6
    assert scene["volume_million_m3"][0] == round(v0, 1) and scene["volume_million_m3"][1] < v0
    small = viz.glacier_scene(grid, bed, frames, mask, max_cells=20)  # thinned for phones
    assert max(small["nx"], small["ny"]) <= 20 and small["volume_million_m3"] == scene["volume_million_m3"]


def test_hillshade_faces_the_sun():
    z = np.tile(np.arange(10.0)[None, :] * 50.0, (10, 1))  # rises to the east: faces west, away from a SE sun
    flat = viz.hillshade(np.zeros((10, 10)), 50.0)
    west = viz.hillshade(z, 50.0)
    assert np.allclose(flat, np.sin(np.radians(viz.SUN_ALTITUDE)))
    assert west.mean() < flat.mean() and (0 <= west).all() and (west <= 1).all()
