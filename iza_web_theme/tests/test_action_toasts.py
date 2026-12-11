"""Tests for the configuration the browser is handed.

Everything visible happens in JavaScript, so what is worth pinning down here is
the contract between the two: the shape of the config, the coercion of values
that are stored as text, and the fact that it reaches the session at all.
"""

import json
import os
import re

from odoo.tests import HttpCase, TransactionCase, tagged

from ..models.action_toasts import (
    ALWAYS_EXCLUDED,
    DEFAULT_CONFIG,
    to_bool,
    to_int,
)


@tagged('post_install', '-at_install')
class TestActionToastConfig(TransactionCase):

    def _config(self):
        return self.env['res.config.settings']._get_action_toast_config()

    def _set(self, key, value):
        self.env['ir.config_parameter'].sudo().set_param(
            'iza_web_theme.toast_' + key, value)

    def test_config_has_every_key_the_client_expects(self):
        config = self._config()
        self.assertEqual(set(config), set(DEFAULT_CONFIG))

    def test_defaults_are_sane_out_of_the_box(self):
        config = self._config()
        self.assertTrue(config['enabled'])
        self.assertEqual(config['position'], 'top-right')
        self.assertEqual(config['duration'], 3000)
        self.assertEqual(config['status_duration'], 6000)

    def test_false_is_off(self):
        """The trap this coercion exists for: ir.config_parameter stores text,
        and bool('False') is True."""
        self._set('enabled', 'False')
        self.assertFalse(self._config()['enabled'])
        self._set('enabled', 'True')
        self.assertTrue(self._config()['enabled'])

    def test_bool_coercion_accepts_what_people_actually_type(self):
        for value in ('1', 'true', 'True', 'yes', 'on', 'TRUE'):
            self.assertTrue(to_bool(value, False), value)
        for value in ('0', 'false', 'False', 'no', 'off'):
            self.assertFalse(to_bool(value, True), value)
        # Absent and empty both mean "never configured", which is not the same
        # as "off" - the default decides.
        self.assertTrue(to_bool(None, True))
        self.assertTrue(to_bool('', True))
        self.assertFalse(to_bool(None, False))

    def test_switching_off_survives_a_reload(self):
        """Regression: with `config_parameter=` on a Boolean, Odoo stores False
        as an empty value, which deletes the parameter - and a default of True
        then reads the switch back as on. Turning a toast off has to stick."""
        settings = self.env['res.config.settings'].create({})
        settings.iza_toast_enabled = False
        settings.iza_toast_on_status = False
        settings.execute()
        self.assertEqual(
            self.env['ir.config_parameter'].sudo().get_param(
                'iza_web_theme.toast_enabled'),
            'False', 'the parameter must still exist, holding False')
        self.assertFalse(self._config()['enabled'])
        self.assertFalse(self._config()['on_status'])
        self.assertEqual(
            self.env['res.config.settings'].get_values()['iza_toast_enabled'],
            False, 'the settings screen must show it as off')

    def test_durations_are_clamped_not_trusted(self):
        self.assertEqual(to_int('abc', 3000), 3000)
        self.assertEqual(to_int('50', 3000), 500, 'too short to read')
        self.assertEqual(to_int('900000', 3000), 60000, 'never stuck on screen')
        self.assertEqual(to_int('4500', 3000), 4500)

    def test_settings_screens_are_always_excluded(self):
        config = self._config()
        for model in ALWAYS_EXCLUDED:
            self.assertIn(model, config['excluded_models'])

    def test_excluded_models_are_parsed_and_merged(self):
        self._set('excluded_models', 'mail.compose.message,  ir.attachment ,\nres.users')
        excluded = self._config()['excluded_models']
        self.assertIn('mail.compose.message', excluded)
        self.assertIn('ir.attachment', excluded, 'surrounding spaces must be trimmed')
        self.assertIn('res.users', excluded, 'newlines separate too')
        self.assertNotIn('', excluded)
        for model in ALWAYS_EXCLUDED:
            self.assertIn(model, excluded, 'a custom list must not drop the built-ins')

    def test_settings_form_round_trip(self):
        settings = self.env['res.config.settings'].create({
            'iza_toast_enabled': False,
            'iza_toast_position': 'bottom-left',
            'iza_toast_duration': 2500,
            'iza_toast_status_duration': 8000,
            'iza_toast_on_save': False,
        })
        settings.execute()
        config = self._config()
        self.assertFalse(config['enabled'])
        self.assertEqual(config['position'], 'bottom-left')
        self.assertEqual(config['duration'], 2500)
        self.assertEqual(config['status_duration'], 8000)
        self.assertFalse(config['on_save'])
        self.assertTrue(config['on_create'], 'the other switches are untouched')

    def test_config_is_readable_without_privileges(self):
        """Every user needs their own toasts to behave, and none of them has
        read access to ir.config_parameter."""
        user = self.env['res.users'].create({
            'name': 'Toast Reader', 'login': 'toast_reader',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        config = self.env['res.config.settings'].with_user(user)._get_action_toast_config()
        self.assertEqual(set(config), set(DEFAULT_CONFIG))


@tagged('post_install', '-at_install')
class TestActionToastSession(HttpCase):
    """The config has to actually reach the browser, not just exist server-side."""

    def test_session_info_carries_the_config(self):
        try:
            self.authenticate('admin', 'admin')
        except Exception:
            self.skipTest('admin/admin is not the password on this database')
        response = self.url_open(
            '/web/session/get_session_info',
            data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'params': {}}),
            headers={'Content-Type': 'application/json'},
        )
        self.assertEqual(response.status_code, 200)
        info = response.json().get('result') or {}
        self.assertIn('iza_action_toasts', info,
                      'the web client would fall back to its own defaults')
        config = info['iza_action_toasts']
        self.assertEqual(set(config), set(DEFAULT_CONFIG))
        self.assertIn('res.config.settings', config['excluded_models'])


