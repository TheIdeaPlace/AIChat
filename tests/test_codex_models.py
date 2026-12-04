from copy import deepcopy

import pytest

from thechatplace.providers.codex_models import read_models
from thechatplace.providers.codex_rpc import CodexRpcError


def model(name='model-one', **changes):
    return dict(id=name, model=name, displayName='Synthetic model', hidden=False,
                isDefault=True, defaultReasoningEffort='future-effort',
                supportedReasoningEfforts=[{'reasoningEffort': 'future-effort'}], **changes)


class Catalog:
    def __init__(self, pages):
        self.pages = iter(pages)
        self.calls = []

    def request(self, method, params):
        self.calls.append((method, deepcopy(params)))
        return next(self.pages)


def test_complete_catalog_uses_advertised_efforts_and_opaque_pagination():
    connection = Catalog([{'data': [model()], 'nextCursor': 'opaque-next'},
                          {'data': [model('two')], 'nextCursor': None}])
    choices = read_models(connection)
    assert [choice.model for choice in choices] == ['model-one', 'two']
    assert choices[0].efforts == ('future-effort',)
    assert choices[0].default_effort == 'future-effort'
    assert connection.calls == [('model/list', {'cursor': None, 'limit': 100, 'includeHidden': False}),
                                ('model/list', {'cursor': 'opaque-next', 'limit': 100, 'includeHidden': False})]


def test_hidden_and_non_text_models_are_not_picker_choices():
    hidden, audio = model('hidden'), model('audio')
    hidden['hidden'] = True
    audio['inputModalities'] = ['audio']
    assert read_models(Catalog([{'data': [hidden, audio, model()]}]))[0].model == 'model-one'


@pytest.mark.parametrize('field,value', [
    ('model', 'injected\nname'), ('isDefault', 1), ('hidden', 'false'),
    ('defaultReasoningEffort', 'unadvertised'), ('inputModalities', 'text'),
    ('supportedReasoningEfforts', [{'reasoningEffort': 'future-effort'},
                                  {'reasoningEffort': 'future-effort'}]),
])
def test_invalid_choices_are_rejected_before_publishing(field, value):
    row = model()
    row[field] = value
    with pytest.raises(CodexRpcError):
        read_models(Catalog([{'data': [model('valid')], 'nextCursor': 'next'},
                            {'data': [row]}]))


@pytest.mark.parametrize('last', [
    {'data': [model()], 'nextCursor': None},
    {'data': [], 'nextCursor': 'next'}, {'data': [], 'nextCursor': 3},
    {'data': None},
])
def test_repeated_choices_and_invalid_pagination_never_publish_partial_catalog(last):
    with pytest.raises(CodexRpcError):
        read_models(Catalog([{'data': [model()], 'nextCursor': 'next'}, last]))


def test_catalog_page_limit_is_bounded():
    pages = [{'data': [], 'nextCursor': str(index)} for index in range(101)]
    connection = Catalog(pages)
    with pytest.raises(CodexRpcError, match='supported size'):
        read_models(connection)
    assert len(connection.calls) == 100


def test_provider_catalog_discovery_never_starts_owned_execution():
    from thechatplace.providers.codex import CodexProvider
    connection = Catalog([{'data': [model()]}])
    provider = CodexProvider(connection)
    assert provider.model_choices()[0].model == 'model-one'
    assert provider.runtime is None
    assert [method for method, _ in connection.calls] == ['model/list']


def test_model_without_reasoning_efforts_is_retained():
    row = model()
    row.update(supportedReasoningEfforts=[], defaultReasoningEffort=None)
    choice, = read_models(Catalog([{'data': [row]}]))
    assert choice.efforts == () and choice.default_effort == ''


def test_provider_descriptions_and_explicit_inputs_survive_discovery():
    row = model(description="For careful analysis.", inputModalities=["text"])
    choice, = read_models(Catalog([{"data": [row]}]))
    assert choice.description == "For careful analysis."
    assert choice.input_modalities == ("text",)


def test_missing_optional_metadata_stays_unknown():
    choice, = read_models(Catalog([{"data": [model()]}]))
    assert choice.description == "" and choice.input_modalities == ()


@pytest.mark.parametrize("description", [None, 42, "bad\ncontrol", "x" * 8001])
def test_invalid_optional_description_does_not_discard_usable_models(description):
    choice, = read_models(Catalog([{"data": [model(description=description)]}]))
    assert choice.description == ""


def test_picker_gets_new_server_catalog_and_keeps_shared_history_connection():
    from thechatplace.providers.codex import CodexProvider
    from thechatplace.providers.codex_connection import ManagedCodexConnection
    created = []
    class Connection(Catalog):
        closed = False
        def initialize(self):
            pass
        def close(self):
            self.closed = True
    def factory(executable):
        assert executable == "same-native-executable"
        name = "older-model" if not created else "gpt-6.2-sol"
        connection = Connection([{"data": [model(name)]}])
        created.append(connection)
        return connection
    manager = ManagedCodexConnection("same-native-executable", factory=factory)
    try:
        assert manager.request("model/list", {})["data"][0]["model"] == "older-model"
        provider = CodexProvider(manager)
        assert provider.model_choices()[0].model == "gpt-6.2-sol"
        assert not created[0].closed and created[1].closed
        assert manager._connection is created[0]
        assert provider.runtime is None and not manager._transient
        assert all(method == "model/list" for conn in created for method, _ in conn.calls)
    finally:
        manager.close()


def test_picker_failure_closes_transient_and_keeps_previous_connection_owned():
    from thechatplace.providers.codex_connection import ManagedCodexConnection
    from thechatplace.providers.codex_models import read_picker_models
    closed = []
    class Broken:
        closed = False
        def initialize(self):
            pass
        def request(self, method, params):
            return {"data": None}
        def close(self):
            self.closed = True
            closed.append(True)
    manager = ManagedCodexConnection(factory=lambda executable: Broken())
    try:
        with pytest.raises(CodexRpcError):
            read_picker_models(manager)
        assert closed and not manager._transient
        assert manager._connection is None and not manager._closed
    finally:
        manager.close()
