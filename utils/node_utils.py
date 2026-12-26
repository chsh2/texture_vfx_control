import bpy
from collections import defaultdict

def list_tfx_node_groups(material):
    """
    Return a map of all textures converted by its add-on and their node groups
    """
    tex_groups_map = defaultdict(list)
    active_tex_name = ''
    
    node_tree = material.node_tree
    if node_tree is None:
        return {}, ''
    
    group_nodes = [node for node in node_tree.nodes if node.type == 'GROUP' and node.node_tree]
    for group_node in group_nodes:
        target_image = None
        if "TfxMedia" in group_node.node_tree.nodes:
            target_image = group_node.node_tree.nodes["TfxMedia"].image
        elif "TfxRoot" in group_node.node_tree.nodes:
            inner_node_tree = group_node.node_tree.nodes["TfxRoot"].node_tree
            target_image = inner_node_tree.nodes["TfxMedia"].image
        if target_image:
            tex_groups_map[target_image.name].append(group_node)
            if group_node == node_tree.nodes.active:
                active_tex_name = target_image.name
                    
    return tex_groups_map, active_tex_name

def is_active_node_tfx():
    """
    Determine if the active node should be controlled by this add-on
    """
    context = bpy.context
    if (context.object is None) or (context.object.active_material is None) or (context.object.active_material.node_tree is None):
        return False
    node_tree = context.object.active_material.node_tree
    if (node_tree.nodes.active is None) or (node_tree.nodes.active.type != 'GROUP') or (node_tree.nodes.active.node_tree is None):
        return False
    active_node_tree = node_tree.nodes.active.node_tree
    if "tfxName" not in active_node_tree:
        return False
    return True

def get_active_image_node(check=False):
    if check and not is_active_node_tfx():
        return None, None
    active_node_tree = bpy.context.object.active_material.node_tree.nodes.active.node_tree
    if "TfxMedia" in active_node_tree.nodes:
        return active_node_tree.nodes["TfxMedia"], active_node_tree
    elif "TfxRoot" in active_node_tree.nodes:
        inner_node_tree = active_node_tree.nodes["TfxRoot"].node_tree
        return inner_node_tree.nodes["TfxMedia"], inner_node_tree
    return None, None

def get_effect_chain_nodes(check=False):
    if check and not is_active_node_tfx():
        return []
    res = []
    node_tree = bpy.context.object.active_material.node_tree.nodes.active.node_tree
    while "TfxNext" in node_tree.nodes and "tfxName" in node_tree:
        res.append((node_tree, node_tree["tfxName"]))
        node_tree = node_tree.nodes["TfxNext"].node_tree
    return res
    
def optimize_with_closure(tree):
    """Replace multiple instances of a node group with closure"""
    if bpy.app.version < (5, 2, 0):
        return
    next_nodes = [node for node in tree.nodes if node.name.startswith("TfxNext")]
    if len(next_nodes) < 2:
        return
    anchor = [0, 0]
    anchor[0] = min([node.location[0] for node in tree.nodes])
    anchor[1] = max([node.location[1] for node in tree.nodes]) + 200

    # Define closure
    cin = tree.nodes.new("NodeClosureInput")
    cout = tree.nodes.new("NodeClosureOutput")
    cin.pair_with_output(cout)
    cin.location = [anchor[0], anchor[1]]
    cout.location = [anchor[0] + 500, anchor[1]]
    cout.input_items.new("VECTOR", "UV")
    cout.output_items.new("RGBA", "Color")
    cout.output_items.new("FLOAT", "Alpha")

    socket_map = {}
    for node in next_nodes:
        socket_map[node.name] = [[], []]
        in_list, out_list = socket_map[node.name][0], socket_map[node.name][1]
        for socket in node.inputs:
            in_list.append([])
            for link in socket.links:
                in_list[-1].append(link.from_socket)
        for socket in node.outputs:
            out_list.append([])
            for link in socket.links:
                out_list[-1].append(link.to_socket)

    # Capture the first next-effect node
    captured_node = tree.nodes["TfxNext"]
    links_to_remove = []
    for socket in list(captured_node.inputs) + list(captured_node.outputs):
        for link in socket.links:
            links_to_remove.append(link)
    for link in links_to_remove:
        tree.links.remove(link)
    tree.links.new(cin.outputs[0], captured_node.inputs[0])
    tree.links.new(captured_node.outputs[0], cout.inputs[0])
    tree.links.new(captured_node.outputs[1], cout.inputs[1])

    # Replace any other next-effect node with closure evaluator
    nodes_to_remove = []
    for node in next_nodes:
        eval_node = tree.nodes.new("NodeEvaluateClosure")
        eval_node.location = node.location

        for item in cout.input_items:
            eval_node.input_items.new(item.socket_type, item.name)
        for item in cout.output_items:
            eval_node.output_items.new(item.socket_type, item.name)
        tree.links.new(cout.outputs[0], eval_node.inputs[0])

        in_list, out_list = socket_map[node.name][0], socket_map[node.name][1]
        for i,sockets in enumerate(in_list):
            for from_socket in sockets:
                tree.links.new(from_socket, eval_node.inputs[i+1])
        for i,sockets in enumerate(out_list):
            for to_socket in sockets:
                tree.links.new(eval_node.outputs[i], to_socket)

        if node.name != "TfxNext":
            nodes_to_remove.append(node)

    for node in nodes_to_remove:
        tree.nodes.remove(node)
    captured_node.location = [anchor[0] + 200, anchor[1]]
