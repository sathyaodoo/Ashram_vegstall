import { Component, onWillUnmount, useEffect, useRef, useState } from '@odoo/owl';

import { _t } from '@web/core/l10n/translation';
import { browser } from '@web/core/browser/browser';
import { url } from '@web/core/utils/urls';
import { user } from '@web/core/user';
import { session } from '@web/session';
import { useService } from '@web/core/utils/hooks';

import { AppFlyout, CLOSE_DELAY, HoverTimer, OPEN_DELAY } from './app_flyout';

// Edge auto-scroll
//
// How close to an edge the pointer has to be before the rail starts moving,
// and how fast it moves once it is right on the edge (px per millisecond, so
// ~540px/s at full tilt - fast enough to cross a long app list, slow enough to
// stop on the app you want).
const EDGE_ZONE = 56;
const EDGE_SPEED = 0.54;

const SIDEBAR_CLASSES = {
    invisible: 'iza_sidebar_type_invisible',
    auto: 'iza_sidebar_type_auto',
    small: 'iza_sidebar_type_small',
    large: 'iza_sidebar_type_large',
};

/**
 * Application navigation rail.
 *
 * Four modes - hidden, revealed on hover, an icon rail and a labelled rail.
 * The choice is a `res.users` preference so it follows the user between
 * devices; the body class it drives is rendered server side, which is what
 * keeps the shell from reflowing after the first paint.
 */
export class AppsBar extends Component {
    static template = 'iza_web_appsbar.AppsBar';
    static props = {};

    setup() {
        this.appMenuService = useService('app_menu');
        this.orm = useService('orm');

        // Odoo 19 dropped the `company` service; the active company now comes
        // from `user`, still carrying the `has_appsbar_image` flag that
        // `ir.http.session_info` adds to `user_companies`.
        const company = user.activeCompany;
        if (company?.has_appsbar_image) {
            this.sidebarImageUrl = url('/web/image', {
                model: 'res.company',
                field: 'appbar_image',
                id: company.id,
            });
        }

        // The stored preference, kept apart from what is on screen: pinning
        // the hover rail open changes the latter without touching the former.
        this.preferredType = session.sidebar_type || 'auto';
        this.state = useState({
            sidebarType: this.preferredType,
            // Keeps the hover rail out while a cascade is open: the pointer has
            // left the rail for the menu, and a rail that slid away underneath
            // would leave the menu floating against nothing.
            flyoutOpen: false,
        });

        this._useEdgeAutoScroll();
        this._useFlyout();

        const renderAfterMenuChange = () => {
            this.render();
        };
        this.env.bus.addEventListener(
            'MENUS:APP-CHANGED', renderAfterMenuChange
        );
        onWillUnmount(() => {
            this.env.bus.removeEventListener(
                'MENUS:APP-CHANGED', renderAfterMenuChange
            );
        });
    }

    /**
     * Cascading menus, opened by resting on an application icon.
     *
     * The rail keeps every icon, size and position it had; this only adds a
     * hover intent to each one. The menu itself is an overlay beside the rail,
     * never an expansion of it, so nothing on the page moves when one opens.
     */
    _useFlyout() {
        this.overlay = useService('overlay');
        this.menuService = useService('menu');

        this.flyoutOpenTimer = new HoverTimer();
        this.flyoutCloseTimer = new HoverTimer();
        this.removeFlyout = null;
        this.flyoutAppId = null;

        onWillUnmount(() => this._closeFlyout());
    }

    /** Applications with no menus below them have nothing to cascade. */
    _flyoutItems(app) {
        return this.menuService.getMenuAsTree(app.id).childrenTree || [];
    }

    /**
     * The tooltip for an icon, when it is still worth having.
     *
     * An application whose menu opens on hover names itself in that menu's
     * header, so a tooltip would only be a slower, smaller copy of something
     * about to appear anyway. One with no menus below it never opens a panel,
     * and on an icon-width rail the tooltip is the only thing identifying it -
     * so that case keeps it.
     */
    tooltipFor(app) {
        if (!this.showTooltips) {
            return false;
        }
        return this._flyoutItems(app).length ? false : app.label;
    }

