{
    "name": "User Activity Tracker",
    "version": "19.0.1.2.0",
    "summary": "Track Odoo user activity and email a daily usage report",
    "description": '''
Tracks authenticated backend user activity using a lightweight browser heartbeat.
Stores sessions and daily summaries and can send a daily report by email.
''',
    "author": "Banibro Technologies Pvt Ltd",
    "category": "Administration",
    "license": "LGPL-3",
    "depends": ["base", "web", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "data/config_data.xml",
        "data/cron_data.xml",
        "report/user_activity_report.xml",
        "views/session_views.xml",
        "views/daily_activity_views.xml",
        "views/config_views.xml",
        "views/menu_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "user_activity_tracker/static/src/js/activity_tracker.js",
        ],
    },
    "installable": True,
    "application": True,
    "auto_install": False,
}
