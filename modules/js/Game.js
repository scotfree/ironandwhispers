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
 *------
 * BGA framework: Gregory Isabelli & Emmanuel Colin & BoardGameArena
 * IronAndWhispers implementation : © Scot Free Kennedy
 *
 * This code has been produced on the BGA studio platform for use on http://boardgamearena.com.
 * See http://en.boardgamearena.com/#!doc/Studio for more information.
 * -----
 */
/**
 * A side's mark, drawn to the right of its name in a title: the Rebels' logo,
 * which is also the back of their cards, or the Empire's pawn.
 *
 * The logo is a background image, so it needs nothing from here. The pawn has
 * to be inlined to take its colours, and its file arrives after the first
 * paint, so an early mark is an empty box until `fillSideMarks` runs.
 */
function sideMark(side, pawnSvg = '') {
    if (side === null) {
        return '';
    }
    return `<span class="iaw-side-mark ${side}" aria-hidden="true">${side === 'empire' ? pawnSvg : ''}</span>`;
}
/** Draw the pawn into every mark that was put on the page before it loaded. */
function fillSideMarks(pawnSvg) {
    document.querySelectorAll('.iaw-side-mark.empire').forEach(mark => {
        mark.innerHTML = pawnSvg;
    });
}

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
 * Presence, drawn.
 *
 * Presence is the one quantity in the game — both sides accumulate it in a
 * town and the higher total wins — so it is drawn the same way wherever it is
 * read: a yellow disc with the number in it, black on gold, whether the
 * presence came from cards or from troops.
 *
 * The point is the contrast with a *count*. A pile of four cards worth three
 * between them shows two numbers side by side, and before this they looked
 * alike; now only one of them is a disc. A count of troops is deliberately
 * left plain for the same reason, even though at `unit.presence` 1 it happens
 * to equal the presence those troops carry — see `BoardView.troopsHtml`.
 */
