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
export function sideMark(side: Side | null, pawnSvg: string = ''): string {
    if (side === null) {
        return '';
    }
    return `<span class="iaw-side-mark ${side}" aria-hidden="true">${side === 'empire' ? pawnSvg : ''}</span>`;
}

/** Draw the pawn into every mark that was put on the page before it loaded. */
export function fillSideMarks(pawnSvg: string): void {
    document.querySelectorAll('.iaw-side-mark.empire').forEach(mark => {
        mark.innerHTML = pawnSvg;
    });
}
