"""Yes or No questions, answered in tests where a message box is.

The Chat Place asks them with its own dialog (``dialogs.YesNoDialog``, #774).
A test, or the visual probe, that says what ``wx.MessageBox`` answers says it
for these too: they reach it as ``(text, title, style, parent)``, the style
with the default button and the icon. With wx's own ``MessageBox`` in place,
nothing stands in: the real dialog is shown.
"""


def install(patch) -> None:
    """``patch`` is ``monkeypatch.setattr``, or ``setattr`` in the probe."""
    import wx
    import wx._core

    from thechatplace.ui import dialogs
    real = dialogs.YesNoDialog
    if getattr(real, "real", None) is not None:
        return  # already

    class StandIn:
        def __init__(self, parent, text, title, default_yes=False, warning=False, on_yes=None):
            self.asked = (parent, text, title, default_yes, warning, on_yes)

        def ShowModal(self):
            parent, text, title, default_yes, warning, on_yes = self.asked
            if wx.MessageBox is wx._core.MessageBox:
                dialog = real(*self.asked)
                try:
                    return dialog.ShowModal()
                finally:
                    dialog.Destroy()
            style = (wx.YES_NO | (wx.YES_DEFAULT if default_yes else wx.NO_DEFAULT)
                     | (wx.ICON_WARNING if warning else wx.ICON_QUESTION))
            if wx.MessageBox(text, title, style, parent) != wx.YES:
                return wx.ID_NO
            if on_yes is not None:
                on_yes()
            return wx.ID_YES

        def Destroy(self):
            pass
    StandIn.real = real
    patch(dialogs, "YesNoDialog", StandIn)
