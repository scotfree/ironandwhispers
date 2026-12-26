# Trained models kept from `gpt/runs/`

`gpt/runs/` is gitignored, so the final models of the runs worth keeping are copied here as
`<run>-<side>.json`: weights, optimizer state, the scenario overrides they were trained under and
their last evaluation. Any of them can be passed to `gpt.selfplay` as `--rebel` or `--empire`
(with `--empire-arch t3`; every Empire here is a T3). What BGA runs is `gpt/weights/`; its
`*_counterforce.json` are `cf3` from here, exported with `gpt.export_weights`.

| run | rules | what it was |
|---|---|---|
| `empire-t3` | location value | the first T3 Empire |
| `rebel-cont` | location value | a continued rebel |
| `t3sp1` to `t3sp4` | location value | rebel against the T3 Empire, each run continuing the last |
| `cf-clone` | Counterforce | rebel copied from MistForce, before any self-play |
| `cf1` | Counterforce | self-play. The rebel learned to stop claiming and collect every town in the end-of-game sweep |
| `cf2` | Counterforce, `final_settling` off | self-play, rebel from `cf-clone`, Empire from `cf1`. The rebel learned to keep the game going while the Empire bots starved themselves |
| `cf3` | Counterforce, `final_settling` off | self-play against the fixed bots, rebel from `cf-clone` again, Empire from `cf2`. The rebel beats MonoLoc and MonoForce by 5 to 8 points: mostly on ground held against MonoLoc, mostly on starvation against MonoForce; the Empire closes most of the gap to it but is no better against rebels it did not train with |
| `cf4-clone` | Counterforce, `final_settling` off | Empire copied from the MonoForce that reinforces (2026-12-26), before any self-play. Width 16, and it plays as `--empire-arch t3fit`: factories build only what supply can feed |

The Counterforce models have a larger vocabulary (they see who holds a resolved town), so they do
not load under the ordinary rules, nor the others under Counterforce. `cf1` and `cf2` were trained
against the Empire bots as they were before the build and open-ground fixes of 2026-12-25, so
their recorded evaluations overstate the rebels.
