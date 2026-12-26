import bpy
from bpy_extras.io_utils import ImportHelper, ExportHelper
import json
from ..utils import asset_manager, node_utils, anim_utils

"""
Effects chain structure:
[Material] -> [Top (Interface Node Group)] -> [FX1 Node Group] -> [FX2 Node Group] -> ... -> [Root (Media Node Group)]
Top (depth==0) and Root (depth==-1) are not allowed to be popped/swapped.
"""

def set_next_depth(current_tree, next_tree):
    current_tree.nodes['TfxNext'].node_tree = next_tree
    i = 1
    while f'TfxNext.{i:03}' in current_tree.nodes:
        current_tree.nodes[f'TfxNext.{i:03}'].node_tree = next_tree
        i += 1

class PushEffectOperator(bpy.types.Operator):
    """Add a new effect to the media"""
    bl_idname = "tfx.push_effect"
    bl_label = "New Effect"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    
    fx_group_name: bpy.props.StringProperty(default='')
    param_group_name: bpy.props.StringProperty(default='')
    asset_file_name: bpy.props.StringProperty(default='')
    
    def execute(self, context):
        if not node_utils.is_active_node_tfx():
            return {'CANCELLED'}
        fx_node_group = asset_manager.create_node_group_instance(self.asset_file_name, self.fx_group_name)
        param_node_group = asset_manager.create_node_group_instance(self.asset_file_name, self.param_group_name)
        fx_node_group.nodes['TfxParam'].node_tree = param_node_group

        top_node = context.object.active_material.node_tree.nodes.active
        inner_node_tree = top_node.node_tree.nodes['TfxNext'].node_tree
        
        set_next_depth(top_node.node_tree, fx_node_group)
        set_next_depth(fx_node_group, inner_node_tree)

        if 'TfxRoot' in inner_node_tree.nodes:
            fx_node_group.nodes['TfxRoot'].node_tree = inner_node_tree.nodes['TfxRoot'].node_tree
        else:
            fx_node_group.nodes['TfxRoot'].node_tree = inner_node_tree
        
        node_utils.optimize_with_closure(fx_node_group)
        return {'FINISHED'}

class PopEffectOperator(bpy.types.Operator):
    """Remove an effect from the chain"""
    bl_idname = "tfx.pop_effect"
    bl_label = "Remove Effect"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    depth: bpy.props.IntProperty()

    def execute(self, context):
        if not node_utils.is_active_node_tfx():
            return {'CANCELLED'}
        active_node = context.object.active_material.node_tree.nodes.active
        
        # Other cases
        chain = node_utils.get_effect_chain_nodes()
        if self.depth >= len(chain) or self.depth <= 0:
            return {'CANCELLED'}
        set_next_depth(chain[self.depth-1][0], chain[self.depth][0].nodes["TfxNext"].node_tree)

        return {'FINISHED'}
    
class SwapEffectOperator(bpy.types.Operator):
    """Reorder two adjacent effects in the chain"""
    bl_idname = "tfx.swap_effect"
    bl_label = "Swap Effect"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    depth: bpy.props.IntProperty() # Swap effects at depth and depth+1

    def execute(self, context):
        if not node_utils.is_active_node_tfx():
            return {'CANCELLED'}
        active_node = context.object.active_material.node_tree.nodes.active

        chain = node_utils.get_effect_chain_nodes()
        if self.depth >= len(chain)-1 or self.depth <= 0:
            return {'CANCELLED'}

        # Step 1: depth->depth+1 ==> depth->depth+2
        set_next_depth(chain[self.depth][0], chain[self.depth+1][0].nodes["TfxNext"].node_tree)

        # Step 2: depth-1->depth ==> depth-1->depth+1
        if self.depth > 0:
            set_next_depth(chain[self.depth-1][0], chain[self.depth+1][0])
        else:
            outer_nodes = [node for node in context.object.active_material.node_tree.nodes if node.type == 'GROUP' and node.node_tree == active_node.node_tree]
            for outer_node in outer_nodes:
                outer_node.node_tree = chain[self.depth+1][0]

        # Step 3: depth+1->depth+2 ==> depth+1->depth
        set_next_depth(chain[self.depth+1][0], chain[self.depth][0])

        return {'FINISHED'}
    
