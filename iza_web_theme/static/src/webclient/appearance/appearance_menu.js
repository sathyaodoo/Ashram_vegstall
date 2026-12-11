import { Component, useState } from '@odoo/owl';

import { _t } from '@web/core/l10n/translation';
import { registry } from '@web/core/registry';
import { useService } from '@web/core/utils/hooks';

import { Dropdown } from '@web/core/dropdown/dropdown';
import { DropdownItem } from '@web/core/dropdown/dropdown_item';
import { DropdownGroup } from '@web/core/dropdown/dropdown_group';

/**
 * Systray control for the per-user appearance and density preferences.
 */
export class AppearanceMenu extends Component {
    static template = 'iza_web_theme.AppearanceMenu';
    static components = { Dropdown, DropdownItem, DropdownGroup };
    static props = {};

    setup() {
        this.appearanceService = useService('theme_appearance');
        this.state = useState({
            appearance: this.appearanceService.appearance,
            density: this.appearanceService.density,
        });
    }

    get appearances() {
        return [
            { id: 'light', label: _t('Light'), icon: 'fa-sun-o' },
            { id: 'dark', label: _t('Dark'), icon: 'fa-moon-o' },
            { id: 'system', label: _t('System'), icon: 'fa-desktop' },
        ];
    }

    get densities() {
        return [
            { id: 'comfortable', label: _t('Comfortable') },
            { id: 'compact', label: _t('Compact') },
        ];
    }

    get currentIcon() {
        if (this.state.appearance === 'system') {
            return 'fa-desktop';
        }
        return this.state.appearance === 'dark' ? 'fa-moon-o' : 'fa-sun-o';
    }

    get currentLabel() {
        const entry = this.appearances.find((a) => a.id === this.state.appearance);
        return _t('Appearance: %s', entry ? entry.label : '');
    }

    async onSelectAppearance(appearance) {
        this.state.appearance = appearance;
        await this.appearanceService.setAppearance(appearance);
    }

    async onSelectDensity(density) {
        this.state.density = density;
        await this.appearanceService.setDensity(density);
    }
}

export const systrayItem = {
    Component: AppearanceMenu,
};

registry.category('systray').add('iza_web_theme.appearance', systrayItem, { sequence: 1 });
