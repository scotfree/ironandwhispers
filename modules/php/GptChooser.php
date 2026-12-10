<?php
declare(strict_types=1);

namespace Bga\Games\IronAndWhispers;

/**
 * The Empire GPT's three choices, for Bots::gptEmpireTurn (gpt/empire_policy.py's EmpireChooser).
 *
 * `begin` encodes the board as the turn starts; each `pick` is one decision
 * among options (a town id, or null for "none" / "stop"), and feeds the
 * previous decision in first, exactly as the Python does — forced decisions
 * included, since they take a position in the sequence all the same.
 */
final class GptChooser
{
    private const WORST_BINS = 5;
    private const TROOP_BINS = 5;

    private Gpt $gpt;
    private array $logits = [];
    private ?int $previous = null;

    public function __construct()
    {
        $this->gpt = new Gpt(GptWeights::EMPIRE);
    }

    /** @param array<string, array> $towns */
    public function begin(Scenario $scenario, array $towns): void
    {
        $this->gpt->reset();
        $this->previous = null;
        $vocab = $this->gpt->vocab();
        $wonEmpire = self::WORST_BINS * self::TROOP_BINS;
        $wonRebels = $wonEmpire + 1;

        $this->logits = $this->gpt->feed((int) $vocab['bos']);
        foreach ($vocab['town_ids'] as $townId) {
            $town = $towns[$townId];
            if ($town['resolved']) {
                $token = $town['winner'] === Rules::EMPIRE ? $wonEmpire : $wonRebels;
            } else {
                $worst = min(max(Bots::globWorstCase($scenario, $town), 0), self::WORST_BINS - 1);
                $troops = min(max((int) $town['troops'], 0), self::TROOP_BINS - 1);
                $token = $worst * self::TROOP_BINS + $troops;
            }
            $this->logits = $this->gpt->feed($token);
        }
    }

    /**
     * @param array<int, ?string> $options town ids, or null for none / stop
     */
    public function pick(array $options): ?string
    {
        $vocab = $this->gpt->vocab();
        $index = array_flip($vocab['town_ids']);
        $tokenOf = static fn(?string $o): int => $o === null
            ? (int) $vocab['skip']
            : (int) $vocab['action_base'] + $index[$o];

        if ($this->previous !== null) {
            $this->logits = $this->gpt->feed($this->previous);
        }
        $legal = array_map($tokenOf, $options);
        $chosen = Gpt::argmax($this->logits, $legal);
        $this->previous = $chosen;
        return $options[array_search($chosen, $legal, true)];
    }
}
