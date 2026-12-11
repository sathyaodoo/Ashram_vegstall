import { onMounted, onPatched } from '@odoo/owl';

import { browser } from '@web/core/browser/browser';
import { patch } from '@web/core/utils/patch';

import { BlockUI } from '@web/core/ui/block_ui';
import { LoadingIndicator } from '@web/webclient/loading_indicator/loading_indicator';

/**
 * Honour `prefers-reduced-motion` for the loader's geometry.
 *
 * Every other piece of motion in the theme is CSS, which the media query in
 * `loading.scss` switches off on its own. SMIL is the exception: an `<animate>`
 * element keeps running whatever the preference says, and there is no
 * declarative way to stop it. `pauseAnimations()` on the SVG root is the
 * missing switch, and this is the smallest thing that can reach it.
 *
 * `onPatched` as well as `onMounted` because the navigation loader renders its
 * mark from inside a `Transition`: the component mounts long before the SVG
 * exists, and the SVG then comes and goes with every request.
 *
 * The media query is read first, so on the overwhelmingly common path this
 * costs one boolean check per render and touches nothing.
 */
function usePausedWhenReduced() {
    const reduced = browser.matchMedia('(prefers-reduced-motion: reduce)');

    const pause = () => {
        if (!reduced.matches) {
            return;
        }
        for (const svg of document.querySelectorAll('svg.iza_cube')) {
            svg.pauseAnimations();
        }
    };

    onMounted(pause);
    onPatched(pause);
}

patch(LoadingIndicator.prototype, {
    setup() {
        super.setup();
        usePausedWhenReduced();
    },
});

patch(BlockUI.prototype, {
    setup() {
        super.setup();
        usePausedWhenReduced();
    },
});
