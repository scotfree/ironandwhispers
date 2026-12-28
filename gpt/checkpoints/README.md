# Trained models kept from `gpt/runs/`

`gpt/runs/` is gitignored, so the final models of the runs worth keeping are copied here as
`<run>-<side>.json`: weights, optimizer state, the scenario overrides they were trained under and
their last evaluation. Any of them can be passed to `gpt.selfplay` as `--rebel` or `--empire`
(with `--empire-arch t3`; every Empire here is a T3, `cf4*` being `t3fit`). What BGA runs is `gpt/weights/`; its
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
| `cf4` | Counterforce, `final_settling` off | self-play, 7,434 steps, rebel from `cf3`, Empire from `cf4-clone` (`--empire-arch t3fit`). Over 300 games the Empire beats MistForce 71%, Mist2 80%, the `cf3` rebel 94% and the `cf4` rebel 72%, all of which it trained against (`cf4` started from `cf3`); the heuristic rebels, 97%, are the only opponent it had not met; the rebel beats MonoLoc 9 points a game and the reinforcing MonoForce by 1.5. Not on BGA |
| `cf5` | Counterforce, `final_settling` off | self-play, one hour, 879 steps. The first rebel with two layers (width 16, 10,080 weights) and the `pair` encoding, which sees exact troop counts and how strong each pile looks; it started as a copy of the MistForce that bluffs. Empire from `cf4`. Over 300 games the final rebel beats the `cf4` Empire 56% (its starting copy: 14%), the `cf5` Empire 43% and MonoForce 51%; `cf5-rebel-best`, from ten minutes earlier, 66%, 44% and 65%. The Empire beats MistForce 53%, no better than `cf4`. `cf5-history.npz` and `cf5-log.jsonl` are what `notebooks/gpt_inside.ipynb` reads. Not on BGA |
| `cf6` | Counterforce, `final_settling` off | self-play, two hours, 1,371 steps, from `cf5-rebel-best` and the final `cf5` Empire, same opponents. Over 300 games the final rebel beats MonoForce 87%, MonoLoc 96%, the `cf4` Empire 62%, the `cf5` Empire 71% and the `cf6` Empire 53%; `cf6-rebel-best`, from step 1,216, beats them 95%, 97%, 61%, 67% and 51%. The Empire beats MistForce 68% and Mist2 81%, but only 45% against the old `cf4` rebel, where `cf5` won 70%. `cf6-history.npz` and `cf6-log.jsonl` continue the `cf5` ones in `notebooks/gpt_inside.ipynb`. Not on BGA |
| `cf7` | Counterforce, `final_settling` off | self-play, 110 minutes, 2,300 steps, from `cf6-rebel-best` and the final `cf6` Empire, same bots plus older GPTs (`--old-empires cf4,cf5`, `--old-rebels cf4,cf5-best`) in an eighth more games a side. Over 300 games the final rebel beats MonoForce 98%, MonoLoc 100%, the `cf4`, `cf5` and `cf6` Empires 83%, 77% and 65%, the `cf7` Empire 44%, and the `cf3` Empire, which it never met, 55% (`cf6`: 47%); it is also its own best. The final Empire beats the old `cf4` rebel 75% (`cf6`: 45%) but MistForce only 46% (`cf6`: 68%), lost in the last 200 steps. **`cf7-empire-best`, from step 1,944, is the one to use**: 76% and 61%, Mist2 79%, the `cf7` rebel 58%; picked by hand from the run's evaluations against both, not by `*_best`, which looks at MistForce alone. `cf7-history.npz` and `cf7-log.jsonl` continue the notebook's. **`cf7-empire-best` is on BGA** |
| `cf8` | Counterforce, `final_settling` off | self-play, 110 minutes, 2,069 steps, from `cf7-rebel` and `cf7-empire-best`, with the `cf6` GPTs added to the older opponents. Over 300 games the final rebel beats MonoForce 97%, MonoLoc 99%, the `cf4` to `cf7` Empires 89%, 90%, 71% and 68%, `cf7-empire-best` 54%, the `cf8` Empire 71%, and the `cf3` Empire, which it never met, 54% (`cf7`: 55%). **The Empire got worse**: MistForce 61%, Mist2 82%, but the `cf4` rebel 52%, the `cf7` rebel 47% and the `cf8` rebel 29%, where `cf7-empire-best` wins 76%, 58% and 46%. Use that one. The run's own `empire_best` is from step 98 and was not kept. `cf8-history.npz` and `cf8-log.jsonl` continue the notebook's. **The rebel is on BGA** |

The Counterforce models have a larger vocabulary (they see who holds a resolved town), so they do
not load under the ordinary rules, nor the others under Counterforce. `cf1` and `cf2` were trained
against the Empire bots as they were before the build and open-ground fixes of 2026-12-25, so
their recorded evaluations overstate the rebels.
