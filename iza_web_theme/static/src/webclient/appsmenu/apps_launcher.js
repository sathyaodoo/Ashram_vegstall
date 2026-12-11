import { Component, useRef, useState, onMounted } from '@odoo/owl';

import { _t } from '@web/core/l10n/translation';
import { url } from '@web/core/utils/urls';
import { user } from '@web/core/user';
import { useService } from '@web/core/utils/hooks';
import { fuzzyLookup } from '@web/core/utils/search';

export const ALL_APPS = '__all__';
export const FAVORITE_APPS = '__favorites__';

/**
 * Contents of the application launcher: search, filters and the app grid.
 *
 * Split out of `AppsMenu` because a dropdown content slot is rendered by the
 * NavBar, not by the dropdown - keeping the launcher a component of its own is
 * what lets it own its search and keyboard state instead of pushing it onto
 * the NavBar.
 */
export class AppsLauncher extends Component {
    static template = 'iza_web_theme.AppsLauncher';
    static props = {};

    setup() {
        this.appMenuService = useService('app_menu');
        this.commandService = useService('command');

        // Configured per company, so it cannot live in the stylesheet. It is
        // published as a custom property and always sits behind a scrim, which
        // is what keeps the labels readable whatever image is uploaded.
        // Odoo 19 dropped the `company` service; the active company now comes
        // from `user`.
        const company = user.activeCompany;
        this.backgroundUrl = company?.has_background_image
            ? url('/web/image', {
                model: 'res.company',
                field: 'background_image',
                id: company.id,
            })
            : '/iza_web_theme/static/src/img/background.png';

        this.rootRef = useRef('root');
        this.searchRef = useRef('search');

        this.state = useState({
            search: '',
            filter: ALL_APPS,
            // Bumped on every favourite toggle so the grid re-reads storage.
            favoriteRevision: 0,
        });

        onMounted(() => this.searchRef.el?.focus());
    }

    // -- Data ---------------------------------------------------------------

    /**
     * The filter row, or nothing when it would not earn its place.
     *
     * On a small install almost every category holds one application, so the
     * row becomes a second copy of the grid: eleven chips, nine of which filter
     * to a single tile that is already on screen. Two rules keep it useful:
     *
     *  - a category is only offered once it groups at least two applications
     *    (`getAppCategories(2)`);
     *  - the row is dropped entirely unless at least two such categories
     *    survive, since filtering is a choice between alternatives and one
     *    alternative is not a choice.
     *
     * Favorites is exempt - it is a user-built set, not a property of the
     * database, so it stays whenever the user has starred something. Nothing is
     * hidden from the user by this: every application is in the grid below, and
     * the row reappears on its own as more apps are installed.
     */
    get categories() {
        const named = this.appMenuService.getAppCategories(2);
        const hasFavorites = this.appMenuService.getFavoriteApps().length > 0;

        if (named.length < 2 && !hasFavorites) {
            return [];
        }

        const categories = [
            { id: ALL_APPS, label: _t('All apps') },
        ];
        if (hasFavorites) {
            categories.push({ id: FAVORITE_APPS, label: _t('Favorites') });
        }
        if (named.length >= 2) {
            for (const name of named) {
                categories.push({ id: name, label: name });
            }
        }
        return categories;
    }

    /**
     * The filter actually in force.
     *
     * The chip for the selected filter can disappear underneath the user - the
     * last favourite is removed, or an application is uninstalled and its
     * category drops below two. Falling back to "All apps" here means the grid
     * can never end up filtered by a chip that is no longer on screen, which
     * would leave no way back to the full list.
     */
    get activeFilter() {
        const filter = this.state.filter;
        if (filter === ALL_APPS) {
            return ALL_APPS;
        }
        return this.categories.some((category) => category.id === filter)
            ? filter
            : ALL_APPS;
    }

    get recentApps() {
        // Recents are a shortcut for an untouched launcher; once the user is
        // searching or filtering, they are noise.
        if (this.state.search || this.activeFilter !== ALL_APPS) {
            return [];
        }
        return this.appMenuService.getRecentApps(6);
    }

    get apps() {
        // Read once so a favourite toggle re-renders the grid.
        void this.state.favoriteRevision;

        let apps = this.appMenuService.getAppsMenuItems();

        const filter = this.activeFilter;
        if (filter === FAVORITE_APPS) {
            apps = this.appMenuService.getFavoriteApps();
        } else if (filter !== ALL_APPS) {
            apps = apps.filter(
                (app) => this.appMenuService.getAppCategory(app) === filter
            );
        }

        const search = this.state.search.trim();
        if (search) {
            apps = fuzzyLookup(search, apps, (app) => app.label);
        }
        return apps;
    }

