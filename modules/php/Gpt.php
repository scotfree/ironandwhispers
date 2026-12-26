<?php
/**
 * The GPT bots: Karpathy's tiny transformer, playing greedily from trained weights.
 *
 * Ported from gpt/ in the repository, which is the specification:
 *
 *  - `Gpt::logits` is `karpathy_numpy.gpt` — one token at a time with a key/value
 *    cache, no training, nothing but loops over plain arrays. At ~1,500
 *    weights a decision is a few thousand multiplications.
 *  - `Gpt::rebelTurn` is `gpt/policy.py`'s `GptPolicy.choose` with the encoding
 *    of `gpt/encoding.py`: the board and the hand as twenty tokens, then the
 *    resolution and one placement per card, each fed back in before the next.
 *  - `GptChooser` is `gpt/empire_policy.py`'s `EmpireChooser`, the Empire's
 *    resolution, claims and army destination, for `Bots::gptEmpireTurn` — which
 *    is MonoLoc with those three choices handed over (`ClaimingMonoLoc`).
 *
 * Both play greedily — the highest-scoring legal move — which is how they were
 * evaluated and chosen. Illegal moves are never scored: the argmax runs over
 * the legal tokens only. Parity with the Python is pinned decision for
 * decision by tests/test_gpt.php against tests/fixtures/gpt_*_parity.jsonl.
 *
 * Town identity is the position of a town's token, so the bots know only the
 * map they were trained on; game option 106 refuses to start a table that
 * pairs them with another (gameoptions.jsonc, startcondition).
 */
declare(strict_types=1);

namespace Bga\Games\IronAndWhispers;

final class Gpt
{
    /** @var array<int, array<int, float[]>> per layer, the keys so far */
    private array $keys = [];
    /** @var array<int, array<int, float[]>> per layer, the values so far */
    private array $values = [];
    private int $pos = 0;

    /** @param array{model: array, vocab: array, state_dict: array} $weights GptWeights::REBEL or ::EMPIRE */
    public function __construct(public readonly array $weights)
    {
        $this->reset();
    }

    public function reset(): void
    {
        $layers = (int) $this->weights['model']['n_layer'];
        $this->keys = array_fill(0, $layers, []);
        $this->values = array_fill(0, $layers, []);
        $this->pos = 0;
    }

    public function vocab(): array
    {
        return $this->weights['vocab'];
    }

    /**
     * Feed one token at the next position; the logits over the vocabulary.
     *
     * @return float[]
     */
    public function feed(int $token): array
    {
        $logits = $this->logits($token, $this->pos);
        $this->pos++;
        return $logits;
    }

    /** Of `$legal` tokens, the one with the highest logit; the first of equals. */
    public static function argmax(array $logits, array $legal): int
    {
        $best = $legal[0];
        foreach ($legal as $token) {
            if ($logits[$token] > $logits[$best]) {
                $best = $token;
            }
        }
        return $best;
    }

    // -- the forward pass: karpathy_numpy.gpt --------------------------------

    /** @return float[] */
    private function logits(int $token, int $pos): array
    {
        $sd = $this->weights['state_dict'];
        $model = $this->weights['model'];
        $nHead = (int) $model['n_head'];
        $headDim = intdiv((int) $model['n_embd'], $nHead);

        $x = self::add($sd['wte'][$token], $sd['wpe'][$pos]);
        $x = self::rmsnorm($x);

        for ($li = 0; $li < (int) $model['n_layer']; $li++) {
            // 1) multi-head attention
            $residual = $x;
            $x = self::rmsnorm($x);
            $q = self::linear($x, $sd["layer{$li}.attn_wq"]);
            $k = self::linear($x, $sd["layer{$li}.attn_wk"]);
            $v = self::linear($x, $sd["layer{$li}.attn_wv"]);
            $this->keys[$li][] = $k;
            $this->values[$li][] = $v;

            $attended = [];
            for ($h = 0; $h < $nHead; $h++) {
                $hs = $h * $headDim;
                $scores = [];
                foreach ($this->keys[$li] as $t => $key) {
                    $dot = 0.0;
                    for ($j = 0; $j < $headDim; $j++) {
                        $dot += $key[$hs + $j] * $q[$hs + $j];
                    }
                    $scores[$t] = $dot / sqrt($headDim);
                }
                $weights = self::softmax($scores);
                for ($j = 0; $j < $headDim; $j++) {
                    $sum = 0.0;
                    foreach ($this->values[$li] as $t => $value) {
                        $sum += $weights[$t] * $value[$hs + $j];
                    }
                    $attended[] = $sum;
                }
            }
            $x = self::add(self::linear($attended, $sd["layer{$li}.attn_wo"]), $residual);

            // 2) MLP
            $residual = $x;
            $x = self::rmsnorm($x);
            $x = self::linear($x, $sd["layer{$li}.mlp_fc1"]);
            foreach ($x as $i => $value) {
                $x[$i] = max($value, 0.0);
            }
            $x = self::add(self::linear($x, $sd["layer{$li}.mlp_fc2"]), $residual);
        }

        return self::linear($x, $sd['lm_head']);
    }

