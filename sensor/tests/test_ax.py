"""sensor/ax.py: scope, click edge, privacy and event dedupe, against a fake AX backend."""

import pytest

from sensor import ax
from sensor.ax import AXEvent, AXSensor, Node, to_observation

CHROME = ("com.google.Chrome", "Google Chrome", 100)
MAIL = ("com.apple.mail", "Mail", 200)
BITWARDEN = ("com.bitwarden.desktop", "Bitwarden", 300)


class FakeBackend:
    def __init__(self):
        self.front_app = CHROME
        self.focused_node: Node | None = None
        self.under_cursor: Node | None = None
        self.down = False
        self.pos = (10, 20)
        self.watching = None
        self.notify = None
        self.trees = 0

    def trusted(self):
        return True

    def front(self):
        return self.front_app

    def focused(self, pid):
        return self.focused_node

    def element_at(self, x, y):
        return self.under_cursor

    def tree(self, pid):
        self.trees += 1
        return [{"depth": 0, "role": "window"}]

    def mouse_down(self):
        return self.down

    def cursor(self):
        return self.pos

    def watch(self, pid, bundle_id, on_notify):
        self.watching, self.notify = bundle_id, on_notify

    def unwatch(self):
        self.watching = self.notify = None

    def pump(self, seconds):
        pass


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def tick(self, s=1.0):
        self.t += s


def button(label="Send", pid=100, window="Inbox", secure=False):
    return Node(
        role="button", label=label, window=window, path=["toolbar:Main"], pid=pid, secure=secure
    )


@pytest.fixture
def rig():
    backend, clock, events = FakeBackend(), Clock(), []
    sensor = AXSensor(events.append, backend, allowed={"com.google.Chrome"}, clock=clock)
    return sensor, backend, clock, events


def kinds(events):
    return [e.kind for e in events]


def test_password_manager_produces_nothing_not_even_its_name(rig):
    sensor, backend, clock, events = rig
    backend.front_app = BITWARDEN
    backend.focused_node = button()
    backend.under_cursor = button()
    backend.down = True
    sensor.step()
    clock.tick()
    sensor.step()
    assert events == [] and backend.watching is None


def test_in_scope_app_announces_itself_and_is_observed(rig):
    sensor, backend, _clock, events = rig
    backend.focused_node = button()
    sensor.step()
    assert kinds(events) == ["app", "focus", "window", "tree"]
    assert backend.watching == "com.google.Chrome"
    assert events[0].app == "Google Chrome" and events[2].node.window == "Inbox"


def test_click_fires_once_per_press_with_the_element_under_the_cursor(rig):
    sensor, backend, clock, events = rig
    sensor.step()
    backend.under_cursor = button("Send")
    backend.down = True
    for _ in range(3):  # held down
        clock.tick(0.01)
        sensor.step()
    backend.down = False
    sensor.step()
    clicks = [e for e in events if e.kind == "click"]
    assert len(clicks) == 1
    assert clicks[0].node.label == "Send" and clicks[0].cursor == (10, 20)


def test_click_on_another_apps_element_is_ignored(rig):
    sensor, backend, _clock, events = rig
    sensor.step()
    backend.under_cursor = button(pid=999)  # menu bar extra, Dock, another window
    backend.down = True
    sensor.step()
    assert "click" not in kinds(events)


def test_a_press_while_leaving_scope_is_not_a_click_on_return(rig):
    sensor, backend, clock, events = rig
    backend.front_app = MAIL
    backend.down = True
    sensor.step()
    backend.front_app = CHROME
    clock.tick()
    backend.under_cursor = button()
    sensor.step()  # still held from before: no edge
    assert "click" not in kinds(events)


def test_secure_field_is_reported_as_used_but_without_label_or_value(rig):
    sensor, backend, _clock, events = rig
    sensor.step()
    node = Node(
        role="textfield",
        subrole="AXSecureTextField",
        secure=True,
        label="Passwort",
        value_shape="text",
        value_len=9,
        window="Login",
        path=["group:Form"],
        pid=100,
    )
    backend.under_cursor = node
    backend.down = True
    sensor.step()
    click = next(e for e in events if e.kind == "click")
    wire = click.wire()["element"]
    assert wire["secure"] is True and "label" not in wire
    assert "valueShape" not in wire and "valueLength" not in wire
    assert to_observation(click, "s1") is None  # and the miner never sees it


