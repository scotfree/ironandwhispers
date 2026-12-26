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
import { endOfferHtml, endOfferLabel } from "../EndOffer";

/**
 * The Empire raises a troop and marches.
 *
 * Any resolution happened in the Resolve state before this one, so the board
 * here is final — which is what lets a garrison that just won its town march
 * straight back out of it. While the resolution was staged with the rest of the
 * turn, the client could not know whether those troops would still exist, and
 * had to forbid the march for no reason it could give.
 *
 * The turn is presented as a sequence rather than as free-form modes. With
 * modes, a player looking at the board on turn one sees a single faintly
 * highlighted town and no indication that raising is a thing they may do.
 *
 * Looking never appears here. Every troop that did not move peeks, there is no
 * decision in it, and the server does it when the turn is committed. The panel
 * says so, because a player who does not know that will go hunting for a button.
 *
 * Starving does, as a last step, when an army that was warned last turn is
 * still over its ceiling on the board as staged. The Empire chooses every troop
 * it loses — the server refuses a turn that does not — and the step exists so
 * that nobody ever loses troops without having looked at which.
 */
export class EmpireTurn {
    /** Town id => troops being built there this turn. */
    private produce: Record<string, number> = {};
    private moves: StagedMove[] = [];
    private source: string | null = null;
    private step: 'build' | 'move' | 'starve' = 'build';
    /** Town id => troops chosen to starve there, in the Starve step. */
    private disband: Record<string, number> = {};
    /** Standing offer to end the game, sent with the turn. */
    private offerEnd = false;
    private args: EmpireTurnArgs;

    constructor(
        private game: Game,
        private bga: Bga<IronAndWhispersPlayer, IronAndWhispersGamedatas>,
    ) {
    }

    onEnteringState(args: EmpireTurnArgs, isCurrentPlayerActive: boolean) {
        // Defensive: a throw in here takes the whole handler with it, and the
        // symptom is a board where nothing is clickable and no buttons appear.
        this.args = {
            production: args?.production ?? {},
            networks: args?.networks ?? [],
            offeredEnd: args?.offeredEnd ?? false,
            opponentOfferedEnd: args?.opponentOfferedEnd ?? false,
        };
        this.reset();

        if (!isCurrentPlayerActive) {
            this.bga.statusBar.setTitle(_('${actplayer} must move'));
            this.game.setStagingText(this.watchingHtml());
            // Building is step 4 of the round. Which of its steps the Empire is
            // on is never notified, so a watcher gets the first one rather than
            // nothing at all.
            this.game.setPhase(4);
            return;
        }

        this.game.board.onTownClick(townId => this.onTownClick(townId));
        this.refresh();
    }

    /**
     * Shown when it is the Empire's turn and you are not the Empire. Without
     * this the screen is indistinguishable from a broken one.
     */
    private watchingHtml(): string {
        return `<div class="iaw-hint">${_('The Empire is moving. You are the Rebels, so there is nothing to do until it is your turn.')}</div>`;
    }

    onLeavingState() {
        this.reset();
        this.game.board.setProjection(null);
        this.game.board.onTroopDrag(null);
        this.game.board.clearInteraction();
        this.game.setStagingText('');
        this.game.clearZoom();
        this.game.setPhase(-1);
        this.game.renderLastTurn();
    }

    private reset(): void {
        this.produce = {};
        this.moves = [];
        this.disband = {};
        this.source = null;
        this.step = this.buildable().length > 0 ? 'build' : 'move';
        // An offer stands until it is withdrawn, so it starts where it was left.
        this.offerEnd = this.args.offeredEnd;
    }

    /** Towns that can build at least one troop this turn. */
    private buildable(): string[] {
        return Object.keys(this.args.production).filter(id => this.args.production[id] > 0);
    }

    /**
     * How many more troops this town may build, given what is already staged.
     *
     * Its own production rate is the only limit. Supply is not: a network's
     * ceiling caps what it can keep, not what it can raise, and building past
     * it is legal — the panel warns instead, because attrition gives a turn of
     * grace and the troops may well be marched out to supply before it falls.
     */
    private buildRoom(townId: string): number {
        const offered = this.args.production[townId] ?? 0;
        return Math.max(0, offered - (this.produce[townId] ?? 0));
    }

