# Checking test build bld03 (0.6.9) in the test VM

0.6.9 is being built from draft pull requests 987 to 991. This check changes no code, and merges,
releases and posts nothing. This file is on the build's branch only.

The build is the unsigned Windows artifact, `thechatplace-windows-0.6.9-bld03-unsigned`, on
https://github.com/TheIdeaPlace/AIChat/actions/runs/51600764856

## 1. What JAWS says, then NVDA

Real keys, five tries of each step, compared with 0.6.8. Write down exactly what's said. The row
you're on should be read once each time.

- Applications key on a message, then Escape. The same on a chat in Express, ten tries: NVDA read
  the row twice there once in three passes on GitHub.
- Alt+V, Escape, Escape from the messages.
- Enter on a message, then Escape.
- Ctrl+4 into Express and back.
- In Express: change a column in View, Express Columns, then OK. Then Sort Express.
- In Express: Delete a chat. Shift+Delete, then No.
- Open a long chat and press Ctrl+2 at once.
- A chat above yours in Express goes or finishes: nothing is read.
- Go to a queued message as its turn ends: it isn't read again.
- Tools, Connected Tools: the first tool once, after "Reading this chat's connected tools..." if
  it's slow.
- Ctrl+3, and Tab from the messages: "Your message" once, not two names.
- Settings, Claude tab: the Remote Control check box's short name, then Tab to About Remote Control.
- Answer a permission request, then Tab to Allow for This Chat: its name, then what it would keep.

## 2. Pictures of the question dialog

The visual probe, light-100 and 150%, from branch `small-fixes-0.6.9`. A choice with a long
description should wrap with nothing cut off.

## Results

In `testing\tcp\0.6.9\bld03`, starting with a short summary: which steps read a row twice, the
exact words, and anything cut off in the pictures.