class SetEffectLocationDriverOperator(bpy.types.Operator):
    """Select an object to use its global location as a reference for the effect"""
    bl_idname = "tfx.set_effect_location_driver"
    bl_label = "Set Effect Location Driver"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    
    obj_name: bpy.props.StringProperty(
        name='Object',
        description='Select an object to use its global location as a reference',
        default='',
        search=lambda self, context, edit_text: [obj.name for obj in context.scene.objects]
    )
    node_group_name: bpy.props.StringProperty()
    
    def draw(self, context):
        layout = self.layout
        layout.prop(self, "obj_name", icon='OBJECT_DATA')
    
    def invoke(self, context, event):
        self.obj_name = ''
        return context.window_manager.invoke_props_dialog(self)
    
    def execute(self, context):
        if self.node_group_name not in bpy.data.node_groups:
            return {'CANCELLED'}
        
        tree = bpy.data.node_groups[self.node_group_name]
        subject = None
        if self.obj_name in bpy.data.objects:
            subject = bpy.data.objects[self.obj_name]
        
        anim_utils.set_global_location_driver(tree, subject)
        
        return {'FINISHED'}
    
class SetEffectTemporalDriverOperator(bpy.types.Operator):
    """Set speed of an animated effect by driving it using the scene frame"""
    bl_idname = "tfx.set_effect_temporal_driver"
    bl_label = "Set Effect Temporal Driver"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    
    node_group_name: bpy.props.StringProperty()
    param_name: bpy.props.StringProperty()
    length: bpy.props.IntProperty(
        name='Length',
        description='Frame duration of the effect animation',
        default=10, soft_min=-128, soft_max=128
    )
    offset: bpy.props.IntProperty(
        name='Offset',
        description='Frame offset of the effect animation',
        default=0, soft_min=-128, soft_max=128
    )

    def draw(self, context):
        layout = self.layout
        hint_text = {
            'Random Seed': "Frames per Seed:",
            'Phase': "Frames per Cycle:",
        }.get(self.param_name, "Frames")
        row = layout.row()
        row.label(text=hint_text)
        row.prop(self, "length", text="")
        row = layout.row()
        row.label(text="Frame Offset:")
        row.prop(self, "offset", text="")
    
    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        if self.node_group_name not in bpy.data.node_groups:
            return {'CANCELLED'}
        from math import pi

        tree = bpy.data.node_groups[self.node_group_name]
        rate = 1.0
        if self.length == 0:
            self.length = 1
        if self.param_name == 'Random Seed':
            rate = 1.0 / self.length
        elif self.param_name.startswith("Phase"):
            rate = 2.0 * pi / self.length
        anim_utils.set_linear_temporal_driver(tree, self.param_name, rate, self.offset)
        
        return {'FINISHED'}

