# Kerbal_Engine_Mapper_Python
This tool visualizes the optimal cost and optimal mass rockets for Kerbal Space Program.
It is intended to serve the same purposes as the original Matlab tool but be more open source.
The tool also has a Rocket Stage Planner that allows you to plan stages of a rocket.
The optimizer finds all best cost and best mass options and constructs a pareto frontier of best case rockets.
It then uses the masses of those rockets to determine the best one to be used on the next stage.

![Best single-stage engine for every delta-v and payload](plots/Linear_vac_TWR1.3.png)

## Setup

```
conda env create -f environment.yml      # or: pip install -r requirements.txt
```

Only numpy, pandas and matplotlib are needed (plus tkinter for the app, which ships with Python).
Run everything from the repository folder, because the data files are read from `data/`.

## Desktop app

```
python app.py
```

This is the Python counterpart of the Matlab `GillermooKerbalEngineMapper.mlapp`: a dark "mission control"
window with three pages in the navigation rail, and KSP 1 / KSP 2 data selectable at the bottom of the rail.

* **Engine Plotter**: delta-v vs payload maps of the best rocket for **single stage**, **sausage** or
  **asparagus** staging, plus three comparison plots (lightest architecture, asparagus vs sausage over
  delta-v x payload, and over delta-v x TWR). Hover over a chart to read the rocket and its mass at that
  point; zoom, pan and save from the toolbar.
* **Engines**: every engine as a chip with its mass, thrust and vacuum Isp, grouped by fuel type, to choose
  what the optimizers may use.
* **Rocket Planner**: add a payload, then the stages under it (single stage, sausage or asparagus, each
  with its own delta-v, flight condition and TWR), and press *Run optimizer*. You get stat tiles, a
  stage table and a drawing of the rocket. The cost-vs-mass chart shows every best trade-off; click a point
  to inspect that rocket.

![Engine Plotter](docs/app_plotter.png)
![Asparagus vs sausage over delta-v and TWR](docs/app_compare.png)
![Rocket Planner](docs/app_planner.png)
![Engines](docs/app_engines.png)

Calculations run in the background, so the window stays responsive. Single-stage maps take about a second.
Sausage and asparagus maps take a few seconds at the default fineness and engine limits. Larger limits
take proportionally longer.

## Scripts

* `python test_iterative_solver.py`: single-stage maps for KSP 1 and KSP 2 (`plots/KSP1vacbig.png`,
  `plots/KSP2vacbig.png`).
* `python compare_asparagus_sausage.py`: the asparagus vs sausage study below (about 10 minutes).
* `Rocket.plan_rocket`: the planner, usable from code:

```python
from Rocket import StageSpec, plan_rocket
designs = plan_rocket([StageSpec('Payload', payload=5),
                       StageSpec('Linear', dv=1500, cond='vac', twr=0.8, max_engines=4),
                       StageSpec('Asparagus', dv=3200, cond='asl', twr=1.4, max_engines=6)])
print(min(designs, key=lambda d: d.mass))
```

## Asparagus vs sausage staging

`compare_asparagus_sausage.py` extends the single-stage delta-v/payload engine maps to two
drop-staging architectures and compares them (plots are written to `plots/`):

* **Sausage** (`Stages/SausageStage.py`): N engines that stay for the whole flight, fed by k equal
  tank blocks that are emptied and decoupled one at a time (k = 2..5).
* **Asparagus** (`Stages/AsparagusStage.py`): a centre core plus s pairs of side boosters (s = 1..4),
  each with its own engines, with ideal cross-feed: every engine drains the outermost pair, and that
  pair is dropped *with its engines* when empty. This follows `aspStage`/`aspDV` in the Matlab version.

Both are solved by `Stages/DropStaging.py`. The tank block mass is swept, delta-v is computed phase
by phase, and the result is inverted for the lightest rocket at each (delta-v, payload). The TWR
requirement has to hold at the start of **every** phase. Each design uses one engine type. All tank blocks have the same mass.
Decouplers, nose cones and fuel lines have no mass. SRBs and the Twin-Boar (its built-in fuel isn't
modelled) are excluded.

**Result:** asparagus wins at high delta-v with a moderate to high TWR requirement (often by 30% or more
above ~6 km/s), because it is the only design that drops engine mass on the way up. Sausage wins
at low TWR, where one or two engines are enough and asparagus' booster engines are dead weight,
and the two are within ~10% below ~3-4 km/s.

![Asparagus vs sausage over delta-v and TWR](plots/asp_vs_sausage_dv_twr_vac.png)

Outputs:
* `<Family>_<cond>_TWR1.3.png`: best configuration maps for single stage, sausage and asparagus
* `winner_map_<cond>.png`: lightest architecture for TWR 0.3 / 0.8 / 1.3 / 2.0
* `asp_vs_sausage_dv_twr_<cond>.png`: asparagus' mass saving vs the best single/sausage rocket as a
  function of delta-v and TWR, for 1, 10 and 100 t payloads

## Code layout

| File | Purpose |
|---|---|
| `app.py` | Tkinter desktop app |
| `Rocket.py` | Multi-stage planner (pareto propagation of cost and mass) |
| `plotting.py` | Shared chart drawing (fixed engine colours, labels, comparison maps) |
| `Stages/LinearStage.py` | Single stage solver (all engines including SRBs) |
| `Stages/SausageStage.py`, `Stages/AsparagusStage.py` | Drop-staging stage classes |
| `Stages/DropStaging.py` | Vectorized phase-by-phase solver for single / sausage / asparagus |
| `Engine.py`, `FuelTank.py`, `Fuels.py` | Game data (KSP 1 and KSP 2) |
