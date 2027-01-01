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
 * The board: square tiles laid edge to edge from the map's grid, and each town
 * showing what the viewing player is entitled to see. Two locations are
 * adjacent exactly when their tiles touch, so there are no roads to draw.
 *
 * This class only draws. It never decides what is legal and never talks to the
 * server — the state classes do that and tell it what to highlight.
 */

import { presenceHtml } from "./presence";

/**
 * A location is a square tile, and tiles touch: adjacency is two tiles sharing
 * an edge, the way printed tiles lie on a table. The grid comes from the map,
 * so nothing here may assume three columns, four rows or twelve towns.
 *
 * A tile is a fixed size, whatever it is holding. It used to grow as troops,
 * supply and cards arrived, so the map rearranged itself as the game went on.
 */
const TILE = 120;

/**
 * The silhouette keeps its own 120x104 proportions at the top of the tile
 * rather than being stretched to a square — img/town.svg and city.svg put the
 * roof's shoulder at y = 26 of 104, and the tile's padding depends on it. The
 * 16px left underneath is where arriving agents sit and where a sideways march
 * crosses into the next tile.
 */
const FRAME_HEIGHT = 104;

/** Table showing round the edge of the tiles. */
const PADDING = 14;

/**
 * A march is a short arrow straddling the edge two tiles share, this far
 * either side of it. Long enough to read as a direction, short enough to stay
 * off the garrison and the stacks, which are the numbers that matter.
 */
const ARROW_HALF = 22;

/**
 * The arrowhead's length, in board pixels. The shaft stops this short of the
 * tip and the head is drawn from there, base on the shaft's end: a shaft run
 * all the way to the point pokes its square end out either side of it.
 */
const ARROW_HEAD = 18;

/**
 * Hide the Empire's supply arithmetic inside the town boxes.
 *
 * A build-time switch rather than a preference: it is here so the fuller
 * version can be brought back in a line, not because it is a choice anybody
 * makes often. What goes is the network badge (troops/ceiling) and the town's
 * own contribution — the two lines nobody was reading. Nothing is lost that is
 * not said elsewhere: the army list beside the board carries each network's
 * numbers and turns red over the ceiling, and troops under notice still pulse
 * with what they are about to lose.
 */
const MINIMAL_TOWNS = true;

/** The drag data type a troop travels in, distinct from a card's text/plain. */
const TROOP_DRAG_TYPE = 'application/x-iaw-troop';

export class BoardView {
    private towns: Record<string, TownView>;

    /** The outlines, once img/town.svg, city.svg and pawn.svg have loaded. */
    private frames: { town: string; city: string; pawn: string } | null = null;
    private clickHandler: (townId: string) => void = () => {};
    private stackHandler: (townId: string, faceUp: boolean) => void = () => {};
    private troopHandler: (townId: string) => void = () => {};
    private dropHandler: ((townId: string, cardId: number) => void) | null = null;
    private troopDropHandler: ((from: string, to: string) => void) | null = null;

    /**
     * The troops each town will hold once the turn being staged is applied, or
     * null when nothing is being staged. While it is set, everything about
     * supply — the networks on the tiles, the army list, who is starving — is
     * drawn from the board as it *will* stand, so a march that repairs a line
     * or cuts one shows at once rather than after the turn is sent.
     */
    private projection: ((townId: string) => number) | null = null;

    /** Whether a garrison's pawn can be picked up and dragged to a neighbour. */
    private troopsDraggable = false;
    private troopDragSource: string | null = null;
    private troopDragStartHandler: (from: string) => void = () => {};
    private troopDragEndHandler: () => void = () => {};

    /** Called after any redraw, so the panels beside the board can follow. */
    private changeHandler: () => void = () => {};

    /** Town id => cards the Insurgency is staging for it this turn. */
    private cardDelta: Record<string, number> = {};

    /** Signed troop changes being staged, shown on the troop badge as 2+1. */
    private troopDelta: Record<string, number> = {};

    /**
     * Town id => troops about to be built there.
     *
     * Kept apart from `troopDelta` because a build and a march are different
     * events that used to add up to one number: Everlan raising a troop while
     * three marched out read as "-2", and the build — the thing you had just
     * chosen — vanished into the arithmetic.
     */
    private buildDelta: Record<string, number> = {};

    /**
     * Town id => troops the Empire is choosing to lose there to starvation,
     * while its turn's Starve step is open. Drawn as the red "−N" beside the
     * garrison; outside that step nothing is ever drawn there, because where a
     * loss falls is the player's choice and not the board's forecast.
     */
    private lossDelta: Record<string, number> = {};

    /** Cards drawn above a town: staged this turn, or placed on the last one. */
    private overlay: Record<string, OverlayCard[]> = {};
    private overlayGhost = false;
    /** Town id => troops the opponent built there on their last turn. */
    private ghostBuilt: Record<string, number> = {};

    /**
     * The town resolved most recently. Only it keeps its result line: the
     * numbers are there for whoever missed the announcement, and once another
     * town has been decided they are old news taking up the box.
     */
    private lastResolved: string | null = null;

    constructor(
        private container: HTMLElement,
        private scenario: ScenarioView,
        towns: Record<string, TownView>,
        private viewerSide: Side | null,
        /** Game option 107: a won town can be retaken, and its supply defends it. */
        private counterforce: boolean = false,
    ) {
        this.towns = towns;
    }

    // -- building -----------------------------------------------------------