class SetTransitionPlaybackDriverOperator(bpy.types.Operator):
    """Bind a transition effect to the video playhead or an action strip"""
    bl_idname = "tfx.set_transition_playback_driver"
    bl_label = "Set Transition Playback Driver"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    
    node_group_name: bpy.props.StringProperty()
    transition_type: bpy.props.EnumProperty(
        items=[ ('In', '', ''),
                ('Out', '', '')],
        default='In',
    )
    length: bpy.props.IntProperty(
        name='Length',
        description='Frame duration of the transition effect',
        default=10, min=1, soft_max=128
    )
    
    def draw(self, context):
        layout = self.layout
        top_node = context.object.active_material.node_tree.nodes.active
        if top_node.node_tree.get("tfxPlaybackControl") == 1:
            layout.prop(self, "length")
    
    def invoke(self, context, event):
        top_node = context.object.active_material.node_tree.nodes.active
        if "tfxPlaybackControl" not in top_node.node_tree:
            self.report({'INFO'}, "The media does not have a playback controller.")
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self)
    
    def execute(self, context):
        param_tree = bpy.data.node_groups[self.node_group_name]
        top_node = context.object.active_material.node_tree.nodes.active
        image_node, media_node_tree = node_utils.get_active_image_node()
        suffix = media_node_tree.name[len("tfx_texture_"):]
        
        if top_node.node_tree.get("tfxPlaybackControl") == 1:
            datapath_duration = 'tfxFrameDuration'
            datapath_playhead = 'tfxPlayhead'
            subject = top_node.node_tree
            id_type = 'NODETREE'
            anim_utils.set_playhead_driver(
                param_tree, self.length, subject, id_type, datapath_playhead, datapath_duration, self.transition_type == 'Out'
            )
        elif top_node.node_tree.get("tfxPlaybackControl") == 2:
            for a in bpy.data.actions:
                if "tfxMediaNodeGroup" in a and a["tfxMediaNodeGroup"] == media_node_tree:
                    action = a
                    break
            else:
                return {'CANCELLED'}
            anim_utils.set_strip_transition_driver(param_tree, action, self.transition_type == 'Out')
                
        return {'FINISHED'}

def parse_driver(fc, expected_type):
    """Detect only drivers set by this add-on with best effort"""
    if not fc or not fc.driver:
        return None
    driver_json = {"type": expected_type}

    if expected_type == 'LOCATION':
        if fc.driver.type != 'AVERAGE' or len(fc.driver.variables) != 1:
            return None
        var = fc.driver.variables[0]
        driver_json["object_name"] = var.name
        return driver_json

    if expected_type == 'TEMPORAL':
        if fc.driver.type != 'SCRIPTED' or len(fc.driver.variables) < 1:
            return None
        var = fc.driver.variables[0]
        if var.type != 'SINGLE_PROP' or len(var.targets) < 1:
            return None
        target = var.targets[0]
        if target.id_type != 'SCENE' or target.data_path != 'frame_current':
            return None
        expr = fc.driver.expression
        i = expr.find("*(t-")
        if i < 0 or not expr.endswith(")"):
            return None
        try:
            driver_json["rate"] = float(expr[:i])
            driver_json["offset"] = round(float(expr[i+4:-1]))
            return driver_json
        except ValueError:
            return None
    
    if expected_type == 'TRANSITION':
        if fc.driver.type != 'SCRIPTED' or len(fc.driver.variables) < 1:
            return None
        expr = fc.driver.expression
        i = expr.find("*d/")
        j = expr.find(",", i)
        if i >= 0 and j >= 0:
            try:
                driver_json["length"] = round(float(expr[i+3:j]))
            except ValueError:
                driver_json["length"] = 1
        return driver_json

