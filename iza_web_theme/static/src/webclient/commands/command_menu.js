import { Component } from '@odoo/owl';

import { _t } from '@web/core/l10n/translation';
import { registry } from '@web/core/registry';
import { useService } from '@web/core/utils/hooks';
import { isMacOS } from '@web/core/browser/feature_detection';

/**
 * Navbar entry point for Odoo's command palette.
 *
 * The palette, its providers and the Ctrl/Cmd+K hotkey are core; this only
 * makes them discoverable for people who never learn the shortcut.
 */
export class CommandMenu extends Component {
    static template = 'iza_web_theme.CommandMenu';
    static props = {};

    setup() {
        this.commandService = useService('command');
        this.modifier = isMacOS() ? '⌘' : 'Ctrl';
    }

    get label() {
        return _t('Search menus, records and actions (%s+K)', this.modifier);
    }

    onClick() {
        this.commandService.openMainPalette();
    }
}

export const systrayItem = {
    Component: CommandMenu,
    isDisplayed: (env) => !env.isSmall,
};

registry.category('systray').add('iza_web_theme.command', systrayItem, { sequence: 2 });
