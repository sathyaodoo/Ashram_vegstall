import { useBus, useService } from '@web/core/utils/hooks';

import { Dropdown } from '@web/core/dropdown/dropdown';

/**
 * Full-screen application launcher.
 *
 * Still a `Dropdown`, so Odoo keeps ownership of opening, closing, the `h`
 * hotkey, focus trapping and outside-click handling. Everything the theme adds
 * lives in `AppsLauncher`, which the NavBar renders into the content slot - and
 * which the home menu mounts as a page.
 */
export class AppsMenu extends Dropdown {
    setup() {
        super.setup();
        // Wrapped rather than passed as is: since Odoo 19 the dropdown state
        // is a class, so a bare `this.state.close` loses its `this` and the
        // launcher stays open over the app the user just picked.
        useBus(this.env.bus, 'ACTION_MANAGER:UI-UPDATED', () => this.state.close());
    }
}
