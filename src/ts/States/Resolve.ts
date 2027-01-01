/**
 *------
 * BGA framework: Gregory Isabelli & Emmanuel Colin & BoardGameArena
 * IronAndWhispers implementation : © Scot Free Kennedy
 *
 * This code has been produced on the BGA studio platform for use on http://boardgamearena.com.
 * See http://en.boardgamearena.com/#!doc/Studio for more information.
 * -----
 */
import { Game } from "../Game";

/**
 * The resolution phase: the first thing either side does on its turn, and a
 * phase of its own rather than a step staged with the rest.
 *
 * That is the whole point. A resolution is judged on the board as your opponent
 * left it (Decision 4), and when it was staged alongside the turn the client
 * could not know how it would come out — so it had to forbid placing into the
 * town, and forbid marching out of it, with no way to explain why. Sending it
 * on its own means the board the player then plans against is the real one.
 *
 * The price is that a resolution cannot be taken back, which is why it takes a
 * click to choose and a button to commit.
 */
export class Resolve {
    private target: string | null = null;
    private args: ResolveArgs;

    constructor(
        private game: Game,
        private bga: Bga<IronAndWhispersPlayer, IronAndWhispersGamedatas>,
    ) {
    }

    onEnteringState(args: ResolveArgs, isCurrentPlayerActive: boolean) {
        const side = args?.side ?? 'empire';
        this.args = {
            side,
            resolvable: isCurrentPlayerActive
                ? this.claimable(side, args?.resolvable ?? [])
                : args?.resolvable ?? [],
        };
        this.target = null;
        // Absolute index into the whole round: the rebels' resolve is step 0,
        // the Empire's is step 3. Set whoever is resolving, active or not — the
        // list shows both sides, so a watcher sees where the turn actually is.
        this.game.setPhase(this.args.side === 'insurgency' ? 0 : 3);

        if (!isCurrentPlayerActive) {
            this.bga.statusBar.setTitle(_('${actplayer} may resolve a town'));
            this.game.setStagingText(
                `<div class="iaw-hint">${_('Your opponent is deciding whether to resolve a town.')}</div>`
            );
            return;
        }

        this.game.board.onTownClick(townId => this.onTownClick(townId));
        this.refresh();
    }

    onLeavingState() {
        this.target = null;
        this.game.board.clearInteraction();
        this.game.setStagingText('');
        // The turn states set their own step; this matters for the hand-off
        // straight back to NextTurn, which has no client state to set one.
        this.game.setPhase(-1);
    }

    /**
     * The rebels may only resolve a location whose agents are worth something:
     * a pile of nothing but +0 decoys cannot be claimed.
     *
     * The server's list deliberately does not apply that rule — it is public,
     * and filtering it would tell the Empire which piles are all decoys — so
     * the rebels' own client narrows it, from the faces it is sent of its own
     * cards. The server refuses the rest in actResolve regardless. The Empire's
     * list is used as it comes.
     */
    private claimable(side: Side, resolvable: string[]): string[] {
        if (side !== 'insurgency') {
            return resolvable;
        }
        return resolvable.filter(townId => {
            const town = this.game.board.getTown(townId);
            const cards = [...town.pile, ...town.revealed];
            return cards.reduce((sum, card) => sum + (card.presence ?? 0), 0) > 0;
        });
    }

    private onTownClick(townId: string): void {
        // Toggle, so a mis-click is undone by clicking the same town again.
        if (this.args.resolvable.includes(townId)) {
            this.target = this.target === townId ? null : townId;
            this.refresh();
        }
    }

    private refresh(): void {
        this.bga.statusBar.setTitle(_('${you} may resolve one town, before anything else happens'));

        this.game.board.setSelectable(this.args.resolvable);
        this.game.board.setSelected(this.target ? [this.target] : []);
        this.game.setStagingText(this.stagingHtml());
        this.buttons();
    }

    private stagingHtml(): string {
        const explanation = this.args.side === 'empire'
            ? _('A town you garrison is judged now, against the cards standing in it. Win and you keep the garrison and the town; lose and the troops are gone.')
            : _('A town you already have cards in is judged now, against the garrison standing in it. This turn\'s cards are not down yet and do not count.');

        if (this.args.resolvable.length === 0) {
            return `<div><b>${_('Nothing to resolve')}</b></div>
                    <div class="iaw-hint">${_('A location can only be resolved when your agents there are worth more than 0 presence. Decoys alone cannot claim it.')}</div>`;
        }

        // Counterforce: this town was won already, so its holder digs in, and
        // the number that decides it is not on the board as presence.
        const town = this.target ? this.game.board.getTown(this.target) : null;
        if (town?.resolved && this.target) {
            const holder = town.winner === 'empire' ? _('the Empire') : _('the Rebels');
            const mine = town.winner === this.args.side;
            return `<div><b>${_('Fighting over')} ${this.townLabel(this.target)}</b></div>
                <div class="iaw-hint">${_('Held by ${holder}, who add its supply of ${n} to their presence.')
                    .replace('${holder}', holder)
                    .replace('${n}', String(this.bga.gameui.gamedatas.scenario.towns[this.target].supply))}
                    ${mine
                        ? _('Win and the attackers are removed, and you score their presence. There is nothing more for the location: it is already yours.')
                        : _('Win and it changes hands, and you score as usual.')}</div>
                <div class="iaw-hint">${_('It happens at once, and cannot be taken back.')}</div>`;
        }

        if (!this.target) {
            return `<div><b>${_('Resolve a town, or none')}</b></div>
                    <div class="iaw-hint">${explanation}</div>
                    <div class="iaw-hint">${_('It happens at once, and cannot be taken back.')}</div>`;
        }

        return `<div><b>${_('Resolving')} ${this.townLabel(this.target)}</b></div>
                <div class="iaw-hint">${explanation}</div>
                <div class="iaw-hint">${_('It happens at once, and cannot be taken back.')}</div>`;
    }

    private buttons(): void {
        this.bga.statusBar.removeActionButtons();

        // With nothing claimable the only answer is to pass, so that is the
        // only button: a Resolve that can never be enabled is a puzzle.
        if (this.args.resolvable.length > 0) {
            this.bga.statusBar.addActionButton(
                this.target
                    ? _('Resolve') + ' ' + this.townLabel(this.target)
                    : _('Resolve'),
                () => this.bga.actions.performAction('actResolve', { town: this.target }),
                { disabled: this.target === null },
            );
        }

        this.bga.statusBar.addActionButton(
            _('Resolve nothing this turn'),
            () => this.bga.actions.performAction('actSkipResolve', {}),
            { color: 'secondary' },
        );
    }

    private townLabel(townId: string): string {
        return this.bga.gameui.gamedatas.scenario.towns[townId].label;
    }
}