    render(): void {
        const definitions = Object.values(this.scenario.towns);
        // Sized from the grid the map actually has. An empty cell has no town
        // and draws nothing: it is bare table, not a missing tile.
        const columns = Math.max(...definitions.map(t => t.x)) + 1;
        const rows = Math.max(...definitions.map(t => t.y)) + 1;
        const width = columns * TILE + PADDING * 2;
        const height = rows * TILE + PADDING * 2;

        // The tiles share one wrapper so they cast one shadow, as a single
        // layer lying on the table; a shadow per tile would fall across its
        // neighbours and draw a seam where there is only a join.
        this.container.innerHTML = `
            <div id="iaw-board" style="width:${width}px;height:${height}px">
                <div id="iaw-tiles">
                    ${definitions.map(town => this.townHtml(town)).join('')}
                </div>
                ${this.arrowsSvg(width, height)}
                <div id="iaw-overlays"></div>
            </div>
        `;

        definitions.forEach(town => {
            const element = document.getElementById(this.townElementId(town.id));
            if (!element) {
                return;
            }

            element.addEventListener('click', event => {
                // A stack opens itself rather than selecting the town under it.
                const target = event.target as HTMLElement;

                const stack = target?.closest('.iaw-stack.clickable') as HTMLElement | null;
                if (stack) {
                    event.stopPropagation();
                    this.stackHandler(stack.dataset.stack!, stack.dataset.face === 'up');
                    return;
                }

                // Most specific target wins. Opening a card you did not want
                // costs a dismissal; taking an action you did not want can cost
                // the whole turn, so the cheap mistake is the one to prefer.
                // While troops can be marched, the pawn is the thing you pick
                // up, so a click on it is a click on its town.
                const troops = target?.closest('.iaw-troops.clickable') as HTMLElement | null;
                if (troops && !this.troopsDraggable) {
                    event.stopPropagation();
                    this.troopHandler(troops.dataset.troop!);
                    return;
                }

                this.clickHandler(town.id);
            });

            // Cards can be dragged onto a town as well as clicked into one.
            // Dragging is what people expect of a hand; clicking is what works
            // on a touchscreen, so both are supported.
            // A troop is dragged by its pawn, one at a time, the way it is
            // moved on a table. The source rides in its own data type so a
            // card dragged from the hand is never mistaken for one.
            element.addEventListener('dragstart', event => {
                const pawn = (event.target as HTMLElement)?.closest('.iaw-troops') as HTMLElement | null;
                if (!pawn || !this.troopsDraggable) {
                    return;
                }
                (event as DragEvent).dataTransfer?.setData(TROOP_DRAG_TYPE, pawn.dataset.troop!);
                this.troopDragSource = pawn.dataset.troop!;
                this.troopDragStartHandler(pawn.dataset.troop!);
            });
            element.addEventListener('dragend', () => {
                this.troopDragSource = null;
                this.troopDragEndHandler();
            });

            element.addEventListener('dragover', event => {
                if (this.troopDragSource !== null) {
                    if (this.troopDropHandler && element.classList.contains('selectable')) {
                        event.preventDefault();
                        element.classList.add('drag-over');
                    }
                    return;
                }
                if (this.dropHandler && element.classList.contains('selectable')) {
                    event.preventDefault();
                    element.classList.add('drag-over');
                }
            });
            element.addEventListener('dragleave', () => element.classList.remove('drag-over'));
            element.addEventListener('drop', event => {
                element.classList.remove('drag-over');
                const from = (event as DragEvent).dataTransfer?.getData(TROOP_DRAG_TYPE);
                if (from) {
                    event.preventDefault();
                    // The drop redraws the source tile, so its dragend fires on
                    // a node no longer in the page and never reaches us.
                    this.troopDragSource = null;
                    if (this.troopDropHandler && element.classList.contains('selectable')) {
                        this.troopDropHandler(from, town.id);
                    }
                    return;
                }
                if (!this.dropHandler || !element.classList.contains('selectable')) {
                    return;
                }
                event.preventDefault();
                const cardId = Number((event as DragEvent).dataTransfer?.getData('text/plain'));
                if (!Number.isNaN(cardId)) {
                    this.dropHandler(town.id, cardId);
                }
            });
        });

        this.updateAll();
    }

    /**
     * Marches are drawn on a layer of their own, above the tiles.
     *
     * The heads are sized in `userSpaceOnUse` rather than the default multiples
     * of stroke width, so the live and the ghost arrows get the same head
     * whatever their stroke. The ghost head is grey to match its line.
     */
    private arrowsSvg(width: number, height: number): string {
        const head = (id: string) => `
            <marker id="${id}" viewBox="0 0 10 10" refX="0" refY="5"
                    markerUnits="userSpaceOnUse"
                    markerWidth="${ARROW_HEAD}" markerHeight="${ARROW_HEAD}" orient="auto-start-reverse">
                <path d="M 0 0 L 10 5 L 0 10 z" />
            </marker>`;
        return `<svg id="iaw-arrows" width="${width}" height="${height}">
            <defs>${head('iaw-arrowhead')}${head('iaw-arrowhead-ghost')}</defs>
            <g id="iaw-ghost-arrows"></g>
            <g id="iaw-move-arrows"></g>
        </svg>`;
    }

    private townHtml(town: TownDef): string {
        return `
            <div id="${this.townElementId(town.id)}" class="iaw-town"
                 style="left:${this.tileLeft(town.x)}px;top:${this.tileTop(town.y)}px">
                <div class="iaw-town-frame">${this.frameSvg(town)}</div>
                <div class="iaw-town-supply"></div>
                <div class="iaw-town-name"></div>
                <div class="iaw-town-result"></div>
                <div class="iaw-town-body">
                    <div class="iaw-town-rebel"></div>
                    <div class="iaw-town-empire"></div>
                </div>
            </div>
        `;
    }

