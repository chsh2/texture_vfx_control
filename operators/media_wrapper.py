import uuid
import os
import bpy
from bpy_extras.io_utils import ImportHelper
from ..utils import asset_manager, node_utils, media_utils, anim_utils

def mat_image_name_search_func(self, context, edit_text):
    """
    Find all image textures used in the active material. List their names as operator options
    """
    if not context.object.active_material or not context.object.active_material.node_tree:
        return []
    node_tree = context.object.active_material.node_tree
    return [node.image.name for node in node_tree.nodes if node.type == 'TEX_IMAGE' and node.image]
    
class WrapMediaOperator(bpy.types.Operator):
    """Convert an image texture in the active material to a node group under the control of this add-on"""
    bl_idname = "tfx.wrap_media"
    bl_label = "Convert a Texture to FX Node"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO'}
    
    image_name: bpy.props.StringProperty(
        name='Texture Media',
        description='Select an existing image/movie texture in the active material',
        default='',
        search=mat_image_name_search_func
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, 'image_name')
        
    def invoke(self, context, event):
        self.image_name = ''
        return context.window_manager.invoke_props_dialog(self, width=500)
    
    def execute(self, context):
        # Create a new node group for this texture
        root_group = asset_manager.create_node_group_instance(None, 'tfx_texture')
        top_group = asset_manager.create_node_group_instance(None, 'tfx_interface')
        
        # Find all image texture nodes given the image name
        if not context.object.active_material or not context.object.active_material.node_tree:
            self.report({'ERROR'}, 'Active object has no material or node tree')
            return {'CANCELLED'}
        node_tree = context.object.active_material.node_tree
        tex_nodes = [node for node in node_tree.nodes if node.type == 'TEX_IMAGE' and node.image and node.image.name == self.image_name]
        
        if len(tex_nodes) < 1:
            return {'FINISHED'}
        
        for src_node in tex_nodes:
            # Place a new shader node
            dst_node = node_tree.nodes.new('ShaderNodeGroup')
            dst_node.node_tree = top_group
            dst_node.location = src_node.location
            #dst_node.width = src_node.width
            dst_node.label = src_node.label
            
            # Rewire the node graph
            for link in src_node.inputs['Vector'].links:
                node_tree.links.new(link.from_socket, dst_node.inputs['UV'])
            if len(dst_node.inputs['UV'].links) < 1:
                # The FX node group requires a UV map to work
                uv_node = node_tree.nodes.new('ShaderNodeUVMap')
                uv_node.location = (dst_node.location.x - 200, dst_node.location.y)
                node_tree.links.new(uv_node.outputs['UV'], dst_node.inputs['UV'])
            
            for link in src_node.outputs['Color'].links:
                node_tree.links.new(dst_node.outputs['Color'], link.to_socket)
            for link in src_node.outputs['Alpha'].links:
                node_tree.links.new(dst_node.outputs['Alpha'], link.to_socket)
            node_tree.nodes.active = dst_node
        
        # Set the image and related properties inside the FX node group
        top_group.nodes['TfxNext'].node_tree = root_group
        top_group.nodes['TfxRoot'].node_tree = root_group
        root_group.nodes['TfxMedia'].image = tex_nodes[0].image
        root_group.nodes['TfxMedia'].interpolation = tex_nodes[0].interpolation
        root_group.nodes['TfxMedia'].projection = tex_nodes[0].projection
        root_group.nodes['TfxMedia'].extension = tex_nodes[0].extension
        if tex_nodes[0].image.source in ('MOVIE', 'SEQUENCE'):
            src_image_user, dst_image_user = tex_nodes[0].image_user, root_group.nodes['TfxMedia'].image_user
            dst_image_user.frame_start = src_image_user.frame_start
            dst_image_user.frame_duration = src_image_user.frame_duration
            dst_image_user.frame_offset = src_image_user.frame_offset
            dst_image_user.use_auto_refresh = src_image_user.use_auto_refresh
            dst_image_user.use_cyclic = src_image_user.use_cyclic
        root_group.nodes['TfxRatio'].inputs[0].default_value = tex_nodes[0].image.size[0]
        root_group.nodes['TfxRatio'].inputs[1].default_value = tex_nodes[0].image.size[1]
        
        # Remove the original texture nodes
        for src_node in tex_nodes:
            node_tree.nodes.remove(src_node)
        
        return {'FINISHED'}
    
    
