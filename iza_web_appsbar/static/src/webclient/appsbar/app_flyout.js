import { Component, onWillUnmount, useEffect, useRef, useState } from '@odoo/owl';

import { useService } from '@web/core/utils/hooks';

/**
 * Cascading navigation for the application rail.
 *
 * Resting the pointer on an application icon opens that application's real menu
 * tree beside the rail; resting on an entry that has children opens its
 * children beside it, and so on to whatever depth the menus actually go.
 *
 * Nothing here is hard-coded: every panel is built from
 * `menu.getMenuAsTree(id).childrenTree`, which is Odoo's own structure, so a
 * menu added by a custom module appears without this file knowing about it.
 */

/**
 * How long the pointer has to rest before a level opens.
 *
 * Long enough that crossing the rail on the way somewhere else opens nothing,
 * short enough that deliberately stopping on an icon feels answered rather than
 * waited out.
 */
export const OPEN_DELAY = 400;

/**
 * Grace period before the hierarchy closes.
 *
 * Travelling from a parent entry to its submenu means crossing a gap and
 * usually a sibling or two on the way, so leaving one does not close anything
 * straight away - anywhere in the hierarchy cancels the pending close.
 */
export const CLOSE_DELAY = 400;

/** Width of a panel, and the row height used to place the next one. */
const PANEL_WIDTH = 248;
const ROW_HEIGHT = 34;
const PANEL_PADDING = 6;
const HEADER_HEIGHT = 30;
const EDGE_GAP = 8;

/** A delay that can be restarted and cancelled. */
export class HoverTimer {
    constructor() {
        this.handle = null;
    }

    start(callback, delay) {
        this.cancel();
        this.handle = setTimeout(callback, delay);
    }

    cancel() {
        if (this.handle !== null) {
            clearTimeout(this.handle);
            this.handle = null;
        }
    }
}

/**
 * Where a panel should sit, given the thing it opens from.
 *
 * Fixed coordinates rather than a CSS anchor: the panel lives in the overlay
 * container at body level, deliberately, so that the rail's own `overflow` and
 * its sliding transform cannot clip it.
 *
 * `estimatedHeight` is only used to decide the first paint. The panel measures
 * itself once mounted and corrects, which matters when a long menu has to be
 * pushed up to stay on screen.
 */
function placePanel(anchor, itemCount, { below = false, header = false } = {}) {
    const height = itemCount * ROW_HEIGHT + PANEL_PADDING * 2 + (header ? HEADER_HEIGHT : 0);
    const viewportW = document.documentElement.clientWidth;
    const viewportH = document.documentElement.clientHeight;

    // Open to the right of the anchor, and flip to its left when there is no
    // room - a rail on a narrow window, or a third level on a small screen.
    let left = anchor.right + (below ? 0 : 2);
    if (left + PANEL_WIDTH > viewportW - EDGE_GAP) {
        left = Math.max(EDGE_GAP, anchor.left - PANEL_WIDTH - 2);
    }

    // Line the first entry up with the thing that opened it, then keep the
    // whole panel on screen.
    let top = below ? anchor.bottom : anchor.top - PANEL_PADDING;
    top = Math.min(top, viewportH - height - EDGE_GAP);
    top = Math.max(EDGE_GAP, top);

    return { left, top };
}

/**
 * One level of the cascade. Renders its own children recursively.
 */
export class FlyoutPanel extends Component {
    static template = 'iza_web_appsbar.FlyoutPanel';
    static props = {
        items: Array,
        anchor: Object,
        // Only the root panel carries one: it names the application the cascade
        // belongs to, which is what the icon's tooltip used to say.
        title: { type: String, optional: true },
        depth: { type: Number, optional: true },
        onSelect: Function,
        onEnter: Function,
        onLeave: Function,
    };

