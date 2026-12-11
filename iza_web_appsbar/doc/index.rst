===========
IZA AppsBar
===========

Adds an application navigation rail to the main screen listing every installed
application.

The rail has three states - labelled (240px), collapsed to icons with tooltips
(68px), and hidden - and marks the current application with an accent bar and a
soft tint rather than a saturated block. It collapses to icons automatically on
tablet widths and disappears on phones, where the burger drawer takes over.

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

Each user picks the rail state in their preferences, or toggles between the
labelled and icon rail from the control at the bottom of the rail itself; the
choice is stored on the user. Administrators can set the default for new users
and a company logo for the rail footer in Settings.