    /** x @ w.T, with w stored (nout, nin) as in the source. */
    private static function linear(array $x, array $w): array
    {
        $out = [];
        foreach ($w as $row) {
            $sum = 0.0;
            foreach ($row as $i => $weight) {
                $sum += $weight * $x[$i];
            }
            $out[] = $sum;
        }
        return $out;
    }

    private static function rmsnorm(array $x): array
    {
        $ms = 0.0;
        foreach ($x as $value) {
            $ms += $value * $value;
        }
        $scale = ($ms / count($x) + 1e-5) ** -0.5;
        return array_map(static fn(float $value) => $value * $scale, $x);
    }

    private static function softmax(array $logits): array
    {
        $max = max($logits);
        $exps = array_map(static fn(float $v) => exp($v - $max), $logits);
        $total = array_sum($exps);
        return array_map(static fn(float $e) => $e / $total, $exps);
    }

    private static function add(array $a, array $b): array
    {
        $out = [];
        foreach ($a as $i => $value) {
            $out[] = $value + $b[$i];
        }
        return $out;
    }

    private static function bin(int $value, int $bins): int
    {
        return min(max($value, 0), $bins - 1);
    }

    // -- the rebels: gpt/policy.py and gpt/encoding.py ------------------------

    private const REBEL_PRESENCE_BINS = 4;
    private const REBEL_TROOP_BINS = 4;
    private const REBEL_HAND_BINS = 4;
    /** Under Counterforce a town's token is (holder, presence, troops), presence in finer bins. */
    private const COUNTERFORCE_BINS = 6;

    /** The town token both sides use under Counterforce: HOLDERS is (nobody, Empire, rebels). */
    private static function counterforceToken(array $town, int $presence, int $troops): int
    {
        $holder = !$town['resolved'] ? 0 : ($town['winner'] === Rules::EMPIRE ? 1 : 2);
        return ($holder * self::COUNTERFORCE_BINS + self::bin($presence, self::COUNTERFORCE_BINS))
            * self::REBEL_TROOP_BINS + self::bin($troops, self::REBEL_TROOP_BINS);
    }

    /**
     * The rebel GPT's whole turn: a resolution, then one placement per card in hand order.
     *
     * @param array<string, array> $towns
     * @param array<int, array{id: int, presence: int}> $hand
     * @return array{placements: array<string, int[]>, resolve: ?string}
     */
    public static function rebelTurn(Scenario $scenario, array $towns, array $hand): array
    {
        $counterforce = $scenario->counterforce;
        $gpt = new self($counterforce ? GptWeights::REBEL_COUNTERFORCE : GptWeights::REBEL);
        $vocab = $gpt->vocab();
        $townIds = $vocab['town_ids'];
        $actionBase = (int) $vocab['action_base'];
        $skip = (int) $vocab['skip'];

        // Vocabulary layout, as encoding.Vocabulary builds it.
        $townStates = $counterforce
            ? 3 * self::COUNTERFORCE_BINS * self::REBEL_TROOP_BINS
            : self::REBEL_PRESENCE_BINS * self::REBEL_TROOP_BINS;
        $resolvedEmpire = $townStates;
        $resolvedRebels = $townStates + 1;
        $handBase = $townStates + 2;
        $pad = $handBase + self::REBEL_HAND_BINS;

        $prompt = [(int) $vocab['bos']];
        foreach ($townIds as $townId) {
            $town = $towns[$townId];
            if ($counterforce) {
                $prompt[] = self::counterforceToken($town, Rules::cardPresence($town),
                    Rules::troopPresence((int) $town['troops'], $scenario->unitPresence()));
                continue;
            }
            if ($town['resolved']) {
                $prompt[] = $town['winner'] === Rules::EMPIRE ? $resolvedEmpire : $resolvedRebels;
                continue;
            }
            $presence = self::bin(Rules::cardPresence($town), self::REBEL_PRESENCE_BINS);
            $troops = self::bin(
                Rules::troopPresence((int) $town['troops'], $scenario->unitPresence()),
                self::REBEL_TROOP_BINS,
            );
            $prompt[] = $presence * self::REBEL_TROOP_BINS + $troops;
        }
        for ($i = 0; $i < $scenario->handSize; $i++) {
            $prompt[] = isset($hand[$i])
                ? $handBase + self::bin((int) $hand[$i]['presence'], self::REBEL_HAND_BINS)
                : $pad;
        }

        $logits = [];
        foreach ($prompt as $token) {
            $logits = $gpt->feed($token);
        }

        // 1. resolve, or decline to: whatever the rules allow, in map order
        $declarable = array_flip(Rules::legalResolutions($towns, Rules::INSURGENCY, $counterforce));
        $legal = [$skip];
        foreach ($townIds as $index => $townId) {
            if (isset($declarable[$townId])) {
                $legal[] = $actionBase + $index;
            }
        }
        $token = self::argmax($logits, $legal);
        $resolve = $token === $skip ? null : $townIds[$token - $actionBase];

        // 2. one placement per card, the previous choice fed in before each
        $placements = [];
        $after = $towns;
        if ($resolve !== null) {
            $after[$resolve]['resolved'] = true;
        }
        $placeable = array_flip(Rules::placeableTownIds($after, $counterforce));
        foreach (array_values($hand) as $card) {
            $legal = [];
            foreach ($townIds as $index => $townId) {
                if (isset($placeable[$townId])) {
                    $legal[] = $actionBase + $index;
                }
            }
            if (!$legal) {
                break;      // the resolution closed the last open location
            }
            $logits = $gpt->feed($token);
            $token = self::argmax($logits, $legal);
            $placements[$townIds[$token - $actionBase]][] = (int) $card['id'];
        }

        return ['placements' => $placements, 'resolve' => $resolve];
    }

