"""Read advertised model choices without starting a chat or inference (#184)."""
from dataclasses import dataclass

from theideaplace_appkit import codex_app_server

from .codex_rpc import CodexRpcError


@dataclass(frozen=True)
class CodexModel:
    model: str
    label: str
    efforts: tuple[str, ...]
    default_effort: str
    is_default: bool
    description: str = ""
    input_modalities: tuple[str, ...] = ()
    catalog_source: str = "provider"


def _text(value, limit=256):
    return (isinstance(value, str) and bool(value.strip()) and len(value) <= limit
            and not any(ord(c) < 32 or ord(c) == 127 for c in value))


class _Pages:
    """Passes app-kit's ``model/list`` requests to ``connection`` and keeps
    each answer, for what app-kit's ``CodexModel`` doesn't carry: Codex's
    description of a model, and whether it said what the model takes."""

    def __init__(self, connection):
        self.connection, self.rows = connection, {}

    def request(self, method, params):
        page = self.connection.request(method, params)
        # Only kept: whether the page is any good is app-kit's to say.
        rows = page.get('data') if isinstance(page, dict) else None
        for row in rows if isinstance(rows, list) else ():
            if isinstance(row, dict) and isinstance(row.get('model'), str):
                self.rows.setdefault(row['model'], row)
        return page


def read_models(connection):
    """Return a complete, bounded catalog; partial pages never become choices.

    app-kit's ``codex_app_server.read_models`` (#910) reads and checks every
    page: a bad field, a repeated model or cursor, or too many of either
    fails the whole list. Its errors become this app's CodexRpcError, which
    the callers handle.

    Discovery advertises choices, not account entitlement. Lifecycle and turn
    billing checks still run independently before any prompt is submitted.
    """
    pages = _Pages(connection)
    try:
        found = codex_app_server.read_models(pages)
    except codex_app_server.CodexRpcError as error:
        raise CodexRpcError(str(error)) from None
    models = []
    for model in found:
        row = pages.rows.get(model.model, {})
        description = row.get('description')
        stated = row.get('inputModalities')
        models.append(CodexModel(
            model.model, model.display_name, model.efforts, model.default_effort,
            model.is_default, description if _text(description, 8000) else '',
            # Only what Codex said: Model Details says what a model takes
            # only when Codex does.
            tuple(stated) if isinstance(stated, list) else ()))
    return tuple(models)


def read_picker_models(connection):
    """Get a new server snapshot without restarting a shared history/chat server.

    Codex may still supply a disk-cached or bundled upstream catalog. A new
    process avoids retaining the discovery server's older in-memory snapshot.
    """
    from .codex_connection import ManagedCodexConnection
    if isinstance(connection, ManagedCodexConnection):
        with connection.fresh() as temporary:
            return read_models(temporary)
    return read_models(connection)