def generate_json_config():
    json_output = {"effects": [], "frame_current": bpy.context.scene.frame_current}
    chain = node_utils.get_effect_chain_nodes()
    for i,tree_info in enumerate(chain):
        if i == 0:
            continue
        if "TfxParam" not in tree_info[0].nodes:
            continue
        effect_json = {"name": tree_info[1], "parameters": {}, "node_attributes": []}

        param_tree = tree_info[0].nodes["TfxParam"].node_tree
        params = param_tree.nodes["Group Output"].inputs
        for j,param in enumerate(params):
            if not param.name:
                continue
            effect_json["parameters"][param.name] = {
                "type": param.type, 
                "value": tuple(param.default_value) if param.type in {'VECTOR', 'RGBA'} else param.default_value
            }
            # Encode keyframes
            if param_tree.animation_data and param_tree.animation_data.action:
                fcurves = anim_utils.get_action_fcurves(param_tree.animation_data.action)
                fcurves = [fc for fc in fcurves if fc.data_path == f'nodes["Group Output"].inputs[{j}].default_value' and len(fc.keyframe_points) > 0]
                if len(fcurves) > 0:
                    fcurves.sort(key=lambda fc: fc.array_index)
                    frames_json = []
                    for fc in fcurves:
                        frame_json = [ 
                            {
                                "frame": p.co[0], "value": p.co[1],
                                "interpolation": p.interpolation, "easing": p.easing,
                                "handle_left": tuple(p.handle_left), "handle_left_type": p.handle_left_type,
                                "handle_right": tuple(p.handle_right), "handle_right_type": p.handle_right_type,
                            } for p in fc.keyframe_points]
                        frames_json.append(frame_json)
                    effect_json["parameters"][param.name]["animation"] = frames_json
            # Encode driver information, enumerating all cases
            driver_json = None
            if param.name == "Use Object Location":
                if tree_info[0].animation_data:
                    fc = tree_info[0].animation_data.drivers.find('nodes["TfxDriverObjLoc"].inputs[0].default_value')
                    driver_json = parse_driver(fc, 'LOCATION')
            elif param.name == "Random Seed" or param.name.startswith("Phase"):
                if param_tree.animation_data:
                    fc = param_tree.animation_data.drivers.find(f'nodes["Group Output"].inputs[{j}].default_value')
                    driver_json = parse_driver(fc, 'TEMPORAL')
                    if driver_json:
                        from math import pi
                        if param.name == "Random Seed":
                            driver_json["length"] = round(1.0 / driver_json["rate"])
                        else:
                            driver_json["length"] = round(2.0 * pi / driver_json["rate"])
            elif param.name in ("In", "Out"):
                if param_tree.animation_data:
                    fc = param_tree.animation_data.drivers.find(f'nodes["Group Output"].inputs[{j}].default_value')
                    driver_json = parse_driver(fc, 'TRANSITION')
            if driver_json is not None:
                effect_json["parameters"][param.name]["driver"] = driver_json
        
        promoted_params = [] if "tfxPromoted" not in tree_info[0] else tree_info[0]["tfxPromoted"]
        for p in promoted_params:
            node = tree_info[0].nodes[p[0]]
            attr_value = getattr(node, p[1])
            v = None
            if isinstance(attr_value, str):
                v = attr_value
            elif isinstance(attr_value, bpy.types.ColorRamp):
                v = {
                    "elements": [], 
                    "interpolation": attr_value.interpolation,
                    "color_mode": attr_value.color_mode,
                    "hue_interpolation": attr_value.hue_interpolation,
                }
                for elem in attr_value.elements:
                    v["elements"].append({
                        "position": elem.position,
                        "color": [elem.color[0], elem.color[1], elem.color[2], elem.color[3]],
                    })
            elif isinstance(attr_value, bpy.types.CurveMapping):
                v = {"curves": []}
                for curve in attr_value.curves:
                    curve_data = {"points": []}
                    for point in curve.points:
                        curve_data["points"].append({
                            "location": [point.location[0], point.location[1]],
                            "handle_type": point.handle_type,
                        })
                    v["curves"].append(curve_data)
            else:
                continue
            effect_json["node_attributes"].append({"node": p[0], "attribute": p[1], "value": v})

        json_output["effects"].append(effect_json)

    json_output["effects"].reverse()
    return json.dumps(json_output, indent=4)

