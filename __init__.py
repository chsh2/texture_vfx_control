bl_info = {
    "name" : "Texture VFX Control",
    "author" : "https://github.com/chsh2/texture_vfx_control",
    "description" : "Playback and VFX management for media textures to provide a video-editor-like experience in the 3D space",
    "blender" : (4, 2, 0),
    "version" : (1, 2, 0),
    "warning" : "This addon is still in an early stage of development",
    "doc_url": "",
    "wiki_url": "",
    "tracker_url": "https://github.com/chsh2/texture_vfx_control/issues",
    "category" : "Node"
}

_needs_reload = "bpy" in locals()

import bpy
from . import (
    operators,
    interfaces,
)

if _needs_reload:
    import importlib
    operators = importlib.reload(operators)
    interfaces = importlib.reload(interfaces)

def register():
    bpy.types.Scene.tfx_editor_sync_frames_fx = bpy.props.BoolProperty(
        name='Effects',
        default=True,
        description='Synchronize keyframes of effects when video strips are moved'
    )
    bpy.types.Scene.tfx_editor_sync_obj_properties = bpy.props.BoolProperty(
        name='Object Properties',
        default=False,
        description='Synchronize keyframes of object properties when video strips are moved. Please avoid using this option if an object contains multiple video textures'
    )
    bpy.types.Scene.tfx_editor_sync_mat_properties = bpy.props.BoolProperty(
        name='Material Properties',
        default=False,
        description='Synchronize keyframes of material properties when video strips are moved. Please avoid using this option if a material contains multiple video textures'
    )
    bpy.types.Scene.tfx_editor_hide_option = bpy.props.EnumProperty(
        name='Visibility Options',
        items=[ ('ALPHA', 'Set Texture Opacity', 'Change the texture alpha value to 0 to make the video invisible'),
                ('RENDER', 'Disable in Renders', 'Globally disable the object in viewports and renders. Please avoid using this option if a material contains multiple video textures')],
        default='ALPHA',
        description='Determine how to hide a video outside its timeline range'
    )
    operators.register_classes()
    interfaces.register_classes()
    
def unregister():
    interfaces.unregister_classes()
    operators.unregister_classes()