    // -- the Counterforce Empire: gpt/empire_t3_policy.py ---------------------

    /** How many single-troop marches it may make in a turn. */
    private const EMPIRE_MOVE_SLOTS = 3;

    /**
     * The Counterforce Empire GPT's whole turn: a resolution, a build to
     * capacity everywhere, then up to three single-troop marches.
     *
     * Unlike `Bots::gptEmpireTurn` nothing here is MonoLoc's: every choice is
     * the model's. The marches are chosen on the board as the resolution left
     * it, which a person sees before marching too. Its picture of a town is
     * what the pile could be worth at most, so it reads nothing hidden.
     *
     * @param array<string, array> $towns
     * @return array{produce: array<string, int>, moves: array<int, array{from: string, to: string, count: int}>, resolve: ?string, disband: array<string, int>}
     */
    public static function empireTurn(Scenario $scenario, array $towns): array
    {
        $gpt = new self(GptWeights::EMPIRE_COUNTERFORCE);
        $vocab = $gpt->vocab();
        $townIds = $vocab['town_ids'];
        $none = (int) $vocab['skip'];
        $actionOf = [];
        foreach ($townIds as $index => $townId) {
            $actionOf[$townId] = (int) $vocab['action_base'] + $index;
        }
        $townOf = array_flip($actionOf);

        $logits = $gpt->feed((int) $vocab['bos']);
        foreach ($townIds as $townId) {
            $logits = $gpt->feed(self::counterforceToken(
                $towns[$townId],
                Bots::globWorstCase($scenario, $towns[$townId]),
                (int) $towns[$townId]['troops'],
            ));
        }

        // 1. resolve, or decline to
        $declarable = array_flip(Rules::legalResolutions($towns, Rules::EMPIRE, $scenario->counterforce));
        $legal = [$none];
        foreach ($townIds as $townId) {
            if (isset($declarable[$townId])) {
                $legal[] = $actionOf[$townId];
            }
        }
        $token = self::argmax($logits, $legal);
        $resolve = $townOf[$token] ?? null;

        $board = $towns;
        if ($resolve !== null) {
            $outcome = Rules::resolveTown(
                $board, $resolve, $scenario->unitPresence(), $scenario->empireWinsTies, 0, $scenario->counterforce,
            );
            $board = Rules::applyResolution($board, $resolve, $outcome['winner']);
        }

        // 2. build to capacity: not a decision, so not a token
        $produce = [];
        foreach (Rules::productionSites($board, $scenario->productionCost) as $site) {
            $produce[$site] = Rules::productionCapacity($board, $site, $scenario->productionCost);
        }
        foreach ($produce as $site => $count) {
            $board[$site]['troops'] += $count;
        }

        // 3. the marches, each a from and a to
        $remaining = array_map(static fn(array $town): int => (int) $town['troops'], $board);
        $moves = [];
        for ($slot = 0; $slot < self::EMPIRE_MOVE_SLOTS; $slot++) {
            $legal = [$none];
            foreach ($townIds as $townId) {
                if ($remaining[$townId] > 0) {
                    $legal[] = $actionOf[$townId];
                }
            }
            $token = self::argmax($gpt->feed($token), $legal);
            $from = $townOf[$token] ?? null;

            $legal = $from === null ? [$none] : array_map(
                static fn(string $id): int => $actionOf[$id], $board[$from]['neighbors'],
            );
            $token = self::argmax($gpt->feed($token), $legal);
            if ($from === null) {
                continue;
            }
            $to = $townOf[$token];
            $remaining[$from]--;
            // Troops taking the same road are one march, in the order first taken.
            $road = "{$from}>{$to}";
            $moves[$road] ??= ['from' => $from, 'to' => $to, 'count' => 0];
            $moves[$road]['count']++;
        }

        return ['produce' => $produce, 'moves' => array_values($moves), 'resolve' => $resolve, 'disband' => []];
    }
}