def apply_json_config(json_config, apply_drivers=True, apply_keyframes=True, frame_offset=0):
    effects = json_config.get("effects", [])
    for effect in effects:
        fx = asset_manager.template_fx_lookup_map.get(effect["name"], None)
        if fx is None:
            continue
        node_name, file_name = fx["node_name"], fx["file"]
        bpy.ops.tfx.push_effect(
            fx_group_name=f'tfx_effect_{node_name}',
            param_group_name=f'tfx_param_{node_name}',
            asset_file_name=file_name
        )

    chain = node_utils.get_effect_chain_nodes()[:len(effects)+1]
    for config,tree_info in zip(effects, chain[:0:-1]):
        tree = tree_info[0]
        params = tree.nodes["TfxParam"].node_tree.nodes["Group Output"].inputs
        for i,param in enumerate(params):
            if not param.name:
                continue
            if param.name in config["parameters"] and param.type == config["parameters"][param.name]["type"]:

                if apply_keyframes and "animation" in config["parameters"][param.name]:
                    dp = f'nodes["Group Output"].inputs[{i}].default_value'
                    channels = config["parameters"][param.name]["animation"]
                    if len(channels) > 0:
                        for c,ch in enumerate(channels):
                            for data in ch:
                                if len(channels) == 1:
                                    param.default_value = data["value"]
                                    tree.nodes["TfxParam"].node_tree.keyframe_insert(dp, frame=data["frame"]+frame_offset)
                                else:
                                    param.default_value[c] = data["value"]
                                    tree.nodes["TfxParam"].node_tree.keyframe_insert(dp, frame=data["frame"]+frame_offset, index=c)

                        fcurves = anim_utils.get_action_fcurves(tree.nodes["TfxParam"].node_tree.animation_data.action)
                        for c,ch in enumerate(channels):
                            fc = fcurves.find(dp, index=c)
                            if not fc:
                                continue
                            for j,point in enumerate(fc.keyframe_points):
                                point.interpolation = channels[c][j]["interpolation"]
                                point.easing = channels[c][j]["easing"]
                                point.handle_left_type = channels[c][j]["handle_left_type"]
                                point.handle_right_type = channels[c][j]["handle_right_type"]
                                point.handle_left = channels[c][j]["handle_left"]
                                point.handle_right = channels[c][j]["handle_right"]
                                point.handle_left[0] += frame_offset
                                point.handle_right[0] += frame_offset
                else:
                    param.default_value = config["parameters"][param.name]["value"]

                if apply_drivers and "driver" in config["parameters"][param.name]:
                    dr = config["parameters"][param.name]["driver"]
                    if dr.get("type") == 'LOCATION':
                        bpy.ops.tfx.set_effect_location_driver(
                            obj_name = dr.get("object_name", ""),
                            node_group_name = tree.name
                        )
                    elif dr.get("type") == 'TEMPORAL':
                        bpy.ops.tfx.set_effect_temporal_driver(
                            node_group_name = tree.name,
                            param_name = param.name,
                            length = int(dr.get("length", 1)),
                            offset = int(dr.get("offset", 0))
                        )
                    elif dr.get("type") == 'TRANSITION':
                        bpy.ops.tfx.set_transition_playback_driver(
                            node_group_name = tree.name,
                            transition_type = param.name,
                            length = int(dr.get("length", 1))
                        )
        
        for attr in config.get("node_attributes", []):
            node = tree.nodes[attr["node"]]
            if not hasattr(node, attr["attribute"]):
                continue
            attr_ref = getattr(node, attr["attribute"])
            v = attr["value"]
            if isinstance(attr_ref, str):
                setattr(node, attr["attribute"], v)
            elif isinstance(attr_ref, bpy.types.ColorRamp):
                attr_ref.interpolation = v.get("interpolation", 'LINEAR')
                attr_ref.color_mode = v.get("color_mode", 'RGB')
                attr_ref.hue_interpolation = v.get("hue_interpolation", 'NEAR')
                num_elems = len(attr_ref.elements)
                for e_idx,elem_data in enumerate(v.get("elements", [])):
                    if e_idx < num_elems:
                        elem = attr_ref.elements[e_idx]
                    else:
                        elem = attr_ref.elements.new(position=elem_data["position"])
                    elem.position = elem_data["position"]
                    elem.color = elem_data["color"]
            elif isinstance(attr_ref, bpy.types.CurveMapping):
                for curve,curve_data in zip(attr_ref.curves, v.get("curves", [])):
                    num_points = len(curve.points)
                    for p_idx,point_data in enumerate(curve_data.get("points", [])):
                        if p_idx < num_points:
                            point = curve.points[p_idx]
                        else:
                            point = curve.points.new(position=point_data["location"][0],value=point_data["location"][1])
                        point.location = point_data["location"]
                        point.handle_type = point_data.get("handle_type", 'AUTO')

