"""Temporary (removed before the pull request is final): what wxPython says of
a menu item once its menu is destroyed, which is what
test_message_menu_binds_on_the_menu_and_opens_at_the_message asked."""
import wx
import wx.siplib as sip

app = wx.App(False)
print("wx", wx.version())
menu = wx.Menu()
item = menu.Append(wx.ID_ANY, "Read &Full Message\tEnter")
found = menu.FindItemByPosition(0)
item_id = item.GetId()
print("FindItemByPosition gives the wrapper Append gave:", found is item, "id", item_id)
menu.Destroy()
for name, it in (("appended", item), ("found", found)):
    print(name, "sip.isdeleted after Destroy:", sip.isdeleted(it))
    try:
        print(name, "GetId after Destroy:", it.GetId(), "expected", item_id)
    except RuntimeError as error:
        print(name, "GetId after Destroy raised RuntimeError:", error)
