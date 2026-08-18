"""
Event Totals Exclusions — RotorHazard plugin

Excludes selected classes and unclassified heats from Event Totals.

Toggle classes from Settings → "Event Totals Exclusions" panel; changes
apply immediately (results caches are invalidated on save).

Race/heat-level results are unaffected. FPVScores sync is unaffected
(it reads saved races directly, not leaderboards).
"""
import logging

from eventmanager import Evt
from filtermanager import Flt
from RHUI import UIField, UIFieldType

logger = logging.getLogger(__name__)

PLUGIN_ID = 'event_totals_exclusions'
OPT_UNCLASSIFIED = 'ept_include_unclassified'
OPT_CLASS_PREFIX = 'ept_class_'

# Fallback for classes created after the plugin started (no checkbox yet).
EXCLUDED_CLASS_NAME_KEYWORDS = ['practice']

_registered_options = set()


def initialize(rhapi):
    """Register filters, settings panel, and cache invalidation hook."""
    # --- settings panel (Settings page) ---
    rhapi.ui.register_panel(PLUGIN_ID, 'Event Totals Exclusions', 'settings', order=0)

    def register_option(name, label, value, desc):
        if name in _registered_options:  # never register a field twice
            return
        _registered_options.add(name)
        rhapi.fields.register_option(
            UIField(name=name, label=label, field_type=UIFieldType.CHECKBOX,
                    value=value, desc=desc),
            PLUGIN_ID,
        )

    register_option(OPT_UNCLASSIFIED, 'Include unclassified heats in event totals',
                    False, 'Heats with no class count toward Event Totals.')

    def register_class_option(race_class):
        name = (race_class.name or '').lower()
        excluded_by_default = any(kw in name for kw in EXCLUDED_CLASS_NAME_KEYWORDS)
        register_option(
            '{}{}'.format(OPT_CLASS_PREFIX, race_class.id),
            "Include '{}' in event totals".format(race_class.name),
            not excluded_by_default,
            'Uncheck to exclude this class from Event Totals.',
        )

    try:
        for race_class in rhapi.db.raceclasses:
            register_class_option(race_class)
    except Exception as exc:  # never block startup
        logger.warning('Event Totals Exclusions: could not register class options: %s', exc)

    # --- keep the panel in sync when classes are added ---
    def on_class_add(args):
        try:
            class_id = (args or {}).get('class_id')
            if class_id is None:
                return
            race_class = rhapi.db.raceclass_by_id(class_id)
            if race_class is None:
                return
            register_class_option(race_class)
            logger.info('Event Totals Exclusions: registered checkbox for new class "%s"', race_class.name)
        except Exception as exc:
            logger.warning('Event Totals Exclusions: class add hook error: %s', exc)

    rhapi.events.on(Evt.CLASS_ADD, on_class_add, name='ept_register_class_checkbox')
    rhapi.events.on(Evt.CLASS_DUPLICATE, on_class_add, name='ept_register_class_duplicate')

    # --- keep the panel in sync when classes are deleted ---
    def on_class_delete(args):
        try:
            class_id = (args or {}).get('class_id')
            class_id = getattr(class_id, 'id', class_id)  # payload may carry the object
            if class_id is None:
                return
            name = '{}{}'.format(OPT_CLASS_PREFIX, class_id)
            _registered_options.discard(name)  # allow re-registration if id is reused
            try:
                settings = rhapi._racecontext.rhui._general_settings
                for idx, setting in enumerate(settings):
                    if setting.name == name:
                        del settings[idx]
                        break
            except Exception as exc:
                logger.warning('Event Totals Exclusions: could not remove panel field: %s', exc)
            try:
                rhapi._racecontext.rhdata.delete_option(name)
            except Exception as exc:
                logger.warning('Event Totals Exclusions: could not remove stored option: %s', exc)
            logger.info('Event Totals Exclusions: removed checkbox for deleted class %s', class_id)
        except Exception as exc:
            logger.warning('Event Totals Exclusions: class delete hook error: %s', exc)

    rhapi.events.on(Evt.CLASS_DELETE, on_class_delete, name='ept_remove_class_checkbox')

    # --- invalidate results caches when a toggle changes ---
    def on_option_set(args):
        name = (args or {}).get('option')
        if name and name.startswith(OPT_CLASS_PREFIX):
            logger.info('Event Totals Exclusions: option "%s" changed, rebuilding results caches', name)
            try:
                rhapi._racecontext.rhdata.clear_results_all()
            except Exception as exc:
                logger.warning('Event Totals Exclusions: cache invalidation failed: %s', exc)

    rhapi.events.on(Evt.OPTION_SET, on_option_set, name='ept_invalidate_cache')

    # --- leaderboard filters ---
    def _opt_bool(name, default):
        try:
            val = rhapi.db.option(name, default)
        except Exception:
            return default
        if isinstance(val, bool):
            return val
        s = str(val).strip().lower()
        if s in ('0', 'false', 'off', 'no', ''):
            return False
        if s in ('1', 'true', 'on', 'yes'):
            return True
        return default

    def _class_included(class_id, class_name):
        name = '{}{}'.format(OPT_CLASS_PREFIX, class_id)
        stored = None
        try:
            stored = rhapi.db.options.get(name)
        except Exception:
            pass
        if stored is not None:
            return _opt_bool(name, True)
        # No stored value: use the checkbox default, or the keyword fallback
        # for classes created after startup (no checkbox registered).
        if any(kw in (class_name or '').lower() for kw in EXCLUDED_CLASS_NAME_KEYWORDS):
            return False
        return _opt_bool(name, True)

    def class_filter(leaderboard, context):
        try:
            class_id = context.get('class_id')
            if class_id is None:
                return leaderboard
            race_class = rhapi.db.raceclass_by_id(class_id)
            if race_class is None:
                return leaderboard
            if not _class_included(class_id, race_class.name):
                logger.info('Event Totals Exclusions: dropping class "%s"', race_class.name)
                return {}
        except Exception as exc:  # never break results rendering
            logger.warning('Event Totals Exclusions: class filter error: %s', exc)
        return leaderboard

    def heat_filter(leaderboard, context):
        try:
            heat_id = context.get('heat_id')
            if heat_id is None:
                return leaderboard
            heat = rhapi.db.heat_by_id(heat_id)
            if heat is None:
                return leaderboard
            if not _opt_bool(OPT_UNCLASSIFIED, False) and heat.class_id is None:
                logger.info('Event Totals Exclusions: dropping unclassified heat "%s"', heat.display_name)
                return {}
        except Exception as exc:  # never break results rendering
            logger.warning('Event Totals Exclusions: heat filter error: %s', exc)
        return leaderboard

    rhapi.filters.add(Flt.LEADERBOARD_BUILD_CLASS, 'ept_exclude_class',
                      class_filter, with_context=True)
    rhapi.filters.add(Flt.LEADERBOARD_BUILD_HEAT, 'ept_exclude_heat',
                      heat_filter, with_context=True)

    logger.info('Event Totals Exclusions plugin loaded')
