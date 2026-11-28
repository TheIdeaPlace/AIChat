"""An accessible chat dialog backed by a normal Muse web session."""
import json
import time

import wx
import wx.html2

from ..providers.muse_web import MUSE_URL, is_muse_url, script


class MuseDialog(wx.Dialog):
    def __init__(self, parent, speak):
        super().__init__(parent, title="Muse (Experimental)",
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER, size=(850, 750))
        self.speak = speak
        self.messages = []
        self.route = ""
        self.pending = None
        self.staging = False

        layout = wx.BoxSizer(wx.VERTICAL)
        self.status = wx.StaticText(self, label="Sign in to Muse in the web panel below.")
        layout.Add(self.status, 0, wx.ALL | wx.EXPAND, 8)
        self.transcript = wx.ListBox(self, name="Muse conversation")
        layout.Add(self.transcript, 1, wx.LEFT | wx.RIGHT | wx.EXPAND, 8)
        self.message = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY,
                                   name="Selected Muse message")
        layout.Add(self.message, 1, wx.ALL | wx.EXPAND, 8)
        self.draft = wx.TextCtrl(self, style=wx.TE_MULTILINE, name="Message to Muse")
        layout.Add(wx.StaticText(self, label="Message to Muse"), 0, wx.LEFT, 8)
        layout.Add(self.draft, 1, wx.ALL | wx.EXPAND, 8)
        actions = wx.BoxSizer(wx.HORIZONTAL)
        self.send = wx.Button(self, label="&Send to Muse")
        self.send.Disable()
        actions.Add(self.send, 0, wx.RIGHT, 8)
        actions.Add(wx.Button(self, wx.ID_CANCEL, "Close"))
        layout.Add(actions, 0, wx.LEFT | wx.BOTTOM, 8)
        layout.Add(wx.StaticText(self, label="Muse web panel (sign-in, side chats and approvals)"),
                   0, wx.LEFT, 8)
        self.web = wx.html2.WebView.New(self, url=MUSE_URL)
        if not self.web:
            self.Destroy()
            raise RuntimeError("The embedded browser is unavailable.")
        self.web.SetName("Muse web panel")
        layout.Add(self.web, 3, wx.ALL | wx.EXPAND, 8)
        self.SetSizer(layout)
        self.transcript.Bind(wx.EVT_LISTBOX, self.on_select)
        self.send.Bind(wx.EVT_BUTTON, self.on_send)
        self.draft.SetFocus()
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.refresh, self.timer)
        self.timer.Start(900)

    def Destroy(self):
        if hasattr(self, "timer"):
            self.timer.Stop()
        return super().Destroy()

    def feedback(self, text):
        self.status.SetLabel(text)
        self.Layout()
        self.speak(text)

    def run(self, operation, draft="", target=""):
        if not is_muse_url(self.web.GetCurrentURL()):
            return None
        try:
            result = self.web.RunScript(script(operation, draft, target))
        except RuntimeError:
            return None
        if not isinstance(result, tuple) or len(result) != 2 or not result[0]:
            return None
        try:
            return json.loads(result[1])
        except (TypeError, ValueError):
            return None

    def on_select(self, _event=None):
        index = self.transcript.GetSelection()
        text = self.messages[index][1] if 0 <= index < len(self.messages) else ""
        if self.message.GetValue() != text:
            self.message.ChangeValue(text)

    def refresh(self, _event=None):
        route = self.web.GetCurrentURL()
        snapshot = self.run("read")
        ready = isinstance(snapshot, dict) and snapshot.get("ready") is True
        self.send.Enable(ready and not self.staging and self.pending is None)
        if not isinstance(snapshot, dict):
            if self.messages:
                self.messages = []
                self.transcript.Clear()
                self.message.Clear()
            return
        rows = snapshot.get("messages")
        if not isinstance(rows, list):
            return
        messages = [(row[0], row[1]) for row in rows if isinstance(row, list) and
                    len(row) == 2 and all(isinstance(item, str) for item in row)]
        known_ids = {key for key, _ in self.messages}
        same_route = route == self.route
        if not same_route and ready and self.pending is None:
            self.feedback("Muse is ready. Type in Message to Muse.")
        if messages != self.messages:
            index = self.transcript.GetSelection()
            selected = self.messages[index][0] if 0 <= index < len(self.messages) else None
            self.messages = messages
            labels = [" ".join(body.split())[:180] for _, body in messages]
            if labels != list(self.transcript.GetItems()):
                self.transcript.Set(labels)
                selected_index = next((i for i, (key, _) in enumerate(messages)
                                       if key == selected), None) if same_route else None
                if selected_index is not None:
                    self.transcript.SetSelection(selected_index)
            self.on_select()
        self.route = route if ready else ""
        if self.pending:
            target, draft, previous_ids, deadline = self.pending
            if route == target and any(key not in previous_ids and body == "User message: " + draft.strip()
                                       for key, body in messages):
                if self.draft.GetValue() == draft:
                    self.draft.Clear()
                self.pending = None
                self.feedback("Your message appeared in the Muse conversation.")
            elif time.monotonic() >= deadline:
                self.pending = None
                self.feedback("Send could not be verified. Check the conversation before trying again. Your draft was kept.")
        elif same_route and any(key not in known_ids and body.startswith("Assistant message: ")
                                for key, body in messages):
            self.speak("A Muse reply is available in the conversation list.")

    def on_send(self, _event):
        if self.pending or self.staging:
            return
        draft = self.draft.GetValue()
        if not draft.strip():
            self.feedback("Enter a message first.")
            return
        target = self.web.GetCurrentURL()
        if target != self.route:
            self.feedback("The Muse conversation changed. Wait for it to load and try again.")
            return
        result = self.run("stage", draft, target)
        if result != "staged":
            self.feedback("Muse already has a draft. Review it in the web panel." if result == "existing-draft"
                          else "The Muse message box is unavailable. Your draft was kept.")
            return
        self.staging = True
        self.send.Disable()
        wx.CallAfter(self.finish_send, draft, target)

    def finish_send(self, draft, target):
        if not self or not self.IsShown():
            return
        self.staging = False
        previous_ids = {key for key, _ in self.messages}
        if self.run("send", draft, target) == "clicked":
            self.pending = (target, draft, previous_ids, time.monotonic() + 15)
            self.feedback("Waiting for your message to appear in Muse.")
        else:
            self.feedback("Muse did not confirm the send action. Review the web panel. Your draft was kept.")