    /**
     * Menu entries matching the query.
     *
     * Searching only application names means a term like "Orders" or "Taxes"
     * finds nothing, even though it is exactly what someone is looking for.
     * Menus are only searched, never browsed - an unfiltered list of every menu
     * in the database is not a useful thing to show.
     */
    get menuResults() {
        const search = this.state.search.trim();
        if (!search) {
            return [];
        }
        const apps = new Map(
            this.appMenuService.getAppsMenuItems().map((app) => [app.id, app])
        );
        let items = this.appMenuService.getMenuItems();
        const filter = this.activeFilter;
        if (filter !== ALL_APPS && filter !== FAVORITE_APPS) {
            items = items.filter(
                (item) => this.appMenuService.getAppCategory(apps.get(item.appID) || {}) === filter
            );
        }
        return fuzzyLookup(search, items, (item) => `${item.label} ${item.parents}`)
            .slice(0, 12)
            // `parents` already starts at the application, so it is the whole
            // path on its own - prefixing the app name repeats it.
            .map((item) => ({
                ...item,
                app: apps.get(item.appID),
                path: item.parents,
            }));
    }

    get hasResults() {
        return this.apps.length > 0 || this.menuResults.length > 0;
    }

    /**
     * The category caption under a tile, or an empty string when it would only
     * repeat the application name (Sales / Sales, Discuss / Discuss...).
     */
    categoryCaption(app) {
        const category = this.appMenuService.getAppCategory(app);
        return category && category !== app.label ? category : '';
    }

    isFavorite(app) {
        void this.state.favoriteRevision;
        return this.appMenuService.isFavoriteApp(app);
    }

    favoriteLabel(app) {
        return this.isFavorite(app)
            ? _t('Remove %s from favorites', app.label)
            : _t('Add %s to favorites', app.label);
    }

    // -- Actions ------------------------------------------------------------

    onSearchInput(ev) {
        this.state.search = ev.target.value;
    }

    onSelectCategory(id) {
        this.state.filter = id;
    }

    onAppSelected(app) {
        this.appMenuService.selectApp(app);
    }

    onMenuSelected(item) {
        this.appMenuService.selectMenuItem(item);
    }

    onToggleFavorite(ev, app) {
        ev.preventDefault();
        ev.stopPropagation();
        this.appMenuService.toggleFavoriteApp(app);
        this.state.favoriteRevision++;
    }

    /**
     * Hand an unmatched search over to the command palette, which searches
     * menus, records and actions rather than just app names.
     */
    onSearchEverywhere() {
        const term = this.state.search.trim();
        this.commandService.openMainPalette({ searchValue: `/${term}` });
    }

    // -- Keyboard navigation ------------------------------------------------

    /**
     * Everything the arrow keys move between, in document order - app tiles
     * first, then any matching menus.
     */
    get tiles() {
        return [...(this.rootRef.el?.querySelectorAll('[data-iza-nav]') || [])];
    }

    /**
     * Number of tiles on the first row, read from the layout rather than
     * assumed, so arrow keys stay correct at every breakpoint.
     */
    get columnCount() {
        const tiles = this.tiles;
        if (!tiles.length) {
            return 1;
        }
        const top = tiles[0].offsetTop;
        const count = tiles.filter((tile) => tile.offsetTop === top).length;
        return Math.max(count, 1);
    }

    focusTile(index) {
        const tiles = this.tiles;
        if (!tiles.length) {
            return;
        }
        const target = Math.min(Math.max(index, 0), tiles.length - 1);
        tiles[target].focus();
    }

    onSearchKeydown(ev) {
        if (ev.key === 'ArrowDown') {
            ev.preventDefault();
            this.focusTile(0);
        } else if (ev.key === 'Escape' && this.state.search) {
            // First Escape clears the query; a second one closes the launcher.
            ev.stopPropagation();
            this.state.search = '';
        } else if (ev.key === 'Enter' && !this.hasResults && this.state.search.trim()) {
            ev.preventDefault();
            this.onSearchEverywhere();
        }
    }

    onResultsKeydown(ev) {
        const tiles = this.tiles;
        const index = tiles.indexOf(document.activeElement);
        if (index === -1) {
            return;
        }
        const columns = this.columnCount;
        const moves = {
            ArrowRight: 1,
            ArrowLeft: -1,
            ArrowDown: columns,
            ArrowUp: -columns,
        };
        if (ev.key in moves) {
            ev.preventDefault();
            if (ev.key === 'ArrowUp' && index < columns) {
                this.searchRef.el?.focus();
                return;
            }
            this.focusTile(index + moves[ev.key]);
        } else if (ev.key === 'Home') {
            ev.preventDefault();
            this.focusTile(0);
        } else if (ev.key === 'End') {
            ev.preventDefault();
            this.focusTile(tiles.length - 1);
        }
    }
}
