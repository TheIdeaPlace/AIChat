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
8. In a member's own chat, open Members and choose the entry marked "(you're here)".
   Listen for "You're already in <member>'s own chat." The chat must not reload:
   the messages list keeps the row it was on.
9. With a member's own chat loaded, go to the session list (Ctrl+1), move to
   another row and open Members. It must offer the whole conversation first, as
   in step 5, not "Load an agent conversation first."
10. Use Find in All Sessions for text in a member's chat and open the result.
    Listen for the location sentence before "Loaded <title>."

## Model and effort

1. From the whole conversation's session-list row, messages list and reply box in
   turn, choose Chat, Chat Settings, Change Model. Listen for "Change Model:
   <conversation>" and "Model for which agent?" Each entry must identify the member,
   chat title and current setting, in the app's usual words: "the default model",
   "Codex's default", "Copilot's own", and an effort by name ("extra high"). Only a
   chat that's gone, or a Copilot chat Copilot hasn't reported on, says "not known".
2. Check that two members of the same provider are distinguishable. Choose each
   member and cancel its provider dialog. Cancel the agent question too. After each
   cancellation, verify the original control; from the reply box, prove it receives
   typing. No setting should change on cancellation.
3. Change a member's model. Properties on the whole conversation must report that
   member's setting; the other members must keep theirs. Copilot's models must load
   without opening its member chat or leaving the conversation; listen for "Getting
   Copilot's models." while it waits. Choosing a Codex or Copilot member must open
   its list, never "ready, but you've moved on".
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
in light-100 and hc-aquatic-100. Capture `main-agents` and `agent-hand-off` too: the
probe's agent conversation now has two chats of its own ("Uploader build" and
"Uploader review") in place of "Visual probe", so "Visual probe" stays in the
session list and the hand-off's target reads "Claude 1, Uploader build". Their
baselines and `testing/visual/descriptions.md` need that change accepted. Run the comparison and review each changed picture
using `tools/ui_review_prompt.md`. Record the result without accepting pictures
that have not been reviewed.

Run on 2026-12-17 in the Windows test VM, on the probe's two-Claude conversation.
With NVDA, Location and going back steps 1 to 6, 8 and 9 passed (9 with the
conversation's own row highlighted, where Members lists the conversation's
members), and so did Model and effort steps 1, 2, 4 and 5. Every typed phrase
arrived in the reply box. The same keys and typing passed under JAWS; its speech
couldn't be read in that VM. Not run by hand: Location steps 7 and 10, and Model
and effort steps 3, 6 and 7 (Codex and Copilot members, a running turn, a
hand-off, a removed chat), which the hidden-window tests cover. The pictures were
reviewed and accepted.
