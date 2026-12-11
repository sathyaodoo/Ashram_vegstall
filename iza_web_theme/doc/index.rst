=================
IZA Backend Theme
=================

A premium, token driven design system for the Odoo Community backend.

* Light, dark and system appearance, stored per user
* Comfortable and compact display density
* A lightweight navbar that reads as a command bar rather than a brand banner
* A searchable, filterable application launcher with favourites and recents
* Odoo's command palette surfaced in the navbar (Ctrl/Cmd+K)
* Restyled control panel, list, form, kanban, dialog and chatter
* Action toasts: an on-screen note when a record is created, saved or changes
  status, on every model
* Visible focus states, tooltips on icon-only controls and reduced-motion support

Nothing in Odoo's routing, permissions, views or business logic is replaced; the
theme works through Odoo's own variables, services and extension points.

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

Settings > General Settings > Backend Theme collects the brand and status
colours, the navigation colours, the rail logo and favicon, the launcher
background and the defaults for new users.

Each user chooses their own appearance and density from the control in the
navbar, and their rail and chatter preferences from their profile.

Action toasts
=============

A note slides in when a record is created, saved, or moves status - on every
model in the database, standard or custom. There is no list of models to
maintain: if it is a record and it was saved, the toast appears.

============================  =================================  =======================================================
Event                         Note                               Where it is detected
============================  =================================  =======================================================
Saved for the first time      **Name** - Created                 ``onWillSaveRecord``, the only moment ``isNew`` is true
An existing record saved      **Name** - Saved                   ``onRecordSaved``
The record's status moved     **Name** - Status changed to ...   the rendered record, so a workflow button counts too
============================  =================================  =======================================================

Status changes are the interesting case. Most never go through a save at all:
pressing Approve runs a Python method and reloads the record, so there is no
``write`` on the client to hook. Watching what is actually on screen catches
every route into a new status - the button, the reload, a manual edit, and a
kanban card dragged into another column.

The status field is found on its own, from three signals, most trustworthy
first: the field a form drives its statusbar with; a conventional name that is
actually loaded (``state``, ``status``, ``stage_id``, ...); or any selection or
many2one field ending in ``_state``, ``_status`` or ``_stage_id``, which is how
custom models nearly always spell it. ``kanban_state`` is deliberately ignored -
it is the red/green blocked/ready marker, not a position in a workflow.

Each note holds while a progress bar runs down, then slides out as the ones
below it glide up to fill the gap. Hovering freezes both the bar and the
countdown, so a note still being read stays put.

Settings > General Settings > Backend Theme > Action Toasts switches the whole
thing off, picks a corner, sets how long an ordinary note and a status note
stay, chooses which of the three events speak up, and excludes any models that
should stay quiet. Settings screens and wizards are always excluded, whatever
the configuration says.
