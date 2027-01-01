<?php
/**
 * The GPT bots, ported: Gpt::rebelTurn and Bots::gptEmpireTurn against gpt/.
 *
 * The Python in gpt/ is the specification. `python -m gpt.parity` records both
 * bots' greedy decisions on 350 positions each — random boards and positions
 * from GPT-against-GPT games — and the PHP must make exactly the same ones:
 * the rebels' resolution and every card's placement, the Empire's resolution,
 * builds, marches in order and losses. The rebels' fixture also carries the
 * logits of the first decision, which pins the forward pass itself.
 * Regenerate the fixtures after exporting new weights; it is the PHP that moves.
 */
declare(strict_types=1);

use Bga\Games\IronAndWhispers\Bots;
use Bga\Games\IronAndWhispers\Gpt;
use Bga\Games\IronAndWhispers\GptWeights;
use Bga\Games\IronAndWhispers\Scenario;

/** A board from a parity fixture's position, as the bots see one. */
function gptBoard(Scenario $scenario, array $position): array
{
    $towns = [];
    foreach ($scenario->towns as $townId => $definition) {
        $recorded = $position[$townId];
        $town = [
            'id' => $townId,
            'neighbors' => $definition['neighbors'],
            'supply' => $definition['supply'],
            'production' => $definition['production'],
            'troops' => (int) $recorded['troops'],
            'resolved' => (bool) $recorded['resolved'],
            'winner' => $recorded['winner'],
            'pile' => [],
            'revealed' => [],
        ];
        foreach (['pile', 'revealed'] as $where) {
            foreach ($recorded[$where] as $i => $value) {
                $town[$where][] = [
                    'id' => ($where === 'pile' ? 1000 : 2000) + $i,
                    'type' => "presence{$value}",
                    'presence' => (int) $value,
                    'seen' => $where === 'revealed',
                ];
            }
        }
        $towns[$townId] = $town;
    }
    return $towns;
}

function gptFixture(string $name): array
{
    $lines = array_filter(explode("\n", (string) file_get_contents(__DIR__ . "/fixtures/{$name}")));
    assertTrue(count($lines) > 300, "{$name} looks truncated");
    return array_map(static fn(string $l) => json_decode($l, true, flags: JSON_THROW_ON_ERROR), $lines);
}

function test_gpt_weights_are_built_from_gpt_weights_json(): void
{
    $shipped = [
        'rebel' => GptWeights::REBEL, 'empire' => GptWeights::EMPIRE,
        'rebel_counterforce' => GptWeights::REBEL_COUNTERFORCE,
        'empire_counterforce' => GptWeights::EMPIRE_COUNTERFORCE,
        'rebel_advanced' => GptWeights::REBEL_ADVANCED,
        'empire_advanced' => GptWeights::EMPIRE_ADVANCED,
    ];
    foreach ($shipped as $side => $built) {
        $record = json_decode(
            (string) file_get_contents(__DIR__ . "/../gpt/weights/{$side}.json"), true, flags: JSON_THROW_ON_ERROR,
        );
        assertSame($record['model'], $built['model'], "{$side}: run npm run build");
        assertSame($record['vocab'], $built['vocab'], "{$side}: run npm run build");
        foreach ($record['state_dict'] as $name => $matrix) {
            foreach ($matrix as $r => $row) {
                foreach ($row as $c => $value) {
                    if ((float) $value !== $built['state_dict'][$name][$r][$c]) {
                        throw new RuntimeException("{$side} {$name}[{$r}][{$c}] is stale: run npm run build");
                    }
                }
            }
        }
    }
}

function test_gpt_weights_know_the_twelve_towns_map(): void
{
    $scenario = Scenario::load('baseline');
    $towns = array_keys($scenario->towns);
    sort($towns);
    foreach ([GptWeights::REBEL, GptWeights::EMPIRE,
              GptWeights::REBEL_COUNTERFORCE, GptWeights::EMPIRE_COUNTERFORCE,
              GptWeights::REBEL_ADVANCED, GptWeights::EMPIRE_ADVANCED] as $weights) {
        $trained = $weights['vocab']['town_ids'];
        sort($trained);
        assertSame($towns, $trained);
    }
}

