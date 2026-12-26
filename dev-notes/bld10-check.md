# Checking test build bld10 (0.6.9) in the test VM

One build with all of 0.6.9 in it, and one check of all of it. The check changes no code, and merges,
releases and posts nothing.

The build is unsigned: `thechatplace-windows-0.6.9-bld10-unsigned` on
https://github.com/TheIdeaPlace/AIChat/actions/runs/51954343668
Help, About should say 0.6.9, build bld10, commit 084d050e on build/069-bld10.

It is bld09 with: Favorites (#312), topics that are named first, sent to, and deleted, Escape as No on
every Yes or No question (#774), a renamed session that stays under a find (#1004), the Linux speech fix
(#418, #895), and what bld09's check found:
- A save in a folder that can't be written to hung the window. It fails now, and says so.
- A failed save read out an error number and two file paths. It says why in the system's words.
- Send and Save as Prompt's box was named by its instruction too. It is "Prompt name:".

First run three steps on 0.6.8, which has known faults: the gallery with NVDA, Ctrl+Shift+U in Express, and
the Codex permission list's name. If the check doesn't hear those, its silence on bld10 means nothing.
Express has to be on: View, Express.

Known, not faults of the build: JAWS reads a row twice after Ctrl+Period in Express, as a plain Windows list
does. JAWS says only the name of Allow for This Chat. In Rename Session JAWS says the label twice when the
session's name is over about 100 letters. JAWS says Express's count twice as the app starts (compare with a
plain list if there's time).

## The check: all of 0.6.9 once, in one build
Real keys in the test VM, raw speech kept. JAWS and NVDA both, unless it says one. "Once" means the row is heard exactly once, and is the row you're on: prove it by copying it.
How many tries: 5 for each step, 15 to 25 where an earlier build failed now and then (marked). Report counts, never "passes". A run with no speech is invalid. Anything odd is compared with a plain Windows control before it's called a fault.

### A. Moving and reading (what the release is for)
1. Session list, Express and messages: arrive by Tab, by Ctrl+1, 2 and 4, and after each of a menu, a dialog, a sort and a column change. The row once.
2. Chats of 6 and of 8,000 messages: "Loading messages…", then your row once. (15, JAWS)
3. Send, and the chat says working, not idle. Delete and Shift+Delete in Express: the next chat, never the deleted one.
4. Connected Tools, first opening after a start, in a Codex chat. (NVDA 15, event log on. bld06: twice in 1 of 45)
5. Sound Scheme Gallery. (NVDA 25. bld06: twice in 12 of 25)
6. Export Chats, Restore from Backup, Filter Sessions, Columns, Change Permission Mode, Go to Topic: the row once as it opens. (15 for choice lists that open on a later row)

### B. Names
7. Reply box, the Remote Control check box, Allow for This Chat (JAWS says only the name: known), Permission mode. Send and Save as Prompt (Ctrl+Shift+Enter): "Prompt name", once, its suggested name selected.
8. F2 on each kind of session: named once, old name selected, new row once. Clearing a desktop session's name. (JAWS 15 of each kind)
9. F2 with a find on, to a name that doesn't match: you stay on it, and it goes when you leave the list.

### C. Express commands
10. Ctrl+Shift+U, Ctrl+Shift+T, Ctrl+Period, Ctrl+Shift+A, Ctrl+L and Ctrl+Shift+B on Claude, Codex and Copilot chats, without opening them: each names the chat you're on. Find in Messages says to open it first.

### D. Topics
The Topics task's own steps are under Topics below, and are the ones to run. 11 to 11d here say what they must cover.
11. Ctrl+Shift+M: the name box, its suggested name selected, typing replaces it. Escape: no new row, nothing sent, and the next message goes to the topic you were in. Prove it by where the message lands. Also Escape after typing a name, Alt+F4, and a blank name.
11a. A named topic with nothing sent yet: not in the list. Close the app then: nothing left behind. Send: its row and the message, once.
11b. Ctrl+Shift+U and the status bar's context part, in topic 1, in topic 2, and after going back to topic 1: the figures and the name are that topic's. The stand-in gives each topic different figures, so a mix-up shows.
11c. Send to an earlier topic from its row and from the picker if there is one: said which topic before you send, the message lands in that one, and Claude gets that topic's history and no other. Read what was sent, not only what was said. Then Tab back, and another message: it goes where the app says it will.
11d. Delete a topic: the first, a middle one, the last, the one you're in, the only one. It asks first and names it. The row you land on is read once. The other topics' messages are untouched, compared as files. Restart: still gone. One with a reply still coming in, and one with a queued message: refused, or stopped cleanly.
12. F8 and Shift+F8, Go to, Rename and Export; a chat with one topic and with five. Restart the app: topics still there.

### E. Favorites
The Favorites task's own steps, with more detail, are under Favorites below: run those 15 too.
13. Ctrl+D on a message, on a chat in the session list and in Express, and in the reply box. On and off. What's said, and that your row isn't read again.
14. Ctrl+B: the first favorite once; Enter goes to the message, in the chat you're in, in another chat, in a hidden chat and in a long chat. Ctrl+C, Copy Code Block with one block and two, Delete, the menu, and Escape back to where you were.
15. Delete a chat with favorites: the question says how many stay, and they do. Back up, restore, still there.
16. Filter to favorites only, then take away the one you're on.

### F. Where the new parts meet (nothing before bld10 could test these)
17. A favorite message in an earlier topic: Ctrl+B, Enter lands on it, and the topic you're sending to doesn't change.
18. F2 on a favorite chat; its favorites show the new name in Ctrl+B.
19. Delete a topic that holds favorite messages: they're kept, and the question says so, as for a chat. Ctrl+D on a topic's own row, on a queued message, and while a reply is coming in.
20. Favorites filter and a find on together, then F2.
21. Every new key once from every part of the window, and with a menu open: Ctrl+B, Ctrl+D, Ctrl+Shift+M, F8, Shift+F8.

### G. The rest of the notes
22. Continue on Subscription, the cache line, Hand-offs in one dialog, Session List Columns with Express open, long choices and questions, From GitHub with an organization.
23. A Yes or No question, once, with JAWS and NVDA: the title, the question and the button heard once; Escape, Y, N, Enter. One question is enough, as they're all the same dialog. The warning sound on Delete Session Permanently.
24. The guide and Keyboard Shortcuts say the same keys as the app.

25. The data folder can't be written to (deny it with icacls, as bld09's check did): F2 and a new name. It says it couldn't save, the window still answers, and nothing is lost once the folder is unlocked. bld09 hung here, because Python on Windows kept trying new file names. The same with a chat's favorite (Ctrl+D) and a setting.

### H. Not on Windows
26. Orca: the whole key check on GitHub, with bld10's own code. A chosen speech-dispatcher voice beside Orca: a fault in it can only be partly shown, since GitHub's Linux machines have no sound; the test checks what's sent and what's cancelled.
27. Mac: the tests, and that the app starts from its .dmg. How VoiceOver sounds isn't tested by anything of ours. The owner's Mac is the only check, and the notes don't claim more.

## Favorites: the steps in detail

Real keys, JAWS and NVDA, raw speech kept. A spare copy of the app's data folder. Five tries each
unless it says otherwise. NVDA and Orca run 1, 3, 6, 7 and 9 on GitHub already.

### The four faults favorites02 had (JAWS 15 tries of 1 and 2)
1. In a chat's messages (not the session list), Ctrl+B, Enter on a favorite in another chat, not open.
   Right: the new chat's name, its messages list, the favorite once, and "Message 6 of 16" with none of
   the message's text. Nothing of the chat you came from. JAWS read the old chat's message in 14 of 23.
2. The same into the 8,000-message chat. The favorite is read, not the old chat's message (JAWS read
   the old one in 10 of 15). Write down how long the window doesn't answer: it was about 8 seconds
   with JAWS. With NVDA it's now about 1 second, and JAWS hasn't been timed.
   Once: Escape as it loads. The dialog closes, and the chat goes on loading and lands on the favorite.
3. Ctrl+B with no favorites: "No favorite messages yet. On a message in a chat, Ctrl+D adds it." once
   as it opens. Again after Delete on the last one, with "removed" said.
4. Filter Sessions (Ctrl+Shift+V), only Favorites, Express on, one favorite chat: Ctrl+D on it. After
   "removed from favorites", you hear that no chats match, and how to change the filter.

### With topics
5. A chat with two topics. Ctrl+D on a message in topic 1, F8 to topic 2, Ctrl+B, Enter: back on that
   message, read once. The same from another chat.
6. Ctrl+D on the row a topic starts with: "This is where a topic starts, not a message, so it can't be
   a favorite."
7. Ctrl+D on a message, then New Topic (Ctrl+Shift+M): on the message again, it still starts with
   "Favorite". Then, before sending anything in the new topic, go to another chat and use Ctrl+B and
   Enter: it opens the chat on the message.
8. Shift+F8 and F8 past favorites: each topic's row read once. Chat, Topics, Export Topic in topic 1:
   only topic 1 is in the file, and no "Favorite" in it.

### With renaming and Express
9. Ctrl+D on a message: "Message added to favorites." and nothing else, the message not read again.
   Down and Up: it starts with "Favorite", read once.
10. F2 on a favorite chat, a new name, Enter: the new row once, with "favorite" after the name. Again
    with Filter Sessions on only Favorites. Ctrl+B: the new name is in its messages' lines.
11. In Express, on a chat that isn't open: Ctrl+D, off it, back on it: "favorite" after its name. Then
    Ctrl+Shift+U and Ctrl+Shift+T there still name that chat.

### Once each, still right
12. Ctrl+B with three favorites: the dialog's name and first row once. Down, Tab to Message,
    Shift+Tab. Ctrl+C, and Alt+B on a message with two code blocks.
13. Ctrl+D on an older message while the chat is working: it isn't read when the reply ends.
14. A favorite whose chat has been deleted: Enter says the chat is gone, and Ctrl+C still copies it.
15. An 8,000-message chat opened from the session list, and one closed with Ctrl+4 and reopened.

## Topics: the steps in detail

Real keys, raw speech kept, both screen readers. "Once" means the row is heard once. Turn sounds on for part 6 only.

Set up a Claude chat called Support with one question and answer in it, "Where is the log kept?".

### 1. New Topic
1. In the messages, press Ctrl+Shift+M. Expect: New Topic, Topic name, Topic 2, selected.
2. Press Escape. Expect: the message you were on, once, and nothing about a topic. F8 says "This chat has only one topic." Send a message: it goes on in the same conversation (the command resumes the first session).
3. Ctrl+Shift+M, type Billing, Enter. Expect: the reply box, "Your message to new topic 2: Billing", then "Your next message starts topic 2. Earlier messages stay here for you and aren't sent to Claude." The message you came from is not read on the way.
4. Shift+Tab. Expect: no title rows. The list's description ends "your message goes to new topic 2". Tab: the same reply box.
5. Escape with the box empty. Expect: the session list, and "Topic 2 wasn't started."
6. Again with a name, type a message, open another chat, come back. Expect: the message is there and the box is still for topic 2. Close the app at this point in a separate try: the chat has one topic afterward.
7. Send it. Expect: two titles in the list, "Topic 1: Where is the log kept?" and "Topic 2: Billing". The command starts a new session.
8. Leave the name as offered. Expect: the title is "Topic 2:" and the first message, never "Topic 2: Topic 2". Also a blank name, and Alt+F4 in the dialog.
9. Make Claude Code fail to start (rename it), and send a new topic's first message. Expect: no new topic, the message back in the box, the box still for the new topic.

### 2. To an earlier topic
1. On topic 1's title, press Tab. Expect: "Your message to topic 1: Where is the log kept?", said before you type.
2. Send. Expect: Claude's command resumes the first session. Topic 1 is now last in the list, still called Topic 1, with your message at the end. Read what was sent: no words from topic 2.
3. Shift+Tab, Tab, and send again. Expect: still topic 1.
4. From a message (not a title) in topic 2, press Tab. Expect: still topic 1. From topic 2's title: topic 2.
5. The same from a title by Ctrl+3, F6, Alt+Y and a mouse click, and by Reply in This Topic from a message in the topic.
6. With a turn running in topic 1, aim at topic 2 and send. Expect: it says Claude is still working, and the message stays.
7. Delete topic 2's transcript file by hand, then Tab from its title. Expect: "Claude Code no longer has topic 2 ...", and the box stays for the other one.
8. Tab from a title with a name of 60 letters. Expect: the name cut at a word in the box's name, whole in the title.

### 3. Usage and Context
Give each topic different figures.
1. In the reply box, Ctrl+Shift+U. Expect the first line: "Support, topic 2, Billing: Context ..." with topic 2's figures. The second says how many topics there are and which one your next message goes to.
2. The same with the focus on a message in topic 1: topic 1's name and figures.
3. In a new topic with nothing sent: "nothing has been sent in this topic yet".
4. Properties: "Context of topic 2". Status bar: "Context 12% full, topic 2".

### 4. Delete Topic
With topics 1, 2 and 3.
1. Shift+Delete on topic 2's title. Expect: the question names topic 2, its messages and that they can't be brought back. Escape: nothing deleted, the title once.
2. Again, Yes. Expect: topic 3's title once, then "Deleted topic 2." Topics 1 and 3 keep their numbers. Their transcript files are byte for byte the same. Restart: still gone.
3. Delete the current topic. Expect: the question says where your next message goes, and it does.
4. Delete topic 1 last of all but one. Expect: no titles left, unless the one left has a name you gave it. The chat keeps its place, its groups and its favorite mark.
5. The only topic: it says so, and points to Delete Session Permanently.
6. One Claude is working in: refused. Another one meanwhile: deleted, and the turn goes on.
7. One with a favorite message: the question says the favorite stays. Ctrl+B lists it with "topic gone".

### 5. Moving
F8 and Shift+F8 land on titles, once. Go to Topic lands on the title you choose, and Tab from there is for that topic. The title's menu (Applications key): Reply in This Topic first.

### 6. Sounds
Tools, Sounds on, scheme Glass. Two topics, two messages each. Press Down from the first title to the end, then Up back.
1. Down: nothing; Bottom of a topic; Moved into another topic; nothing; Bottom of a topic; then the end of a list.
2. Up: nothing; Top of a topic; Bottom of a topic; nothing; Top of a topic; then the end of a list.
3. One sound at most for a key. None with F8, none with Shift or Ctrl held, none in a chat with one topic.
4. Holding Down never leaves sounds playing after you let go.
5. The same in Soft bell and Wood. Help, Sound Tutorial has the three by name. In River Voicing Glass they say "No sound" until its clips are made.
6. The row is still read in full with each sound, in JAWS and in NVDA.

Still to run before 0.6.9 ships, not part of this check: the real Claude with topics (tests/test_live_topics.py), a real
Codex chat, the installer, the update from inside the app, and the Mac and Linux files.