    // -- staging ------------------------------------------------------------

    private onTownClick(townId: string): void {
        if (this.step === 'starve') {
            this.chooseLoss(townId);
            this.refresh();
            return;
        }

        if (this.step === 'build') {
            // Click again to build another, while supply and the town allow it.
            if (this.buildRoom(townId) > 0) {
                this.produce[townId] = (this.produce[townId] ?? 0) + 1;
            }
            this.refresh();
            return;
        }

        // One troop per gesture, as a pawn is moved on a table (2026-12-08):
        // pick a town up, put one troop down next door, and the hand is empty
        // again. It used to be a mode — every click on a neighbour sent one
        // more, and you clicked the source again to leave — which had no
        // physical counterpart and was easy to forget you were in.
        if (this.source === null) {
            if (this.canSendFrom(townId)) {
                this.source = townId;
            }
            this.refresh();
            return;
        }

        if (townId === this.source) {
            this.source = null;
            this.refresh();
            return;
        }

        if (this.destinationsFrom(this.source).includes(townId)) {
            this.moveOne(this.source, townId);
            this.source = null;
            this.refresh();
            return;
        }

        // Somewhere else entirely: pick that up instead, if there is anything
        // there to send.
        this.source = this.canSendFrom(townId) ? townId : null;
        this.refresh();
    }

    /**
     * Stage one troop from `from` to `to`. Sending a troop back the way it came
     * this turn takes that march back rather than staging a second one — what
     * picking the pawn up and putting it back means on a table. It is the only
     * thing it could mean anyway: a troop that arrives this turn may not march
     * on, so it cannot be a new march.
     */
    private moveOne(from: string, to: string): void {
        const back = this.moves.find(move => move.from === to && move.to === from);
        if (back) {
            back.count -= 1;
            if (back.count === 0) {
                this.moves = this.moves.filter(move => move !== back);
            }
            return;
        }
        if (this.marchable(from) > 0 && this.game.board.neighborsOf(from).includes(to)) {
            this.addMove(from, to);
        }
    }

    /** Whether anything can be sent from a town: a troop free to march, or one to take back. */
    private canSendFrom(townId: string): boolean {
        return this.marchable(townId) > 0 || this.moves.some(move => move.to === townId);
    }

    /** Where a troop picked up in `from` may be put down. */
    private destinationsFrom(from: string): string[] {
        return this.game.board.neighborsOf(from).filter(to =>
            this.marchable(from) > 0 || this.moves.some(move => move.from === to && move.to === from));
    }

    /**
     * Dragging a pawn is the same gesture as two clicks. Starting a drag only
     * marks where it may land — it must not redraw the board, which would
     * replace the very element being dragged and end the drag.
     */
    private troopDragHandlers() {
        return {
            onStart: (from: string) => {
                this.source = null;
                this.game.board.setSelectable(this.canSendFrom(from) ? this.destinationsFrom(from) : []);
                this.game.board.setSelected([from]);
            },
            onEnd: () => this.refresh(),
            onDrop: (from: string, to: string) => {
                if (this.destinationsFrom(from).includes(to)) {
                    this.moveOne(from, to);
                }
                this.source = null;
                this.refresh();
            },
        };
    }

    private addMove(from: string, to: string): void {
        const existing = this.moves.find(move => move.from === from && move.to === to);
        if (existing) {
            existing.count += 1;
        } else {
            this.moves.push({ from, to, count: 1 });
        }
    }

    /**
     * Troops that may still march out of a town this turn.
     *
     * Not the same as what will be standing there afterwards: movement is
     * simultaneous, so a troop that *arrives* this turn cannot march on, while
     * a troop *built* here can — production is applied before movement, which
     * is what lets the Empire raise troops and walk them out to the supply that
     * will feed them in one motion.
     *
     * This used to be `projected`, which counts arrivals, so the client happily
     * staged a march the server then refused on commit: a real game lost a turn
     * to "fenn has 3 troops, tried to move 4" after a troop had been walked into
     * Fenn on the same turn. The rule is `Rules::planMoves` / `engine.apply_
     * empire_turn`: departures are checked against the garrison as the turn
     * began, plus whatever was built.
     */
    private marchable(townId: string): number {
        let troops = this.game.board.getTown(townId).troops + (this.produce[townId] ?? 0);
        this.moves.forEach(move => {
            if (move.from === townId) {
                troops -= move.count;
            }
        });
        return troops;
    }