class ReplaceMediaOperator(bpy.types.Operator, ImportHelper):
    """For a node group under the add-on's control, replace its media file"""
    bl_idname = "tfx.replace_media"
    bl_label = "Replace Media File"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO'}
    
    directory: bpy.props.StringProperty(subtype='DIR_PATH')
    files: bpy.props.CollectionProperty(type=bpy.types.OperatorFileListElement)
    filepath = bpy.props.StringProperty(name="File Path", subtype='FILE_PATH')
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN'})
    filter_image: bpy.props.BoolProperty(default=True, options={'HIDDEN'})
    filter_movie: bpy.props.BoolProperty(default=True, options={'HIDDEN'})
    
    def execute(self, context):
        # Use the native operator to load files, which can detect movie or sequence automatically
        files_dict = [{"name": f.name} for f in self.files]
        images_pre = {img.name: img for img in bpy.data.images}
        bpy.ops.image.open(
            filepath=self.filepath,
            directory=self.directory, 
            files=files_dict, 
            relative_path=True,
            use_sequence_detection=True, use_udim_detecting=False
        )
        images_post = {img.name: img for img in bpy.data.images}
        
        # The user may import multiple files, but only one can be loaded in the node group
        target_image = None
        for name in images_post:
            if name not in images_pre:
                target_image = images_post[name]
                break
        for item in files_dict:
            if item["name"] in images_post:
                target_image = images_post[item["name"]]
                break
        if target_image is None:
            self.report({'ERROR'}, 'Failed to load new media file')
            return {'CANCELLED'}
        
        image_node, node_tree = node_utils.get_active_image_node(check=True)
        if image_node is not None:
            image_node.image = target_image
            if target_image.source in ('MOVIE', 'SEQUENCE'):
                image_user = image_node.image_user
                image_user.frame_start = 1
                image_user.frame_duration = media_utils.get_media_duration(target_image)
                image_user.frame_offset = 0
                image_user.use_auto_refresh = True
                image_user.use_cyclic = True
            node_tree.nodes['TfxRatio'].inputs[0].default_value = target_image.size[0]
            node_tree.nodes['TfxRatio'].inputs[1].default_value = target_image.size[1]
        
        return {'FINISHED'}

