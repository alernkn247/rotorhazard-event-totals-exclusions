"""Portable smoke test for the event_totals_exclusions plugin.

Runs without a RotorHazard server: stubs the server-only imports
(gevent/socketio) and exercises the filters, hooks and option handling
against fake objects that mirror the real RHAPI shapes.
"""
import importlib.util
import os
import sys
import types

# --- stub server-only modules (the plugin only needs constants/classes) ---
fake_evt = types.ModuleType('eventmanager')
fake_evt.Evt = types.SimpleNamespace(OPTION_SET='optionSet', CLASS_ADD='classAdd',
                                     CLASS_DELETE='classDelete', CLASS_DUPLICATE='classDuplicate')
sys.modules['eventmanager'] = fake_evt

fake_rhui = types.ModuleType('RHUI')


class _UIFieldType:
    CHECKBOX = 'checkbox'


class _UIField:
    def __init__(self, **kw):
        self.__dict__.update(kw)


fake_rhui.UIField = _UIField
fake_rhui.UIFieldType = _UIFieldType
sys.modules['RHUI'] = fake_rhui

fake_fm = types.ModuleType('filtermanager')
fake_fm.Flt = types.SimpleNamespace(LEADERBOARD_BUILD_CLASS='leaderboardBuildClass',
                                    LEADERBOARD_BUILD_HEAT='leaderboardBuildHeat')
sys.modules['filtermanager'] = fake_fm

# --- load the plugin ---
_PLUGIN_INIT = os.path.join(os.path.dirname(__file__), '..', 'event_totals_exclusions', '__init__.py')
_spec = importlib.util.spec_from_file_location('event_totals_exclusions', _PLUGIN_INIT)
mod = importlib.util.module_from_spec(_spec)
sys.modules['event_totals_exclusions'] = mod
_spec.loader.exec_module(mod)


# --- fakes mirroring the real RHAPI shapes ---
class FakeClass:
    def __init__(self, cid, name):
        self.id = cid
        self.name = name


class FakeHeat:
    def __init__(self, class_id, display_name):
        self.class_id = class_id
        self.display_name = display_name


class FakeDB:
    def __init__(self):
        self.classes = {1: FakeClass(1, 'Practice'), 2: FakeClass(2, 'Qualifiers'), 5: FakeClass(5, 'Gran Final')}
        self.heats = {10: FakeHeat(None, 'Orphan 1'), 11: FakeHeat(2, 'Qual A')}
        self.options = {}  # stored option values (strings, like the settings page saves)
        self.field_defaults = {1: False, 2: True, 5: True}  # registered checkbox defaults

    @property
    def raceclasses(self):
        return list(self.classes.values())

    def raceclass_by_id(self, cid):
        return self.classes.get(cid)

    def heat_by_id(self, hid):
        return self.heats.get(hid)

    def option(self, name, default=False, as_int=False):
        # mimics RHAPI.option(): stored value wins, else field default, else given default
        if name in self.options:
            return self.options[name]
        if name == 'ept_include_unclassified':
            return False
        if name.startswith('ept_class_'):
            cid = int(name.split('_')[-1])
            if cid in self.field_defaults:
                return self.field_defaults[cid]
        return default


class FakeUI:
    def __init__(self):
        self.panels = []

    def register_panel(self, pid, label, page, order=0):
        self.panels.append((pid, label, page, order))


class FakeSetting:
    def __init__(self, name):
        self.name = name


class FakeRHUI:
    def __init__(self):
        self._general_settings = []


class FakeFields:
    def __init__(self, rhapi):
        self._rhapi = rhapi

    @property
    def options(self):
        # mirrors real RHUI: fields.options IS the general_settings list
        return self._rhapi._racecontext.rhui._general_settings

    def register_option(self, field, plugin_id):
        self._rhapi._racecontext.rhui._general_settings.append(FakeSetting(field.name))


class FakeEvents:
    def __init__(self):
        self.handlers = []

    def on(self, evt, fn, name=None):
        self.handlers.append((evt, fn, name))


class FakeFilters:
    def __init__(self):
        self.registered = []

    def add(self, hook, name, fn, priority=200, with_context=False):
        self.registered.append((hook, name, fn, with_context))


class FakeRHData:
    def __init__(self):
        self.cleared = 0
        self.deleted_options = []
        self._db = None

    def clear_results_all(self):
        self.cleared += 1

    def delete_option(self, name):
        self.deleted_options.append(name)
        if self._db is not None:  # mirror real RHData.delete_option (removes the row)
            self._db.options.pop(name, None)


class FakeRaceContext:
    def __init__(self):
        self.rhdata = FakeRHData()
        self.rhui = FakeRHUI()


class FakeRhapi:
    def __init__(self):
        self.db = FakeDB()
        self.ui = FakeUI()
        self.fields = FakeFields(self)
        self.events = FakeEvents()
        self.filters = FakeFilters()
        self._racecontext = FakeRaceContext()
        self._racecontext.rhdata._db = self.db


SAMPLE = {'meta': {'primary_leaderboard': 'by_race_time'}, 'by_race_time': [{'pilot_id': 1, 'laps': 5}]}

rhapi = FakeRhapi()
mod.initialize(rhapi)

results = []

