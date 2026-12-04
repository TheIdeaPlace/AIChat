"""Model browsing, refresh and late callbacks on isolated hidden controls."""
import pytest
wx = pytest.importorskip("wx")
from test_ui_hidden import env, frame  # noqa: F401
from fake_env import pump
from thechatplace.providers.codex_models import CodexModel
from thechatplace.ui.dialogs import NewSessionDialog, ModelDetailsDialog


def catalog(*names):
    return tuple(CodexModel(n, n, ("low", "high"), "low", False, "Synthetic description.", ("text",)) for n in names)


def new(frame, **options):
    return NewSessionDialog(frame, "", providers=("claude", "codex", "copilot"), provider="codex", **options)


def test_refresh_preserves_selection_effort_permissions_and_form(frame):
    dialog = new(frame)
    try:
        dialog._set_codex_models(catalog("one", "two"), False)
        dialog.model.SetSelection(2)
        dialog._on_codex_model()
        dialog.effort_choice.SetSelection(2)
        dialog.mode.SetSelection(2)
        dialog.message.SetValue("Keep my draft")
        dialog.title_text.SetValue("Keep title")
        dialog._set_codex_models(catalog("two", "one", "new"), False)
        assert dialog._model_id() == "two" and dialog.effort() == "high"
        assert dialog.mode.GetSelection() == 2
        assert dialog.message.GetValue() == "Keep my draft"
        assert dialog.title_text.GetValue() == "Keep title"
        dialog._set_codex_models(None, True)
        assert dialog._model_id() == "two" and dialog.effort() == "high"
        assert "Refresh failed" in dialog._model_info_status()
    finally:
        dialog.Destroy()


def test_removed_model_requires_explicit_replacement(frame, monkeypatch):
    dialog = new(frame)
    try:
        dialog._set_codex_models(catalog("gone"), False)
        dialog.model.SetSelection(1)
        dialog._set_codex_models(catalog("replacement"), False)
        assert dialog.model.GetSelection() == wx.NOT_FOUND
        warnings = []
        monkeypatch.setattr(dialog, "_warn", lambda text, control: warnings.append((text, control)))
        dialog._on_ok(None)
        assert warnings and warnings[0][1] is dialog.model
        assert "Choose a model" in warnings[0][0]
    finally:
        dialog.Destroy()


def test_wrong_billing_response_cannot_change_active_choices(frame):
    dialog = new(frame, openai_key=True)
    try:
        dialog._set_codex_models(catalog("subscription-only"), False)
        dialog.model.SetSelection(1)
        before = dialog.model.GetStrings()
        dialog._set_api_models(catalog("api-only"), False)
        assert dialog.model.GetStrings() == before
        assert dialog._model_id() == "subscription-only"
        dialog.charge.SetSelection(1)
        dialog._on_charge()
        assert "subscription-only" not in [m.model for m in dialog._model_info_choices()]
        assert "api-only" in [m.model for m in dialog._model_info_choices()]
    finally:
        dialog.Destroy()


def test_stale_refresh_is_ignored_and_closed_dialog_is_safe(frame):
    callbacks = []
    dialog = new(frame, load_models=callbacks.append)
    assert pump(lambda: len(callbacks) == 1)
    completed = []
    dialog._refresh_model_info(lambda *args: completed.append(args))
    callbacks[1](catalog("fresh"), False)
    callbacks[0](catalog("stale"), False)
    assert dialog._codex_models[0].model == "fresh" and len(completed) == 1
    dialog.Destroy()
    callbacks[1](catalog("late"), False)


def test_browse_and_cancel_do_not_change_model_or_effort(frame, monkeypatch):
    dialog = new(frame)
    try:
        dialog._set_codex_models(catalog("one", "two"), False)
        dialog.model.SetSelection(1)
        dialog._on_codex_model()
        dialog.effort_choice.SetSelection(2)
        def browse(self):
            self.models.SetSelection(2)
            self._show_details()
            assert "Synthetic description" in self.details.GetValue()
            return wx.ID_CANCEL
        monkeypatch.setattr(ModelDetailsDialog, "ShowModal", browse)
        dialog.on_about_models()
        assert dialog._model_id() == "one" and dialog.effort() == "high"
    finally:
        dialog.Destroy()


