_needs_reload = "bpy" in locals()

import bpy
from . import (
    dev,
    panel_fx,
    panel_media,
    panel_nla,
    panel_playback,
)

if _needs_reload:
    import importlib

    dev = importlib.reload(dev)
    panel_fx = importlib.reload(panel_fx)
    panel_media = importlib.reload(panel_media)
    panel_nla = importlib.reload(panel_nla)
    panel_playback = importlib.reload(panel_playback)

_all_classes = [
    dev.NODE_TREE_PT_custom_props,
    panel_fx.NewFxMenu,
    panel_fx.NewFxByCategorySubMenu,
    panel_fx.NewFxByNameSubMenu,
    panel_fx.NewFxCategorySubMenuBase,
    panel_fx.TFX_PT_panel_fx_chain,
    panel_media.TFX_PT_panel_media_selection,
    panel_media.TFX_PT_panel_media_properties,
    panel_nla.TFX_PT_panel_strip_properties,
    panel_nla.TFX_PT_panel_editor_settings,
    panel_playback.TFX_PT_panel_playback_control,
]


def register_classes():
    for cls in _all_classes:
        bpy.utils.register_class(cls)
    panel_fx.register_category_submenus()
    bpy.types.NLA_HT_header.prepend(panel_nla.draw_nla_header)

def unregister_classes():
    bpy.types.NLA_HT_header.remove(panel_nla.draw_nla_header)
    panel_fx.unregister_category_submenus()
    for cls in reversed(_all_classes):
        bpy.utils.unregister_class(cls)
