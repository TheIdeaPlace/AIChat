"""Throwaway: only #729's steps, with NVDA."""
import sys
import jaws_trial
import nvda_speech as speech
every = speech.steps
speech.steps = lambda: jaws_trial.pick(every())
sys.exit(speech.main())
