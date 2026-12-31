"""A stand-in for a screen reader that isn't Orca but answers its D-Bus
service (#1026), for test_orca.py. Prints "ready", then each text it's given,
as JSON. Through libgio by ctypes: CI's test jobs have no python3-gi."""
import ctypes
import json

NAME, PATH = "org.gnome.Orca.Service", "/org/gnome/Orca/Service"
XML = f"""<node><interface name="{NAME}"><method name="PresentMessage">
<arg direction="in" name="message" type="s"/><arg direction="out" name="return" type="b"/>
</method></interface></node>"""

vp, cp, i, u = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint
gio, glib = ctypes.CDLL("libgio-2.0.so.0"), ctypes.CDLL("libglib-2.0.so.0")
for library, name, result, arguments in (
        (gio, "g_bus_get_sync", vp, [i, vp, vp]),
        (gio, "g_dbus_node_info_new_for_xml", vp, [cp, vp]),
        (gio, "g_dbus_node_info_lookup_interface", vp, [vp, cp]),
        (gio, "g_dbus_connection_register_object", u, [vp, cp, vp, vp, vp, vp, vp]),
        (gio, "g_dbus_connection_call_sync", vp, [vp, cp, cp, cp, cp, vp, vp, i, i, vp, vp]),
        (gio, "g_dbus_method_invocation_return_value", None, [vp, vp]),
        (glib, "g_variant_new_string", vp, [cp]),
        (glib, "g_variant_new_uint32", vp, [ctypes.c_uint32]),
        (glib, "g_variant_new_boolean", vp, [i]),
        (glib, "g_variant_new_tuple", vp, [ctypes.POINTER(vp), ctypes.c_size_t]),
        (glib, "g_variant_get_child_value", vp, [vp, ctypes.c_size_t]),
        (glib, "g_variant_get_string", cp, [vp, vp]),
        (glib, "g_main_loop_new", vp, [vp, i]),
        (glib, "g_main_loop_run", None, [vp])):
    function = getattr(library, name)
    function.restype, function.argtypes = result, arguments


def pack(*values):
    return glib.g_variant_new_tuple((vp * len(values))(*values), len(values))


@ctypes.CFUNCTYPE(None, vp, cp, cp, cp, cp, vp, vp, vp)
def called(_bus, _sender, _path, _interface, _method, parameters, invocation, _data):
    text = glib.g_variant_get_string(glib.g_variant_get_child_value(parameters, 0), None)
    print(json.dumps(text.decode("utf-8")), flush=True)
    gio.g_dbus_method_invocation_return_value(invocation, pack(glib.g_variant_new_boolean(1)))


class VTable(ctypes.Structure):
    _fields_ = [("method_call", type(called)), ("get_property", vp), ("set_property", vp),
                ("padding", vp * 8)]


bus = gio.g_bus_get_sync(2, None, None)
info = gio.g_dbus_node_info_lookup_interface(gio.g_dbus_node_info_new_for_xml(XML.encode(), None),
                                             NAME.encode())
table = VTable(method_call=called)
assert gio.g_dbus_connection_register_object(bus, PATH.encode(), info, ctypes.byref(table),
                                             None, None, None)
assert gio.g_dbus_connection_call_sync(
    bus, b"org.freedesktop.DBus", b"/org/freedesktop/DBus", b"org.freedesktop.DBus",
    b"RequestName", pack(glib.g_variant_new_string(NAME.encode()), glib.g_variant_new_uint32(0)),
    None, 0, 5000, None, None)
print("ready", flush=True)
glib.g_main_loop_run(glib.g_main_loop_new(None, 0))
