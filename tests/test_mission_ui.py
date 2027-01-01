from types import SimpleNamespace

from manisha.__main__ import App


class FakeMissionStore:
    def __init__(self, steps):
        self.steps = steps
        self.reset_calls = []

    def list_step_runs(self, mission_id):
        return self.steps

    def reset_interrupted_step(self, mission_id, step_id):
        self.reset_calls.append((mission_id, step_id))
        return True


def interrupted(step_id="upload_report"):
    return {
        "step_id": step_id,
        "title": "Upload report",
        "status": "INTERRUPTED",
    }


def make_app(store):
    app = App.__new__(App)
    app._selected_mission_id = lambda: 17
    app.missions = store
    app.refresh_missions = lambda select_id=None: setattr(app, "refreshed", select_id)
    app.status = SimpleNamespace(configure=lambda **kwargs: setattr(app, "status_text", kwargs))
    return app


def test_retry_interrupted_step_requires_confirmation_and_refreshes(monkeypatch):
    store = FakeMissionStore([interrupted()])
    app = make_app(store)
    prompts = []
    monkeypatch.setattr(
        "manisha.__main__.messagebox.askyesno",
        lambda title, message: prompts.append((title, message)) or True,
    )
    app.retry_selected_interrupted_step()
    assert store.reset_calls == [(17, "upload_report")]
    assert app.refreshed == 17
    assert app.status_text["text"] == "● STEP RETRY AUTHORIZED"
    assert "outcome" in prompts[0][1].casefold()


def test_retry_interrupted_step_does_not_reset_when_user_declines(monkeypatch):
    store = FakeMissionStore([interrupted()])
    app = make_app(store)
    monkeypatch.setattr("manisha.__main__.messagebox.askyesno", lambda *args: False)
    app.retry_selected_interrupted_step()
    assert store.reset_calls == []


def test_retry_interrupted_step_requires_a_single_interrupted_step(monkeypatch):
    store = FakeMissionStore([interrupted("one"), interrupted("two")])
    app = make_app(store)
    warnings = []
    monkeypatch.setattr(
        "manisha.__main__.messagebox.showwarning",
        lambda *args: warnings.append(args),
    )
    monkeypatch.setattr(
        "manisha.__main__.messagebox.askyesno",
        lambda *args: (_ for _ in ()).throw(AssertionError("must not ask to retry multiple steps")),
    )
    app.retry_selected_interrupted_step()
    assert store.reset_calls == []
    assert warnings


def test_retry_interrupted_step_without_selection_does_not_touch_store(monkeypatch):
    store = FakeMissionStore([interrupted()])
    app = make_app(store)
    app._selected_mission_id = lambda: None
    infos = []
    monkeypatch.setattr(
        "manisha.__main__.messagebox.showinfo",
        lambda *args: infos.append(args),
    )
    app.retry_selected_interrupted_step()
    assert store.reset_calls == []
    assert infos


def test_retry_interrupted_step_without_interruption_does_not_prompt(monkeypatch):
    store = FakeMissionStore([{
        "step_id": "complete", "title": "Completed", "status": "COMPLETED"
    }])
    app = make_app(store)
    infos = []
    monkeypatch.setattr(
        "manisha.__main__.messagebox.showinfo",
        lambda *args: infos.append(args),
    )
    monkeypatch.setattr(
        "manisha.__main__.messagebox.askyesno",
        lambda *args: (_ for _ in ()).throw(AssertionError("unexpected retry prompt")),
    )
    app.retry_selected_interrupted_step()
    assert store.reset_calls == []
    assert infos