    _onAppPointerEnter(app, ev) {
        // Hover is a pointer idea: on a touch screen the icon is tapped, and
        // tapping already opens the application.
        if (ev.pointerType && ev.pointerType !== 'mouse') {
            return;
        }
        this.flyoutCloseTimer.cancel();

        if (this.flyoutAppId === app.id) {
            return;
        }
        if (!this._flyoutItems(app).length) {
            return;
        }

        // Vertically the icon, horizontally the rail: the link is inset inside
        // the rail, so anchoring on it alone would open the panel on top of the
        // rail's own edge instead of beside it.
        const icon = ev.currentTarget.getBoundingClientRect();
        const rail = this.railRef?.el
            ? this.railRef.el.getBoundingClientRect()
            : icon;
        const anchor = {
            top: icon.top,
            bottom: icon.bottom,
            left: rail.left,
            right: rail.right,
        };
        this.flyoutOpenTimer.start(() => this._openFlyout(app, anchor), OPEN_DELAY);
    }

    _onAppPointerLeave() {
        this.flyoutOpenTimer.cancel();
        this.flyoutCloseTimer.start(() => this._closeFlyout(), CLOSE_DELAY);
    }

    _openFlyout(app, anchor) {
        // One cascade at a time: moving to another icon replaces it rather than
        // leaving two hierarchies on screen.
        this._closeFlyout();
        this.flyoutAppId = app.id;
        this.state.flyoutOpen = true;
        this.removeFlyout = this.overlay.add(AppFlyout, {
            app,
            anchor,
            onEnter: () => this.flyoutCloseTimer.cancel(),
            onLeave: () => this.flyoutCloseTimer.start(
                () => this._closeFlyout(), CLOSE_DELAY
            ),
            onSelect: (item) => {
                this._closeFlyout();
                // Odoo's own navigation, so breadcrumbs, the current-app mark
                // and the URL all behave exactly as they do from anywhere else.
                this.menuService.selectMenu(item);
            },
        });
    }

    _closeFlyout() {
        this.flyoutOpenTimer.cancel();
        this.flyoutCloseTimer.cancel();
        this.flyoutAppId = null;
        this.state.flyoutOpen = false;
        if (this.removeFlyout) {
            this.removeFlyout();
            this.removeFlyout = null;
        }
    }

    /**
     * Scroll the rail while the pointer rests near its top or bottom edge.
     *
     * With enough applications installed the rail overflows, and the apps past
     * the fold can only be reached by finding the 6px scrollbar or by wheeling
     * over a bar that is 68px wide. Moving towards the edge is the gesture
     * people already make when they are looking for what is below, so that is
     * what drives it.
     *
     * The loop only exists while it is actually scrolling: it starts when the
     * pointer enters a hot zone and stops the moment the pointer leaves, the
     * rail reaches an end, or the component unmounts. Nothing runs - no
     * listener work beyond a cheap coordinate test, no frame - while the
     * pointer is anywhere else.
     */
    _useEdgeAutoScroll() {
        // Kept on the instance as well: the flyout anchors its first panel on
        // the rail's own edge, and this is the element that has it.
        const scroller = this.railRef = useRef('scroller');

        let frame = null;
        let speed = 0;
        let lastFrameAt = 0;
        // Set when the user takes over with the wheel, cleared as soon as they
        // move the pointer again - otherwise the loop would fight a deliberate
        // scroll for as long as the pointer happened to be resting near an edge.
        let suspended = false;

        const stop = () => {
            if (frame !== null) {
                cancelAnimationFrame(frame);
                frame = null;
            }
            speed = 0;
        };

        const step = (now) => {
            const el = scroller.el;
            if (!el || !speed) {
                stop();
                return;
            }
            // Clamped because a backgrounded tab can hand back a gap of several
            // seconds, which would otherwise arrive as one enormous jump.
            const elapsed = lastFrameAt ? Math.min(now - lastFrameAt, 50) : 16;
            lastFrameAt = now;

            const before = el.scrollTop;
            el.scrollTop = before + speed * elapsed;
            if (el.scrollTop === before) {
                // Already at that end: nothing left to do until the pointer
                // moves again.
                stop();
                return;
            }
            frame = requestAnimationFrame(step);
        };

        const onPointerMove = (ev) => {
            suspended = false;
            const el = scroller.el;
            // Touch and pen already scroll by dragging, and adding a second
            // behaviour on top of that would fight the finger.
            if (!el || ev.pointerType !== 'mouse') {
                return;
            }
            if (el.scrollHeight <= el.clientHeight) {
                stop();
                return;
            }

            const box = el.getBoundingClientRect();
            const fromTop = Math.max(ev.clientY - box.top, 0);
            const fromBottom = Math.max(box.bottom - ev.clientY, 0);

            // Proportional rather than fixed: the rail creeps at the edge of the
            // zone and runs at the very edge, so a small movement of the hand is
            // enough to control it.
            if (fromBottom < EDGE_ZONE) {
                speed = EDGE_SPEED * (1 - fromBottom / EDGE_ZONE);
            } else if (fromTop < EDGE_ZONE) {
                speed = -EDGE_SPEED * (1 - fromTop / EDGE_ZONE);
            } else {
                speed = 0;
            }

            if (!speed) {
                stop();
            } else if (frame === null) {
                lastFrameAt = 0;
                frame = requestAnimationFrame(step);
            }
        };

        const onWheel = () => {
            suspended = true;
            stop();
        };

        useEffect(
            (el) => {
                if (!el) {
                    return;
                }
                // Unprompted movement is exactly what this preference asks us
                // not to do, and the wheel and the scrollbar both still work.
                if (browser.matchMedia('(prefers-reduced-motion: reduce)').matches) {
                    return;
                }
                const move = (ev) => {
                    if (!suspended || ev.movementX || ev.movementY) {
                        onPointerMove(ev);
                    }
                };
                el.addEventListener('pointermove', move);
                el.addEventListener('pointerleave', stop);
                el.addEventListener('wheel', onWheel, { passive: true });
                return () => {
                    el.removeEventListener('pointermove', move);
                    el.removeEventListener('pointerleave', stop);
                    el.removeEventListener('wheel', onWheel);
                    stop();
                };
            },
            () => [scroller.el]
        );

        onWillUnmount(stop);
    }