    setup() {
        this.root = useRef('root');
        this.openTimer = new HoverTimer();
        this.closeChildTimer = new HoverTimer();

        this.state = useState({
            openId: null,
            anchor: null,
            ...placePanel(this.props.anchor, this.props.items.length, {
                header: !!this.props.title,
            }),
        });

        // The estimate above is good enough to paint with; this corrects it
        // from the real height, which is only knowable once the panel exists.
        useEffect(
            (el) => {
                if (!el) {
                    return;
                }
                const box = el.getBoundingClientRect();
                const viewportH = document.documentElement.clientHeight;
                const overflow = box.bottom - (viewportH - EDGE_GAP);
                if (overflow > 0) {
                    this.state.top = Math.max(EDGE_GAP, this.state.top - overflow);
                }
            },
            () => [this.root.el]
        );

        onWillUnmount(() => {
            this.openTimer.cancel();
            this.closeChildTimer.cancel();
        });
    }

    get depth() {
        return this.props.depth || 0;
    }

    hasChildren(item) {
        return !!(item.childrenTree && item.childrenTree.length);
    }

    get openItem() {
        return this.props.items.find((item) => item.id === this.state.openId);
    }

    get panelStyle() {
        return `left: ${this.state.left}px; top: ${this.state.top}px; width: ${PANEL_WIDTH}px;`;
    }

    // -- Hover -------------------------------------------------------------

    onItemEnter(item, ev) {
        // Hover is a pointer idea. Touch and pen open the menu by tapping the
        // entry, which the anchor below already does.
        if (ev.pointerType && ev.pointerType !== 'mouse') {
            return;
        }
        this.props.onEnter();
        this.closeChildTimer.cancel();

        if (item.id === this.state.openId) {
            this.openTimer.cancel();
            return;
        }

        if (!this.hasChildren(item)) {
            // A leaf cannot open anything, but moving onto one still means the
            // open submenu is no longer what the pointer is heading for.
            this.openTimer.cancel();
            this.scheduleChildClose();
            return;
        }

        const anchor = ev.currentTarget.getBoundingClientRect();
        this.openTimer.start(() => {
            this.state.anchor = anchor;
            this.state.openId = item.id;
        }, OPEN_DELAY);

        if (this.state.openId) {
            this.scheduleChildClose();
        }
    }

    onItemLeave() {
        this.openTimer.cancel();
    }

    /**
     * Close the open submenu, unless the pointer reaches it first.
     *
     * The same grace the whole hierarchy gets: the path from an entry to its
     * submenu crosses siblings, and none of those crossings should take the
     * submenu away.
     */
    scheduleChildClose() {
        this.closeChildTimer.start(() => {
            this.state.openId = null;
            this.state.anchor = null;
        }, CLOSE_DELAY);
    }

    onPanelEnter() {
        this.props.onEnter();
        this.closeChildTimer.cancel();
    }

    onPanelLeave() {
        this.props.onLeave();
    }

    // -- Selection ---------------------------------------------------------

    onItemClick(item, ev) {
        ev.preventDefault();
        // A branch is navigated by hovering it; clicking one that has no action
        // of its own would otherwise do nothing at all.
        if (!item.actionID && this.hasChildren(item)) {
            this.state.anchor = ev.currentTarget.getBoundingClientRect();
            this.state.openId = item.id;
            return;
        }
        this.props.onSelect(item);
    }
}

// Assigned after the class exists: a panel renders panels, and a static
// `components` block cannot name the class it is being defined on.
FlyoutPanel.components = { FlyoutPanel };

/**
 * The root of the cascade, opened from an application icon.
 */
export class AppFlyout extends Component {
    static template = 'iza_web_appsbar.AppFlyout';
    static components = { FlyoutPanel };
    static props = {
        app: Object,
        anchor: Object,
        onEnter: Function,
        onLeave: Function,
        onSelect: Function,
        close: { type: Function, optional: true },
    };

    setup() {
        this.menuService = useService('menu');
    }

    get items() {
        // Odoo's own tree, read fresh each time the flyout opens, so a menu
        // added or hidden since the session started is reflected.
        return this.menuService.getMenuAsTree(this.props.app.id).childrenTree || [];
    }

    /**
     * The application's name for the panel header.
     *
     * The rail iterates the computed app items, which carry `label`; the raw
     * menu records carry `name`. Both are accepted so the header is right
     * whichever object the caller happens to hold.
     */
    get title() {
        return this.props.app.label || this.props.app.name || '';
    }
}
