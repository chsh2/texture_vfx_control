_needs_reload = "bpy" in locals()

import bpy
from . import (
    effects_chain,
    media_wrapper,
    playback_control,
    playback_control_modal,
    ui_misc,
)

if _needs_reload:
    import importlib

    effects_chain = importlib.reload(effects_chain)
    media_wrapper = importlib.reload(media_wrapper)
    playback_control = importlib.reload(playback_control)
    playback_control_modal = importlib.reload(playback_control_modal)
    ui_misc = importlib.reload(ui_misc)

_all_classes = [
    effects_chain.PushEffectOperator,
    effects_chain.PopEffectOperator,
    effects_chain.SwapEffectOperator,
    effects_chain.SetEffectLocationDriverOperator,
    effects_chain.SetEffectTemporalDriverOperator,
    effects_chain.SetTransitionPlaybackDriverOperator,
    effects_chain.CopyEffectsChain,
    effects_chain.PasteEffectsChain,
    effects_chain.SaveEffectsChain,
    effects_chain.LoadEffectsChain,
    media_wrapper.WrapMediaOperator,
    media_wrapper.ReplaceMediaOperator,
    media_wrapper.MakeSingleUserOperator,
    playback_control.AddPlaybackDriverOperator,
    playback_control.RemovePlaybackDriverOperator,
    playback_control.OpenGlobalManagerWorkspaceOperator,
    playback_control.RefreshDriversOperator,
    playback_control_modal.PlaybackManagerModalOperator,
    playback_control_modal.AppendMediaOperator,
    ui_misc.SetNodeActiveOperator,
]


def register_classes():
    for cls in _all_classes:
        bpy.utils.register_class(cls)


def unregister_classes():
    for cls in reversed(_all_classes):
        bpy.utils.unregister_class(cls)