def test_focus_is_deduped_and_tree_is_once_per_window(rig):
    sensor, backend, clock, events = rig
    backend.focused_node = button("A")
    sensor.step()
    clock.tick()
    sensor.step()  # same element
    backend.focused_node = button("B")
    clock.tick()
    sensor.step()
    assert kinds(events).count("focus") == 2
    assert kinds(events).count("tree") == 1 and backend.trees == 1
    backend.focused_node = button("B", window="Compose")
    clock.tick()
    sensor.step()
    assert backend.trees == 2 and kinds(events).count("window") == 2


def test_value_and_selection_notifications_are_debounced(rig):
    sensor, _backend, clock, events = rig
    sensor.step()
    field = Node(
        role="textfield", label="Search", value_shape="text", value_len=3, window="Inbox", pid=100
    )
    for _ in range(5):
        sensor.backend.notify("AXValueChanged", field)
        sensor.backend.notify("AXSelectedTextChanged", field)
        clock.tick(0.05)
    assert kinds(events).count("value") == 1 and kinds(events).count("selection") == 1
    clock.tick(ax.VALUE_DEBOUNCE_S)
    sensor.backend.notify("AXValueChanged", field)
    assert kinds(events).count("value") == 2
    value = next(e for e in events if e.kind == "value")
    assert "value" not in value.wire()["element"]  # shape and length only


def test_menu_item_and_unknown_notifications(rig):
    sensor, _backend, _clock, events = rig
    sensor.step()
    sensor.backend.notify("AXMenuItemSelected", Node(role="menuitem", label="Copy", pid=100))
    sensor.backend.notify("AXLayoutChanged", None)
    assert kinds(events)[-1] == "menu" and events[-1].node.label == "Copy"


def test_pet_window_is_never_in_scope():
    sensor = AXSensor(lambda e: None, FakeBackend(), allowed=None)
    assert not sensor.in_scope("com.github.Electron") and sensor.in_scope("com.apple.mail")


def test_every_app_but_the_deny_list_is_observed(monkeypatch):
    # The allowlist is gone (2026-12-12); the deny list in sensor/deny.py no env var can lift.
    monkeypatch.setenv("AX_APPS", "all")
    assert ax.allowed_apps() is None
    sensor = AXSensor(lambda e: None, FakeBackend(), allowed=None)
    assert sensor.in_scope("com.apple.mail")
    assert not any(sensor.in_scope(b) for b in ("com.bitwarden.desktop", "com.1password.1password"))


def test_a_vault_tab_in_the_browser_gives_no_event(rig):
    sensor, backend, _clock, events = rig
    sensor.step()
    before = len(events)
    vault_url = button("Copy", window="Vault")
    vault_url.url = "https://vault.bitwarden.com/#/vault"
    backend.notify("AXMenuItemSelected", vault_url)  # by URL
    backend.notify("AXMenuItemSelected", button("Copy", window="1Password"))  # by title
    assert len(events) == before
    backend.notify("AXMenuItemSelected", button("Copy", window="Inbox"))
    assert len(events) == before + 1


def test_label_cleaning_redacts_sensitive_words_and_truncates():
    assert ax.clean_label("  Enter   your password ") == "[redacted]"
    assert ax.clean_label("x" * 200).endswith("…") and len(ax.clean_label("x" * 200)) == 80
    assert ax.clean_label(None) is None and ax.clean_label("  ") is None


def test_value_shapes():
    assert ax.value_shape("a@b.de") == "email" and ax.value_shape("https://x.y") == "url"
    assert ax.value_shape("1.234,50 €") == "number" and ax.value_shape("hello") == "text"
    assert ax.value_shape("  ") is None


def test_to_observation_maps_a_click_to_the_sensor_contract():
    ev = AXEvent(
        kind="click",
        ts=5,
        bundle_id="com.google.Chrome",
        app="Google Chrome",
        pid=1,
        node=button("Send"),
        cursor=(1, 2),
    )
    o = to_observation(ev, "s1")
    assert o.kind == "click" and o.actor == "human" and o.app.app_class == "browser"
    assert o.target.via == "ax" and o.target.label == "Send" and o.target.landmark is None
    assert o.target.hints["ax_path"] == ["toolbar:Main"]
    tree = AXEvent(kind="tree", ts=5, bundle_id="x", app="x", pid=1, tree=[])
    assert to_observation(tree, "s1") is None


def test_start_reports_why_it_cannot_run(monkeypatch):
    backend = FakeBackend()
    backend.trusted = lambda: False
    sensor = AXSensor(lambda e: None, backend)
    assert sensor.start() is False and "Accessibility permission" in sensor.error
    monkeypatch.setattr(ax, "ENABLED", False)
    assert AXSensor(lambda e: None, FakeBackend()).start() is False
