"""The candidate backings, by the name ``--backing`` takes."""
from .dataview import DataViewBacking
from .listbox import ListBoxBacking, ListBoxRowsBacking
from .listctrl import ListCtrlBacking, VirtualListCtrlBacking

BACKINGS = {cls.name: cls for cls in (ListBoxBacking, ListBoxRowsBacking, ListCtrlBacking,
                                      VirtualListCtrlBacking, DataViewBacking)}