# --- registration checks ---
results.append(('settings panel registered', any(p[0] == 'event_totals_exclusions' and p[2] == 'settings' for p in rhapi.ui.panels)))
results.append(('4 checkboxes registered (unclassified + 3 classes)', len(rhapi.fields.options) == 4))
results.append(('2 filters registered', len(rhapi.filters.registered) == 2))
results.append(('option-set hook registered', any(h[2] == 'ept_invalidate_cache' for h in rhapi.events.handlers)))

class_fn = [f[2] for f in rhapi.filters.registered if f[0] == 'leaderboardBuildClass'][0]
heat_fn = [f[2] for f in rhapi.filters.registered if f[0] == 'leaderboardBuildHeat'][0]

# --- defaults (no stored values) ---
results.append(('default: practice excluded', class_fn(SAMPLE, {'class_id': 1}) == {}))
results.append(('default: qualifiers kept', class_fn(SAMPLE, {'class_id': 2}) is SAMPLE))
results.append(('default: gran final kept', class_fn(SAMPLE, {'class_id': 5}) is SAMPLE))
results.append(('default: unclassified heat dropped', heat_fn(SAMPLE, {'heat_id': 10}) == {}))
results.append(('classified heat kept', heat_fn(SAMPLE, {'heat_id': 11}) is SAMPLE))

# --- toggles (stored values override) ---
rhapi.db.options['ept_class_1'] = '1'  # user re-enabled practice
results.append(('stored "1": practice included', class_fn(SAMPLE, {'class_id': 1}) is SAMPLE))
rhapi.db.options['ept_class_2'] = '0'  # user disabled qualifiers
results.append(('stored "0": qualifiers excluded', class_fn(SAMPLE, {'class_id': 2}) == {}))
rhapi.db.options['ept_include_unclassified'] = '1'
results.append(('unclassified include on: orphan heat kept', heat_fn(SAMPLE, {'heat_id': 10}) is SAMPLE))
rhapi.db.options['ept_include_unclassified'] = '0'
results.append(('unclassified include off: orphan heat dropped', heat_fn(SAMPLE, {'heat_id': 10}) == {}))

# --- cache invalidation hook ---
option_set_fn = [h[1] for h in rhapi.events.handlers if h[2] == 'ept_invalidate_cache'][0]
option_set_fn({'option': 'ept_class_2'})
results.append(('option change invalidates caches', rhapi._racecontext.rhdata.cleared == 1))
option_set_fn({'option': 'unrelated_option'})
results.append(('unrelated option does not invalidate', rhapi._racecontext.rhdata.cleared == 1))

# --- live class-add: new classes get a checkbox automatically ---
class_add_fn = [h[1] for h in rhapi.events.handlers if h[2] == 'ept_register_class_checkbox'][0]
results.append(('class-add hook registered', class_add_fn is not None))

# new non-practice class "Finals" (id 6)
rhapi.db.classes[6] = FakeClass(6, 'Finals')
class_add_fn({'class_id': 6})
results.append(('new class gets a checkbox', len(rhapi.fields.options) == 5))
results.append(('new class included by default', class_fn(SAMPLE, {'class_id': 6}) is SAMPLE))

# new practice-named class "Practice 2" (id 7)
rhapi.db.classes[7] = FakeClass(7, 'Practice 2')
class_add_fn({'class_id': 7})
results.append(('new practice class gets a checkbox', len(rhapi.fields.options) == 6))
results.append(('new practice class excluded by default', class_fn(SAMPLE, {'class_id': 7}) == {}))

# duplicate CLASS_ADD fire must not register a second checkbox
class_add_fn({'class_id': 6})
results.append(('duplicate class-add does not double-register', len(rhapi.fields.options) == 6))

# --- live class-delete: checkbox, option and registry are cleaned up ---
class_del_fn = [h[1] for h in rhapi.events.handlers if h[2] == 'ept_remove_class_checkbox'][0]
results.append(('class-delete hook registered', class_del_fn is not None))

rhapi.db.options['ept_class_6'] = '0'  # user had toggled it before deleting
rhapi.db.classes.pop(6)
class_del_fn({'class_id': 6})
results.append(('deleted class checkbox removed from panel', len(rhapi.fields.options) == 5))
results.append(('deleted class option row removed', rhapi._racecontext.rhdata.deleted_options == ['ept_class_6']))
results.append(('deleted class removed from settings list', all(s.name != 'ept_class_6' for s in rhapi._racecontext.rhui._general_settings)))

# id reuse: same id re-added must get a fresh checkbox
rhapi.db.classes[6] = FakeClass(6, 'Finals')
class_add_fn({'class_id': 6})
results.append(('re-added class gets a fresh checkbox', len(rhapi.fields.options) == 6))
results.append(('re-added class included by default', class_fn(SAMPLE, {'class_id': 6}) is SAMPLE))

# object payload form (RHData passes the class object)
class_del_fn({'class_id': FakeClass(6, 'Finals')})
results.append(('object payload handled', len(rhapi.fields.options) == 5))

ok = True
for name, passed in results:
    print(('PASS' if passed else 'FAIL'), '-', name)
    ok = ok and passed
print('ALL PASS' if ok else 'FAILURES PRESENT')
sys.exit(0 if ok else 1)
