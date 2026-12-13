# Agent conversation members (#885)

Run these checks in the Windows test VM, once with JAWS and once with NVDA.
Do not run the app or hidden-window tests on the working PC.

Use synthetic conversations with two Claude members and with Claude, Codex and
Copilot members. Include replies with headings, lists, code blocks and tool calls.
Keep a separate ordinary chat available to check that other chats still work.

## Location and going back

1. Load the whole conversation. From its session-list row, messages list and
   reply box in turn, open Session, Agent Conversation Members. It should list
   members only. Escape should return to the control the command came from.
2. Choose a member. After loading, listen for "<member>'s own chat, in
   <conversation>." The messages list's accessible name must still be its label.
3. From the reply box, press Alt+Enter. Session Properties must contain
   "Agent conversation: <conversation>, as <member>." Escape returns to the reply
   box. Type a distinctive phrase and check that the phrase appears in that box;
   a focus report alone does not prove the result. Clear the phrase afterward.
4. Press Ctrl+Shift+T. The first spoken sentence must be the same location sentence,
   followed by the usual status. Check idle, working and waiting-for-you states.
5. Open Members again. Listen for "Go to the whole conversation, or another
   member's own chat?" The selected first entry must be "The whole conversation:
   <conversation>". Arrow down through the members; the current chat must have
   "(you're here)" immediately after its title, before its role.
6. Walk Tab and Shift+Tab through the native dialog, then Escape. Prove the reply
   box receives typing again. Reopen Members and press Enter without moving the
   selection. It must load the whole conversation and select its session-list row.
7. Repeat for a member with no messages yet. Repeat choosing a different member
   from a member's own chat. A removed member chat must say "That chat is gone."

## Model and effort

1. From the whole conversation's session-list row, messages list and reply box in
   turn, choose Chat, Chat Settings, Change Model. Listen for "Change Model:
   <conversation>" and "Model for which agent?" Each entry must identify the member,
   chat title and current setting; unknown settings say "not known".
2. Check that two members of the same provider are distinguishable. Choose each
   member and cancel its provider dialog. Cancel the agent question too. After each
   cancellation, verify the original control; from the reply box, prove it receives
   typing. No setting should change on cancellation.
3. Change a member's model. Properties on the whole conversation must report that
   member's setting; the other members must keep theirs. Copilot's models must load
   without opening its member chat or leaving the conversation.
4. Repeat with Change Effort. Listen for "Effort for which agent?" Copilot must be
   absent. With one eligible member, only its provider dialog should open. With
   none, listen for "No agent in <conversation> has an effort setting."
5. Open a member through Members and try both commands there. They must affect that
   chat directly, without the agent question. Copilot offers model only.
6. During a Claude turn, change its model. Listen for confirmation of a live change
   only if Claude accepts it. If it refuses, the message must say the next turn and
   that the running turn carries on as it started. Effort and the other providers
   keep their existing behavior. Confirm the saved settings in Properties.
7. Let an automatic hand-off occur while the agent question is open. The entry
   chosen must still determine the chat changed. Test a member removed during the
   question and an unavailable provider; no different chat may be changed.
8. After each dialog, type into the reply box and verify the text arrives there.

## Pictures

Capture `agent-members-own`, `agent-model` and `agent-effort` with the visual probe
in light-100 and hc-aquatic-100. Run the comparison and review each changed picture
using `tools/ui_review_prompt.md`. Record the result without accepting pictures
that have not been reviewed.

These VM checks and picture reviews were not performed in the implementation
session: `vmtest` was unavailable. Cross-platform hidden-window tests and the Orca
Members keyboard steps run in pull-request CI.
