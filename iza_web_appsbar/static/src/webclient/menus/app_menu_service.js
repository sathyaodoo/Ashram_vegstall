import { registry } from '@web/core/registry';
import { user } from '@web/core/user';
import { session } from '@web/session';
import { browser } from '@web/core/browser/browser';

import { computeAppsAndMenuItems, reorderApps } from '@web/webclient/menus/menu_helpers';

const RECENT_KEY = 'iza_web_appsbar.recent_apps';
const FAVORITE_KEY = 'iza_web_appsbar.favorite_apps';
const RECENT_LIMIT = 8;

/**
 * Reads a list of app xmlids from local storage.
 *
 * Preferences that only affect what a single browser shows first are kept
 * client side on purpose: they must not cost a write on every navigation.
 */
function readStoredIds(key) {
    try {
        const raw = browser.localStorage.getItem(key);
        const parsed = raw ? JSON.parse(raw) : [];
        return Array.isArray(parsed) ? parsed.filter((id) => typeof id === 'string') : [];
    } catch {
        return [];
    }
}

function writeStoredIds(key, ids) {
    try {
        browser.localStorage.setItem(key, JSON.stringify(ids));
    } catch {
        // Private browsing or a full quota: the ordering hint is optional.
    }
}

export const appMenuService = {
    dependencies: ['menu'],
    async start(env, { menu }) {
        // { module_name: category_display_name }, provided by ir.http.session_info
        const categories = session.app_categories || {};

        const service = {
            getCurrentApp() {
                return menu.getCurrentApp();
            },
            getAppsMenuItems() {
                const menuItems = computeAppsAndMenuItems(
                    menu.getMenuAsTree('root')
                );
                const apps = menuItems.apps;
                const menuConfig = JSON.parse(
                    user.settings?.homemenu_config || 'null'
                );
                if (menuConfig) {
                    reorderApps(apps, menuConfig);
                }
                return apps;
            },
            selectApp(app) {
                service.pushRecentApp(app);
                menu.selectMenu(app);
            },

            /**
             * Every menu entry below an application.
             *
             * `computeAppsAndMenuItems` already returns these alongside the
             * apps, each carrying a `parents` breadcrumb, so searching menus
             * costs nothing extra.
             */
            getMenuItems() {
                return computeAppsAndMenuItems(
                    menu.getMenuAsTree('root')
                ).menuItems;
            },
            selectMenuItem(item) {
                const app = service.getAppsMenuItems().find((a) => a.id === item.appID);
                if (app) {
                    service.pushRecentApp(app);
                }
                menu.selectMenu(item);
            },

            // -- Categories ------------------------------------------------

            /**
             * Apps are menu records, so their category is resolved through the
             * module that declared them: `sale.sale_menu_root` -> `sale` ->
             * "Sales".
             */
            getAppCategory(app) {
                const module = (app.xmlid || '').split('.')[0];
                return categories[module] || '';
            },
            /**
             * Category names, alphabetically.
             *
             * `minApps` is what keeps the launcher's filter row honest: a
             * category holding a single application filters the grid down to
             * the tile the user can already see, so asking for 2 returns only
             * the categories that actually group something.
             */
            getAppCategories(minApps = 1) {
                const counts = new Map();
                for (const app of service.getAppsMenuItems()) {
                    const category = service.getAppCategory(app);
                    if (category) {
                        counts.set(category, (counts.get(category) || 0) + 1);
                    }
                }
                return [...counts.entries()]
                    .filter(([, count]) => count >= minApps)
                    .map(([name]) => name)
                    .sort((a, b) => a.localeCompare(b));
            },

            // -- Recent apps -----------------------------------------------

            pushRecentApp(app) {
                if (!app || !app.xmlid) {
                    return;
                }
                const ids = readStoredIds(RECENT_KEY).filter((id) => id !== app.xmlid);
                ids.unshift(app.xmlid);
                writeStoredIds(RECENT_KEY, ids.slice(0, RECENT_LIMIT));
            },
            getRecentApps(limit = RECENT_LIMIT) {
                const apps = service.getAppsMenuItems();
                const byXmlid = new Map(apps.map((app) => [app.xmlid, app]));
                return readStoredIds(RECENT_KEY)
                    .map((id) => byXmlid.get(id))
                    .filter(Boolean)
                    .slice(0, limit);
            },

            // -- Favorite apps ---------------------------------------------

            isFavoriteApp(app) {
                return readStoredIds(FAVORITE_KEY).includes(app.xmlid);
            },
            toggleFavoriteApp(app) {
                if (!app || !app.xmlid) {
                    return false;
                }
                const ids = readStoredIds(FAVORITE_KEY);
                const index = ids.indexOf(app.xmlid);
                if (index === -1) {
                    ids.push(app.xmlid);
                } else {
                    ids.splice(index, 1);
                }
                writeStoredIds(FAVORITE_KEY, ids);
                return index === -1;
            },
            getFavoriteApps() {
                const apps = service.getAppsMenuItems();
                const favorites = new Set(readStoredIds(FAVORITE_KEY));
                return apps.filter((app) => favorites.has(app.xmlid));
            },
        };
        return service;
    },
};

registry.category('services').add('app_menu', appMenuService);
