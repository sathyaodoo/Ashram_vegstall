import { Component, onMounted, onWillUnmount } from '@odoo/owl';

import { _t } from '@web/core/l10n/translation';
import { patch } from '@web/core/utils/patch';
import { registry } from '@web/core/registry';

import { WebClient } from '@web/webclient/webclient';

import { AppsLauncher } from '@iza_web_theme/webclient/appsmenu/apps_launcher';

export const HOME_MENU_TAG = 'iza_web_theme.home_menu';

// Collapses the navigation rail for as long as the home menu is on screen.
const HOME_MENU_CLASS = 'iza_home_menu_open';

/**
 * The application launcher as a full page.
 *
 * Same component as the navbar drop-down, mounted as a client action instead of
 * an overlay, so signing in lands on the applications rather than on whichever
 * app happens to sort first.
 */
export class HomeMenu extends Component {
    static template = 'iza_web_theme.HomeMenu';
    static components = { AppsLauncher };
    static props = ['*'];

    setup() {
        // The launcher is a destination, not a panel beside the navigation, so
        // the rail steps out of the way while it is shown - the same thing it
        // does for the other full-viewport contexts. A body class rather than a
        // prop, because the rail is rendered by the web client, not from here.
        onMounted(() => document.body.classList.add(HOME_MENU_CLASS));
        onWillUnmount(() => document.body.classList.remove(HOME_MENU_CLASS));
    }
}

registry.category('actions').add(HOME_MENU_TAG, HomeMenu);

/**
 * Odoo falls back to `_loadDefaultApp()` whenever a request carries no action -
 * signing in, opening `/odoo`, or any code that fires
 * `WEBCLIENT:LOAD_DEFAULT_APP`. Core answers by selecting the first root menu,
 * which is why a fresh session used to open in an arbitrary application.
 *
 * Only the fallback is replaced: a URL that names an action still restores it,
 * so bookmarks, the back button and reloads keep working.
 */
patch(WebClient.prototype, {
    _loadDefaultApp() {
        return this.actionService.doAction(
            {
                type: 'ir.actions.client',
                tag: HOME_MENU_TAG,
                target: 'main',
                name: _t('Apps'),
            },
            { clearBreadcrumbs: true }
        );
    },
});
