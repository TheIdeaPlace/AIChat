# The Chat Place's sounds: the rules and the set

The first set of sounds (#250, 0.5 previews) took ten of its fifteen sounds from QuickMail and gave
them different meanings. Filed (QuickMail: a message was archived) meant a conversation was
compacted. Matched (a mail rule matched) meant a message from another session. Reminder (a calendar
reminder) meant a usage warning. Disconnected (the connection was lost) meant service trouble.
Sent, Queued, Error, Arrived, Attention and Failed came across too. Steering had no sound of its own,
and Ask Aside borrowed Reply finished and Message not sent. A sound that means one thing in one app
and another thing in the next is worse than no sound. These rules replace that set.

## The rules

1. **One sound, one meaning.** Every event has a sound of its own, made for it. No two events share a
   sound, and no sound is borrowed from another app. QuickMail keeps its sounds; The Chat Place has
   its own. If two apps ever share a sound, it's because the event means exactly the same thing in
   both, and Kelly has agreed to it.
2. **Families share a pattern, so a new sound is half-learned.** What a sound is about decides its
   shape:

   | Family | Pattern | Level |
   | --- | --- | --- |
   | Work going on | One very short high tick, or one low hum | Soft, under speech |
   | Your message | Starts on D5 and leaps an octave: the leap is the message going. An answer to a chat that needed you then comes to rest on that call's note | Normal |
   | Answers | Notes rising to an open fifth | Normal; another chat's softer and lower |
   | Needs you | The same note fast, three times, then a leap up | Loudest; goes first |
   | Something went wrong | Falling, or bending down a half step, or wavering | Normal |
   | Housekeeping | A chord settling down into one note: something rewritten and put away, with nothing for you to do | Normal; a file written softer |
   | Another session | A knock: one note twice, then a lower note answering | Normal |
   | Where you are in a list | From edge's A4: that note alone where the list ends, up and resting high at a topic's top, down and resting low at its bottom. Going into another topic opens one low note into a chord | Soft, and over within a quarter of a second |

3. **Rising means something started or arrived for you. Falling means something didn't work,**
   **or that you took something back** (Stop, Withdraw), and those two are quick and quiet. A
   repeated note means waiting, or wanting you. A sound that only says where you are does neither:
   it may start downward, but it ends stepping up.
4. **Related events sound related.** Steering is the send sound with a step on the way up. A queued
   message going out is the queued sound leaping into a send, and one you delete is the same held
   note dropping an octave instead. Ask Aside's failure starts like its answer and then bends
   down. Another chat's reply is the reply an octave lower. Your answer to a chat that needed you
   is the send's leap, then a step down to A5, the note Needs you calls on. A file written is the
   compacted settle made smaller: two notes instead of three, a fourth instead of an octave. An
   agent's reply handed on to the next agent starts as the reply does and then leaps on as the
   send does: an answer that arrives and goes straight out again. The top and bottom of a topic
   start on the note that means the end of a list and rest a fifth either side of it.
5. **Short.** Work-going-on sounds are under a tenth of a second plus a short ring. Nothing is longer
   than a second.
6. **A tone doesn't change the meaning.** Glass, Soft bell and Wood play the same notes in a
   different timbre, so a sound means the same thing in any of them.
7. **A new event needs a new sound, made by these rules, and a line in this file.** Never point a new
   event at an existing sound.
8. **No sound may be mistaken for another.** app-kit's `python/tests/test_sound_design.py` compares
   every sound's notes with every other's: strictly against every other app's set, and normally
   within this one. Only pairs this file says are related (the two replies) may be alike. It
   caught the first redesign's Tick sounding like QuickMail's Matched, Fall like QuickMail's
   Failed, and six more, before anyone had to hear them. Shapes aren't everything: File changed
   was once two soft high ticks (A6 then C7), a different shape from Tool ran's, and passed, but
   heard in passing the two were the same blip, and Kelly couldn't tell them apart. So the test
   also fails any two sounds in an app that are both very short (0.2 seconds or less, ring
   included), both soft (half the normal level or less) and start within 7 semitones of each other.

## The events and their sounds

Notes are named with their octave (C5 is the C above middle C). Times are in seconds after the
sound starts.

### Work going on

| Event | When | Sound (`thechatplace/<tone>/…`) |
| --- | --- | --- |
| Tool ran | A tool starts in a chat: a command, a search, an MCP tool | `tool`: C7 and G7 a hair apart: one very soft, very short tick |
| Still working | 20 quiet seconds of a turn in the loaded chat | `working`: one low hum, C3. The softest |

### Your message

| Event | When | Sound |
| --- | --- | --- |
| Message sent | Your message starts a turn, or goes to a chat waiting only on background work | `send`: D5 leaping to D6, quick |
| Message queued | Your message waits for the turn to finish | `queue`: D5 three times, each softer: held |
| Message steered | Your message goes into the running turn without stopping it | `steer`: D5, E5, then D6: the send with a step on the way |
| Steer taken | Claude has your steered message, at its next step. (Codex accepts one as it's sent, so there only Message steered plays.) | `steertaken`: A5, B5, C-sharp 6, D6, a soft quick climb to the note the steer ended on |
| Queued message sent | A message that was waiting goes, on its own, when the turn ends | `queuesent`: D5 twice, then D6: the held note leaping into a send |
| Queued message removed | You remove a queued message (Delete, or its menu's Remove Queued Message) | `queuedelete`: D5 twice, then D4, quiet: the held note dropping instead of leaping. Added after Kelly found it missing |
| You stopped a turn | Stop, from you | `stop`: C4 dropping to F3, quick and damped |
| Answer sent | You send an answer to what a chat was waiting on you for: a question, a permission (Allow, Allow for This Chat or Refuse), a plan, a connected tool's form; Claude, Codex or Copilot. Not when you leave it for later, or it couldn't be sent | `answer`: D5 leaping to D6, then A5: the send's leap coming to rest on the note Needs you calls on. Plays whichever chat it was for, as the answer to your key press. Added at Kelly's request |

### Answers

| Event | When | Sound |
| --- | --- | --- |
| Reply finished | A turn in the loaded chat finishes with a reply | `reply`: G4, D5, G5, rising open fifths |
| Another chat finished | The same, in a chat that isn't loaded | `otherreply`: G3, D4, G4: the same shape, an octave lower and softer |
| Agent reply handed on | In an agent conversation, one agent's reply goes to the next agent by itself (automatic hand-offs), so the conversation goes on without you. Played instead of the member's reply sound and of the send to the next agent | `handon`: G4, D5, then D6 at 0.14: the reply's first two notes, then the send's octave leap instead of coming to rest; 0.40, a little softer than the reply |
| Ask Aside answered | Your aside question has its answer | `aside`: E5, A4, E5, quiet: down and back |

### Needs you

| Event | When | Sound |
| --- | --- | --- |
| Needs you | A permission, a question, a form or a plan waits for you | `needsyou`: A5 three times, fast, then E6 |

### Something went wrong

| Event | When | Sound |
| --- | --- | --- |
| Turn failed | A turn ends in an error | `turnfailed`: D5, A4, F4, D4: four notes falling, minor |
| Message not sent | A message comes back to you unsent | `notsent`: E4, E-flat 4, then down to B3 |
| Ask Aside not answered | Your aside question couldn't be answered | `asidefailed`: E5, A4, then G-sharp 4: the aside, bending down instead of coming back |
| Service trouble | The AI is retrying, moved to another model, or a turn ended without you stopping it | `trouble`: D4 and C-sharp 4 wavering, four quick notes |
| Usage or context warning | Close to a usage limit, or the context is filling up | `warning`: E6, C6, E6: high, alternating |

### Housekeeping and other sessions

| Event | When | Sound |
| --- | --- | --- |
| Conversation compacted | The conversation was compacted | `compacted`: C5, E5 and G5 together, settling into C4 |
| File changed | A file change has been made, once it has worked | `write`: A5 and C-sharp 6 together, settling a fourth onto E5; soft (0.30) and short (0.29 seconds) |
| Message from another session | Another session sent this chat a message | `peer`: B5 twice like a knock, then E5 answering |
| Prompt suggested | Claude's suggested next prompt was put in your message box (#474); the only sign of it, as nothing is said | `suggested`, Taps: two light high taps, F-sharp 6, with A5 between, "ding-ding"; 0.42, and 0.48 seconds. High and quick, so it stands apart from the replies' rising fifths it follows. It was called Message suggested, with a soft D5, A5, F-sharp 5 (a two-note rise was QuickMail's sent and moved): Kelly found that too easy to miss, and River's reading of the name sounded like "message adjusted". He chose this one from three candidates (a rising sparkle, these taps, a four-note turn) heard in all three packs (2026-11-24). |

File changed was in "work going on" as `edit`, two soft high ticks, A6 then C7. Kelly couldn't tell
it from Tool ran's tick without listening for it, and it shared Tool ran's setting, though a tool
can tick dozens of times a turn and a file changes far less often. It isn't work going on: it's a
result, something written and put away, so it joined Housekeeping beside a compacted conversation
(which is the conversation rewritten) and took that family's settling chord, smaller and softer.
It's in the middle register, more than an octave below the tick, three times its length and
nearly twice its level. Like every sound but Tool ran, it follows "Other sounds play for".

### Where you are in a list

| Event | When | Sound |
| --- | --- | --- |
| Reached the end of a list | Up or Home at the top of the session or messages list, Down or End at the bottom: nothing moves (#714) | `edge`: one soft, short A4; 0.30, and 0.15 seconds, so it's over before the next key. QuickMail's own sound and event, note for note, the one sound the two apps share: it's the same event in both, and Kelly chose to share it (2026-11-24). app-kit's design tests name the pair as their one exception. Once per press, not on a held key's repeats; it plays at once or not at all, never late behind another sound |
| Moved into another topic | You arrow into a different topic from the one you were in, and land on its title | `topicnew`, Open: D4, then D5, F-sharp 5 and A5 together at 0.06; 0.30, and 0.24 seconds. A conversation compacted is a chord closing into one note; this is one note opening into a chord. The only sound in the family that isn't one note at a time, as it's the one that says something is different, not only where you are |
| Top of a topic | You arrow up onto the title of the topic you're in | `topictop`, Ceiling: A4, F-sharp 5 at 0.04, E5 at 0.08; 0.30, and 0.23 seconds. Up from edge's note, resting a fifth above it |
| Bottom of a topic | You land on a topic's last message | `topicbottom`, Floor: A4, B3 at 0.04, D4 at 0.08; 0.36, and 0.23 seconds. Down from edge's note, then a step up to rest a fifth below it. Its peak is a little higher than its pair's because a low note sounds quieter at the same level |

Kelly asked for these when a chat could hold several topics, each starting with a title row in the
messages list. They're heard often, while arrowing, as the screen reader starts the row, so
they're as soft as Reached the end of a list and about as short.

**One family.** Edge, the end of a list, is one A4. The top and bottom of a topic both start on it
and go opposite ways, so the two are a pair, and which one it was is in both the direction and
where it comes to rest, more than an octave apart. Bottom of a topic rests on D4, and
Moved into another topic starts there: arrowing down out of one topic into the next, the second
sound carries on from the first.

**Why the bottom isn't a fall.** Falling means something didn't work, or you took something back,
and reaching a topic's last message is neither. Every sound that means one of those ends on its
lowest note: Turn failed, Message not sent, Ask Aside not answered, You stopped a turn, Queued
message removed. Bottom of a topic touches its lowest note in passing and ends by stepping up
from it: you've landed, nothing is lost. A plain drop from A4 to D4 would have been the same
fall of a fifth as You stopped a turn's. app-kit's design tests check both halves of this.

**What they were changed to avoid.**

- Moved into another topic doesn't rise in single notes. A quick climb is Steered message taken's,
  and QuickMail's address suggestions'; a rise of a fifth and then a fourth is Reply finished's.
- Top of a topic went through G5 at first. That made it the leap and settle of Answer sent, a
  little lower, so it goes through F-sharp 5.
- Bottom of a topic went through C4 at first. Two low notes a step apart, ringing together,
  flutter, and a flutter around D4 is Service trouble's sound, so it goes through B3.
- Two-note steps up or down of a second to a fifth are QuickMail's sent, moved, filed and
  removed.

Like Reached the end of a list, they answer your key press: they play at once or not at all, never
late behind another sound.

**Schemes without them.** A scheme of your own made before these events plays nothing for them, as
for any event it doesn't have. Nothing played at these moments before, so nobody hears less than
they did, and they need no stand-in as Agent reply handed on does. Essentials, the gallery's scheme
of only the sounds you'd otherwise miss, doesn't take them, for the reason it doesn't take Reached
the end of a list: each answers a key you just pressed, and the row you land on is read to you.

### Agent conversations (#248)

Kelly asked whether conversations with several agents need events of their own. Each member is a
chat of its own, so everything that happens inside a member's turn already had its sound: Tool
ran, File changed, Still working (for any member while the conversation is loaded), Needs you,
Answer sent, Turn failed (a member failing, whether the relay stops or, after "@all", the others
carry on), Service trouble, You stopped a turn (Ctrl+Period stops every member), Message not sent
(a message to a member that couldn't go), Compacted and the usage warning. Your own message to
the conversation, and a reply you hand on with Ctrl+Shift+E, are Message sent.

One moment had no sound that meant it: a reply that goes from one agent to the next by itself.
It played Reply finished, which means "your turn", and then Message sent for the conversation's
send, though you'd sent nothing. In an automatic conversation that says only when it stops, the
two were the only sign of a hand-off, and they said the wrong thing. So it got its own event,
Agent reply handed on, which plays instead of both. Reply finished (or Another chat finished)
keeps one meaning in a conversation too: it has stopped and waits for you. That covers each
reply when you approve every hand-off, the relay finishing (DONE, repeating replies, agents only
thanking each other), the turn limit, a pause for something refused or unanswered, a hand-off
that couldn't go, and each reply to a message you sent to "@all".

Those stops have no sounds of their own: each waits for you in the same way, and what stopped it
is said. A reply waiting for your hand-off isn't Needs you either: nothing is blocked, and in
Approve each mode it's every turn, so a loud urgent sound would wear thin.

A member turn that ends with more of the conversation's text queued for it has no reply sound:
nobody waits on that reply, and nothing is said. What follows differs by provider. A Claude
member's chat sends the queued text as a new turn, which plays Message sent. Codex and Copilot
take it into their own queue, which plays nothing. If the text queued is only your own, typed
in the member chat itself, the reply sounds as usual.

**Never quieter than before.** A scheme with no sound for Agent reply handed on hears a hand-off
as it did before the event existed: the reply's sound, then Message sent for the send to the
next agent. That covers a scheme of your own made before it (it has no entry for the event, and
a scheme of your own plays nothing for an event it doesn't keep), one where you chose None, and
Essentials. Choosing None counts the same as having no entry, on purpose: once the dialog
saves a scheme of your own, a missing event is written as None, so the two can't be told
apart, and silencing hand-offs for everyone whose old scheme was saved again would make them
quieter than before, which nobody chose. To hear nothing at a hand-off, give Reply finished
and Message sent None too.

Essentials, the gallery's scheme of only the sounds you'd otherwise miss, doesn't take Agent
reply handed on: it's news of progress, and when the conversation needs you it plays Reply
finished, Needs you or Turn failed, which Essentials has. By the rule above, an automatic
hand-off in Essentials plays its Reply finished (or Another chat finished), as before.

## How they're made

`sounds/generate.py` in TheIdeaPlace/app-kit builds every sound from these notes, in each tone, with
no recordings and no licences. The Chat Place's set is in `sounds/thechatplace/<tone>/`, apart from
QuickMail's. app-kit's `sounds/apps.json` lists each event with its sound, and The Chat Place copies
the files into `thechatplace/assets/sounds/`. `sounds/measure.py` checks every file's format, length,
level and that it starts and ends without a click, and `python/tests/test_sound_design.py` that
no sound could be mistaken for another (rule 8). Whether each one suits its event is for Kelly to
hear.