function presenceHtml(value, extraClass = '', title = '') {
    return `<span class="iaw-presence${extraClass ? ` ${extraClass}` : ''}"${title ? ` title="${title}"` : ''}>${value}</span>`;
}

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
class BoardView {
    constructor(container, scenario, towns, viewerSide, 
    /** Game option 107: a won town can be retaken, and its supply defends it. */
    counterforce = false) {
        this.container = container;
        this.scenario = scenario;
        this.viewerSide = viewerSide;
        this.counterforce = counterforce;
        /** The outlines, once img/town.svg, city.svg and pawn.svg have loaded. */
        this.frames = null;
        this.clickHandler = () => { };
        this.stackHandler = () => { };
        this.troopHandler = () => { };
        this.dropHandler = null;
        this.troopDropHandler = null;
        /**
         * The troops each town will hold once the turn being staged is applied, or
         * null when nothing is being staged. While it is set, everything about
         * supply — the networks on the tiles, the army list, who is starving — is
         * drawn from the board as it *will* stand, so a march that repairs a line
         * or cuts one shows at once rather than after the turn is sent.
         */
        this.projection = null;
        /** Whether a garrison's pawn can be picked up and dragged to a neighbour. */
        this.troopsDraggable = false;
        this.troopDragSource = null;
        this.troopDragStartHandler = () => { };
        this.troopDragEndHandler = () => { };
        /** Called after any redraw, so the panels beside the board can follow. */
        this.changeHandler = () => { };
        /** Town id => cards the Insurgency is staging for it this turn. */
        this.cardDelta = {};
        /** Signed troop changes being staged, shown on the troop badge as 2+1. */
        this.troopDelta = {};
        /**
         * Town id => troops about to be built there.
         *
         * Kept apart from `troopDelta` because a build and a march are different
         * events that used to add up to one number: Everlan raising a troop while
         * three marched out read as "-2", and the build — the thing you had just
         * chosen — vanished into the arithmetic.
         */
        this.buildDelta = {};
        /**
         * Town id => troops the Empire is choosing to lose there to starvation,
         * while its turn's Starve step is open. Drawn as the red "−N" beside the
         * garrison; outside that step nothing is ever drawn there, because where a
         * loss falls is the player's choice and not the board's forecast.
         */
        this.lossDelta = {};
        /** Cards drawn above a town: staged this turn, or placed on the last one. */
        this.overlay = {};
        this.overlayGhost = false;
        /** Town id => troops the opponent built there on their last turn. */
        this.ghostBuilt = {};
        /**
         * The town resolved most recently. Only it keeps its result line: the
         * numbers are there for whoever missed the announcement, and once another
         * town has been decided they are old news taking up the box.
         */
        this.lastResolved = null;
        this.towns = towns;
    }
    // -- building -----------------------------------------------------------
    render() {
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
                const target = event.target;
                const stack = target?.closest('.iaw-stack.clickable');
                if (stack) {
                    event.stopPropagation();
                    this.stackHandler(stack.dataset.stack, stack.dataset.face === 'up');
                    return;
                }
                // Most specific target wins. Opening a card you did not want
                // costs a dismissal; taking an action you did not want can cost
                // the whole turn, so the cheap mistake is the one to prefer.
                // While troops can be marched, the pawn is the thing you pick
                // up, so a click on it is a click on its town.
                const troops = target?.closest('.iaw-troops.clickable');
                if (troops && !this.troopsDraggable) {
                    event.stopPropagation();
                    this.troopHandler(troops.dataset.troop);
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
                const pawn = event.target?.closest('.iaw-troops');
                if (!pawn || !this.troopsDraggable) {
                    return;
                }
                event.dataTransfer?.setData(TROOP_DRAG_TYPE, pawn.dataset.troop);
                this.troopDragSource = pawn.dataset.troop;
                this.troopDragStartHandler(pawn.dataset.troop);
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
                const from = event.dataTransfer?.getData(TROOP_DRAG_TYPE);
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
                const cardId = Number(event.dataTransfer?.getData('text/plain'));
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
    arrowsSvg(width, height) {
        const head = (id) => `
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
    townHtml(town) {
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
    async loadFrames() {
        const read = async (name) => {
            const response = await fetch(`${g_gamethemeurl}img/${name}.svg`);
            return this.frameMarkup(await response.text());
        };
        try {
            this.frames = {
                town: await read('town'),
                city: await read('city'),
                pawn: await read('pawn'),
            };
        }
        catch (error) {
            console.warn('iaw: town frames could not be loaded', error);
            return;
        }
        Object.values(this.scenario.towns).forEach(town => {
            const element = document.getElementById(this.townElementId(town.id));
            const frame = element?.querySelector('.iaw-town-frame');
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
    frameMarkup(file) {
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
    pawnSvg() {
        return this.frames ? this.frames.pawn : '';
    }
    /**
     * The two silhouettes, for anything outside the board that needs to show
     * what a town looks like — the help legend draws the real files rather than
     * a picture of them, so it cannot drift from the board.
     */
    townSvg() {
        return this.frames ? this.frames.town : '';
    }
    citySvg() {
        return this.frames ? this.frames.city : '';
    }
    /** A production town is drawn as a skyline, everything else as a hut. */
    frameSvg(town) {
        if (!this.frames) {
            return '';
        }
        return town.production > 0 ? this.frames.city : this.frames.town;
    }
    tileLeft(column) {
        return PADDING + column * TILE;
    }
    tileTop(row) {
        return PADDING + row * TILE;
    }
    townElementId(townId) {
        return `iaw-town-${townId}`;
    }
    /**
     * The Empire's supply networks, worked out from the board rather than sent.
     * A town is in a network if the Empire stands in it; two occupied towns are
     * linked if the map links them. Computing it here keeps it correct after any
     * notification without anything having to be kept in step.
     */
    networks(troopsIn = id => this.troopsNow(id)) {
        const occupied = new Set(Object.keys(this.towns).filter(id => troopsIn(id) > 0));
        const seen = new Set();
        const found = [];
        occupied.forEach(start => {
            if (seen.has(start)) {
                return;
            }
            const network = [];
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
    supplyOf(townId) {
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
    armyStarving(townId) {
        const network = this.networks().find(n => n.includes(townId));
        return network ? this.supplyState(network).starving : 0;
    }
    /** Troops in a town now: as staged, while a turn is being staged. */
    troopsNow(townId) {
        return this.projection ? this.projection(townId) : this.towns[townId].troops;
    }
    isProjecting() {
        return this.projection !== null;
    }
    /**
     * Show supply against the board as a turn being staged will leave it, or
     * pass null to go back to the board as it stands.
     */
    setProjection(troopsIn) {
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
    supplyState(network) {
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
    setLossDelta(losses) {
        this.lossDelta = losses;
        this.updateAll();
    }
    /**
     * Mark the towns a starvation loss may be taken from, in red rather than
     * the blue every other choice uses: this is the one choice on the board
     * that only costs. Pass an empty list to clear it.
     */
    setStarveChoices(townIds) {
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
    networkOf(townId, troopsIn = id => this.troopsNow(id)) {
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
    overSupplied(troopsIn = id => this.troopsNow(id)) {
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
    setTowns(towns) {
        this.towns = towns;
        this.updateAll();
    }
    getTown(townId) {
        return this.towns[townId];
    }
    allTowns() {
        return this.towns;
    }
    updateAll() {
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
    updateNetworks() {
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
            const sides = [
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
    townAt(x, y) {
        const found = Object.values(this.scenario.towns).find(town => town.x === x && town.y === y);
        return found ? found.id : null;
    }
    updateTown(townId) {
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
        const name = element.querySelector('.iaw-town-name');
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
        const supply = element.querySelector('.iaw-town-supply');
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
        const result = element.querySelector('.iaw-town-result');
        result.innerHTML = this.resultHtml(townId, town);
        const rebel = element.querySelector('.iaw-town-rebel');
        rebel.innerHTML = this.faceDownHtml(townId, town) + this.faceUpHtml(town);
        const empire = element.querySelector('.iaw-town-empire');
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
    resultHtml(townId, town) {
        if (!town.resolved || townId !== this.lastResolved) {
            return '';
        }
        return `<div class="iaw-result-line" title="${_('How this location was decided: rebel presence against Empire presence')}"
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
    troopsHtml(townId, town) {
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
    garrisonHtml(troops) {
        const each = this.scenario.unit.presence;
        if (each === 1) {
            return presenceHtml(troops, '', _('Presence this garrison carries'));
        }
        return `<span class="iaw-troop-count">${troops}</span>${presenceHtml(troops * each, '', _('Presence this garrison carries'))}`;
    }
    /**
     * Supply, as "troops standing / what this network holds" over "what this
     * town adds". The first line is the same for every town in a network, which
     * is what makes a network visible.
     */
    supplyHtml(townId, town, denied) {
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
    faceDownHtml(townId, town) {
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
                     title="${_('Agents you are placing here this turn')}">+${delta} ${delta === 1 ? _('card') : _('cards')}</span>`;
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
    faceUpHtml(town) {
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
    onTownClick(handler) {
        this.clickHandler = handler;
    }
    /**
     * A click on either of a town's stacks, which opens it rather than
     * selecting the town. Bound once on the board and delegated, because the
     * stacks are rewritten on every update.
     */
    onStackClick(handler) {
        this.stackHandler = handler;
    }
    /** A click on a garrison, which explains the troop rather than the town. */
    onTroopClick(handler) {
        this.troopHandler = handler;
    }
    /**
     * Anything drawn from the board but living outside it — the army list —
     * redraws through here. Called once per town update, so it runs a dozen
     * times on a full refresh; it is a couple of small innerHTML writes and
     * idempotent, which is cheaper than working out when it is really needed.
     */
    onBoardChanged(handler) {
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
    armies() {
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
    setArmyHighlight(townIds) {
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
    onTroopDrag(handlers) {
        this.troopsDraggable = handlers !== null;
        this.troopDragStartHandler = handlers?.onStart ?? (() => { });
        this.troopDragEndHandler = handlers?.onEnd ?? (() => { });
        this.troopDropHandler = handlers?.onDrop ?? null;
        this.updateAll();
    }
    /** Accept cards dragged from the hand. Pass null to stop accepting them. */
    onTownDrop(handler) {
        this.dropHandler = handler;
    }
    /**
     * The one town a resolution announcement is about, marked hard in red while
     * the announcement is up. Red is used nowhere else on the board except a
     * starving garrison, and that mark is small and local; this is meant to be
     * the only thing you can see.
     */
    setLastResolved(townId) {
        const previous = this.lastResolved;
        this.lastResolved = townId || null;
        [previous, this.lastResolved].forEach(id => {
            if (id && this.towns[id]) {
                this.updateTown(id);
            }
        });
    }
    setResolving(townId) {
        Object.keys(this.scenario.towns).forEach(id => {
            document.getElementById(this.townElementId(id))
                ?.classList.toggle('resolving', id === townId);
        });
    }
    /** Highlight the towns a player may click right now. */
    setSelectable(townIds) {
        Object.keys(this.scenario.towns).forEach(townId => {
            const element = document.getElementById(this.townElementId(townId));
            element?.classList.toggle('selectable', townIds.includes(townId));
        });
    }
    setSelected(townIds) {
        Object.keys(this.scenario.towns).forEach(townId => {
            const element = document.getElementById(this.townElementId(townId));
            element?.classList.toggle('selected', townIds.includes(townId));
        });
    }
    /** @param delta town id => cards being staged onto that town this turn */
    setCardDelta(delta) {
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
    setOverlay(overlay, ghost = false) {
        this.overlay = overlay;
        this.overlayGhost = ghost;
        this.drawOverlay();
    }
    /**
     * Drawn on a layer of its own rather than inside the tile, because
     * `.iaw-town` clips its contents — the tile is a fixed size whatever it
     * holds, and these sit on top of it.
     */
    drawOverlay() {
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
                             style="left:${this.tileLeft(town.x) + TILE / 2}px;top:${this.tileTop(town.y) + FRAME_HEIGHT + 6}px"
                        >${cards.map(card => card.presence === null
                ? `<span class="iaw-chip face-down" title="${hint}"></span>`
                : presenceHtml(`+${card.presence}`, 'iaw-chip', hint)).join('')}${this.ghostPawnsHtml(townId)}</div>`;
        }).join('');
    }
    /**
     * The troops the opponent built on their last turn, as small faded pawns
     * where their cards would land — one per troop, on the same layer and in
     * the same place, since both say "this is new here".
     */
    setGhostBuilt(built) {
        this.ghostBuilt = built;
        this.drawOverlay();
    }
    ghostPawnsHtml(townId) {
        const count = this.ghostBuilt[townId] ?? 0;
        return Array.from({ length: count }, () => `<span class="iaw-chip iaw-chip-pawn" title="${_('Built here on the last turn')}">${this.pawnSvg()}</span>`).join('');
    }
    /**
     * Call attention to what the opponent just did: their arrows, cards and
     * built troops pulse until the player does anything at all.
     */
    setAttention(on) {
        document.getElementById('iaw-board')?.classList.toggle('attention', on);
    }
    /**
     * Last turn's marches, drawn faded across the edges they crossed.
     *
     * A separate layer from the staging arrows so the two can be on screen at
     * once: what your opponent did, and what you are about to do in reply.
     */
    setGhostArrows(moves) {
        this.drawArrows('iaw-ghost-arrows', moves);
    }
    /** @param delta town id => signed troop change being staged this turn */
    setTroopDelta(delta) {
        this.troopDelta = delta;
        this.updateAll();
    }
    /** @param build town id => troops being raised there this turn */
    setBuildDelta(build) {
        this.buildDelta = build;
        this.updateAll();
    }
    /**
     * Draw the marches being staged as arrows across the edges they cross, so
     * the plan is visible on the map rather than only in a list.
     */
    setMoveArrows(moves) {
        this.drawArrows('iaw-move-arrows', moves);
    }
    drawArrows(layerId, moves) {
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
    crossing(from, to) {
        const centre = (town) => ({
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
    clearInteraction() {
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
    neighborsOf(townId) {
        return this.scenario.towns[townId].neighbors;
    }
}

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
 * Agreeing to end the game, which both turn states offer in the same words.
 *
 * It is deliberately not called a pass. A pass that skipped your turn would
 * stop the deck draining, and the deck is the clock — two players could stall
 * forever, which is the failure the clock was designed to prevent. This is a
 * standing offer: when both are up the game ends and every remaining town
 * resolves at once, exactly as running the deck out does.
 *
 * The offer travels with the turn rather than as an action of its own, so it
 * cannot be made or withdrawn out of turn, and it survives until withdrawn.
 */
function endOfferLabel(offered) {
    return offered ? _('Withdraw offer to end') : _('Offer to end the game');
}
/** @param settles whether ending resolves what is still open; not so under Counterforce */
function endOfferHtml(offered, opponentOffered, settles = true) {
    if (!settles) {
        const nothing = _('Locations still open score nobody.');
        if (offered && opponentOffered) {
            return `<div class="iaw-warning"><b>${_('Confirming ends the game.')}</b>
                ${_('Your opponent has already offered, so the game stops as the board stands.')} ${nothing}</div>`;
        }
        if (offered) {
            return `<div class="iaw-hint"><b>${_('Offering to end.')}</b>
                ${_('The game stops when your opponent offers too.')} ${nothing}</div>`;
        }
        return opponentOffered
            ? `<div class="iaw-hint"><b>${_('Your opponent has offered to end the game.')}</b>
                ${_('Offer as well and it stops here.')} ${nothing}</div>`
            : '';
    }
    if (offered && opponentOffered) {
        return `<div class="iaw-warning"><b>${_('Confirming ends the game.')}</b>
                ${_('Your opponent has already offered, so every remaining town resolves at once — at the presence standing in it today.')}</div>`;
    }
    if (offered) {
        return `<div class="iaw-hint"><b>${_('Offering to end.')}</b>
                ${_('The game stops when your opponent offers too, and every remaining town resolves at once.')}</div>`;
    }
    if (opponentOffered) {
        return `<div class="iaw-hint"><b>${_('Your opponent has offered to end the game.')}</b>
                ${_('Offer as well and it stops here, resolving every remaining town at once.')}</div>`;
    }
    return '';
}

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
class EmpireTurn {
    constructor(game, bga) {
        this.game = game;
        this.bga = bga;
        /** Town id => troops being built there this turn. */
        this.produce = {};
        this.moves = [];
        this.source = null;
        this.step = 'build';
        /** Town id => troops chosen to starve there, in the Starve step. */
        this.disband = {};
        /** Standing offer to end the game, sent with the turn. */
        this.offerEnd = false;
    }
    onEnteringState(args, isCurrentPlayerActive) {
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
    watchingHtml() {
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
    reset() {
        this.produce = {};
        this.moves = [];
        this.disband = {};
        this.source = null;
        this.step = this.buildable().length > 0 ? 'build' : 'move';
        // An offer stands until it is withdrawn, so it starts where it was left.
        this.offerEnd = this.args.offeredEnd;
    }
    /** Towns that can build at least one troop this turn. */
    buildable() {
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
    buildRoom(townId) {
        const offered = this.args.production[townId] ?? 0;
        return Math.max(0, offered - (this.produce[townId] ?? 0));
    }
    // -- staging ------------------------------------------------------------
    onTownClick(townId) {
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
    moveOne(from, to) {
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
    canSendFrom(townId) {
        return this.marchable(townId) > 0 || this.moves.some(move => move.to === townId);
    }
    /** Where a troop picked up in `from` may be put down. */
    destinationsFrom(from) {
        return this.game.board.neighborsOf(from).filter(to => this.marchable(from) > 0 || this.moves.some(move => move.from === to && move.to === from));
    }
    /**
     * Dragging a pawn is the same gesture as two clicks. Starting a drag only
     * marks where it may land — it must not redraw the board, which would
     * replace the very element being dragged and end the drag.
     */
    troopDragHandlers() {
        return {
            onStart: (from) => {
                this.source = null;
                this.game.board.setSelectable(this.canSendFrom(from) ? this.destinationsFrom(from) : []);
                this.game.board.setSelected([from]);
            },
            onEnd: () => this.refresh(),
            onDrop: (from, to) => {
                if (this.destinationsFrom(from).includes(to)) {
                    this.moveOne(from, to);
                }
                this.source = null;
                this.refresh();
            },
        };
    }
    addMove(from, to) {
        const existing = this.moves.find(move => move.from === from && move.to === to);
        if (existing) {
            existing.count += 1;
        }
        else {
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
    marchable(townId) {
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
    projected(townId) {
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
    starving() {
        return this.game.board.overSupplied(townId => this.projected(townId))
            .filter(network => network.warned)
            .map(network => ({ towns: network.towns, over: network.over }));
    }
    chosenIn(towns) {
        return towns.reduce((total, id) => total + (this.disband[id] ?? 0), 0);
    }
    /** The first starving army that still needs losses chosen, if any. */
    unchosen() {
        return this.starving().find(army => this.chosenIn(army.towns) < army.over);
    }
    /**
     * A click takes one more troop from this town, while its army still owes
     * any. Once the army's losses are all placed, clicking a town that is
     * losing troops gives one back, so a choice can be moved without starting
     * the step again.
     */
    chooseLoss(townId) {
        const army = this.starving().find(candidate => candidate.towns.includes(townId));
        if (!army) {
            return;
        }
        const chosen = this.disband[townId] ?? 0;
        if (this.chosenIn(army.towns) < army.over && chosen < this.projected(townId)) {
            this.disband[townId] = chosen + 1;
        }
        else if (chosen > 0) {
            this.disband[townId] = chosen - 1;
            if (this.disband[townId] === 0) {
                delete this.disband[townId];
            }
        }
    }
    /** The army named the way the army list names it: after its largest garrison. */
    armyLabel(towns) {
        const largest = [...towns].sort((a, b) => this.projected(b) - this.projected(a) || a.localeCompare(b))[0];
        return this.townLabel(largest);
    }
    /** Towns that will hold a stationary troop, and so will read a card. */
    willLook() {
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
    refresh() {
        const title = this.title();
        this.bga.statusBar.setTitle(title.text, title.args);
        // Building, marching and starving are steps 4, 5 and 7 of the round.
        this.game.setPhase(this.step === 'build' ? 4 : this.step === 'move' ? 5 : 7);
        // Show the change, not the result: a town with two troops that is
        // raising reads "2+1", and the marches are drawn across the edges they cross.
        const delta = {};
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
    title() {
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
    lossChoices() {
        return this.starving()
            .flatMap(army => army.towns)
            .filter(townId => this.projected(townId) > 0);
    }
    selectableTowns() {
        if (this.step === 'starve') {
            return []; // drawn red by setStarveChoices instead
        }
        if (this.step === 'build') {
            return this.buildable().filter(id => this.buildRoom(id) > 0);
        }
        if (this.source !== null) {
            return this.destinationsFrom(this.source);
        }
        return Object.keys(this.game.board.allTowns()).filter(townId => this.canSendFrom(townId));
    }
    stagingHtml() {
        const lines = [];
        const built = Object.entries(this.produce).filter(([, count]) => count > 0);
        lines.push(built.length
            ? built.map(([townId, count]) => `<div>${_('Building')} ${count} ${_('at')} <b>${this.townLabel(townId)}</b></div>`).join('')
            : `<div>${_('Building nothing')}</div>`);
        const network = this.game.board.networkOf(this.buildable()[0] ?? '');
        if (network) {
            lines.push(`<div class="iaw-hint">${_('Supply here')}: ${network.troops} / ${network.ceiling}</div>`);
        }
        lines.push(this.supplyWarningHtml());
        lines.push(endOfferHtml(this.offerEnd, this.args.opponentOfferedEnd, this.bga.gameui.gamedatas.finalSettling ?? true));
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
    supplyWarningHtml() {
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
    buttons() {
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
    townLabel(townId) {
        return this.bga.gameui.gamedatas.scenario.towns[townId].label;
    }
    // -- sending ------------------------------------------------------------
    commit() {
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

/**
 * The Insurgency stages its whole hand, then commits.
 *
 * Placing is one simultaneous decision — every card goes out every turn — so
 * the client stages the assignment locally and sends it in a single action,
 * which is also what makes the PHP a direct port of the simulator's
 * InsurgencyTurn.
 *
 * Any resolution happened in the Resolve state before this one, so `openTowns`
 * is already final: a town resolved this turn is simply not in it.
 */
class InsurgencyTurn {
    constructor(game, bga) {
        this.game = game;
        this.bga = bga;
        /** card id => town it is staged for. */
        this.assigned = {};
        this.order = [];
        this.selectedCard = null;
        /** Standing offer to end the game, sent with the turn. */
        this.offerEnd = false;
    }
    onEnteringState(args, isCurrentPlayerActive) {
        this.args = {
            openTowns: args?.openTowns ?? [],
            offeredEnd: args?.offeredEnd ?? false,
            opponentOfferedEnd: args?.opponentOfferedEnd ?? false,
        };
        this.reset();
        this.bga.statusBar.setTitle(this.holds()
            ? (isCurrentPlayerActive
                ? _('${you} may place any of your hand')
                : _('${actplayer} is placing cards'))
            : (isCurrentPlayerActive
                ? _('${you} must place the entire hand')
                : _('${actplayer} must place the whole hand')));
        // Step 1 of the round, whoever is watching.
        this.game.setPhase(1);
        if (!isCurrentPlayerActive) {
            this.game.setStagingText(`<div class="iaw-hint">${_('The Rebels are placing cards. You are the Empire, so there is nothing to do until it is your turn.')}</div>`);
            return;
        }
        this.game.onHandClick(cardId => this.onCardClick(cardId));
        this.game.board.onTownClick(townId => this.onTownClick(townId));
        this.game.board.onTownDrop((townId, cardId) => this.onCardDropped(townId, cardId));
        this.refresh();
    }
    onLeavingState() {
        this.reset();
        this.game.board.clearInteraction();
        this.game.setStagingText('');
        this.game.clearZoom();
        this.game.setPhase(-1);
        this.game.renderHand();
        this.game.renderLastTurn();
    }
    reset() {
        this.assigned = {};
        this.order = [];
        this.selectedCard = null;
        // An offer stands until it is withdrawn, so it starts where it was left.
        this.offerEnd = this.args.offeredEnd;
    }
    // -- staging ------------------------------------------------------------
    onCardClick(cardId) {
        this.selectedCard = this.selectedCard === cardId ? null : cardId;
        this.refresh();
    }
    /**
     * The zoom panel, which is also the only feedback that a card is selected.
     *
     * Selecting used to change nothing on screen — `selectedCard` was never
     * passed to the renderer — so players reported that click-then-click did
     * not work. It always did; it just said nothing.
     */
    refreshZoom() {
        if (this.selectedCard === null) {
            this.game.clearZoom();
            return;
        }
        const card = this.game.cardById(this.selectedCard);
        if (card) {
            this.game.zoomCard(card, _('Click a town to place it.'), () => {
                this.selectedCard = null;
                this.refresh();
            });
        }
    }
    onTownClick(townId) {
        if (!this.args.openTowns.includes(townId)) {
            return;
        }
        // Clicking a town with no card picked places the next one waiting, which
        // makes dealing a hand out quickly a matter of clicking towns.
        const cardId = this.selectedCard ?? this.unassigned()[0]?.id;
        if (cardId === undefined) {
            return;
        }
        this.assign(cardId, townId);
    }
    onCardDropped(townId, cardId) {
        if (!this.args.openTowns.includes(townId)) {
            return;
        }
        this.assign(cardId, townId);
    }
    assign(cardId, townId) {
        this.assigned[cardId] = townId;
        this.order = this.order.filter(id => id !== cardId).concat(cardId);
        this.selectedCard = null;
        this.refresh();
    }
    /** Game option 104: the rebels may keep cards rather than place them all. */
    holds() {
        return this.bga.gameui.gamedatas.rebelsHold ?? false;
    }
    unassigned() {
        return this.game.hand.filter(card => this.assigned[card.id] === undefined);
    }
    // -- display ------------------------------------------------------------
    refresh() {
        const delta = {};
        Object.values(this.assigned).forEach(townId => {
            delta[townId] = (delta[townId] ?? 0) + 1;
        });
        // Your own staged cards, face up over the town they are going to. Safe
        // pre-commit — they are yours — and cleared on leaving, or they would
        // still be on screen once they are face down.
        const overlay = {};
        this.order.forEach(cardId => {
            const townId = this.assigned[cardId];
            (overlay[townId] ?? (overlay[townId] = [])).push({
                presence: this.game.cardById(cardId)?.presence ?? null,
            });
        });
        this.game.board.setOverlay(overlay);
        this.game.board.setCardDelta(delta);
        this.game.renderHand(this.assigned, this.selectedCard);
        this.refreshZoom();
        this.game.board.setSelectable(this.args.openTowns);
        this.game.board.setSelected([]);
        const remaining = this.unassigned().length;
        if (this.holds()) {
            // Option 104: anything not placed is kept, so nothing is ever
            // "still to place" — the count is what you are holding back.
            this.game.setStagingText(`<div><b>${_('Cards held for later')}: ${remaining}</b></div>`
                + this.placementsHtml()
                + `<div class="iaw-hint">${_('Drag a card onto a town, or click a card then a town. Anything you do not place stays in your hand; placing nothing is allowed.')}</div>`
                + endOfferHtml(this.offerEnd, this.args.opponentOfferedEnd, this.bga.gameui.gamedatas.finalSettling ?? true));
            this.buttons(0);
            return;
        }
        this.game.setStagingText((remaining > 0
            ? `<div><b>${_('Cards still to place')}: ${remaining}</b></div>`
            : `<div><b>${_('The whole hand is placed.')}</b></div>`)
            + this.placementsHtml()
            + (remaining > 0
                ? `<div class="iaw-hint">${_('Drag a card onto a town, or click a card then a town. Every card must go somewhere.')}</div>`
                : `<div class="iaw-hint">${_('Confirm when you are happy with it.')}</div>`)
            + endOfferHtml(this.offerEnd, this.args.opponentOfferedEnd, this.bga.gameui.gamedatas.finalSettling ?? true));
        this.buttons(remaining);
    }
    /**
     * One line per staged card, in the order they were placed.
     *
     * The Empire's box lists its marches, and placement deserves the same: "+2"
     * on a town says how many but not which, and which is the whole decision.
     * The order is real information too — the last card onto a town is the top
     * of its pile, which is what a look reads first — so these are listed in
     * placement order rather than grouped by town.
     */
    placementsHtml() {
        return this.order.map(cardId => {
            const card = this.game.cardById(cardId);
            const value = card?.presence ?? 0;
            // "Agent", not "Influence": influence is dead vocabulary, and the
            // value it carries is presence, so it is drawn as presence.
            return `<div>${_('Agent')} ${presenceHtml(value)} ${_('to')}
                    <b>${this.townLabel(this.assigned[cardId])}</b></div>`;
        }).join('');
    }
    townLabel(townId) {
        return this.bga.gameui.gamedatas.scenario.towns[townId].label;
    }
    buttons(remaining) {
        this.bga.statusBar.removeActionButtons();
        this.bga.statusBar.addActionButton(_('Confirm placement'), () => this.commit(), { disabled: remaining > 0 });
        this.bga.statusBar.addActionButton(_('Reset'), () => {
            this.reset();
            this.refresh();
        }, { color: 'secondary' });
        this.bga.statusBar.addActionButton(endOfferLabel(this.offerEnd), () => {
            this.offerEnd = !this.offerEnd;
            this.refresh();
        }, { color: 'secondary' });
    }
    // -- sending ------------------------------------------------------------
    commit() {
        const placements = {};
        // Order matters: cards go on one at a time, so the last one listed for a
        // town ends up on top of its pile.
        this.order.forEach(cardId => {
            const townId = this.assigned[cardId];
            (placements[townId] ?? (placements[townId] = [])).push(cardId);
        });
        this.bga.actions.performAction('actCommitTurn', {
            placements: JSON.stringify(placements),
            offerEnd: this.offerEnd ? '1' : '0',
        });
    }
}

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
class Resolve {
    constructor(game, bga) {
        this.game = game;
        this.bga = bga;
        this.target = null;
    }
    onEnteringState(args, isCurrentPlayerActive) {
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
            this.game.setStagingText(`<div class="iaw-hint">${_('Your opponent is deciding whether to resolve a town.')}</div>`);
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
    claimable(side, resolvable) {
        if (side !== 'insurgency') {
            return resolvable;
        }
        return resolvable.filter(townId => {
            const town = this.game.board.getTown(townId);
            const cards = [...town.pile, ...town.revealed];
            return cards.reduce((sum, card) => sum + (card.presence ?? 0), 0) > 0;
        });
    }
    onTownClick(townId) {
        // Toggle, so a mis-click is undone by clicking the same town again.
        if (this.args.resolvable.includes(townId)) {
            this.target = this.target === townId ? null : townId;
            this.refresh();
        }
    }
    refresh() {
        this.bga.statusBar.setTitle(_('${you} may resolve one town, before anything else happens'));
        this.game.board.setSelectable(this.args.resolvable);
        this.game.board.setSelected(this.target ? [this.target] : []);
        this.game.setStagingText(this.stagingHtml());
        this.buttons();
    }
    stagingHtml() {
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
    buttons() {
        this.bga.statusBar.removeActionButtons();
        // With nothing claimable the only answer is to pass, so that is the
        // only button: a Resolve that can never be enabled is a puzzle.
        if (this.args.resolvable.length > 0) {
            this.bga.statusBar.addActionButton(this.target
                ? _('Resolve') + ' ' + this.townLabel(this.target)
                : _('Resolve'), () => this.bga.actions.performAction('actResolve', { town: this.target }), { disabled: this.target === null });
        }
        this.bga.statusBar.addActionButton(_('Resolve nothing this turn'), () => this.bga.actions.performAction('actSkipResolve', {}), { color: 'secondary' });
    }
    townLabel(townId) {
        return this.bga.gameui.gamedatas.scenario.towns[townId].label;
    }
}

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
 * GENERATED by tools/build-text.mjs from src/text/*.md — do not edit.
 *
 * Each export is a function rather than a constant so that `_()` is called when
 * the text is needed rather than when this module is imported, which is before
 * BGA has installed the translator.
 */
/** From `src/text/primer-counterforce.md`. Edit that file, not this one. */
const primerCounterforce = () => _('<p><b>Locations can be taken back at this table.</b> A won ${town} location can be fought over again: move ${troop} troops or place ${agent} agents there and <b>resolve</b> it. Whoever holds it adds its supply number to their ${presence} presence. Every ${troop} troop or ${agent} agent destroyed scores its ${presence} presence, whether the attack wins or is beaten off.</p><p><b>What is still open at the end scores nobody.</b> The game ends as soon as every location has been resolved, or when the deck runs out.</p>');
/** From `src/text/primer-empire-start.md`. Edit that file, not this one. */
const primerEmpireStart = () => _('<p>You build ${troop} troops in ${city} cities. Drag them to move to other ${town} locations, but keep them supplied with networks of occupied ${town} locations. When you think you have more ${troop} troops than the rebels have ${agent} agents in a ${town} location, <b>resolve</b> it at the start of your turn — whoever has more will get points and occupy it.</p>');
/** From `src/text/primer-empire.md`. Edit that file, not this one. */
const primerEmpire = () => _('<p>You build ${troop} troops in ${city} cities, march them between neighbouring locations, and keep them supplied by networks of occupied ${town} locations. When you think a ${troop} garrison outweighs the rebels\' ${presence} presence in a ${town} location, <b>resolve</b> it and find out: you score the ${presence} presence you capture, if you win.</p><p><b>You win ties.</b> A ${troop} garrison only has to match the ${presence} presence against it.</p>');
/** From `src/text/primer-hold.md`. Edit that file, not this one. */
const primerHold = () => _('<p><b>The Rebels may hold cards at this table.</b> They draw ${hand} every turn whatever they kept, and may place any of their hand, or none of it. Cards still in hand when the deck runs out are never played.</p>');
/** From `src/text/primer-locations.md`. Edit that file, not this one. */
const primerLocations = () => _('<p><b>Locations score at this table.</b> Winning a ${town} location also scores its value — 1 point, for either side, even if nobody contested it.</p>');
/** From `src/text/primer-rebels.md`. Edit that file, not this one. */
const primerRebels = () => _('<p>You place <b>${hand} hidden ${agent} agents</b> on ${town} locations each turn — some are decoys, some carry real ${presence} presence, and you must place your whole hand. When you think a ${town} location\'s ${agent} cards overpower its ${troop} garrison, <b>resolve</b> it and find out: you score the ${presence} presence you drive out, if you win.</p><p><b>The Empire wins ties.</b> You have to <i>beat</i> a ${troop} garrison, not match it.</p>');

/**
 * The player's manual, served from the game's own folder.
 *
 * It used to link out to `ironandwhisper.md` on GitHub, because `*.md` is
 * excluded from the deploy and the rules were not on the BGA server. `rules.html`
 * is not excluded, so the manual now ships with the game: no external site, no
 * GitHub Pages to configure, and it works for a player who has never heard of
 * the repository. `g_gamethemeurl` is the game folder BGA serves the artwork
 * from, so the file sits beside `img/`.
 */
const rulesUrl = () => `${g_gamethemeurl}rules.html`;
/**
 * The cheat sheet, and the side-specific reminder beside the board.
 *
 * Both draw the *real* components — the silhouettes fetched from img/, the
 * pawn, the stack and badge markup the board itself uses — rather than pictures
 * of them, so the legend cannot drift from what is actually on screen. That is
 * also why this needs the BoardView: it owns the SVG files.
 *
 * Numbers come from the scenario for the same reason. Hand size and game length
 * are tuning knobs that live in `scenarios/`, and a help page with last month's
 * numbers written into it is worse than no help page.
 */
/**
 * The icons that may appear in running text, by placeholder name.
 *
 * Every piece of prose that names a piece of the game draws that piece beside
 * the word: the text writes `${troop} troops`, and `withIcons` swaps the
 * placeholder for the real mark. Placeholders rather than markup, so a
 * translator sees `${troop}` instead of a wall of SVG, and so the `_()`
 * literal survives into the bundle where BGA's extractor can find it.
 */
const ICON_NAMES = ['troop', 'town', 'city', 'agent', 'presence'];
class Help {
    constructor(scenario, board, 
    /** Game option 103: whether winning a location scores its value. */
    locationValue = false, 
    /** Game option 104: whether the rebels may keep cards in hand. */
    rebelsHold = false, 
    /** Game option 107: whether a won location can be fought over again. */
    counterforce = false) {
        this.scenario = scenario;
        this.board = board;
        this.locationValue = locationValue;
        this.rebelsHold = rebelsHold;
        this.counterforce = counterforce;
        this.dialog = null;
    }
    /**
     * One mark, at the size of a letter, for use inside a sentence.
     *
     * The pawn and the two silhouettes are the files from `img/`, the same
     * markup the board draws; the agent and the presence disc are the board's
     * own CSS, made small. None is a copy, so none can drift. A word joiner
     * follows each, so a line never breaks between an icon and its word.
     *
     * The SVGs arrive after the first paint (`BoardView.loadFrames`); until
     * then those three are empty boxes of the right size, and whatever drew
     * them is redrawn when the files land — see `Game.setup`.
     */
    icon(name) {
        const svg = name === 'troop' ? this.board.pawnSvg()
            : name === 'town' ? this.board.townSvg()
                : name === 'city' ? this.board.citySvg()
                    : '';
        return `<span class="iaw-icon iaw-icon-${name}" aria-hidden="true">${svg}</span>\u2060`;
    }
    /**
     * Replace every `${troop}`-style placeholder in `text` with its icon.
     *
     * The source writes `${troop} troops`, with a space, because that is how a
     * translator will read it. The space is absorbed here so the icon sits
     * against its word, as it does in the manual.
     */
    withIcons(text) {
        return ICON_NAMES.reduce((result, name) => result
            .split('${' + name + '} ').join(this.icon(name))
            .split('${' + name + '}').join(this.icon(name)), text);
    }
    /**
     * Put a ? at the right-hand end of the status bar.
     *
     * Deliberately not a status bar action button: `removeActionButtons()` runs
     * on every state change and would take it with it. This lives in a corner of
     * the title bar of its own, added once.
     */
    install() {
        const bar = document.getElementById('page-title');
        if (!bar || document.getElementById('iaw-help-corner')) {
            return;
        }
        bar.insertAdjacentHTML('beforeend', `
            <div id="iaw-help-corner">
                <button id="iaw-help-button" type="button"
                        title="${_('How to play')}"
                        aria-label="${_('How to play')}">?</button>
            </div>
        `);
        document.getElementById('iaw-help-button')
            ?.addEventListener('click', () => this.show());
    }
    show() {
        // Rebuilt every time: a popin's close button destroys its DOM, so a
        // kept instance opens once and then does nothing at all.
        this.dialog?.destroy();
        this.dialog = new ebg.popindialog();
        this.dialog.create('iaw-help-dialog');
        this.dialog.setTitle(_('Iron and Whispers — how to play'));
        this.dialog.setMaxWidth(760);
        // Set every time: the silhouettes arrive after the first paint, so a
        // dialog built at setup would have an empty legend for ever.
        this.dialog.setContent(this.sheetHtml());
        this.dialog.show();
    }
    /**
     * The side reminder, blown up and shown full-screen at the start of the
     * game — the same frame `primerHtml` renders beside the board, not the
     * cheat sheet, so a player learns which side they are and what it does
     * without being handed the whole rulebook. Not a BGA popin: this needs to
     * disappear at the first click or keypress *anywhere*, and a popin only
     * closes from its own chrome.
     */
    showStartOverlay(side) {
        if (document.getElementById('iaw-start-overlay')) {
            return;
        }
        const overlay = document.createElement('div');
        overlay.id = 'iaw-start-overlay';
        overlay.innerHTML = `
            <div id="iaw-start-card">
                <div id="iaw-start-primer">${this.primerHtml(side)}</div>
                <div id="iaw-start-hint">${_('Click anywhere, or press any key, to continue')}</div>
            </div>
        `;
        document.body.appendChild(overlay);
        const dismiss = () => {
            overlay.remove();
            document.removeEventListener('keydown', dismiss);
        };
        // Everything dismisses this except the one control on it. Removing the
        // card mid-click can cancel the link's own navigation, and a player who
        // asked for the manual should not have to find it twice.
        overlay.addEventListener('click', event => {
            if (event.target?.closest('.iaw-primer-more')) {
                return;
            }
            dismiss();
        });
        document.addEventListener('keydown', dismiss);
    }
    /**
     * Redraw the start card's text in place, if it is still up. The icons in
     * it are the SVG files, which can land after the card has opened.
     */
    refreshStartOverlay(side) {
        const primer = document.getElementById('iaw-start-primer');
        if (primer) {
            primer.innerHTML = this.primerHtml(side);
        }
    }
    /**
     * What just happened in a town, full-screen, until it is dismissed.
     *
     * A resolution is the only thing in the game that settles a location for
     * good, it happens at most twice a round, and before this the only sign of
     * one was a line in the log and a tint on a distant box. It is built like
     * the start card — a plain fixed backdrop, not a BGA popin, because it has
     * to close on the first click or keypress *anywhere*.
     *
     * The board's own mark for the town stays afterwards, drawn by
     * `BoardView.resultHtml`: this says it once, loudly, and the box keeps the
     * record for whoever arrives later.
     */
    showResolution(result, onDismiss) {
        document.getElementById('iaw-resolution')?.remove();
        const rebels = result.winner === 'insurgency';
        const label = this.scenario.towns[result.townId]?.label ?? result.townId;
        const held = result.holder === result.winner;
        const verdict = held
            ? (rebels ? _('The Rebels held ${town}') : _('The Empire held ${town}'))
            : result.holder !== null
                ? (rebels ? _('The Rebels took ${town} back') : _('The Empire took ${town} back'))
                : (rebels ? _('The Rebels won ${town}') : _('The Empire won ${town}'));
        const won = verdict.replace('${town}', label);
        // Counterforce: what the ground added, beside whoever it was added to.
        // Without it the card shows a side winning with the smaller number.
        const dugIn = (side) => result.holder === side && result.defence > 0
            ? `<span class="iaw-resolution-defence" title="${_('Defence: this location\'s supply, added to whoever holds it')}">+${result.defence}</span>`
            : '';
        // With location value (option 103) a walkover is worth something, so the
        // line about there being no prize only applies to capture-only scoring.
        const scored = this.withIcons(held
            ? (result.points > 0
                ? _('and beat off the attack, scoring ${points} ${presence} presence').replace('${points}', String(result.points))
                : _('and beat off the attack, which was all decoys and scores nothing'))
            : result.locationPoints > 0
                ? (result.points > 0
                    ? _('and scored ${points} ${presence} presence and ${value} for the ${town} location')
                    : _('and scored ${value} for the ${town} location'))
                    .replace('${points}', String(result.points))
                    .replace('${value}', String(result.locationPoints))
                : result.points > 0
                    ? _('and scored ${points} ${presence} presence').replace('${points}', String(result.points))
                    : _('and scored nothing: there is no prize for a ${town} location nobody contested'));
        const overlay = document.createElement('div');
        overlay.id = 'iaw-resolution';
        overlay.innerHTML = `
            <div id="iaw-resolution-card" class="${rebels ? 'insurgency' : 'empire'}">
                <div class="iaw-resolution-town">${label}</div>
                <div class="iaw-resolution-score">
                    <span class="iaw-resolution-side">
                        <span class="iaw-resolution-who">${_('Rebels')}${sideMark('insurgency')}</span>
                        ${presenceHtml(result.cardPresence, 'large')}${dugIn('insurgency')}
                    </span>
                    <span class="iaw-resolution-dash">&ndash;</span>
                    <span class="iaw-resolution-side">
                        <span class="iaw-resolution-who">${_('Empire')}${sideMark('empire', this.board.pawnSvg())}</span>
                        ${presenceHtml(result.troopPresence, 'large')}${dugIn('empire')}
                    </span>
                </div>
                <div class="iaw-resolution-verdict">${won}</div>
                <div class="iaw-resolution-points">${scored}</div>
                <div id="iaw-start-hint">${_('Click anywhere, or press any key, to continue')}</div>
            </div>
        `;
        document.body.appendChild(overlay);
        const dismiss = () => {
            overlay.remove();
            document.removeEventListener('keydown', dismiss);
            onDismiss();
        };
        overlay.addEventListener('click', dismiss);
        document.addEventListener('keydown', dismiss);
    }
    // -- the cheat sheet ----------------------------------------------------
    /**
     * The quick reference: what every mark on the board means, and a way to the
     * manual for everything else.
     *
     * It used to open with four paragraphs of rules as well. Those said the same
     * things `rules.html` says at more length, so there were two places to keep
     * current and one of them was always going to lose. What is left is the one
     * thing this does *better* than the manual: the legend draws the **real**
     * components — the silhouettes fetched from `img/`, the same pip and stack
     * markup the board itself uses — so it cannot drift from what is on screen,
     * where the manual's picture is hand-built and can.
     */
    sheetHtml() {
        return `
            <div class="iaw-help">
                <p class="iaw-help-more">
                    <a href="${rulesUrl()}" target="_blank" rel="noopener">
                        ${_('Read the full rules — how to play, with a picture of every symbol')}</a>
                </p>
                <div class="iaw-help-heading">${_('What you are looking at')}</div>
                ${this.legendHtml()}
            </div>
        `;
    }
    legendHtml() {
        const art = (svg) => `<span class="iaw-legend-art">${svg}</span>`;
        const stack = (kind, count, sum) => `<span class="iaw-stack ${kind}"><span class="iaw-stack-count">${count}</span>${sum === undefined ? '' : presenceHtml(sum)}</span>`;
        const rows = [
            // First, because it is the one quantity in the game and every row
            // under it is either presence or a count of something else.
            [presenceHtml(2),
                _('${presence} Presence, wherever it is shown. ${agent} Cards carry it and ${troop} troops carry it; a ${town} town goes to whoever has more of it. A plain number — the height of a stack, the size of a ${troop} garrison — is a count of pieces, not ${presence} presence.')],
            [art(this.board.townSvg()),
                _('A ${town} town. Adds its supply to whatever Empire network holds it.')],
            [art(this.board.citySvg()) + ' <span class="iaw-produce">&#128296;</span>',
                _('A ${city} city, marked with a hammer. Also builds a ${troop} troop a turn for whoever holds it.')],
            [`<span class="iaw-troops">${this.board.pawnSvg()
                    ? `<span class="iaw-pawn">${this.board.pawnSvg()}</span>` : ''}${this.scenario.unit.presence === 1
                    ? presenceHtml(3)
                    : `<span class="iaw-troop-count">3</span>${presenceHtml(3 * this.scenario.unit.presence)}`}</span>`,
                _('Empire ${troop} troops standing here. Each is worth ${n} ${presence} presence at a resolution.')
                    .replace('${n}', String(this.scenario.unit.presence))],
            [stack('face-down', 4, '?'),
                _('Face-down ${agent} agents: how many, and what they total. The Rebels see their own total; the Empire sees a question mark. Click either stack to see the pile in order.')],
            [stack('face-up', 2, 3),
                _('Face-up ${agent} agents and their ${presence} presence. A ${troop} troop that does not march turns one ${agent} card over each turn.')],
            // Roads used to show the network; with tiles that touch, the
            // ground of the tile does, so the legend says what the tint means.
            [`<span class="iaw-legend-network"><span></span><span></span></span>`,
                _('Tiles tinted purple, with one line round them, are an Empire supply network: ${troop} troops in tiles that touch share their supply.')],
            [`<span class="iaw-supply">2/4</span>`,
                _('${troop} Troops standing in this network, and the most it can supply.')],
            [`<span class="iaw-contribution">(2)</span>`,
                this.counterforce
                    ? _('What this ${town} location adds to that. A ${town} location the Rebels hold adds nothing until the Empire takes it back.')
                    : _('What this ${town} location adds to that. A ${town} location the Rebels have won adds nothing, for ever.')],
            [`<span class="iaw-troops-doomed">&minus;1</span>`,
                _('${troop} Troops chosen to starve this turn. An army that cannot feed itself pulses red a turn ahead, and the army list says how many it will lose; if it is still short at the end of the Empire\'s next turn, the Empire chooses which ${troop} troops go.')],
            [`<span class="iaw-troop-delta">+1</span>
              <span class="iaw-card-delta">+2 ${_('cards')}</span>`,
                _('What you are staging this turn, shown beside what is already there.')],
            [presenceHtml('+2', 'iaw-chip') + `<span class="iaw-chip face-down"></span>`,
                _('${agent} Agents above a ${town} town: face up while you are placing them, and greyed afterwards to show what your opponent placed on their last turn.')],
        ];
        return `<table class="iaw-legend">${rows.map(([icon, text]) => `<tr><td class="iaw-legend-icon">${icon}</td><td>${this.withIcons(text)}</td></tr>`).join('')}</table>`;
    }
    // -- the reminder beside the board --------------------------------------
    /**
     * The numbered turn order for a side, and which step is live.
     *
     * Split out of the primer so the two can be shown separately: the phase
     * list changes constantly and belongs with the turn and deck counts, while
     * the primer never changes and is the part an experienced player wants to
     * hide. `current` is a step index, or -1 for none of them — the steps that
     * happen on commit are never "current", because nobody is ever asked about
     * them.
     */
    phaseListHtml(side, current) {
        // Which half of the round is yours, so the other side's steps can be
        // drawn quieter without being hidden: what the opponent will do next is
        // the reason this list shows both.
        const mine = (index) => side === null
            || (side === 'insurgency' ? index < 3 : index >= 3);
        return `
            <ol class="iaw-phases">${this.steps().map((step, index) => {
            const classes = [
                index === current ? 'current' : '',
                mine(index) ? 'mine' : 'theirs',
            ].filter(Boolean).join(' ');
            return `<li class="${classes}">${this.withIcons(step)}</li>`;
        }).join('')}</ol>
        `;
    }
    /**
     * The whole round, both sides, in the order it actually happens.
     *
     * It used to list only the viewer's own three or five steps, which answered
     * "what do I do now" and never "what happens after I do it" — and the thing
     * players most need to see is that **resolution comes first on both sides**,
     * so anything you commit is exposed to your opponent's reply before it pays.
     * Two logged games were lost to not having that in front of somebody.
     *
     * The indices are absolute and the state classes pass them directly, so a
     * step belonging to the side that is *not* you can be lit as well.
     */
    steps() {
        return [
            _('Rebels: resolve a ${town} location they have an ${agent} agent in'),
            this.rebelsHold
                ? _('Rebels: place any of their ${agent} agents, or none')
                : _('Rebels: place their entire hand of ${agent} agents'),
            (this.rebelsHold
                ? _('Rebels: draw ${hand} more')
                : _('Rebels: draw back up to ${hand}')).replace('${hand}', String(this.scenario.handSize)),
            _('Empire: resolve a ${town} location it has ${troop} troops in'),
            _('Empire: build ${troop} troops in ${city} cities it holds'),
            _('Empire: march ${troop} troops to neighbouring locations'),
            _('Empire: ${troop} troops that stayed put each read an ${agent} agent'),
            _('Empire: ${troop} troops over supply starve'),
        ];
    }
    /**
     * A permanent few lines saying what your side does, and a way into the manual.
     *
     * "How to play" is a *link to `rules.html`*, not a button that opens the
     * cheat sheet: the `?` in the title bar already opens that, and two
     * differently-named controls doing one thing left the document that
     * actually teaches the game as a text link at the bottom of a dialog. Being
     * an anchor rather than a button is also what makes it work inside the
     * full-screen start card, which renders this same markup and never had a
     * click handler attached to its copy — see `showStartOverlay`.
     *
     * Spectators get the Empire's, arbitrarily: something is more use than an
     * empty box. No turn order here any more — that is `phaseListHtml`, which
     * lives with the rest of the game state.
     *
     * Full-screen at the start of the game its title names your side — the
     * one place a player is certain to look. In the column it is "How to Play
     * Rebels": which side you are is the Game Status band's job, at the top,
     * where a player returning to a window looks first.
     */
    primerHtml(side, where = 'start') {
        const rebel = side === 'insurgency';
        // A spectator is playing no side, so the frame goes back to being
        // named for what it is. In the column the Game Status band already
        // says which side you are, so the frame says what it is; full-screen,
        // the card is the announcement and says it loudly.
        const title = side === null
            ? _('Rules Summary')
            : where === 'column'
                ? (rebel ? _('How to Play Rebels') : _('How to Play Empire'))
                : (rebel ? _('You Are Playing the Rebels') : _('You Are Playing the Empire'));
        // Written as Markdown in `src/text/`, compiled into
        // `primers.generated.ts` by `tools/build-text.mjs`. Prose belongs in a
        // prose file; `*.md` is excluded from the deploy, so it is compiled in
        // rather than fetched, and the generated form keeps the literal inside
        // `_()` so BGA can still translate it.
        //
        // The Empire's start card has a shorter text of its own. Ties and the
        // table's options are in the column's copy, which stays on screen.
        const brief = side === 'empire' && where === 'start';
        const summary = this.withIcons((rebel
            ? primerRebels().replace('${hand}', String(this.scenario.handSize))
            : (brief ? primerEmpireStart() : primerEmpire()))
            + (brief ? '' : (this.locationValue ? primerLocations() : '')
                + (this.counterforce ? primerCounterforce() : '')
                + (this.rebelsHold ? primerHold().replace('${hand}', String(this.scenario.handSize)) : '')));
        return `
            <div class="iaw-primer ${side ?? 'spectator'}">
                <div class="iaw-frame-title">${title}${sideMark(side, this.board.pawnSvg())}</div>
                ${summary}
                <a class="iaw-primer-more" href="${rulesUrl()}"
                   target="_blank" rel="noopener">${_('How to play')}</a>
            </div>
        `;
    }
    /**
     * One card, big, with what it does spelled out.
     *
     * Built from `data/cards.json` rather than written here, so a card that
     * gains a rule gains it in one place. The decoy line is the whole reason
     * this exists: a zero is not a broken card, it is a card with a use.
     */
    cardDetailHtml(card) {
        const known = card.presence !== null;
        const type = known ? this.scenario.cardTypes[card.type] : null;
        const value = card.presence ?? 0;
        return `
            <div class="iaw-detail">
                <div class="iaw-detail-card ${known ? card.type : 'unknown'}"
                    >${known ? presenceHtml(`+${value}`, 'large') : ''}</div>
                <div class="iaw-detail-name">${known
            ? (type?.label ?? `${_('Agent')} +${value}`)
            : _('A face-down agent')}</div>
                <div class="iaw-detail-text">${known
            ? (value > 0
                ? this.withIcons(_('Adds ${n} ${presence} presence to the Rebels in the ${town} location it is placed in.')
                    .replace('${n}', String(value)))
                : this.withIcons(_('Adds no ${presence} presence. Use it as a decoy: face down it is indistinguishable from any other ${agent} agent, and it makes a pile look dangerous.')))
            : _('The Empire knows it is there and how deep in the pile it sits, but not what it is worth.')}</div>
            </div>
        `;
    }
    /**
     * One troop, in the same shape as a card, so the two read as comparable
     * things — which is the point of both carrying presence.
     */
    troopDetailHtml() {
        const unit = this.scenario.unit;
        return `
            <div class="iaw-detail">
                <div class="iaw-detail-art">${this.board.pawnSvg()}</div>
                <div class="iaw-detail-name">${unit.label} ${presenceHtml(unit.presence)}</div>
                <div class="iaw-detail-text">${this.withIcons(_('${presence} Presence +${n}. Moves ${movement} ${town} town per turn. Costs ${supply} supply to keep standing, and reads ${peek} ${agent} card per turn when it holds still.')
            .replace('${n}', String(unit.presence))
            .replace('${movement}', String(unit.movement))
            .replace('${supply}', String(this.scenario.supplyPerTroop))
            .replace('${peek}', String(unit.peek)))}</div>
            </div>
        `;
    }
}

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
 * Iron and Whisper — client entry point.
 *
 * The two sides see different games, so almost everything here branches on
 * `side`. Nothing in this file may show a player something the server did not
 * send them: the filtering is done in View.php, and the client simply draws
 * what it was given.
 */
class Game {
    constructor(bga) {
        /** The side the person looking at the screen is playing. Null for spectators. */
        this.side = null;
        /** The Insurgency's hand. Empty for anyone else — they are never sent it. */
        this.hand = [];
        /** The solo opponent, or null in a two-player game. */
        this.bot = null;
        /** Which step of the current side's turn we are on; -1 for none. */
        this.phase = -1;
        /**
         * The army list entry the pointer is over, by name, or null.
         *
         * Kept by name rather than by element because the list is rebuilt on every
         * board change — a dozen times on a full refresh — and the highlight has to
         * survive that. If the army it names has gone (a line was cut while the
         * pointer sat there) the highlight goes with it.
         */
        this.hoveredArmy = null;
        /** Reused rather than rebuilt, so repeated opens do not leak dialogs. */
        this.pileDialog = null;
        /**
         * What happened on the last turn somebody else took.
         *
         * Deliberately persistent rather than animated: an animation plays once and
         * is gone, and in a turn-based game you often arrive after it played. These
         * markers survive a reload and can be read at your own pace. Cleared when
         * the acting side is you — you do not need a ghost of your own move.
         */
        this.lastTurn = null;
        this.handClickHandler = () => { };
        this.bga = bga;
        this.bga.states.register('Resolve', new Resolve(this, bga));
        this.bga.states.register('InsurgencyTurn', new InsurgencyTurn(this, bga));
        this.bga.states.register('EmpireTurn', new EmpireTurn(this, bga));
    }
    setup(gamedatas) {
        this.gamedatas = gamedatas;
        // The server says who you are. Working it back from a player id is how
        // the hand ended up invisible: one lookup miss and the Insurgency was
        // treated as a spectator.
        this.side = gamedatas.you;
        this.hand = gamedatas.hand ?? [];
        // #iaw-shell exists only to be measured: the narrow-screen layout is
        // switched on it by watchWidth, so it follows the game area's width
        // rather than the window's.
        this.bga.gameArea.getElement().insertAdjacentHTML('beforeend', `
            <div id="iaw-shell">
            <div id="iaw-table">
                <div id="iaw-board-area"></div>
                <div id="iaw-side-area">
                    <div id="iaw-state" class="${this.side ?? 'spectator'}">
                        <div class="iaw-frame-title">
                            <span class="iaw-state-side">${this.sideTitle()}${sideMark(this.side)}</span>
                            <span id="iaw-clock"></span>
                        </div>
                        <div id="iaw-card-counts"></div>
                        <div id="iaw-phases"></div>
                    </div>
                    <div id="iaw-zoom"></div>
                    <div id="iaw-staging">
                        <div class="iaw-frame-title">${_('Turn Status')}</div>
                        <div id="iaw-staging-text"></div>
                        <div id="iaw-hand"></div>
                    </div>
                    <div id="iaw-armies-frame" hidden>
                        <div class="iaw-frame-title">${_('Armies')}</div>
                        <div id="iaw-armies"></div>
                    </div>
                    <div id="iaw-last-turn"></div>
                    <div id="iaw-primer"></div>
                </div>
            </div>
            </div>
        `);
        this.board = new BoardView(document.getElementById('iaw-board-area'), gamedatas.scenario, gamedatas.towns, this.side, gamedatas.counterforce ?? false);
        // The card counts are derived from the board, like the armies, so they
        // are redrawn whenever it changes: a look or a resolution turns cards
        // face up, and nothing else would tell the state box.
        this.board.onBoardChanged(() => {
            this.renderArmies();
            this.renderCardCounts();
        });
        this.board.setLastResolved(gamedatas.lastResolved);
        this.board.render();
        this.watchWidth();
        // The silhouettes are files, so they arrive after the first paint. The
        // board is drawn and usable without them. The prose beside it draws
        // them too, as icons, so that is redrawn once they land.
        this.board.loadFrames().then(() => {
            this.renderPrimer();
            this.renderPhases();
            this.help?.refreshStartOverlay(this.side);
            fillSideMarks(this.board.pawnSvg());
        });
        // The bot has no player record, so it gets a panel of its own rather
        // than a row in gamedatas.players.
        this.bot = gamedatas.bot;
        if (this.bot) {
            this.bga.playerPanels.addAutomataPlayerPanel(this.bot.id, this.bot.name, {
                color: this.bot.side === 'empire' ? '6b3fa0' : '2e7d4f',
                score: this.bot.score,
            });
        }
        const sideLabel = (side) => (side === 'empire' ? _('Empire') : _('Rebels')) + sideMark(side, this.board.pawnSvg());
        Object.entries(gamedatas.players).forEach(([playerId, player]) => {
            this.bga.playerPanels.getElement(Number(playerId)).insertAdjacentHTML('beforeend', `
                <div class="iaw-player-side">${sideLabel(player.side)}</div>
            `);
        });
        if (this.bot) {
            this.bga.playerPanels.getElement(this.bot.id).insertAdjacentHTML('beforeend', `
                <div class="iaw-player-side">${sideLabel(this.bot.side)}</div>
            `);
        }
        this.help = new Help(gamedatas.scenario, this.board, gamedatas.locationValue ?? false, gamedatas.rebelsHold ?? false, gamedatas.counterforce ?? false);
        this.help.install();
        this.renderPrimer();
        // The same reminder, blown up and shown once at the start of the game:
        // round 1 is the closest thing to "just sat down" that a page load can
        // tell, since every reload re-runs setup() with no other signal for it.
        if (gamedatas.round <= 1) {
            this.help.showStartOverlay(this.side);
        }
        this.renderPhases();
        this.wireArmyHover();
        this.board.onStackClick((townId, faceUp) => this.showPile(townId, faceUp));
        this.board.onTroopClick(() => this.showTroopZoom());
        document.addEventListener('keydown', event => {
            if (event.key === 'Escape') {
                this.dismissZoom();
            }
        });
        this.renderHand();
        this.updateClock(gamedatas.deckCount, gamedatas.handCount, gamedatas.round);
        this.setupNotifications();
    }
    // -- shared UI ----------------------------------------------------------
    /**
     * The clock is public information and worth showing plainly: the deck size
     * divided by the hand size is exactly how many turns are left.
     */
    updateClock(deckCount, handCount, round) {
        const element = document.getElementById('iaw-clock');
        if (!element) {
            return;
        }
        const scenario = this.gamedatas.scenario;
        const deckSize = Object.values(scenario.deck).reduce((sum, count) => sum + count, 0);
        // The hand is the rebels' whatever side you are: the Empire has none,
        // and reads how many cards are coming at it here. With option 104 the
        // rebels may hold cards, so it is not always the hand size.
        element.innerHTML = [
            _('${turn}/${turns} turns')
                .replace('${turn}', String(Math.min(round, scenario.turns)))
                .replace('${turns}', String(scenario.turns)),
            _('${deck}/${size} cards')
                .replace('${deck}', String(deckCount))
                .replace('${size}', String(deckSize)),
            _('${hand} in hand').replace('${hand}', String(handCount)),
        ].map(part => `<span>${part}</span>`).join(' ');
    }
    /**
     * What the deck is made of, and how much of it is face up on the table.
     *
     * Both halves are public, and only public: the deck's composition is in the
     * scenario, and a face-up card is on the table for everyone. Face-down
     * cards and the hand are left out even for the rebels, who know their own,
     * so that both sides read identical numbers here — the line is a fact about
     * the table, not about what one player happens to remember. Subtracting
     * one from the other is how a player bounds what is still unseen.
     *
     * Types come from the scenario rather than being written in as +0 and +1,
     * so graded cards (open question 2) need nothing changed here.
     */
    renderCardCounts() {
        const element = document.getElementById('iaw-card-counts');
        if (!element) {
            return;
        }
        const scenario = this.gamedatas.scenario;
        const faceUp = {};
        Object.values(this.board.allTowns()).forEach(town => {
            town.revealed.forEach(card => {
                if (card.type !== null) {
                    faceUp[card.type] = (faceUp[card.type] ?? 0) + 1;
                }
            });
        });
        // Cheapest card first, the order a player reads a deck in.
        const types = Object.keys(scenario.deck)
            .filter(type => scenario.cardTypes[type])
            .sort((a, b) => scenario.cardTypes[a].presence - scenario.cardTypes[b].presence);
        const row = (counts) => types.map(type => `<span class="iaw-card-count">${counts[type] ?? 0}&times;${presenceHtml(scenario.cardTypes[type].presence, '', scenario.cardTypes[type].label)}</span>`).join('');
        element.innerHTML = `
            <div title="${_('Every card in the game, by what it is worth')}">
                <span class="iaw-card-counts-label">${_('In the deck')}</span>${row(scenario.deck)}</div>
            <div title="${_('Cards face up anywhere on the board, by what they are worth. Face-down cards are not counted, for either side.')}">
                <span class="iaw-card-counts-label">${_('Face up')}</span>${row(faceUp)}</div>
        `;
    }
    /**
     * Choose one of three layouts from the game area's width:
     *
     * - **side by side**, the board and the column next to each other, when
     *   both fit;
     * - **stacked**, the column under the board (2026-12-05), when they do not
     *   fit side by side but the area is wider than a phone — a wide map such
     *   as Two Valleys on an ordinary laptop, where swiping between panels on a
     *   desktop would be strange;
     * - **narrow**, map and column as two panels to swipe between, on a phone
     *   (issue #17), where stacking would put the hand a long scroll from the
     *   map.
     *
     * The side-by-side threshold is measured, since the board's width is the
     * map's: the board, the gap and the column's minimum. The two constants
     * mirror `#iaw-table`'s gap and `#iaw-side-area`'s min-width in Game.scss.
     * PHONE_MAX is the old container query's 700px, the width below which the
     * swipe layout was always used.
     */
    watchWidth() {
        const TABLE_GAP = 24;
        const SIDE_MIN = 220;
        const PHONE_MAX = 700;
        const shell = document.getElementById('iaw-shell');
        const board = document.getElementById('iaw-board');
        if (!shell || !board) {
            return;
        }
        const check = () => {
            const width = shell.clientWidth;
            const sideBySide = width >= board.offsetWidth + TABLE_GAP + SIDE_MIN;
            const phone = width < PHONE_MAX;
            shell.classList.toggle('iaw-narrow', !sideBySide && phone);
            shell.classList.toggle('iaw-stacked', !sideBySide && !phone);
            // Stacked, the column is drawn as wide as the board above it.
            shell.style.setProperty('--iaw-board-width', `${board.offsetWidth}px`);
        };
        check();
        if (typeof ResizeObserver !== 'undefined') {
            new ResizeObserver(check).observe(shell);
        }
    }
    /**
     * The first thing in the column, on a band in your side's colour: which
     * side this window is playing. Two windows side by side in a two-account
     * game could not be told apart, and the side was otherwise named only in
     * the rules summary at the foot of the column.
     */
    sideTitle() {
        if (this.side === null) {
            return _('Watching');
        }
        return this.side === 'insurgency' ? _('Playing Rebels') : _('Playing Empire');
    }
    /**
     * The Empire's armies, one per supply network.
     *
     * Usually there is one. When a line is cut there are two, and the split is
     * the single most consequential thing on the board — each half now feeds
     * itself or starves — so it is worth saying in words rather than leaving
     * to be read off twelve separate supply badges.
     */
    renderArmies() {
        const element = document.getElementById('iaw-armies');
        if (!element) {
            return;
        }
        // The frame's title has nothing to say about an Empire with no troops
        // left standing, so the whole thing goes rather than leaving a heading
        // over an empty box.
        const frame = document.getElementById('iaw-armies-frame');
        const armies = this.board.armies();
        if (frame) {
            frame.hidden = armies.length === 0;
        }
        if (!armies.length) {
            element.innerHTML = '';
            return;
        }
        element.innerHTML = armies.map(army => `
            <div class="iaw-army${army.supplyUsed > army.supplyAvailable || army.starving > 0 || army.goingShort > 0 ? ' over' : ''}"
                 data-army="${army.name}"
                 title="${_('Hover to find this army on the map')}">
                <div class="iaw-army-pawn">${this.board.pawnSvg()}</div>
                <div class="iaw-army-detail">
                    <div class="iaw-army-name">${army.name} ${_('Army')}
                        <span class="iaw-army-load"
                              title="${_('Supply used, of supply available')}"
                            >(${army.supplyUsed}/${army.supplyAvailable})</span></div>
                    <div class="iaw-army-supply">${this.supplySentence(army)}</div>
                    ${this.armyWarningHtml(army)}
                </div>
            </div>
        `).join('');
        // The list was just rebuilt under the pointer, so the highlight has to
        // be put back — and dropped if that army no longer exists.
        const hovered = armies.find(army => army.name === this.hoveredArmy);
        if (this.hoveredArmy && !hovered) {
            this.hoveredArmy = null;
        }
        this.board.setArmyHighlight(hovered ? hovered.towns : []);
        if (hovered) {
            element.querySelector(`[data-army="${hovered.name}"]`)?.classList.add('hovered');
        }
    }
    /**
     * What an army's supply means for it, in words.
     *
     * While the Empire stages a turn the list follows the staging, so the
     * sentence is about the end of *this* turn: an army already under notice
     * that is still short loses troops now, and one that has only just gone
     * short is put under notice. Otherwise it is the server's forecast, which
     * falls due at the end of the Empire's next turn.
     */
    armyWarningHtml(army) {
        const staging = this.board.isProjecting();
        if (army.starving > 0) {
            const text = staging
                ? _('${n} will starve at the end of this turn unless its supply is restored. You choose which.')
                : _('${n} will starve at the end of the Empire\'s next turn unless its supply is restored. The Empire chooses which.');
            return `<div class="iaw-army-starving">${text.replace('${n}', String(army.starving))}</div>`;
        }
        if (army.goingShort > 0) {
            return `<div class="iaw-army-starving">${_('${n} over its supply: it goes under notice at the end of this turn, and starves at the end of your next unless its supply is restored.')
                .replace('${n}', String(army.goingShort))}</div>`;
        }
        return '';
    }
    /**
     * Hovering an army lights its network on the map.
     *
     * Delegated from the container and bound once, because the entries
     * themselves are thrown away and rebuilt on every board change — listeners
     * attached to them would not survive a single notification.
     */
    wireArmyHover() {
        const element = document.getElementById('iaw-armies');
        if (!element) {
            return;
        }
        element.addEventListener('mouseover', event => {
            const entry = event.target?.closest('.iaw-army');
            this.highlightArmy(entry?.dataset.army ?? null);
        });
        element.addEventListener('mouseleave', () => this.highlightArmy(null));
    }
    highlightArmy(name) {
        if (name === this.hoveredArmy) {
            return;
        }
        this.hoveredArmy = name;
        document.querySelectorAll('.iaw-army.hovered')
            .forEach(node => node.classList.remove('hovered'));
        const army = this.board.armies().find(candidate => candidate.name === name);
        this.board.setArmyHighlight(army ? army.towns : []);
        if (army) {
            document.querySelector(`.iaw-army[data-army="${name}"]`)?.classList.add('hovered');
        }
    }
    /**
     * Kept as one translatable sentence with placeholders rather than
     * concatenated fragments, which no translator can reorder.
     */
    supplySentence(army) {
        // Where the supply comes from is the other half of a cut line: an army
        // of four drawing on three towns loses a third of its ceiling with the
        // first town it gives up. Only towns that actually contribute are
        // counted — a town the rebels have won stays in the network, and feeds
        // nothing, for ever.
        const sentence = army.supplyTowns === 1
            ? _('${troops} troops using ${used} supply of ${available} available from one town.')
            : _('${troops} troops using ${used} supply of ${available} available from ${towns} towns.');
        return sentence
            .replace('${troops}', presenceHtml(army.troops, '', _('Presence this army carries')))
            .replace('${used}', String(army.supplyUsed))
            .replace('${available}', String(army.supplyAvailable))
            .replace('${towns}', String(army.supplyTowns));
    }
    onHandClick(handler) {
        this.handClickHandler = handler;
    }
    /**
     * @param assigned card id => town it is staged for, drawn as already dealt with
     * @param selected the card currently picked up, drawn as picked up
     */
    renderHand(assigned = {}, selected = null) {
        const element = document.getElementById('iaw-hand');
        if (!element) {
            return;
        }
        // If the server sent a hand, it is yours. Deciding that here would only
        // be a second opinion, and a second opinion can disagree. Anyone else
        // reads the rebels' card count off the clock, so this stays empty
        // rather than repeating it under a heading.
        if (this.gamedatas.hand === null) {
            element.innerHTML = '';
            return;
        }
        element.innerHTML = this.hand.map(card => {
            const label = String(card.presence ?? 0);
            const staged = assigned[card.id] ? ' staged' : '';
            const picked = card.id === selected ? ' selected' : '';
            const where = assigned[card.id] ? ` title="${assigned[card.id]}"` : '';
            return `<span class="iaw-card hand ${card.type}${staged}${picked}" draggable="true"
                          data-card-id="${card.id}"${where}>${presenceHtml(label)}</span>`;
        }).join('');
        element.querySelectorAll('.iaw-card').forEach(node => {
            const cardId = Number(node.dataset.cardId);
            node.addEventListener('click', () => this.handClickHandler(cardId));
            node.addEventListener('dragstart', event => {
                event.dataTransfer?.setData('text/plain', String(cardId));
                node.classList.add('dragging');
            });
            node.addEventListener('dragend', () => node.classList.remove('dragging'));
        });
    }
    /**
     * Which step of your side's turn the game is waiting on, or -1 for none.
     *
     * The steps that happen on commit — looking, starving, drawing — are never
     * current, because nobody is ever asked about them. Each state class sets
     * this on entering; `NextTurn` and the opponent's turn clear it.
     */
    setPhase(phase) {
        this.phase = phase;
        this.renderPhases();
    }
    renderPhases() {
        const element = document.getElementById('iaw-phases');
        if (element && this.help) {
            element.innerHTML = this.help.phaseListHtml(this.side, this.phase);
        }
    }
    /**
     * The card or troop under inspection, drawn large in the side column.
     *
     * Clicking a card in hand selects it for placement *and* shows it here —
     * selection used to change nothing on screen at all, which is why players
     * reported that click-then-click did not work.
     */
    showZoom(html, footer = '', onDismiss) {
        const element = document.getElementById('iaw-zoom');
        if (!element) {
            return;
        }
        this.onZoomDismiss = onDismiss;
        if (!html) {
            element.innerHTML = '';
            element.classList.remove('open');
            document.getElementById('iaw-side-area')?.classList.remove('zoomed');
            return;
        }
        element.innerHTML = `
            <button type="button" class="iaw-zoom-close"
                    title="${_('Close')}" aria-label="${_('Close')}">&times;</button>
            ${html}
            ${footer ? `<div class="iaw-zoom-hint">${footer}</div>` : ''}
        `;
        element.classList.add('open');
        document.getElementById('iaw-side-area')?.classList.add('zoomed');
        element.querySelector('.iaw-zoom-close')
            ?.addEventListener('click', () => this.dismissZoom());
    }
    /**
     * Close the panel, and tell whoever opened it.
     *
     * A card opened by selecting it has to put the card down as well as close
     * the panel, which is what `onDismiss` is for; a card opened to be looked at
     * has nothing to undo.
     */
    dismissZoom() {
        const dismiss = this.onZoomDismiss;
        this.clearZoom();
        dismiss?.();
    }
    clearZoom() {
        this.onZoomDismiss = undefined;
        const element = document.getElementById('iaw-zoom');
        if (element) {
            element.innerHTML = '';
            element.classList.remove('open');
        }
        document.getElementById('iaw-side-area')?.classList.remove('zoomed');
    }
    zoomCard(card, footer = '', onDismiss) {
        this.showZoom(this.help.cardDetailHtml(card), footer, onDismiss);
    }
    showTroopZoom() {
        this.showZoom(this.help.troopDetailHtml());
    }
    /**
     * A town's agents, in the order they were placed, newest on top.
     *
     * Order is real information for both sides: the top of the pile is what the
     * Empire's next look reads. The rebels see the faces of their own cards —
     * remembering twenty turns of placements across twelve towns is clerical
     * rather than strategic, and the player who keeps notes should not beat the
     * player who does not.
     */
    showPile(townId, faceUp) {
        const town = this.board.getTown(townId);
        const cards = faceUp ? town.revealed : town.pile;
        const label = this.gamedatas.scenario.towns[townId].label;
        // Rebuilt every time rather than reused. A BGA popin's close button
        // destroys its DOM — that is what replaceCloseCallback exists for — so a
        // kept instance opens exactly once and then silently does nothing.
        this.pileDialog?.destroy();
        this.pileDialog = new ebg.popindialog();
        this.pileDialog.create('iaw-pile-dialog');
        this.pileDialog.setMaxWidth(560);
        this.pileDialog.setTitle(`${label} — ${faceUp
            ? _('face up') : _('face down')}`);
        this.pileDialog.setContent(cards.length
            ? `<div class="iaw-pile-view">${cards.map((card, index) => `
                   <div class="iaw-pile-row">
                       <span class="iaw-pile-position">${index === 0
                ? _('top') : String(index + 1)}</span>
                       ${this.help.cardDetailHtml(card)}
                   </div>`).join('')}</div>`
            : `<p>${_('Nothing here.')}</p>`);
        this.pileDialog.show();
    }
    setStagingText(html) {
        const element = document.getElementById('iaw-staging-text');
        if (element) {
            element.innerHTML = html;
        }
    }
    /**
     * The permanent reminder of what your side does, below everything that
     * changes. Rendered once: nothing in it depends on the state of the game.
     * Which side you are is said by the Game Status band at the top; this
     * frame was tried up there and cost too much of the column.
     */
    renderPrimer() {
        const element = document.getElementById('iaw-primer');
        if (!element || !this.help) {
            return;
        }
        // No wiring: "How to play" is an ordinary link to the manual, which is
        // what lets the start card's copy of this markup work as well.
        element.innerHTML = this.help.primerHtml(this.side, 'column');
    }
    /** A finished game's replay, or "replay from here" in one still running. */
    isReplay() {
        return typeof g_replayFrom !== 'undefined'
            || (typeof g_archive_mode !== 'undefined' && g_archive_mode);
    }
    cardById(cardId) {
        return this.hand.find(card => card.id === cardId);
    }
    // -- notifications ------------------------------------------------------
    setupNotifications() {
        this.bga.notifications.setupPromiseNotifications({});
    }
    /**
     * Cards land on top of their piles. This arrives with ids and no types: the
     * Insurgency fills the faces in from the hand it already holds, and for
     * everyone else they stay face down.
     */
    async notif_cardsPlaced(args) {
        Object.entries(args.cards).forEach(([townId, cardIds]) => {
            const town = this.board.getTown(townId);
            // Placed one at a time, so the last one given ends up on top.
            [...cardIds].reverse().forEach(cardId => {
                const known = this.cardById(cardId);
                town.pile.unshift(known ?? { id: cardId, type: null, presence: null });
            });
            town.pileSize = town.pile.length;
            town.cardCount += cardIds.length;
            this.board.updateTown(townId);
        });
        // Face up if they are yours, backs if they are not: the payload carries
        // real types only for the side that placed them.
        const placed = {};
        Object.entries(args.cards).forEach(([townId, cardIds]) => {
            placed[townId] = cardIds.map(cardId => ({
                presence: this.board.getTown(townId).pile
                    .find(card => card.id === cardId)?.presence ?? null,
            }));
        });
        this.recordLastTurn('insurgency', {
            side: 'insurgency', moves: [], produced: {}, placed,
        });
        this.hand = [];
        if (this.gamedatas.hand !== null) {
            this.gamedatas.hand = [];
        }
        this.renderHand();
    }
    /**
     * Log-only notifications. The board is moved by the notification that
     * follows each of these; these exist so the game log reads as an account of
     * the turn — which town was built in, what marched where, how many cards
     * went into each pile — rather than a one-line summary.
     */
    async notif_built(args) {
    }
    async notif_marched(args) {
    }
    async notif_placedIn(args) {
    }
    /**
     * Someone put up or took down a standing offer to end the game. Log only —
     * the turn states read the current offers from their args, so there is
     * nothing to move on the board.
     */
    async notif_endOffered(args) {
    }
    async notif_empireMoved(args) {
        Object.entries(args.troops).forEach(([townId, troops]) => {
            this.board.getTown(townId).troops = troops;
            this.board.updateTown(townId);
        });
        this.recordLastTurn('empire', {
            side: 'empire',
            moves: args.moves ?? [],
            produced: args.produced ?? {},
            placed: {},
        });
    }
    /**
     * Remember one side's turn, unless it was yours.
     *
     * `mine` is decided from the side rather than the player id, because the
     * bot has no player row and would otherwise never be recognised as the
     * opponent.
     */
    recordLastTurn(actingSide, turn) {
        this.lastTurn = actingSide === this.side ? null : turn;
        this.renderLastTurn();
        if (this.lastTurn) {
            this.callAttention();
        }
    }
    /**
     * Pulse the opponent's last turn on the board until the player does
     * anything — a click or a key anywhere (2026-12-08). The marks stay on the
     * board after that; only the movement stops, so it draws the eye when the
     * turn arrives and is out of the way once you start on yours. Earlier the
     * marks sat still on the principle that history should; in practice they
     * were missed.
     */
    callAttention() {
        this.board.setAttention(true);
        const stop = () => {
            this.board.setAttention(false);
            document.removeEventListener('pointerdown', stop, true);
            document.removeEventListener('keydown', stop, true);
        };
        document.addEventListener('pointerdown', stop, true);
        document.addEventListener('keydown', stop, true);
    }
    /**
     * Draw what the opponent just did: ghost arrows across the edges they marched over,
     * their cards above the towns they landed in, and the same lines their own
     * staging panel showed them, in the side column.
     */
    renderLastTurn() {
        const element = document.getElementById('iaw-last-turn');
        const turn = this.lastTurn;
        this.board.setGhostArrows(turn?.moves ?? []);
        this.board.setOverlay(turn?.placed ?? {}, true);
        this.board.setGhostBuilt(turn?.produced ?? {});
        if (!element) {
            return;
        }
        if (!turn) {
            element.innerHTML = '';
            return;
        }
        const label = (townId) => this.gamedatas.scenario.towns[townId].label;
        const lines = [];
        Object.entries(turn.produced).forEach(([townId, count]) => {
            lines.push(`${_('Built')} ${count} ${_('at')} <b>${label(townId)}</b>`);
        });
        turn.moves.forEach(move => {
            lines.push(`${move.count} ${_('from')} <b>${label(move.from)}</b>
                        ${_('to')} <b>${label(move.to)}</b>`);
        });
        Object.entries(turn.placed).forEach(([townId, cards]) => {
            lines.push(`${cards.length} ${cards.length === 1 ? _('agent') : _('agents')}
                        ${_('to')} <b>${label(townId)}</b>`);
        });
        element.innerHTML = `
            <div class="iaw-last-turn">
                <div class="iaw-frame-title">${_('Last Turn')}</div>
                ${lines.length
            ? lines.map(line => `<div>${line}</div>`).join('')
            : `<div class="iaw-hint">${_('Nothing moved.')}</div>`}
            </div>
        `;
    }
    /**
     * A look turns the top card of a pile face up, where it stays. This is
     * public: the cards are on the table, and the Insurgency could work out
     * what the Empire had seen in any case.
     */
    async notif_cardsRevealed(args) {
        Object.entries(args.revealed).forEach(([townId, cards]) => {
            const town = this.board.getTown(townId);
            const turned = new Set(cards.map(card => card.id));
            town.pile = town.pile.filter(card => !turned.has(card.id));
            town.revealed.push(...cards);
            town.pileSize = town.pile.length;
            this.board.updateTown(townId);
        });
    }
    async notif_townResolved(args) {
        // A real player's score is kept by the framework's counter, which
        // updates itself. The bot's is ours to move.
        if (this.bot && args.player_id === this.bot.id) {
            this.bot.score += args.points + args.locationPoints;
            this.bga.playerPanels.getScoreCounter(this.bot.id)?.setValue(this.bot.score);
        }
        const town = this.board.getTown(args.town_id);
        town.resolved = true;
        town.winner = args.winner;
        town.resolvedCardPresence = args.cardPresence;
        town.resolvedTroopPresence = args.troopPresence;
        // Only the loser's commitment leaves. The Empire keeps its garrison in
        // a town it wins, so zeroing troops here made them vanish until the
        // next turn's notification put them back.
        town.troops -= args.troopsLost;
        town.pile = [];
        town.pileSize = 0;
        // Captured cards are taken off the board; cards the Insurgency held
        // stay, face up.
        town.revealed = args.winner === 'empire' ? [] : args.pile;
        town.cardCount = town.revealed.length;
        this.board.updateTown(args.town_id);
        this.board.setLastResolved(args.town_id);
        // Said once, loudly, with the town itself marked in red so the
        // announcement and the place it is about are connected. The board keeps
        // its own record of the numbers afterwards.
        this.board.setResolving(args.town_id);
        // Not in a replay: the card waits for a click nobody in a replay makes,
        // so they piled up on screen. The red mark and the result under the
        // town's name carry the same numbers. Not `bgaAnimationsActive()`
        // either — that is also false in a background tab, and a player coming
        // back to one should still be told.
        if (this.isReplay()) {
            return;
        }
        this.help.showResolution({
            townId: args.town_id,
            winner: args.winner,
            cardPresence: args.cardPresence,
            troopPresence: args.troopPresence,
            points: args.points,
            locationPoints: args.locationPoints,
            holder: args.holder ?? null,
            defence: args.defence ?? 0,
        }, () => this.board.setResolving(null));
    }
    /**
     * Troops that have starved, taken off the board.
     *
     * This handler did not exist, and the notification carries an authoritative
     * troop count for every town — so after any starvation the board went on
     * showing troops that were gone, through the rebels' whole turn and the
     * Empire's next resolve phase, until the next `empireMoved` re-synced it.
     * Anyone planning a resolution in that window was reading a garrison that
     * was not there.
     */
    async notif_troopsStarved(args) {
        // Starved troops score for the rebels. A person's counter moves by
        // itself; the bot's is ours to move, and this handler used to forget,
        // so a solo Empire saw the rebels' score stand still when it starved.
        if (this.bot && args.player_id === this.bot.id) {
            this.bot.score += args.points;
            this.bga.playerPanels.getScoreCounter(this.bot.id)?.setValue(this.bot.score);
        }
        Object.entries(args.troops ?? {}).forEach(([townId, troops]) => {
            this.board.getTown(townId).troops = troops;
            this.board.updateTown(townId);
        });
    }
    /**
     * Which garrisons are under notice. Sent every Empire turn, including when
     * it is empty, because a repaired supply line has to clear the warning as
     * visibly as breaking one raised it.
     */
    async notif_starvationWarning(args) {
        Object.keys(this.board.allTowns()).forEach(townId => {
            this.board.getTown(townId).starving = args.starving[townId] ?? 0;
            this.board.updateTown(townId);
        });
    }
    async notif_deckCount(args) {
        this.gamedatas.deckCount = args.deckCount;
        this.gamedatas.handCount = args.handCount;
        // The round advances at the end of the Empire's turn. Reusing the one
        // from setup left the counter stuck at whatever it read on page load.
        this.gamedatas.round = args.round;
        this.updateClock(args.deckCount, args.handCount, args.round);
    }
    async notif_handDrawn(args) {
        this.hand = args.hand;
        this.gamedatas.hand = args.hand;
        this.renderHand();
    }
    async notif_gameEnding(args) {
        this.board.clearInteraction();
    }
    /**
     * The result, with both scores. The message is the point; the bot's score
     * rides along so its panel ends on the authoritative number even if an
     * earlier notification was missed.
     */
    async notif_finalScore(args) {
        if (this.bot && args.bot_score !== null) {
            this.bot.score = args.bot_score;
            this.bga.playerPanels.getScoreCounter(this.bot.id)?.setValue(this.bot.score);
        }
    }
}

export { Game };
