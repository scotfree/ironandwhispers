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

export function endOfferLabel(offered: boolean): string {
    return offered ? _('Withdraw offer to end') : _('Offer to end the game');
}

/** @param settles whether ending resolves what is still open; not so under Counterforce */
export function endOfferHtml(offered: boolean, opponentOffered: boolean, settles = true): string {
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
