import { registry } from '@web/core/registry';
import { session } from '@web/session';
import { cookie } from '@web/core/browser/cookie';
import { browser } from '@web/core/browser/browser';
import { user } from '@web/core/user';

export const APPEARANCES = ['system', 'light', 'dark'];
export const DENSITIES = ['comfortable', 'compact'];

/**
 * Appearance (light / dark / system) and display density.
 *
 * The scheme decides which stylesheet bundle the server sends, so changing it
 * costs one reload - there is no way to swap `web.assets_web` for
 * `web.assets_web_dark` in place. Density is only a set of CSS custom
 * properties, so it is applied by toggling a body class with no reload at all.
 *
 * The preferences live on `res.users`, which is what makes them follow the user
 * across devices; the `color_scheme` cookie is only the transport the server
 * and core components can read.
 */
export const themeAppearanceService = {
    dependencies: ['orm'],
    start(env, { orm }) {
        const media = browser.matchMedia('(prefers-color-scheme: dark)');

        const state = {
            appearance: APPEARANCES.includes(session.theme_appearance)
                ? session.theme_appearance
                : 'system',
            density: DENSITIES.includes(session.theme_density)
                ? session.theme_density
                : 'comfortable',
        };

        const resolve = (appearance) => {
            if (appearance === 'system') {
                return media.matches ? 'dark' : 'light';
            }
            return appearance;
        };

        /**
         * Align the cookie with the resolved scheme.
         *
         * The cookie is not only how the server picks the bundle: core code
         * (graphs, the code editor, mail) reads it to pick its own colors, so
         * it is written even when nothing else has to happen. A reload is only
         * needed when the page was served with the other bundle - which the
         * server tells us, so an explicit Light/Dark preference costs no
         * reload at all.
         *
         * @returns {boolean} whether a reload was triggered
         */
        const syncColorScheme = () => {
            const scheme = resolve(state.appearance);
            if (cookie.get('color_scheme') !== scheme) {
                cookie.set('color_scheme', scheme);
            }
            if (session.theme_color_scheme && session.theme_color_scheme !== scheme) {
                browser.location.reload();
                return true;
            }
            return false;
        };

        const applyDensity = () => {
            const body = document.body;
            body.classList.toggle('iza_density_compact', state.density === 'compact');
            body.classList.toggle('iza_density_comfortable', state.density !== 'compact');
        };

        // While "System" is selected, follow the OS the moment it changes.
        // Event driven, so no polling and no observers.
        media.addEventListener('change', () => {
            if (state.appearance === 'system') {
                syncColorScheme();
            }
        });

        syncColorScheme();
        applyDensity();

        return {
            get appearance() {
                return state.appearance;
            },
            get density() {
                return state.density;
            },
            get colorScheme() {
                return resolve(state.appearance);
            },
            get prefersDark() {
                return media.matches;
            },
            isAppearance(appearance) {
                return state.appearance === appearance;
            },
            isDensity(density) {
                return state.density === density;
            },
            async setAppearance(appearance) {
                if (!APPEARANCES.includes(appearance) || appearance === state.appearance) {
                    return;
                }
                state.appearance = appearance;
                await orm.write('res.users', [user.userId], {
                    theme_appearance: appearance,
                });
                syncColorScheme();
            },
            async setDensity(density) {
                if (!DENSITIES.includes(density) || density === state.density) {
                    return;
                }
                state.density = density;
                applyDensity();
                await orm.write('res.users', [user.userId], {
                    theme_density: density,
                });
            },
        };
    },
};

registry.category('services').add('theme_appearance', themeAppearanceService);
