import { patch } from '@web/core/utils/patch';
import { useService } from '@web/core/utils/hooks';

import { NavBar } from '@web/webclient/navbar/navbar';

import { AppsMenu } from '@iza_web_theme/webclient/appsmenu/appsmenu';
import { AppsLauncher } from '@iza_web_theme/webclient/appsmenu/apps_launcher';

patch(NavBar.prototype, {
    setup() {
        super.setup();
        this.appMenuService = useService('app_menu');
    },
});

patch(NavBar, {
    components: {
        ...NavBar.components,
        AppsMenu,
        // Rendered inside the AppsMenu content slot, which the NavBar owns.
        AppsLauncher,
    },
});