class MakeSingleUserOperator(bpy.types.Operator):
    """For a material with multiple users, make a copy of it along with all its media node groups"""
    bl_idname = "tfx.make_single_user"
    bl_label = "Make Single User"
    bl_category = 'View'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if (context.object is None) or (context.object.active_material is None) or (context.object.active_material.node_tree is None):
            return {'CANCELLED'}
        src_mat = context.object.active_material

        nodes_tex, nodes_chain, nodes_playback = {}, {}, {}
        tex_groups_map, _ = node_utils.list_tfx_node_groups(context.object.active_material)
        for tex_name,nodes in tex_groups_map.items():
            for node in nodes:
                src_mat.node_tree.nodes.active = node
                img_node, media_node_tree = node_utils.get_active_image_node(True)
                nodes_tex[node.name] = [tex_name, img_node]

                chain_json_filepath = os.path.join(bpy.app.tempdir, str(uuid.uuid4())[:8])
                bpy.ops.tfx.save_effects_chain(filepath=chain_json_filepath)
                nodes_chain[node.name] = chain_json_filepath

                # Recover properties of the previously applied operator
                playback_info = [node.node_tree.get("tfxPlaybackControl", 0), 1, 65536, None]
                if playback_info[0] == 1:
                    playback_info[1] = node.node_tree.get("tfxFirstFrame", 1)
                    playback_info[2] = node.node_tree.get("tfxFrameDuration", 65536) + playback_info[1] - 1
                    playback_info[3] = node.node_tree
                elif playback_info[0] == 2:
                    suffix = media_node_tree.name[len("tfx_texture_"):]
                    subject = anim_utils.get_global_playback_manager()
                    playback_info[1] = subject.get(f"tfxFirstFrame_{suffix}", 1)
                    playback_info[2] = subject.get(f"tfxFrameDuration_{suffix}", 65536) + playback_info[1] - 1
                    track = subject.animation_data.nla_tracks.get(tex_name)
                    if track:
                        playback_info[3] = track.strips.get(tex_name)
                nodes_playback[node.name] = playback_info
                
        new_imgs = {}
        for tex_name in tex_groups_map:
            new_imgs[tex_name] = bpy.data.images[tex_name].copy()
        new_mat = src_mat.copy()
        context.object.material_slots[context.object.active_material_index].material = new_mat

        alpha_animation_created = False
        tex_processed = {}
        for to_replace,tex_info in nodes_tex.items():
            node_tree = new_mat.node_tree
            if tex_info[0] in tex_processed:
                node_tree.nodes[to_replace].node_tree = tex_processed[tex_info[0]]
                continue
            src_node = node_tree.nodes[to_replace]
            dst_node = node_tree.nodes.new("ShaderNodeTexImage")
            dst_node.location = src_node.location
            for link in src_node.inputs['UV'].links:
                node_tree.links.new(link.from_socket, dst_node.inputs['Vector'])      
            for link in src_node.outputs['Color'].links:
                node_tree.links.new(dst_node.outputs['Color'], link.to_socket)
            for link in src_node.outputs['Alpha'].links:
                node_tree.links.new(dst_node.outputs['Alpha'], link.to_socket)
            node_tree.nodes.active = dst_node
            node_tree.nodes.remove(src_node)

            dst_node.image = new_imgs[tex_info[0]]
            if tex_info[1] is not None:
                dst_node.interpolation = tex_info[1].interpolation
                dst_node.projection = tex_info[1].projection
                dst_node.extension = tex_info[1].extension
                if dst_node.image.source in ('MOVIE', 'SEQUENCE'):
                    dst_node.image_user.use_auto_refresh = tex_info[1].image_user.use_auto_refresh
                    dst_node.image_user.use_cyclic = tex_info[1].image_user.use_cyclic
            bpy.ops.tfx.wrap_media(image_name=new_imgs[tex_info[0]].name)
            
            new_group_node = node_tree.nodes.active
            tex_processed[tex_info[0]] = new_group_node.node_tree
            new_img_name = dst_node.image.name

            # For global playback control, align the timeline position
            if nodes_playback[to_replace][0] == 2:
                if nodes_playback[to_replace][3] is not None:
                    context.scene.frame_set(int(nodes_playback[to_replace][3].frame_start))
            if nodes_playback[to_replace][0] > 0:
                bpy.ops.tfx.add_playback_driver(
                    controller='GLOBAL' if nodes_playback[to_replace][0] == 2 else 'LOCAL',
                    trim_media=True, add_keyframes=False,
                    first_frame=nodes_playback[to_replace][1],
                    last_frame=nodes_playback[to_replace][2]
                )
            # For local playback control, needs duplicating animation manually
            if nodes_playback[to_replace][0] == 1:
                # Playhead
                if nodes_playback[to_replace][3].animation_data and nodes_playback[to_replace][3].animation_data.action:
                    new_group_node.node_tree.animation_data_create()
                    new_group_node.node_tree.animation_data.action = nodes_playback[to_replace][3].animation_data.action.copy()
                    if bpy.app.version >= (4, 5, 0):
                        new_group_node.node_tree.animation_data.action_slot = new_group_node.node_tree.animation_data.action_suitable_slots[0]     
                # Alpha        
                if src_mat.node_tree.animation_data and src_mat.node_tree.animation_data.action:
                    if not alpha_animation_created:
                        node_tree.animation_data_create()
                        node_tree.animation_data.action = src_mat.node_tree.animation_data.action.copy()
                        alpha_animation_created = True
                    fcurves = anim_utils.get_action_fcurves(node_tree.animation_data.action)
                    fc = fcurves.find(f'nodes["{to_replace}"].inputs[1].default_value')
                    if fc:
                        fc.data_path = f'nodes["{new_group_node.name}"].inputs[1].default_value'
                    if bpy.app.version >= (4, 5, 0):
                        node_tree.animation_data.action_slot = node_tree.animation_data.action_suitable_slots[0]
            # For global playback control, needs set strip properties
            if nodes_playback[to_replace][0] == 2 and nodes_playback[to_replace][3]:
                src_strip = nodes_playback[to_replace][3]
                subject = anim_utils.get_global_playback_manager()
                track = subject.animation_data.nla_tracks.get(new_img_name)
                if track:
                    dst_strip = track.strips.get(new_img_name)
                    if dst_strip:
                        dst_strip.frame_start = src_strip.frame_start
                        dst_strip.frame_end = src_strip.frame_end
                        dst_strip.action_frame_start = src_strip.action_frame_start
                        dst_strip.action_frame_end = src_strip.action_frame_end
                        dst_strip.repeat = src_strip.repeat
                        dst_strip.scale = src_strip.scale
                        dst_strip.use_reverse = src_strip.use_reverse
                        dst_strip.action["tfxInLength"] = src_strip.action.get("tfxInLength", 12)
                        dst_strip.action["tfxOutLength"] = src_strip.action.get("tfxOutLength", 12)
                        dst_strip.action["tfxHideBefore"] = src_strip.action.get("tfxHideBefore", True)
                        dst_strip.action["tfxHideAfter"] = src_strip.action.get("tfxHideAfter", True)

            bpy.ops.tfx.load_effects_chain(filepath=nodes_chain[to_replace])

        return {'FINISHED'}