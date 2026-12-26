/**
 *------
 * BGA framework: Gregory Isabelli & Emmanuel Colin & BoardGameArena
 * IronAndWhispers implementation : © Scot Free Kennedy
 *
 * This code has been produced on the BGA studio platform for use on http://boardgamearena.com.
 * See http://en.boardgamearena.com/#!doc/Studio for more information.
 * -----
 */
/**
 * Shapes coming back from the PHP. These mirror View::forSide exactly — if you
 * change one, change the other.
 */

type Side = 'empire' | 'insurgency';

interface CardView {
    id: number;
    /** null when the viewer is not entitled to know what this card is. */
    type: string | null;
    presence: number | null;
}

/** A card drawn above a town: a value to show, or null for a face-down back. */
interface OverlayCard {
    presence: number | null;
}

/** One side's completed turn, kept so the other side can see what happened. */
interface LastTurn {
    side: Side;
    moves: StagedMove[];
    produced: Record<string, number>;
    placed: Record<string, OverlayCard[]>;
}

interface TownView {
    id: string;
    troops: number;
    /**
     * How many of this town's troops will starve at the end of the Empire's
     * next turn if its network is still short. A warning, not a reservation.
     */
    starving: number;
    resolved: boolean;
    winner: Side | null;
    resolvedCardPresence: number;
    resolvedTroopPresence: number;
    /** Cards still face down. Only the Insurgency is sent their faces. */
    pileSize: number;
    pile: CardView[];
    /** Face up beside the pile, visible to everyone, still counting at resolution. */
    revealed: CardView[];
    cardCount: number;
}

interface TownDef {
    id: string;
    label: string;
    x: number;
    y: number;
    neighbors: string[];
    /** What this town adds to the ceiling of whatever Empire network holds it. */
    supply: number;
    /** Troops it can build per turn, if the Empire stands there. */
    production: number;
    /** Points to whoever wins it, when the table scores locations (option 103). */
    value: number;
}

interface ScenarioView {
    id: string;
    label: string;
    towns: Record<string, TownDef>;
    edges: [string, string][];
    unit: { id: string; label: string; presence: number; movement: number; peek: number };
    cardTypes: Record<string, { id: string; label: string; presence: number }>;
    deck: Record<string, number>;
    handSize: number;
    supplyPerTroop: number;
    productionCost: number;
    empireWinsTies: boolean;
    turns: number;
}

interface IronAndWhispersPlayer extends Player {
    side: Side;
}

/** The solo opponent. Null in a two-player game. */
interface BotView {
    id: number;
    side: Side;
    name: string;
    score: number;
}

interface IronAndWhispersGamedatas extends Gamedatas<IronAndWhispersPlayer> {
    bot: BotView | null;
    /** The side of whoever this payload was built for. Null for a spectator. */
    you: Side | null;
    sides: Record<string, Side>;
    scenario: ScenarioView;
    /** Whether this table scores location value (game option 103). */
    locationValue: boolean;
    /** Whether the rebels may keep cards in hand (game option 104). */
    rebelsHold: boolean;
    /** Whether a resolved town can be fought over again (game option 107). */
    counterforce: boolean;
    /** Whether the end of the game resolves whatever is still open. */
    finalSettling: boolean;
    towns: Record<string, TownView>;
    /** The Insurgency's hand. Null for the Empire — it is not entitled to it. */
    hand: CardView[] | null;
    handCount: number;
    deckCount: number;
    round: number;
    /** The town resolved most recently, or '' before any has been. */
    lastResolved: string;
}

/** The resolution phase, which both sides pass through before their turn. */
interface ResolveArgs {
    side: Side;
    resolvable: string[];
}

interface InsurgencyTurnArgs {
    /** Where cards may go: the open towns, or every town under Counterforce. */
    openTowns: string[];
    /** Whether this side's standing offer to end the game is up. */
    offeredEnd: boolean;
    opponentOfferedEnd: boolean;
}

interface EmpireTurnArgs {
    /** Town id => how many troops it may build this turn, ceiling included. */
    production: Record<string, number>;
    networks: { towns: string[]; ceiling: number; troops: number }[];
    /** Whether this side's standing offer to end the game is up. */
    offeredEnd: boolean;
    opponentOfferedEnd: boolean;
}

/** One of the Empire's supply networks, as the army list shows it. */
interface ArmyView {
    /** The town in it holding the most troops. */
    name: string;
    towns: string[];
    troops: number;
    supplyUsed: number;
    supplyAvailable: number;
    /** How many of its towns actually feed it: a rebel-won town feeds nothing. */
    supplyTowns: number;
    /**
     * Troops it will lose to starvation: at the end of the Empire's next turn
     * as the board stands, at the end of this one while the Empire is staging.
     */
    starving: number;
    /**
     * While the Empire is staging: how far over its ceiling an army is that
     * carries no mark yet, so will be put under notice when the turn is sent.
     */
    goingShort: number;
}

/** A move staged in the client, before it is sent. */
interface StagedMove {
    from: string;
    to: string;
    count: number;
}
