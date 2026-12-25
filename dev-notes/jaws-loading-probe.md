# What makes JAWS read Connected Tools' first tool three times

A small test for the test VM, with JAWS only. It finds a cause; it doesn't check a build. It changes
no code, and merges, releases and posts nothing. This file and the program are on this branch only.

The first tool was read three times in bld03 and in bld04, in the same words, and "Reading this
chat's connected tools..." was never said. Two causes worked out from the code were wrong or not
enough, so this changes one thing at a time.

## Running it

From source, on Windows with Python 3.12 and `pip install -r requirements.txt`:

    python tools/jaws_list_probe.py probe.log

It opens a window with twelve buttons. Nothing outside is touched: the tools are made up.

For each button, three tries: Tab to it, press Enter, wait until the speech has stopped (about 5
seconds, 10 for button 11), then press Escape. Real keys. Write down the exact words JAWS says from
Enter until Escape, with times to the millisecond if the speech log has them, and keep both logs.

`probe.log` has the clock time of everything JAWS asks the list ("asked"), everything Windows
reports ("event"), and what the app would have said itself ("THE APP SAYS"; the program says nothing
aloud).

## What to report

For each button, how many times the first tool is read, and the exact words:

1. As it is, slow (4 seconds)
2. As it is, quick (0.3 seconds)
3. No scrolling sideways
4. The second row is the one you land on
5. The buttons and the Details box don't change as the rows come
6. Windows' own answer about who has the focus while the list is empty
7. None of the app's own answers to screen readers
8. The focus waits on Close and comes after the rows, slow
9. The same, quick
10. A row that says "Reading this chat's connected tools..." until the tools come
11. One step at a time, two seconds apart: the rows go in, the first is selected, the list stops
    loading, the buttons and the Details box change. Which step is each reading after?
12. A plain Windows list box with none of the app's code

And from `probe.log`, for one try each of 1, 7, 11 and 12: the lines from "ROWS READY" to two seconds
after "ROWS DONE", and for 1 also the lines from "OPEN" to "THE APP SAYS" or, without that, to one
second after "OPEN".

Results in `testing\tcp\0.6.9\probe`, with the JAWS version, starting with the twelve counts.