function test_gpt_rebels_decide_exactly_what_the_python_decides(): void
{
    $scenario = Scenario::load('baseline');
    $mismatches = [];
    $worstLogit = 0.0;

    foreach (gptFixture('gpt_rebel_parity.jsonl') as $index => $fixture) {
        $towns = gptBoard($scenario, $fixture['position']);
        $hand = [];
        foreach ($fixture['hand'] as $i => $presence) {
            $hand[] = ['id' => 500 + $i, 'type' => "presence{$presence}", 'presence' => (int) $presence];
        }

        // the forward pass, number for number, on the prompt
        $turn = Gpt::rebelTurn($scenario, $towns, $hand);
        $placements = [];
        foreach ($turn['placements'] as $townId => $ids) {
            $placements[$townId] = array_map(static fn(int $id) => $id - 500, $ids);
        }
        ksort($placements);

        $want = json_encode([$fixture['resolve'], $fixture['placements'] ?: new stdClass()]);
        $mine = json_encode([$turn['resolve'], $placements ?: new stdClass()]);
        if ($mine !== $want) {
            $mismatches[] = "#{$index}: php {$mine} vs python {$want}";
        }
    }

    // logits after the prompt, for the first position: the forward pass itself
    $first = gptFixture('gpt_rebel_parity.jsonl')[0];
    $gpt = new Gpt(GptWeights::REBEL);
    $logits = gptRebelPromptLogits($gpt, $scenario, gptBoard($scenario, $first['position']), $first['hand']);
    foreach ($first['logits'] as $i => $want) {
        $worstLogit = max($worstLogit, abs($logits[$i] - $want));
    }
    assertTrue($worstLogit < 1e-9, "logits drift from the Python by {$worstLogit}");

    assertSame([], array_slice($mismatches, 0, 5), count($mismatches) . ' rebel positions disagree with gpt/');
}

/** The rebel prompt fed through the model, mirroring Gpt::rebelTurn's encoding. */
function gptRebelPromptLogits(Gpt $gpt, Scenario $scenario, array $towns, array $hand): array
{
    $vocab = $gpt->vocab();
    $tokens = [(int) $vocab['bos']];
    foreach ($vocab['town_ids'] as $townId) {
        $town = $towns[$townId];
        if ($town['resolved']) {
            $tokens[] = $town['winner'] === 'empire' ? 16 : 17;
            continue;
        }
        $presence = 0;
        foreach (array_merge($town['pile'], $town['revealed']) as $card) {
            $presence += $card['presence'];
        }
        $tokens[] = min($presence, 3) * 4 + min((int) $town['troops'] * $scenario->unitPresence(), 3);
    }
    for ($i = 0; $i < $scenario->handSize; $i++) {
        $tokens[] = isset($hand[$i]) ? 18 + min((int) $hand[$i], $gpt->weights['max_card']) : 22;
    }
    $logits = [];
    foreach ($tokens as $token) {
        $logits = $gpt->feed($token);
    }
    return $logits;
}

function test_gpt_empire_decides_exactly_what_the_python_decides(): void
{
    $scenario = Scenario::load('baseline');
    $mismatches = [];

    foreach (gptFixture('gpt_empire_parity.jsonl') as $index => $fixture) {
        $turn = Bots::gptEmpireTurn($scenario, gptBoard($scenario, $fixture['position']));
        ksort($turn['produce']);
        ksort($turn['disband']);
        $got = [
            'resolve' => $turn['resolve'],
            'produce' => $turn['produce'],
            'moves' => array_map(static fn(array $m) => [$m['from'], $m['to'], $m['count']], $turn['moves']),
            'disband' => $turn['disband'],
        ];
        foreach (['resolve', 'produce', 'moves', 'disband'] as $field) {
            $want = json_encode($fixture[$field]);
            $mine = json_encode($got[$field]);
            if ($mine !== $want) {
                $mismatches[] = "#{$index} {$field}: php {$mine} vs python {$want}";
                break;
            }
        }
    }

    assertSame([], array_slice($mismatches, 0, 5), count($mismatches) . ' Empire positions disagree with gpt/');
}