    /**
     * Troops as they will stand once this turn is committed. Used for what the
     * board shows, never for what may march — see `marchable`.
     */
    private projected(townId: string): number {
        let troops = this.game.board.getTown(townId).troops + (this.produce[townId] ?? 0);
        this.moves.forEach(move => {
            if (move.from === townId) {
                troops -= move.count;
            }
            if (move.to === townId) {
                troops += move.count;
            }
        });
        return troops;
    }

    // -- starving -------------------------------------------------------------

    /**
     * The armies that lose troops when this turn is committed, as staged.
     *
     * The same test the server applies (`Rules::requiredLosses`): an army with
     * a mark on it from last turn, still over its ceiling once this turn's
     * building and marching are done. An army only now going short is marked
     * at the end of the turn and does not appear here.
     */
    private starving(): { towns: string[]; over: number }[] {
        return this.game.board.overSupplied(townId => this.projected(townId))
            .filter(network => network.warned)
            .map(network => ({ towns: network.towns, over: network.over }));
    }

    private chosenIn(towns: string[]): number {
        return towns.reduce((total, id) => total + (this.disband[id] ?? 0), 0);
    }

    /** The first starving army that still needs losses chosen, if any. */
    private unchosen(): { towns: string[]; over: number } | undefined {
        return this.starving().find(army => this.chosenIn(army.towns) < army.over);
    }

    /**
     * A click takes one more troop from this town, while its army still owes
     * any. Once the army's losses are all placed, clicking a town that is
     * losing troops gives one back, so a choice can be moved without starting
     * the step again.
     */
    private chooseLoss(townId: string): void {
        const army = this.starving().find(candidate => candidate.towns.includes(townId));
        if (!army) {
            return;
        }
        const chosen = this.disband[townId] ?? 0;
        if (this.chosenIn(army.towns) < army.over && chosen < this.projected(townId)) {
            this.disband[townId] = chosen + 1;
        } else if (chosen > 0) {
            this.disband[townId] = chosen - 1;
            if (this.disband[townId] === 0) {
                delete this.disband[townId];
            }
        }
    }

    /** The army named the way the army list names it: after its largest garrison. */
    private armyLabel(towns: string[]): string {
        const largest = [...towns].sort((a, b) =>
            this.projected(b) - this.projected(a) || a.localeCompare(b))[0];
        return this.townLabel(largest);
    }

    /** Towns that will hold a stationary troop, and so will read a card. */
    private willLook(): string[] {
        return Object.keys(this.game.board.allTowns()).filter(townId => {
            const town = this.game.board.getTown(townId);
            // A resolved town has a pile only under Counterforce, and is read there too.
            if (town.pileSize === 0) {
                return false;
            }
            // Whoever may still march is exactly whoever held still: the
            // engine counts a troop as stationary when it did not depart, and
            // one raised here this turn counts with them.
            return this.marchable(townId) > 0;
        });
    }

    // -- display ------------------------------------------------------------

    private refresh(): void {
        const title = this.title();
        this.bga.statusBar.setTitle(title.text, title.args);
        // Building, marching and starving are steps 4, 5 and 7 of the round.
        this.game.setPhase(this.step === 'build' ? 4 : this.step === 'move' ? 5 : 7);

        // Show the change, not the result: a town with two troops that is
        // raising reads "2+1", and the marches are drawn across the edges they cross.
        const delta: Record<string, number> = {};
        Object.keys(this.game.board.allTowns()).forEach(townId => {
            const change = this.projected(townId) - this.game.board.getTown(townId).troops;
            if (change !== 0) {
                delta[townId] = change;
            }
        });
        this.game.board.setTroopDelta(delta);
        // Supply follows the staging: networks, armies and who is starving are
        // all drawn from the board as this turn will leave it.
        this.game.board.setProjection(townId => this.projected(townId));
        this.game.board.onTroopDrag(this.step === 'move' ? this.troopDragHandlers() : null);
        this.game.board.setBuildDelta({ ...this.produce });
        this.game.board.setMoveArrows(this.moves);
        this.game.board.setLossDelta(this.step === 'starve' ? { ...this.disband } : {});
        this.game.board.setStarveChoices(this.step === 'starve' ? this.lossChoices() : []);

        this.game.board.setSelectable(this.selectableTowns());
        this.game.board.setSelected(this.source ? [this.source] : []);

        this.game.setStagingText(this.stagingHtml());
        this.buttons();
    }

