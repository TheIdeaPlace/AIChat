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
        dialog._on_model()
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
        assert "couldn't be read" in dialog._model_info_status()
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("failed_read", [False, True])
def test_remembered_codex_choice_can_start_before_a_successful_read(frame, tmp_path, failed_read):
    frame.speech.codex_remember_model = True
    frame.speech.codex_last_model = "saved-model"
    frame.speech.codex_last_effort = "high"
    callbacks = []
    with NewSessionDialog(frame, str(tmp_path), providers=("codex",), provider="codex",
                          load_models=callbacks.append, message="Review the changes") as dialog:
        assert pump(lambda: len(callbacks) == 1)
        if failed_read:
            callbacks[0](None, True)
        assert dialog.model.GetStringSelection() == "saved-model (remembered)"
        assert dialog.effort_choice.GetStringSelection() == "High"
        assert dialog._model_info_choices()[1].model == "saved-model"
        assert dialog.values()[-1] == "saved-model" and dialog.effort() == "high"
        dialog._on_ok(None)
        assert dialog.GetReturnCode() == wx.ID_OK


def test_codex_catalog_replaces_remembered_entry_and_respects_a_new_choice(frame):
    frame.speech.codex_remember_model = True
    frame.speech.codex_last_model = "saved"
    frame.speech.codex_last_effort = "high"
    with new(frame) as dialog:
        dialog._set_codex_models(None, True)
        dialog._set_codex_models(catalog("another", "saved"), False)
        assert dialog.model.GetStringSelection() == "saved"
        assert dialog.effort() == "high"
        assert len(dialog.model.GetStrings()) == 3  # default and two live choices
        dialog._set_codex_models(catalog("another"), False)
        assert dialog.model.GetSelection() == wx.NOT_FOUND
        dialog._set_codex_models(None, True)
        assert dialog.model.GetSelection() == wx.NOT_FOUND
    with new(frame) as dialog:
        dialog.model.SetSelection(0)
        dialog._on_model()
        dialog._set_codex_models(catalog("saved"), False)
        assert dialog._model_id() == "" and dialog.effort() == ""


@pytest.mark.parametrize("made", [False, True])
def test_late_codex_list_during_worktree_creation(frame, tmp_path, monkeypatch, made):
    from types import SimpleNamespace
    from thechatplace.ui.dialogs import WORK_IN_WORKTREE

    frame.speech.codex_remember_model = True
    frame.speech.codex_last_model = "saved"
    frame.speech.codex_last_effort = "high"
    with NewSessionDialog(frame, str(tmp_path), providers=("codex",), provider="codex",
                          message="Review the changes", openai_key=True) as dialog:
        dialog.work_in.SetSelection(WORK_IN_WORKTREE)
        monkeypatch.setattr(dialog, "make_worktree", lambda: setattr(dialog, "_making", True))
        monkeypatch.setattr(dialog, "_warn", lambda *args: None)
        dialog._on_ok(None)
        assert dialog._making
        if made:
            dialog.charge.SetSelection(1)
            dialog._on_charge()
        dialog._set_codex_models(catalog("another"), False)
        if made:
            dialog.charge.SetSelection(0)
            dialog._on_charge()
        dialog._on_provider()  # a delayed saved-rules callback redraws the form
        assert dialog._model_id() == "saved" and dialog.effort() == "high"
        result = SimpleNamespace(folder=tmp_path, said=lambda: "Made worktree.") if made else None
        dialog._worktree_made(result, "" if made else "Worktree failed.")
        if made:
            assert dialog.GetReturnCode() == wx.ID_OK
            assert dialog.values()[-1] == "saved" and dialog.effort() == "high"
        else:
            assert dialog.GetReturnCode() != wx.ID_OK
            assert dialog.model.GetSelection() == wx.NOT_FOUND
            assert "another" in dialog.model.GetStrings()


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
        dialog._on_model()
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
        assert "offered its latest chat" in completed[0][1]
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
        dialog._on_model()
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
        assert "No Copilot model list is saved yet" in dialog._model_info_status()
        assert "start a Copilot chat" in dialog._model_info_status()
        dialog._copilot_models = (("new", "New model"),)
        dialog._on_provider()
        assert "offered its latest chat" in dialog._model_info_status()
        assert "No Copilot model list" not in dialog._model_info_status()
    finally:
        dialog.Destroy()


# -- Claude (#843): Claude Code's own list, read through initialize

from thechatplace.claude_cli import ClaudeModel  # noqa: E402

ALL = ("low", "medium", "high", "xhigh", "max")


