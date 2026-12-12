"""One wx.App for every window test in the prototype's tests: a second one
made after the first was let go left wx with no app (CI, bld04)."""
import pytest


@pytest.fixture(scope="session")
def app():
    wx = pytest.importorskip("wx")
    application = wx.GetApp() or wx.App()
    yield application