@tagged('post_install', '-at_install')
class TestJavascriptModuleGraph(TransactionCase):
    """Guard against import cycles between this module's own JS files.

    Odoo's client-side loader refuses to load *every* module in a cycle, not
    just one of them. The failure is silent from the server's point of view:
    the files are still bundled, the bundle still compiles, and the only
    symptom is a console line saying the service does not exist. That is
    exactly how a cycle between the toast service and its container shipped
    once - so it gets a test rather than a comment.
    """

    JS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          'static', 'src', 'webclient', 'toasts')

    # `from "./sibling"` and `from "@iza_web_theme/webclient/toasts/sibling"`
    IMPORT_RE = re.compile(
        r'''from\s+["'](?:\./|@iza_web_theme/webclient/toasts/)([\w./-]+)["']''')

    def _graph(self):
        graph = {}
        for entry in sorted(os.listdir(self.JS_DIR)):
            if not entry.endswith('.js'):
                continue
            name = entry[:-3]
            with open(os.path.join(self.JS_DIR, entry), encoding='utf-8') as fh:
                source = fh.read()
            graph[name] = {
                target.rsplit('/', 1)[-1].removesuffix('.js')
                for target in self.IMPORT_RE.findall(source)
            }
        return graph

    def test_javascript_files_are_discovered(self):
        graph = self._graph()
        self.assertIn('action_toast_service', graph)
        self.assertIn('action_toast_container', graph)
        self.assertTrue(
            any(edges for edges in graph.values()),
            'no local imports were parsed - the regex has stopped matching, '
            'so this test would pass no matter what')

    def test_no_import_cycles(self):
        graph = self._graph()
        visiting, done = set(), set()
        trail = []

        def walk(node):
            if node in done:
                return
            if node in visiting:
                cycle = trail[trail.index(node):] + [node]
                self.fail('JavaScript import cycle: %s' % ' -> '.join(cycle))
            visiting.add(node)
            trail.append(node)
            for target in sorted(graph.get(node, ())):
                if target in graph:
                    walk(target)
            trail.pop()
            visiting.discard(node)
            done.add(node)

        for node in sorted(graph):
            walk(node)

    def test_the_container_does_not_import_the_service(self):
        """The specific edge that broke it: the service must import the
        container to register it, so the arrow can only point one way."""
        graph = self._graph()
        self.assertIn('action_toast_container', graph['action_toast_service'])
        self.assertNotIn('action_toast_service', graph['action_toast_container'])
