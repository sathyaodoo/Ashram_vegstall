==========
IZA Colors
==========

The foundation of the IZA design system.

Defines the semantic tokens the whole suite is built on - colour, surface,
shape, rhythm, typography, motion and elevation - and publishes them as CSS
custom properties (``--iza-*``) so every rule reads the same values in light and
dark mode.

It also supplies the dark variable set Odoo Community ships without: Odoo builds
a ``web.assets_web_dark`` bundle but defines no dark values for it, so without
this module dark mode has nothing to paint with.

Installation
============

Download the module into your Odoo addons folder, restart the server, then open
the Apps menu, click "Update Apps List" in developer mode and install it.

Upgrade
=======

Download the new version into your addons folder, restart the server, then
upgrade the module from the Apps menu.

Configuration
=============

Settings > General Settings > Backend Theme lets an administrator set the brand
and status colours for light and dark mode. Every hover, active, soft and text
variant is derived from those seeds, so the system stays coherent after a
change. "Reset all theme colors" restores the shipped palette.