def claude_catalog():
    return (ClaudeModel("", "Default (recommended)", "Opus 5.5 · Best for everyday tasks",
                        "claude-opus-5-5", ALL, True),
            ClaudeModel("opus", "Opus 5.5", "For complex work", "claude-opus-5-5", ALL, True),
            ClaudeModel("sonnet", "Sonnet 5.5", "Efficient", "claude-sonnet-5-5", ("low", "high")),
            ClaudeModel("haiku", "Haiku 5.5", "Fastest", "claude-haiku-5-5", ALL),
            ClaudeModel("fable", "Fable 5.2", "Toughest", "claude-fable-5-2", ALL, True),
            ClaudeModel("claude-opus-4-8", "Opus 4.8", "Older Opus", "claude-opus-4-8", ALL),
            ClaudeModel("claude-fable-5-1", "Fable 5.1", "Older Fable", "claude-fable-5-1", ALL),
            ClaudeModel("claude-haiku-4-5-20251001", "Haiku 4.5", "Fastest",
                        "claude-haiku-4-5-20251001", ()))


def claude_dialog(frame, calls, **options):
    def load(billing, folder, done, use_kept=True):
        calls.append((billing, done, use_kept))
    return NewSessionDialog(frame, "", providers=("claude", "codex"), provider="claude",
                            load_claude_models=load, **options)


def answer(calls, index=-1, models=None, error=False):
    calls[index][1](claude_catalog() if models is None else models, 1_700_000_000, error)


def test_claude_list_shows_versions_and_keeps_choices_by_value(frame):
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        assert calls[0][0] == "subscription"
        dialog.model.SetSelection(2)  # Sonnet
        dialog._on_model()
        dialog.effort_choice.SetSelection(3)  # High
        dialog.message.SetValue("Draft")
        answer(calls)
        assert dialog.model.GetStrings()[:3] == [
            "Default (your Claude Code setting, currently Opus 5.5)", "Opus (currently Opus 5.5)",
            "Sonnet (currently Sonnet 5.5)"]
        assert dialog._model_id() == "sonnet" and dialog.effort() == "high"
        # Sonnet takes only low and high here.
        assert dialog.effort_choice.GetStrings() == ["Default (your Claude Code setting)",
                                                     "Low", "High"]
        assert dialog.message.GetValue() == "Draft"
        assert "read at" in dialog._model_info_status()
    finally:
        dialog.Destroy()


def test_claude_effort_follows_the_model_and_a_model_without_effort(frame):
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        answer(calls)
        dialog.effort_choice.SetSelection(5)  # Max, on the default
        assert dialog.effort() == "max"
        dialog._choose_model("claude-haiku-4-5-20251001")
        assert dialog._model_id() == "claude-haiku-4-5-20251001"
        assert dialog.effort() == "" and not dialog.effort_choice.IsEnabled()
        assert dialog.effort_choice.GetStrings() == ["Not offered for this model"]
        assert dialog.values()[4] == "claude-haiku-4-5-20251001"
    finally:
        dialog.Destroy()


def test_failed_claude_read_keeps_the_built_in_choices(frame):
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        calls[-1][1](None, 0, True)
        assert "couldn't be read" in dialog._model_info_status()
        assert "built-in choices" in dialog._model_info_status()
        assert dialog.model.GetStrings() == ["Default (your Claude Code setting)", "Opus",
                                             "Sonnet", "Haiku"]
        assert dialog._model_id() == "" and dialog.effort_choice.GetCount() == 6
    finally:
        dialog.Destroy()


def test_about_models_offers_pinned_versions_and_use_adds_one_to_model(frame, monkeypatch):
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        answer(calls)
        listed = [m.model for m in dialog._model_info_choices()]
        assert "claude-opus-4-8" in listed and "claude-haiku-4-5-20251001" in listed
        # No Fable on a plan without it (#722), pinned or not.
        assert "fable" not in listed and "claude-fable-5-1" not in listed
        monkeypatch.setattr(ModelDetailsDialog, "ShowModal",
                            lambda self: (setattr(self, "chosen", "claude-opus-4-8"), wx.ID_OK)[1])
        dialog.on_about_models()
        assert dialog._model_id() == "claude-opus-4-8"
        assert dialog.model.GetStringSelection() == "Opus 4.8"
        assert dialog.values()[4] == "claude-opus-4-8"
        details = {m.model: m.text for m in dialog._model_info_choices()}
        assert "A pinned version" in details["claude-opus-4-8"]
        assert "Currently: Opus 5.5 (claude-opus-5-5)" in details["opus"]
    finally:
        dialog.Destroy()


def test_pinned_fable_follows_the_plan_and_api_credits(frame, monkeypatch):
    monkeypatch.setattr(frame, "claude_plan", "max", raising=False)
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        answer(calls)
        assert "claude-fable-5-1" in [m.model for m in dialog._model_info_choices()]
    finally:
        dialog.Destroy()
    monkeypatch.setattr(frame, "claude_plan", "pro", raising=False)
    calls = []
    dialog = claude_dialog(frame, calls, api_key=True)
    try:
        assert pump(lambda: calls)
        dialog.charge.SetSelection(1)
        dialog._on_charge()
        assert [c[0] for c in calls] == ["subscription", "api"]
        answer(calls)
        assert "claude-fable-5-1" in [m.model for m in dialog._model_info_choices()]
        dialog._choose_model("claude-fable-5-1")
        said = []
        dialog._feedback = said.append
        dialog.charge.SetSelection(0)  # back to the subscription, on Pro
        dialog._on_charge()
        assert dialog._model_id() == ""
        assert said and said[-1].startswith("Model changed to Default")
    finally:
        dialog.Destroy()