    get isCollapsed() {
        return this.state.sidebarType === 'small';
    }

    get isAuto() {
        return this.state.sidebarType === 'auto';
    }

    /** Hover rail currently held open. Still the icon rail, just not hiding. */
    get isPinned() {
        return this.preferredType === 'auto' && this.state.sidebarType === 'small';
    }

    /**
     * Labels are hidden on every icon-width rail, so the icons need tooltips to
     * stay identifiable - including the hover rail, which is icon width too.
     */
    get showTooltips() {
        return this.isCollapsed || this.isAuto;
    }

    get toggleLabel() {
        if (this.isAuto) {
            return _t('Pin navigation open');
        }
        if (this.isPinned) {
            return _t('Unpin navigation');
        }
        return this.isCollapsed ? _t('Expand navigation') : _t('Collapse navigation');
    }

    get toggleIcon() {
        if (this.isAuto || this.isPinned) {
            return 'fa fa-thumb-tack';
        }
        return this.isCollapsed ? 'oi oi-chevron-right' : 'oi oi-chevron-left';
    }

    isCurrentApp(app) {
        return app.id === this.appMenuService.getCurrentApp()?.id;
    }

    /**
     * Drop focus after a pointer click, so the hover rail can retract.
     *
     * Clicking a link focuses it, and the rail stays out for as long as it
     * holds focus - which left it covering the view it had just opened. A
     * keyboard activation reports `detail === 0`, so focus is only released for
     * real pointer clicks and tabbing into the rail still reveals it.
     */
    _releaseFocus(ev) {
        if (ev && ev.detail > 0) {
            ev.currentTarget?.blur();
        }
    }

    _onAppClick(app, ev) {
        this._releaseFocus(ev);
        this._closeFlyout();
        return this.appMenuService.selectApp(app);
    }

    /** Show a mode straight away, without waiting on the server. */
    _applyType(sidebarType) {
        this.state.sidebarType = sidebarType;
        const body = document.body;
        for (const className of Object.values(SIDEBAR_CLASSES)) {
            body.classList.remove(className);
        }
        body.classList.add(SIDEBAR_CLASSES[sidebarType]);
    }

    /**
     * The control in the rail footer.
     *
     * For someone who chose the hover rail it is a pin: holding it open is a
     * convenience for the work in front of them, not a change of mind about the
     * navigation, so it toggles both ways and is deliberately not written to
     * `res.users` - reloading returns to the mode they actually chose.
     *
     * For the icon and labelled rails it is the collapse control, and that one
     * is a real preference, so it is stored.
     */
    async _onToggleSidebar(ev) {
        this._releaseFocus(ev);
        if (this.isAuto) {
            this._applyType('small');
            return;
        }
        if (this.isPinned) {
            this._applyType('auto');
            return;
        }
        const sidebarType = this.isCollapsed ? 'large' : 'small';
        this._applyType(sidebarType);
        await this.orm.write('res.users', [user.userId], {
            sidebar_type: sidebarType,
        });
    }
}