def test_use_applies_choice_and_keeps_default_as_valid_choice(frame, monkeypatch):
    dialog = new(frame)
    try:
        dialog._set_codex_models(catalog("one"), False)
        def choose(self):
            self.chosen = "one"
            return wx.ID_OK
        monkeypatch.setattr(ModelDetailsDialog, "ShowModal", choose)
        dialog.on_about_models()
        assert dialog._model_id() == "one"
        monkeypatch.setattr(ModelDetailsDialog, "ShowModal", lambda self: (setattr(self, "chosen", ""), wx.ID_OK)[1])
        dialog.on_about_models()
        assert dialog._model_id() == ""
    finally:
        dialog.Destroy()


def test_browser_busy_error_and_late_completion(frame):
    parent = new(frame)
    callbacks = []
    dialog = ModelDetailsDialog(parent, "Codex", parent._model_info_choices(), "", "Saved list", callbacks.append)
    try:
        dialog._reload()
        dialog._reload()
        assert len(callbacks) == 1 and dialog.refresh_btn.IsEnabled()
        assert not dialog.use_btn.IsEnabled()
        callbacks[0](parent._model_info_choices(), "Refresh failed; previous list remains.")
        assert dialog.refresh_btn.IsEnabled() and dialog.use_btn.IsEnabled()
        assert "Refresh failed" in dialog.status.GetValue()
        dialog.Destroy()
        callbacks[0]((), "late")
    finally:
        if dialog and not dialog.IsBeingDeleted():
            dialog.Destroy()
        parent.Destroy()


def test_copilot_refresh_rereads_cache_without_changing_form(frame):
    callbacks = []
    dialog = NewSessionDialog(frame, "", providers=("copilot",), provider="copilot",
        copilot_models=(("old", "Old (1x)"),), load_copilot_models=callbacks.append)
    try:
        dialog.model.SetSelection(1)
        dialog.message.SetValue("Draft")
        completed = []
        dialog._refresh_model_info(lambda *args: completed.append(args))
        callbacks[0]((("new", "New (2x)"), ("old", "Old (1x)")), False)
        assert dialog._model_id() == "old" and dialog.message.GetValue() == "Draft"
        assert "original fetch time is unknown" in completed[0][1]
    finally:
        dialog.Destroy()


def test_copilot_late_refresh_does_not_replace_another_providers_models(frame):
    callbacks = []
    dialog = new(frame, load_copilot_models=callbacks.append)
    try:
        dialog.provider_choice.SetSelection(2)
        dialog._on_provider()
        dialog._refresh_model_info(lambda *args: None)
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        before = dialog.model.GetStrings()
        callbacks[0]((("copilot-only", "Copilot only"),), False)
        assert dialog.model.GetStrings() == before
        assert dialog._copilot_models == (("copilot-only", "Copilot only"),)
    finally:
        dialog.Destroy()


def test_inactive_codex_selection_follows_id_after_reorder(frame):
    dialog = new(frame)
    try:
        dialog._set_codex_models(catalog("one", "two"), False)
        dialog.model.SetSelection(1)
        dialog._on_codex_model()
        dialog.effort_choice.SetSelection(2)
        dialog.provider_choice.SetSelection(0)
        dialog._on_provider()
        from dataclasses import replace
        reordered = catalog("two", "one")
        dialog._set_codex_models((reordered[0], replace(reordered[1], efforts=("high", "low"))), False)
        dialog.provider_choice.SetSelection(1)
        dialog._on_provider()
        assert dialog._model_id() == "one" and dialog.effort() == "high"
    finally:
        dialog.Destroy()


def test_refresh_preserves_browsing_changed_while_request_was_pending(frame):
    parent = new(frame)
    parent._set_codex_models(catalog("one", "two"), False)
    callbacks = []
    choices = parent._model_info_choices()
    dialog = ModelDetailsDialog(parent, "Codex", choices, "one", "Saved", callbacks.append)
    try:
        dialog._reload()
        dialog.models.SetSelection(2)
        dialog._show_details()
        callbacks[0](choices, "Refreshed")
        assert dialog._choices[dialog.models.GetSelection()].model == "two"
    finally:
        dialog.Destroy()
        parent.Destroy()


def test_copilot_status_explains_empty_cache_and_changes_when_choices_arrive(frame):
    dialog = NewSessionDialog(frame, "", providers=("copilot",), provider="copilot")
    try:
        assert "No Copilot model list has been saved yet" in dialog._model_info_status()
        assert "Open a Copilot chat" in dialog._model_info_status()
        dialog._copilot_models = (("new", "New model"),)
        dialog._on_provider()
        assert "latest saved chat model list" in dialog._model_info_status()
        assert "No Copilot model list" not in dialog._model_info_status()
    finally:
        dialog.Destroy()