    /**
     * Load the two silhouettes and redraw with them.
     *
     * They are fetched rather than built from coordinates in here so they can
     * be edited in a drawing app: img/town.svg and img/city.svg are ordinary
     * files. Until they arrive the board draws a plain box, so a failed fetch
     * costs the shape and nothing else.
     */
    async loadFrames(): Promise<void> {
        const read = async (name: string): Promise<string> => {
            const response = await fetch(`${g_gamethemeurl}img/${name}.svg`);
            return this.frameMarkup(await response.text());
        };

        try {
            this.frames = {
                town: await read('town'),
                city: await read('city'),
                pawn: await read('pawn'),
            };
        } catch (error) {
            console.warn('iaw: town frames could not be loaded', error);
            return;
        }

        Object.values(this.scenario.towns).forEach(town => {
            const element = document.getElementById(this.townElementId(town.id));
            const frame = element?.querySelector('.iaw-town-frame') as HTMLElement;
            if (frame) {
                frame.innerHTML = this.frameSvg(town);
            }
        });
        // The pawns are drawn as part of the troop badge, so redraw those too.
        this.updateAll();
    }

    /**
     * The file's <svg> element, stretched to the box and wired to the town's
     * colours.
     *
     * preserveAspectRatio="none" is what lets the drawing be any size: it is
     * squashed to the town box whatever its viewBox says. The stroke would be
     * squashed with it, which is what non-scaling-stroke in the CSS prevents.
     *
     * The colours cannot be done in CSS. A drawing app writes them as inline
     * style attributes, and an inline style beats any stylesheet rule — the
     * first hand-written frames used presentation attributes, which do not, so
     * the CSS worked until a real drawing replaced them. Rewriting the markup
     * is the only thing that reaches them both.
     *
     * The convention: **white and black are the game's colours** and become the
     * fill and stroke of whoever holds the town. Anything drawn in another
     * colour — a gradient, a detail line, fill:none — is left exactly as it is.
     * So a silhouette drawn in plain black on white just works, and detail can
     * opt out by not being black or white.
     */
    private frameMarkup(file: string): string {
        const start = file.indexOf('<svg');
        const end = file.lastIndexOf('</svg>');
        if (start === -1 || end === -1) {
            return '';
        }

        const white = /(fill\s*[:=]\s*"?)(#fff(?:fff)?|white)\b/gi;
        const black = /(stroke\s*[:=]\s*"?)(#000(?:000)?|black)\b/gi;

        return file.slice(start, end + '</svg>'.length)
            .replace(/\swidth="[^"]*"/, '')
            .replace(/\sheight="[^"]*"/, '')
            .replace(white, '$1var(--art-fill)')
            .replace(black, '$1var(--art-stroke)')
            .replace('<svg', '<svg preserveAspectRatio="none"');
    }

    /** The pawn markup, or nothing if the file has not arrived yet. */
    pawnSvg(): string {
        return this.frames ? this.frames.pawn : '';
    }

    /**
     * The two silhouettes, for anything outside the board that needs to show
     * what a town looks like — the help legend draws the real files rather than
     * a picture of them, so it cannot drift from the board.
     */
    townSvg(): string {
        return this.frames ? this.frames.town : '';
    }

    citySvg(): string {
        return this.frames ? this.frames.city : '';
    }

    /** A production town is drawn as a skyline, everything else as a hut. */
    private frameSvg(town: TownDef): string {
        if (!this.frames) {
            return '';
        }
        return town.production > 0 ? this.frames.city : this.frames.town;
    }

    private tileLeft(column: number): number {
        return PADDING + column * TILE;
    }

    private tileTop(row: number): number {
        return PADDING + row * TILE;
    }

    private townElementId(townId: string): string {
        return `iaw-town-${townId}`;
    }

    /**
     * The Empire's supply networks, worked out from the board rather than sent.
     * A town is in a network if the Empire stands in it; two occupied towns are
     * linked if the map links them. Computing it here keeps it correct after any
     * notification without anything having to be kept in step.
     */
    networks(troopsIn: (townId: string) => number = id => this.troopsNow(id)): string[][] {
        const occupied = new Set(
            Object.keys(this.towns).filter(id => troopsIn(id) > 0),
        );

        const seen = new Set<string>();
        const found: string[][] = [];

        occupied.forEach(start => {
            if (seen.has(start)) {
                return;
            }
            const network: string[] = [];
            const frontier = [start];
            seen.add(start);

            while (frontier.length) {
                const current = frontier.pop();
                network.push(current);
                this.scenario.towns[current].neighbors.forEach(neighbor => {
                    if (occupied.has(neighbor) && !seen.has(neighbor)) {
                        seen.add(neighbor);
                        frontier.push(neighbor);
                    }
                });
            }
            found.push(network);
        });

        return found;
    }

    /**
     * What a town gives the Empire, which is nothing once the rebels have won
     * it. An Insurgency victory denies the ground permanently: the Empire may
     * garrison it and hold a line through it, but it will never feed one.
     */
    supplyOf(townId: string): number {
        const town = this.towns[townId];
        if (town.resolved && town.winner === 'insurgency') {
            return 0;
        }
        return this.scenario.towns[townId].supply;
    }

    /**
     * How many troops the army holding this town is under notice to lose: the
     * sum of the server's forecast over the whole network. The forecast names
     * towns, but only its total means anything once the Empire chooses where
     * the loss falls, and the total is the same whichever towns it names.
     */
    armyStarving(townId: string): number {
        const network = this.networks().find(n => n.includes(townId));
        return network ? this.supplyState(network).starving : 0;
    }

    /** Troops in a town now: as staged, while a turn is being staged. */
    troopsNow(townId: string): number {
        return this.projection ? this.projection(townId) : this.towns[townId].troops;
    }

    isProjecting(): boolean {
        return this.projection !== null;
    }

    /**
     * Show supply against the board as a turn being staged will leave it, or
     * pass null to go back to the board as it stands.
     */
    setProjection(troopsIn: ((townId: string) => number) | null): void {
        this.projection = troopsIn;
        this.updateAll();
    }

    /**
     * What a network's supply means for it: how far over its ceiling it is,
     * how many troops will starve, and whether it is only now going short.
     *
     * Without a projection this is the server's forecast, the marks it left on
     * the towns at the end of the Empire's last turn. With one it is worked out
     * here the way the engine will work it out when the turn is sent
     * (`required_losses` and `_attrition` in sim/engine.py): a network carrying
     * a mark in any of its towns that is still over its ceiling loses the
     * excess at the end of this turn; one that is over without a mark is put
     * under notice instead; one that is under its ceiling is clear, mark or no
     * mark, because the mark is a forecast rather than a reservation.
     */
    supplyState(network: string[]): { over: number; starving: number; goingShort: number } {
        const supply = network.reduce((total, id) => total + this.supplyOf(id), 0);
        const ceiling = Math.floor(supply / this.scenario.supplyPerTroop);
        const over = network.reduce((total, id) => total + this.troopsNow(id), 0) - ceiling;

        if (!this.projection) {
            const marked = network.reduce((total, id) => total + (this.towns[id].starving ?? 0), 0);
            return { over, starving: marked, goingShort: 0 };
        }

        const warned = network.some(id => this.towns[id].starving > 0);
        return {
            over,
            starving: warned && over > 0 ? over : 0,
            goingShort: !warned && over > 0 ? over : 0,
        };
    }

    /** @param losses town id => troops chosen to starve there this turn */
    setLossDelta(losses: Record<string, number>): void {
        this.lossDelta = losses;
        this.updateAll();
    }

    /**
     * Mark the towns a starvation loss may be taken from, in red rather than
     * the blue every other choice uses: this is the one choice on the board
     * that only costs. Pass an empty list to clear it.
     */
    setStarveChoices(townIds: string[]): void {
        Object.keys(this.scenario.towns).forEach(townId => {
            document.getElementById(this.townElementId(townId))
                ?.classList.toggle('starve-choice', townIds.includes(townId));
        });
    }

    /**
     * The ceiling and load of the network a town belongs to, if any.
     *
     * `troopsIn` lets a turn being staged ask the question of the board as it
     * *will* stand rather than as it stands: massing changes which towns are
     * occupied, so it changes the networks themselves, not just their load.
     */
    networkOf(
        townId: string,
        troopsIn: (id: string) => number = id => this.troopsNow(id),
    ): { towns: string[]; ceiling: number; troops: number } | null {
        const network = this.networks(troopsIn).find(n => n.includes(townId));
        if (!network) {
            return null;
        }
        const supply = network.reduce((total, id) => total + this.supplyOf(id), 0);
        return {
            towns: network,
            ceiling: Math.floor(supply / this.scenario.supplyPerTroop),
            troops: network.reduce((total, id) => total + troopsIn(id), 0),
        };
    }

    /**
     * Every Empire network that cannot feed what is standing in it, given a
     * board that may still be being staged.
     *
     * `warned` is whether the network is already under notice: a network that
     * has only just gone short is marked at the end of this turn and starves at
     * the end of the next one, so the two say very different things to a player.
     */
    overSupplied(
        troopsIn: (id: string) => number = id => this.troopsNow(id),
    ): { towns: string[]; over: number; warned: boolean }[] {
        return this.networks(troopsIn)
            .map(network => {
                const supply = network.reduce((total, id) => total + this.supplyOf(id), 0);
                const ceiling = Math.floor(supply / this.scenario.supplyPerTroop);
                return {
                    towns: network,
                    over: network.reduce((total, id) => total + troopsIn(id), 0) - ceiling,
                    warned: network.some(id => this.towns[id].starving > 0),
                };
            })
            .filter(network => network.over > 0);
    }

    // -- updating -----------------------------------------------------------

    setTowns(towns: Record<string, TownView>): void {
        this.towns = towns;
        this.updateAll();
    }

    getTown(townId: string): TownView {
        return this.towns[townId];
    }

    allTowns(): Record<string, TownView> {
        return this.towns;
    }

    updateAll(): void {
        Object.keys(this.towns).forEach(townId => this.updateTown(townId));
        this.updateNetworks();
    }

    /**
     * Draw the Empire's supply networks on the tiles themselves.
     *
     * The roads used to carry this — a road was purple when the Empire held
     * both ends — and with the roads gone it falls to the ground of the tile:
     * every occupied tile is tinted, and a purple line runs round the outside
     * of each network but not across the joins inside it. Two occupied tiles
     * that touch are by definition one network, so a region of tint with one
     * outline round it *is* one army, and a cut line shows as the outline
     * closing across the gap.
     */
    private updateNetworks(): void {
        // A network over its ceiling is outlined in red rather than purple,
        // whether it is starving this turn or only going short: either way the
        // outline is where a player looks to see which army is in trouble.
        const shortTowns = new Set(this.overSupplied().flatMap(network => network.towns));

        Object.values(this.scenario.towns).forEach(town => {
            const element = document.getElementById(this.townElementId(town.id));
            if (!element) {
                return;
            }
            const occupied = this.towns[town.id] !== undefined && this.troopsNow(town.id) > 0;
            element.classList.toggle('in-network', occupied);
            element.classList.toggle('net-short', occupied && shortTowns.has(town.id));

            // An edge is outer when the tile across it is not in the network:
            // empty table, the board's edge, or a tile with no troops.
            const sides: [string, number, number][] = [
                ['net-n', 0, -1], ['net-e', 1, 0], ['net-s', 0, 1], ['net-w', -1, 0],
            ];
            sides.forEach(([name, dx, dy]) => {
                const across = this.townAt(town.x + dx, town.y + dy);
                const joined = across !== null
                    && town.neighbors.includes(across)
                    && this.towns[across] !== undefined
                    && this.troopsNow(across) > 0;
                element.classList.toggle(name, occupied && !joined);
            });
        });
    }

    /** The town on a grid cell, or null for an empty cell or off the board. */
    private townAt(x: number, y: number): string | null {
        const found = Object.values(this.scenario.towns).find(town => town.x === x && town.y === y);
        return found ? found.id : null;
    }

    updateTown(townId: string): void {
        const town = this.towns[townId];
        const element = document.getElementById(this.townElementId(townId));
        if (!town || !element) {
            return;
        }

        element.classList.toggle('resolved', town.resolved);
        element.classList.toggle('empire-held', town.resolved && town.winner === 'empire');
        element.classList.toggle('insurgency-held', town.resolved && town.winner === 'insurgency');

        const definition = this.scenario.towns[townId];
        const denied = town.resolved && town.winner === 'insurgency';

        // The production mark sits beside the name rather than in the body,
        // which is now divided by side and has no room for anything neutral.
        const name = element.querySelector('.iaw-town-name') as HTMLElement;
        name.innerHTML = `${definition.production > 0 && !denied
            ? `<span class="iaw-produce" title="${_('Can build troops')}">&#128296;</span>`
            : ''}${definition.label}`;

        // Rebels down the left, Empire down the right, so which side a number
        // belongs to can be read off the board without reading the number.
        // What happened here, kept on the board rather than only announced.
        // The pop-up says it once, and in a turn-based game you often arrive
        // after it played — the same argument that made the opponent's last turn
        // persistent instead of animated.
        // The location's own supply, small in the corner, as it would be
        // printed on a tile: a property of the place, shown whether or not
        // anybody holds it. Nothing once the rebels have won it.
        const supply = element.querySelector('.iaw-town-supply') as HTMLElement;
        //
        // Under Counterforce the same number defends whoever holds the town, so
        // it stays on the board after the rebels win it, in their colour.
        const digsIn = this.counterforce && town.resolved;
        supply.textContent = String(digsIn ? definition.supply : this.supplyOf(townId));
        supply.classList.toggle('denied', denied && !digsIn);
        supply.classList.toggle('rebel-defence', denied && digsIn);
        supply.title = digsIn
            ? (denied
                ? _('Defence: added to the Rebels\' presence if this location is fought over. Supplies the Empire nothing')
                : _('Supply this location gives the Empire, and defence: added to its presence if this location is fought over'))
            : denied
                ? _('Taken by the Rebels: supplies the Empire nothing')
                : _('Supply this location gives the Empire');

        const result = element.querySelector('.iaw-town-result') as HTMLElement;
        result.innerHTML = this.resultHtml(townId, town);

        const rebel = element.querySelector('.iaw-town-rebel') as HTMLElement;
        rebel.innerHTML = this.faceDownHtml(townId, town) + this.faceUpHtml(town);

        const empire = element.querySelector('.iaw-town-empire') as HTMLElement;
        empire.innerHTML = this.troopsHtml(townId, town) + this.supplyHtml(townId, town, denied);

        this.changeHandler();
    }

    /**
     * The two presences a resolution was decided on, side by side, on the most
     * recently resolved town only. Kept for the rest of the game on every town,
     * they were clutter nobody read, and they forced the garrison small.
     *
     * It reads left to right in the same order as the rest of the box — rebels,
     * then Empire — so which pip is whose needs no label.
     */
    private resultHtml(townId: string, town: TownView): string {
        if (!town.resolved || townId !== this.lastResolved) {
            return '';
        }
        return `<div class="iaw-result-line" title="${
                _('How this location was decided: rebel presence against Empire presence')}"
            >${presenceHtml(town.resolvedCardPresence)}<span class="iaw-result-dash"
            >&ndash;</span>${presenceHtml(town.resolvedTroopPresence)}</div>`;
    }

    /**
     * The garrison: a pawn and a count, with what this turn would change and
     * what is about to starve.
     *
     * A live town draws the pawn large with its presence underneath, which uses
     * the height of the Empire's column rather than the width of a single line.
     * The town carrying the **result line** draws it small and inline instead:
     * the result is the thing worth reading there, and the two together do not
     * fit in a fixed 104px box. Every other resolved town keeps the large token.
     */
    private troopsHtml(townId: string, town: TownView): string {
        const delta = this.troopDelta[townId] ?? 0;
        const built = this.buildDelta[townId] ?? 0;
        if (town.troops === 0 && delta === 0 && built === 0) {
            return '';
        }

        const pawn = this.frames
            ? `<span class="iaw-pawn">${this.frames.pawn}</span>`
            : '';
        const compact = town.resolved && townId === this.lastResolved ? ' compact' : '';

        // The build is called out on its own, loudly: it is the one change on
        // the board the Empire *creates* rather than moves, and it is the step
        // being decided when it is shown. What is left of the delta is the
        // marching — arrivals less departures — and stays quiet.
        const raising = built === 0 ? ''
            : `<span class="iaw-build-delta" title="${_('Building here this turn')}"
                >+${built}</span>`;
        const marching = delta - built;
        const change = marching === 0 ? ''
            : `<span class="iaw-troop-delta">${marching > 0 ? '+' : '-'}${Math.abs(marching)}</span>`;
        // A garrison in an army under notice pulses, every garrison in it: the
        // warning belongs to the army, since the Empire chooses where the loss
        // falls. How many is on the army's entry in the list. The red "−N" is
        // drawn only for a loss actually being chosen, during the Starve step.
        const underNotice = this.armyStarving(townId) > 0;
        const losing = this.lossDelta[townId] ?? 0;
        const doomed = losing > 0
            ? `<span class="iaw-troops-doomed" title="${_('Chosen to starve this turn')}">&minus;${losing}</span>`
            : '';

        const draggable = this.troopsDraggable && this.troopsNow(townId) > 0;
        return `<div class="iaw-troops clickable${compact}${underNotice ? ' starving' : ''}"
                 data-troop="${townId}"${draggable ? ' draggable="true"' : ''}
                 >${pawn}<span class="iaw-garrison-row">${this.garrisonHtml(town.troops)}<span
                 class="iaw-troop-marks">${change}${raising}${doomed}</span></span></div>`;
    }

    /**
     * The garrison, as the number that decides the town.
     *
     * While a troop is worth 1 presence the count *is* the presence, so it is
     * drawn as a pip and there is only one number: the pawn already says these
     * are troops. The moment a troop is worth more the two part company and
     * both are wanted — how many pieces are standing there, and what they are
     * worth — so the plain count comes back with the pip beside it.
     */
    private garrisonHtml(troops: number): string {
        const each = this.scenario.unit.presence;
        if (each === 1) {
            return presenceHtml(troops, '', _('Presence this garrison carries'));
        }
        return `<span class="iaw-troop-count">${troops}</span>${
            presenceHtml(troops * each, '', _('Presence this garrison carries'))}`;
    }

    /**
     * Supply, as "troops standing / what this network holds" over "what this
     * town adds". The first line is the same for every town in a network, which
     * is what makes a network visible.
     */
    private supplyHtml(townId: string, town: TownView, denied: boolean): string {
        if (MINIMAL_TOWNS) {
            return '';
        }

        const network = this.networkOf(townId);
        if (!network) {
            return '';
        }

        return `<div class="iaw-supply${network.troops > network.ceiling ? ' over' : ''}"
                     title="${_('Troops standing, and what this network supports')}"
                  >${network.troops}/${network.ceiling}</div>
                <div class="iaw-contribution${denied ? ' denied' : ''}"
                     title="${denied
                         ? _('Taken by the Rebels: supplies nothing, builds nothing')
                         : _('What this town adds to the network')}"
                  >(${this.supplyOf(townId)})</div>`;
    }

    /**
     * The face-down stack: a height and nothing else.
     *
     * The Insurgency is still *sent* the faces — it placed the cards, and the
     * server has no reason to withhold them — but nobody is shown them. Once a
     * card is down it is down, for the player who put it there as much as for
     * the one who has to guess, and remembering the board is part of the game.
     */
    private faceDownHtml(townId: string, town: TownView): string {
        const delta = this.cardDelta[townId] ?? 0;
        if (town.pileSize === 0 && delta === 0) {
            return '';
        }

        // The rebels see the total of their own pile; everyone else gets a "?".
        // Showing the unknown as a symbol rather than an absence says what the
        // Empire is missing, instead of leaving a gap it has to interpret.
        const mine = this.viewerSide === 'insurgency';
        const total = mine
            ? String(town.pile.reduce((sum, card) => sum + (card.presence ?? 0), 0))
            : '?';

        // Beside the pile, not across the bottom of the box: the change reads
        // against the number it changes, exactly as the garrison's does on the
        // Empire side. A town with no pile yet still shows the marker, or the
        // first card placed anywhere would land invisibly.
        const stack = town.pileSize > 0
            ? `<span class="iaw-stack face-down clickable" data-stack="${townId}"
                     data-face="down"
                     title="${town.pileSize} ${_('face down')} — ${_('click to see the pile in order')}"
                ><span class="iaw-stack-count">${town.pileSize}</span
                >${presenceHtml(total, '', mine
                    ? _('Presence in this pile')
                    : _('Presence in this pile: not yours to know'))}</span>`
            : '';
        const change = delta === 0 ? ''
            : `<span class="iaw-card-delta"
                     title="${_('Agents you are placing here this turn')}">+${delta} ${
                        delta === 1 ? _('card') : _('cards')}</span>`;

        return `<div class="iaw-pile-line${delta === 0 ? '' : ' staging'}">${stack}${change}</div>`;
    }

    /**
     * The face-up stack: how many, and what they add up to.
     *
     * The sum is the whole reason the Empire looks, so it is on the stack
     * rather than left to be worked out; the individual values are on the
     * tooltip for anyone who wants to check the arithmetic. Everything here is
     * public — face-up cards are on the table.
     */
    private faceUpHtml(town: TownView): string {
        const cards = town.revealed;
        if (cards.length === 0) {
            return '';
        }

        const values = cards.map(card => card.presence ?? 0);
        const total = values.reduce((sum, value) => sum + value, 0);

        return `<span class="iaw-stack face-up clickable" data-stack="${town.id}"
                      data-face="up"
                      title="${_('Face up')}: ${values.join(', ')} — ${_('click to see them in order')}"
                 ><span class="iaw-stack-count">${cards.length}</span
                 >${presenceHtml(total, '', _('Presence turned face up here'))}</span>`;
    }

    // -- interaction --------------------------------------------------------

    onTownClick(handler: (townId: string) => void): void {
        this.clickHandler = handler;
    }

    /**
     * A click on either of a town's stacks, which opens it rather than
     * selecting the town. Bound once on the board and delegated, because the
     * stacks are rewritten on every update.
     */
    onStackClick(handler: (townId: string, faceUp: boolean) => void): void {
        this.stackHandler = handler;
    }

    /** A click on a garrison, which explains the troop rather than the town. */
    onTroopClick(handler: (townId: string) => void): void {
        this.troopHandler = handler;
    }

    /**
     * Anything drawn from the board but living outside it — the army list —
     * redraws through here. Called once per town update, so it runs a dozen
     * times on a full refresh; it is a couple of small innerHTML writes and
     * idempotent, which is cheaper than working out when it is really needed.
     */
    onBoardChanged(handler: () => void): void {
        this.changeHandler = handler;
    }

    /**
     * The Empire's armies: one per supply network, named for the town holding
     * most of it.
     *
     * The name breaks ties by hashing the network's membership rather than by
     * picking the alphabetically first town, which would mean the same name
     * forever. Hashing keeps it stable while the army is — a name that changed
     * on every redraw would be unreadable — and shuffles it when the army does.
     */
    armies(): ArmyView[] {
        return this.networks().map(towns => {
            const most = Math.max(...towns.map(id => this.troopsNow(id)));
            const tied = towns.filter(id => this.troopsNow(id) === most).sort();
            const seed = [...towns].sort().join('|');
            let hash = 0;
            for (let i = 0; i < seed.length; i++) {
                hash = (hash * 31 + seed.charCodeAt(i)) | 0;
            }

            const troops = towns.reduce((total, id) => total + this.troopsNow(id), 0);
            const state = this.supplyState(towns);
            const supply = towns.reduce((total, id) => total + this.supplyOf(id), 0);

            return {
                name: this.scenario.towns[tied[Math.abs(hash) % tied.length]].label,
                towns,
                troops,
                supplyUsed: troops * this.scenario.supplyPerTroop,
                supplyAvailable: supply,
                supplyTowns: towns.filter(id => this.supplyOf(id) > 0).length,
                starving: state.starving,
                goingShort: state.goingShort,
            };
        });
    }

    /**
     * Light up one supply network on the map, in the Empire's purple.
     *
     * Hovering an entry in the army list is the only way to ask "which of these
     * tiles is *this* army?", and a split line is exactly when that question is
     * worth asking. Pass an empty list to clear it. The tiles it lights are
     * already tinted as a network, so this deepens rather than colours, and
     * nothing else on the board is dimmed.
     */
    setArmyHighlight(townIds: string[]): void {
        const inArmy = new Set(townIds);

        Object.keys(this.scenario.towns).forEach(townId => {
            document.getElementById(this.townElementId(townId))
                ?.classList.toggle('army-hover', inArmy.has(townId));
        });
    }

    /**
     * Let garrisons be dragged to a neighbouring town. `onStart` is told which
     * town a drag began in, so the caller can mark where it may land; `onDrop`
     * gets the source and the town it was dropped on. Pass null to stop.
     */
    onTroopDrag(
        handlers: {
            onStart: (from: string) => void;
            onEnd: () => void;
            onDrop: (from: string, to: string) => void;
        } | null,
    ): void {
        this.troopsDraggable = handlers !== null;
        this.troopDragStartHandler = handlers?.onStart ?? (() => {});
        this.troopDragEndHandler = handlers?.onEnd ?? (() => {});
        this.troopDropHandler = handlers?.onDrop ?? null;
        this.updateAll();
    }

    /** Accept cards dragged from the hand. Pass null to stop accepting them. */
    onTownDrop(handler: ((townId: string, cardId: number) => void) | null): void {
        this.dropHandler = handler;
    }

    /**
     * The one town a resolution announcement is about, marked hard in red while
     * the announcement is up. Red is used nowhere else on the board except a
     * starving garrison, and that mark is small and local; this is meant to be
     * the only thing you can see.
     */
    setLastResolved(townId: string | null): void {
        const previous = this.lastResolved;
        this.lastResolved = townId || null;
        [previous, this.lastResolved].forEach(id => {
            if (id && this.towns[id]) {
                this.updateTown(id);
            }
        });
    }

    setResolving(townId: string | null): void {
        Object.keys(this.scenario.towns).forEach(id => {
            document.getElementById(this.townElementId(id))
                ?.classList.toggle('resolving', id === townId);
        });
    }

    /** Highlight the towns a player may click right now. */
    setSelectable(townIds: string[]): void {
        Object.keys(this.scenario.towns).forEach(townId => {
            const element = document.getElementById(this.townElementId(townId));
            element?.classList.toggle('selectable', townIds.includes(townId));
        });
    }

    setSelected(townIds: string[]): void {
        Object.keys(this.scenario.towns).forEach(townId => {
            const element = document.getElementById(this.townElementId(townId));
            element?.classList.toggle('selected', townIds.includes(townId));
        });
    }

    /** @param delta town id => cards being staged onto that town this turn */
    setCardDelta(delta: Record<string, number>): void {
        this.cardDelta = delta;
        this.updateAll();
    }

    /**
     * Cards to draw above a town.
     *
     * Used twice: face up for what you are staging right now, and greyed for
     * what landed on the opponent's last turn. A card with a null presence is
     * drawn as a back, which is what the Empire sees of a rebel placement.
     */
    setOverlay(overlay: Record<string, OverlayCard[]>, ghost = false): void {
        this.overlay = overlay;
        this.overlayGhost = ghost;
        this.drawOverlay();
    }

    /**
     * Drawn on a layer of its own rather than inside the tile, because
     * `.iaw-town` clips its contents — the tile is a fixed size whatever it
     * holds, and these sit on top of it.
     */
    private drawOverlay(): void {
        const layer = document.getElementById('iaw-overlays');
        if (!layer) {
            return;
        }

        const townIds = new Set([
            ...Object.keys(this.overlay).filter(id => this.overlay[id].length > 0),
            ...Object.keys(this.ghostBuilt).filter(id => this.ghostBuilt[id] > 0),
        ]);

        layer.innerHTML = [...townIds]
            .map(townId => {
                const cards = this.overlay[townId] ?? [];
                const town = this.scenario.towns[townId];
                // On the strip of tile under the silhouette, straddling the
                // building's foot: on the boundary it reads as being *added*
                // rather than as part of the town, and it stays inside its own
                // tile — the tile below now touches this one.
                // Two different things share this layer, so they say which they
                // are: what you are placing now, and what landed last turn.
                const hint = this.overlayGhost
                    ? _('Played here on the last turn')
                    : _('You are placing these here this turn');

                return `<div class="iaw-town-overlay${this.overlayGhost ? ' ghost' : ''}"
                             style="left:${this.tileLeft(town.x) + TILE / 2}px;top:${
                                 this.tileTop(town.y) + FRAME_HEIGHT + 6}px"
                        >${cards.map(card => card.presence === null
                            ? `<span class="iaw-chip face-down" title="${hint}"></span>`
                            : presenceHtml(`+${card.presence}`, 'iaw-chip', hint)
                        ).join('')}${this.ghostPawnsHtml(townId)}</div>`;
            }).join('');
    }

    /**
     * The troops the opponent built on their last turn, as small faded pawns
     * where their cards would land — one per troop, on the same layer and in
     * the same place, since both say "this is new here".
     */
    setGhostBuilt(built: Record<string, number>): void {
        this.ghostBuilt = built;
        this.drawOverlay();
    }

    private ghostPawnsHtml(townId: string): string {
        const count = this.ghostBuilt[townId] ?? 0;
        return Array.from({ length: count }, () =>
            `<span class="iaw-chip iaw-chip-pawn" title="${_('Built here on the last turn')}">${this.pawnSvg()}</span>`,
        ).join('');
    }

    /**
     * Call attention to what the opponent just did: their arrows, cards and
     * built troops pulse until the player does anything at all.
     */
    setAttention(on: boolean): void {
        document.getElementById('iaw-board')?.classList.toggle('attention', on);
    }

    /**
     * Last turn's marches, drawn faded across the edges they crossed.
     *
     * A separate layer from the staging arrows so the two can be on screen at
     * once: what your opponent did, and what you are about to do in reply.
     */
    setGhostArrows(moves: StagedMove[]): void {
        this.drawArrows('iaw-ghost-arrows', moves);
    }

    /** @param delta town id => signed troop change being staged this turn */
    setTroopDelta(delta: Record<string, number>): void {
        this.troopDelta = delta;
        this.updateAll();
    }

    /** @param build town id => troops being raised there this turn */
    setBuildDelta(build: Record<string, number>): void {
        this.buildDelta = build;
        this.updateAll();
    }

    /**
     * Draw the marches being staged as arrows across the edges they cross, so
     * the plan is visible on the map rather than only in a list.
     */
    setMoveArrows(moves: StagedMove[]): void {
        this.drawArrows('iaw-move-arrows', moves);
    }

    private drawArrows(layerId: string, moves: StagedMove[]): void {
        const layer = document.getElementById(layerId);
        if (!layer) {
            return;
        }
        const ghost = layerId === 'iaw-ghost-arrows';

        layer.innerHTML = moves.map(move => {
            const from = this.scenario.towns[move.from];
            const to = this.scenario.towns[move.to];
            const anchor = this.crossing(from, to);
            const length = Math.hypot(to.x - from.x, to.y - from.y) || 1;
            const dx = (to.x - from.x) / length;
            const dy = (to.y - from.y) / length;

            const tail = { x: anchor.x - dx * ARROW_HALF, y: anchor.y - dy * ARROW_HALF };
            // Where the shaft ends and the head begins; the head reaches the tip.
            const shaftEnd = {
                x: anchor.x + dx * (ARROW_HALF - ARROW_HEAD),
                y: anchor.y + dy * (ARROW_HALF - ARROW_HEAD),
            };

            // The count rides on the arrow's tail, as a token on the shaft.
            // There is no gap between tiles any more to put it in, and beside
            // the arrow it would land on a garrison or a stack.
            const badge = { x: anchor.x - dx * 13, y: anchor.y - dy * 13 };
            const label = move.count > 1
                ? `<g class="iaw-move-count">
                       <circle cx="${badge.x}" cy="${badge.y}" r="8" />
                       <text x="${badge.x}" y="${badge.y}" dy="0.35em">${move.count}</text>
                   </g>`
                : '';
            return `<line class="iaw-move-arrow" x1="${tail.x}" y1="${tail.y}"
                          x2="${shaftEnd.x}" y2="${shaftEnd.y}"
                          marker-end="url(#${ghost ? 'iaw-arrowhead-ghost' : 'iaw-arrowhead'})" />${label}`;
        }).join('');
    }

    /**
     * Where a march between two touching tiles crosses their shared edge.
     *
     * A sideways march crosses at the middle of the tiles' height (2026-12-08;
     * it was low, in the strip under the silhouettes, which read as attached to
     * the bottom of the card rather than as going from one to the other). An up
     * or down march crosses right of centre, where one tile's strip meets the
     * other's roof and the name is clear of it. Anything not on the grid —
     * there should be nothing — falls back to the midpoint between centres.
     */
    private crossing(from: TownDef, to: TownDef): { x: number; y: number } {
        const centre = (town: TownDef) => ({
            x: this.tileLeft(town.x) + TILE / 2,
            y: this.tileTop(town.y) + TILE / 2,
        });
        const a = centre(from);
        const b = centre(to);
        const middle = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };

        if (from.y === to.y) {
            return middle;
        }
        if (from.x === to.x) {
            return { x: this.tileLeft(from.x) + TILE * 0.78, y: middle.y };
        }
        return middle;
    }

    clearInteraction(): void {
        this.dropHandler = null;
        this.cardDelta = {};
        this.troopDelta = {};
        this.buildDelta = {};
        this.lossDelta = {};
        this.setOverlay({});
        this.setMoveArrows([]);
        this.setStarveChoices([]);
        this.setSelectable([]);
        this.setSelected([]);
        this.updateAll();
    }

    neighborsOf(townId: string): string[] {
        return this.scenario.towns[townId].neighbors;
    }
}