class CopyEffectsChain(bpy.types.Operator):
    """Copy the effects chain configuration to clipboard as JSON"""
    bl_idname = "tfx.copy_effects_chain"
    bl_label = "Copy Effects Chain"
    bl_category = 'View'
    bl_options = {'REGISTER'}

    def execute(self, context):
        json_config = generate_json_config()
        context.window_manager.clipboard = json_config
        self.report({'INFO'}, "Effects chain configuration copied to clipboard.")
        return {'FINISHED'}

class PasteEffectsChain(bpy.types.Operator):
    """Add effects according to the JSON configuration from the clipboard"""
    bl_idname = "tfx.paste_effects_chain"
    bl_label = "Paste Effects Chain"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO'}

    apply_drivers: bpy.props.BoolProperty(
        name='Apply Drivers', default=True
    )
    apply_keyframes: bpy.props.BoolProperty(
        name='Apply Keyframes', default=True
    )
    frame_mapping: bpy.props.EnumProperty(
        name='Frame Mapping',
        items=[ ('ABSOLUTE', 'Absolute', 'Paste keyframes using the exact same frame numbers'),
                ('RELATIVE', 'Relative', 'Offset the frame numbers based on the current frame')],
        default='ABSOLUTE',
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "apply_drivers")
        layout.prop(self, "apply_keyframes")
        layout.prop(self, "frame_mapping")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        json_config = context.window_manager.clipboard
        try:
            config = json.loads(json_config)
        except:
            self.report({'WARNING'}, "No configurations available in the clipboard.")
            return {'CANCELLED'}
        apply_json_config(
            config, 
            apply_drivers=self.apply_drivers, 
            apply_keyframes=self.apply_keyframes,
            frame_offset=0 if self.frame_mapping == 'ABSOLUTE' else context.scene.frame_current - config.get("frame_current", 1)
        )
        return {'FINISHED'}

class SaveEffectsChain(bpy.types.Operator, ExportHelper):
    """Save the effects chain configuration to a preset file"""
    bl_idname = "tfx.save_effects_chain"
    bl_label = "Copy Effects Chain"
    bl_category = 'View'
    bl_options = {'PRESET'}

    filter_glob: bpy.props.StringProperty(
        default='*.json', 
        options={'HIDDEN'},
    )
    filename_ext='.json'

    def execute(self, context):
        json_config = generate_json_config()
        try:
            with open(self.filepath, 'w') as f:
                f.write(json_config)
            self.report({'INFO'}, f"Effects chain configuration saved to {self.filepath}.")
        except Exception as e:
            self.report({'WARNING'}, f"Failed to save configuration: {str(e)}")
            return {'CANCELLED'}
        return {'FINISHED'}

class LoadEffectsChain(bpy.types.Operator, ImportHelper):
    """Load effects chain configuration from a preset file"""
    bl_idname = "tfx.load_effects_chain"
    bl_label = "Load Effects Chain"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO', 'PRESET'}

    filter_glob: bpy.props.StringProperty(
        default='*.json', 
        options={'HIDDEN'},
    )
    apply_drivers: bpy.props.BoolProperty(
        name='Apply Drivers', default=True
    )
    apply_keyframes: bpy.props.BoolProperty(
        name='Apply Keyframes', default=True
    )
    frame_mapping: bpy.props.EnumProperty(
        name='Frame Mapping',
        items=[ ('ABSOLUTE', 'Absolute', 'Paste keyframes using the exact same frame numbers'),
                ('RELATIVE', 'Relative', 'Offset the frame numbers based on the current frame')],
        default='ABSOLUTE',
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "apply_drivers")
        layout.prop(self, "apply_keyframes")
        layout.prop(self, "frame_mapping")
    
    def execute(self, context):
        try:
            with open(self.filepath, 'r') as f:
                json_config = f.read()
            config = json.loads(json_config)
        except Exception as e:
            self.report({'WARNING'}, f"Failed to load configuration: {str(e)}")
            return {'CANCELLED'}
        apply_json_config(
            config, 
            apply_drivers=self.apply_drivers, 
            apply_keyframes=self.apply_keyframes,
            frame_offset=0 if self.frame_mapping == 'ABSOLUTE' else context.scene.frame_current - config.get("frame_current", 1)
        )
        return {'FINISHED'}