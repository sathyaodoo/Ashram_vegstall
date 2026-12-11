`2.2.1`
-------

- Fixed the kanban drop target, which Odoo tints with nine parts white and
  which therefore turned the column under a dragged card into a white slab in
  dark mode; it now uses the theme's soft primary and brand border

`2.2.0`
-------

- Fixed the onboarding tour bubble, which kept web_tour's hardcoded black text
  on a dark panel and was unreadable in dark mode; its surface, border, arrow
  and skip link now follow the theme tokens

`2.0.0`
-------

- Rebranded to the IZA namespace
- Added light / dark / system appearance stored per user, with the served
  bundle chosen server side so an explicit choice costs no reload
- Added comfortable / compact display density
- Redesigned the navbar as a lightweight command bar
- Redesigned the application launcher: search, category filters, favourites,
  recent applications and keyboard navigation
- Surfaced Odoo's command palette in the navbar
- Restyled the control panel, list, form, kanban and settings views
- Split the theme into a layered SCSS architecture
- Added focus states, tooltips on icon-only controls and reduced-motion support

`1.2.0`
-------

- Add Dialog Module

`1.1.0`
-------

- Add Chatter Module

`1.0.0`
-------

- Initial Release