    /**
     * The title carries the whole state of the marching interaction, because
     * the highlights alone were too easy to miss: which click the game is
     * waiting for, and from where.
     */
    private title(): { text: string; args?: any } {
        if (this.step === 'starve') {
            const army = this.unchosen();
            if (!army) {
                return { text: _('${you} must confirm the turn: the chosen troops starve') };
            }
            return {
                text: _('${you} must choose ${n} more troops to starve from the ${army} Army'),
                args: { n: army.over - this.chosenIn(army.towns), army: this.armyLabel(army.towns) },
            };
        }
        if (this.step === 'build') {
            return { text: _('${you} may build: click a highlighted town, again for another troop') };
        }
        if (this.source === null) {
            return { text: _('${you} may pick up a troop: click a town, or drag its troops to a neighbour') };
        }
        return {
            text: _('${you} must choose where the troop from ${town} goes'),
            args: { town: this.townLabel(this.source) },
        };
    }

    /** Where a loss may be taken from: any town with troops in a starving army. */
    private lossChoices(): string[] {
        return this.starving()
            .flatMap(army => army.towns)
            .filter(townId => this.projected(townId) > 0);
    }

    private selectableTowns(): string[] {
        if (this.step === 'starve') {
            return [];   // drawn red by setStarveChoices instead
        }
        if (this.step === 'build') {
            return this.buildable().filter(id => this.buildRoom(id) > 0);
        }
        if (this.source !== null) {
            return this.destinationsFrom(this.source);
        }
        return Object.keys(this.game.board.allTowns()).filter(townId => this.canSendFrom(townId));
    }

    private stagingHtml(): string {
        const lines: string[] = [];

        const built = Object.entries(this.produce).filter(([, count]) => count > 0);
        lines.push(built.length
            ? built.map(([townId, count]) =>
                `<div>${_('Building')} ${count} ${_('at')} <b>${this.townLabel(townId)}</b></div>`).join('')
            : `<div>${_('Building nothing')}</div>`);

        const network = this.game.board.networkOf(this.buildable()[0] ?? '');
        if (network) {
            lines.push(`<div class="iaw-hint">${_('Supply here')}: ${network.troops} / ${network.ceiling}</div>`);
        }

        lines.push(this.supplyWarningHtml());
        lines.push(endOfferHtml(this.offerEnd, this.args.opponentOfferedEnd,
                    this.bga.gameui.gamedatas.finalSettling ?? true));

        this.moves.forEach((move, index) => {
            // The newest march flashes until the next action, so the thing you
            // just did is distinguishable from the pile of things you staged.
            const flash = index === this.moves.length - 1 ? ' class="iaw-flash"' : '';
            lines.push(`<div${flash}>${move.count} ${_('from')} <b>${this.townLabel(move.from)}</b>
                        ${_('to')} <b>${this.townLabel(move.to)}</b></div>`);
        });
        if (!this.moves.length) {
            lines.push(`<div>${_('No marches')}</div>`);
        }

        const looking = this.willLook();
        lines.push(`<div class="iaw-hint">${_('Troops that do not march read one card each, automatically, when you confirm.')}
                    ${looking.length
                        ? _('This turn they will read in') + ': ' + looking.map(id => this.townLabel(id)).join(', ')
                        : _('None of them are standing over a pile this turn.')}</div>`);

        if (this.step === 'starve') {
            this.starving().forEach(army => {
                const chosen = Object.entries(this.disband)
                    .filter(([townId, count]) => count > 0 && army.towns.includes(townId))
                    .map(([townId, count]) => `${count} ${_('at')} <b>${this.townLabel(townId)}</b>`);
                lines.push(`<div class="iaw-warning"><b>${this.armyLabel(army.towns)} ${_('Army')}</b>:
                    ${_('${chosen} of ${over} troops chosen to starve')
                        .replace('${chosen}', String(this.chosenIn(army.towns)))
                        .replace('${over}', String(army.over))}${chosen.length ? ' — ' + chosen.join(', ') : ''}</div>`);
            });
            lines.push(`<div class="iaw-hint">${_('Click a red town to lose a troop there. Once an army\'s losses are all chosen, click a town again to give one back.')}</div>`);
        }

        if (this.step === 'move') {
            lines.push(this.source === null
                ? `<div class="iaw-hint">${_('Troops march one at a time: click a town and then a neighbour, or drag a troop across. Send a troop back where it came from to take its march back.')}</div>`
                : `<div class="iaw-hint">${_('Click a neighbour to send one troop there.')}
                   ${_('Click')} <b>${this.townLabel(this.source)}</b> ${_('again to put it down.')}</div>`);
        }

        return lines.join('');
    }