def test_claude_refresh_asks_claude_code_again_and_reports_it(frame):
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        answer(calls)
        done = []
        dialog._refresh_model_info(lambda *args: done.append(args))
        assert calls[-1][2] is False  # not the kept list
        answer(calls)
        assert len(done) == 1 and "Claude Code's own list" in done[0][1]
        stale = calls[0][1]
        stale((), 0, True)  # an earlier request's answer, after the refresh's
        assert len(done) == 1 and "read at" in dialog._model_info_status()
    finally:
        dialog.Destroy()


def test_change_model_keeps_a_pinned_version_without_offering_fable_on_pro(frame, monkeypatch):
    # The review of #843: a pinned Opus must not bring Fable onto a Pro list (#722).
    from thechatplace.own_store import OwnSession
    monkeypatch.setattr(frame, "claude_plan", "pro", raising=False)
    own = OwnSession("pin-1", "Pinned", "C:\G\Scratch", model="claude-opus-4-8")
    values = [value for value, _label in frame._claude_models(own)]
    assert "claude-opus-4-8" in values and "fable" not in values
    assert dict(frame._claude_models(own))["claude-opus-4-8"] == "Opus 4.8"
    assert frame._model_said("claude-opus-4-8") == "Opus 4.8"
    assert frame._model_said("opus") == "Opus"
    # A chat already on Fable keeps it on the list while the plan isn't known.
    fable = OwnSession("pin-2", "Fable", "C:\G\Scratch", model="claude-fable-5-1")
    assert "fable" in dict(frame._claude_models(fable))


def test_a_turns_initialize_answer_is_kept_for_new_session(frame):
    frame._remember_claude_models("subscription", {"models": [
        {"value": "opus", "resolvedModel": "claude-opus-5-5", "displayName": "Opus 5.5"}]})
    frame._remember_claude_models("api", {"models": [{"value": "opus", "supportsEffort": True,
                                                       "supportedEffortLevels": [{"bad": 1}]}]})
    kept = frame._claude_models_cache()
    assert kept["subscription"][0][0].resolved == "claude-opus-5-5"
    assert kept["api"][0][0].efforts == ()


def test_a_late_list_that_drops_the_chosen_effort_says_so(frame):
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        said = []
        dialog._feedback = said.append
        dialog.model.SetSelection(2)  # Sonnet, before Claude Code's list
        dialog._on_model()
        dialog.effort_choice.SetSelection(5)  # Max
        assert dialog.effort() == "max"
        mode_before, note_before = dialog.mode.GetSelection(), dialog.note.GetValue()
        answer(calls)  # Sonnet takes only low and high
        assert dialog._model_id() == "sonnet" and dialog.effort() == ""
        assert said[-1] == ("Effort changed to Default (your Claude Code setting): "
                            "Sonnet (currently Sonnet 5.5) doesn't offer Max.")
        assert dialog.mode.GetSelection() == mode_before and dialog.note.GetValue() == note_before
    finally:
        dialog.Destroy()


def test_the_same_list_again_leaves_the_controls_alone(frame, monkeypatch):
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        answer(calls)
        refills = []
        monkeypatch.setattr(dialog.model, "Set", lambda labels: refills.append(labels))
        monkeypatch.setattr(dialog.effort_choice, "Set", lambda labels: refills.append(labels))
        answer(calls)
        assert refills == []
    finally:
        dialog.Destroy()


def test_a_list_read_while_about_models_is_open_keeps_the_access_keys(frame):
    # bld01's acceptance test: About models disables New Session while it's
    # open; a Refresh then took Alt+D and Alt+E away for good.
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        dialog.Disable()  # as Windows does to the owner of a modal dialog
        answer(calls)
        dialog._sync_access_keys()
        dialog.Enable()
        assert dialog.model_label.GetLabel() == "Mo&del:"
        assert dialog.effort_label.GetLabel() == "&Effort:"
        assert dialog.effort_choice.IsThisEnabled()
        # A control that really is off still gives its key up (#515).
        dialog._choose_model("claude-haiku-4-5-20251001")
        assert dialog.effort_label.GetLabel() == "Effort:"
    finally:
        dialog.Destroy()


def test_a_used_pinned_version_keeps_its_place_in_about_models(frame):
    calls = []
    dialog = claude_dialog(frame, calls)
    try:
        assert pump(lambda: calls)
        answer(calls)
        before = [m.model for m in dialog._model_info_choices()]
        dialog._choose_model("claude-haiku-4-5-20251001")
        assert [m.model for m in dialog._model_info_choices()] == before
    finally:
        dialog.Destroy()