    /**
     * What the turn being staged does to supply, judged on the board as it will
     * stand once it is committed — massing changes which towns are occupied, so
     * it changes the networks and not merely their load.
     *
     * The distinction that matters is whether a network is already under
     * notice. One that has just gone short is only marked; one that was marked
     * last turn loses its excess at the end of this one.
     */
    private supplyWarningHtml(): string {
        const over = this.game.board.overSupplied(townId => this.projected(townId));
        if (!over.length) {
            return '';
        }

        return over.map(network => {
            const where = network.towns.map(id => this.townLabel(id)).join(', ');
            return network.warned
                ? `<div class="iaw-warning"><b>${network.over} ${_('troops starve at the end of this turn')}</b>
                   — ${where} ${_('cannot feed them. Take ground or spread out to stop it, or you will choose which go when you confirm.')}</div>`
                : `<div class="iaw-warning">${network.over} ${_('troops are short of supply')}
                   — ${where}. ${_('They starve at the end of your next turn unless the line is repaired.')}</div>`;
        }).join('');
    }

    private buttons(): void {
        this.bga.statusBar.removeActionButtons();

        if (this.step === 'build') {
            this.bga.statusBar.addActionButton(_('Done building'), () => {
                this.step = 'move';
                this.refresh();
            });
            this.bga.statusBar.addActionButton(_('Reset'), () => {
                this.reset();
                this.refresh();
            }, { color: 'secondary' });
            return;
        }

        if (this.step === 'starve') {
            if (!this.unchosen()) {
                this.bga.statusBar.addActionButton(_('Confirm turn'), () => this.commit());
            }
            this.bga.statusBar.addActionButton(_('Back to marching'), () => {
                this.step = 'move';
                this.disband = {};
                this.refresh();
            }, { color: 'secondary' });
            return;
        }

        // An army already under notice and still short means the Empire has to
        // say where the loss falls before the turn can go.
        this.bga.statusBar.addActionButton(_('Confirm turn'), () => {
            if (this.starving().length) {
                this.step = 'starve';
                this.source = null;
                this.disband = {};
                this.refresh();
                return;
            }
            this.commit();
        });

        if (this.buildable().length) {
            this.bga.statusBar.addActionButton(_('Build…'), () => {
                this.step = 'build';
                this.source = null;
                this.refresh();
            }, { color: 'secondary' });
        }

        this.bga.statusBar.addActionButton(_('Reset'), () => {
            this.reset();
            this.refresh();
        }, { color: 'secondary' });

        this.bga.statusBar.addActionButton(endOfferLabel(this.offerEnd), () => {
            this.offerEnd = !this.offerEnd;
            this.refresh();
        }, { color: 'secondary' });
    }

    private townLabel(townId: string): string {
        return this.bga.gameui.gamedatas.scenario.towns[townId].label;
    }

    // -- sending ------------------------------------------------------------

    private commit(): void {
        this.bga.actions.performAction('actCommitTurn', {
            produce: JSON.stringify(this.produce),
            moves: JSON.stringify(this.moves),
            offerEnd: this.offerEnd ? '1' : '0',
            // Every troop a starving army loses, chosen in the Starve step. The
            // server refuses a turn whose choice is not the whole shortfall.
            disband: JSON.stringify(this.step === 'starve' ? this.disband : {}),
        });
    }
}
