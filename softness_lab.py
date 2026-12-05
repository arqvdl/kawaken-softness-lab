"""
Kawaken-style Softness Lab scene generator + renderer (Blender 4.2, bpy).

Usage:
  blender -b --factory-startup -noaudio --python softness_lab.py -- \
      --softness 80 --outdir /content/output --res 1080x1920 --endframe 90

Args (after `--`):
  --softness 0..100   0 = almost rigid, 100 = total jelly splat
  --outdir PATH       where the MP4 / stills are written
  --res WxH           render resolution, e.g. 1080x1920
  --endframe N        last frame (30 fps, default 90)
  --stills f1,f2,...  render those frames as PNG stills instead of a video
  --series            render the whole 0,10,20,...,100 series as MP4s
"""
import bpy
import os
import sys
from mathutils import Vector


# ---------------------------------------------------------------- args
def parse_args():
    argv = sys.argv
    argv = argv[argv.index('--') + 1:] if '--' in argv else []
    args = {'softness': 50, 'outdir': '/tmp/softness_out', 'res': '1080x1920',
            'endframe': 90, 'stills': '', 'series': False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--softness':
            args['softness'] = int(argv[i + 1]); i += 2
        elif a == '--outdir':
            args['outdir'] = argv[i + 1]; i += 2
        elif a == '--res':
            args['res'] = argv[i + 1]; i += 2
        elif a == '--endframe':
            args['endframe'] = int(argv[i + 1]); i += 2
        elif a == '--stills':
            args['stills'] = argv[i + 1]; i += 2
        elif a == '--series':
            args['series'] = True; i += 1
        else:
            i += 1
    return args


def lerp(a, b, t):
    return a + (b - a) * t


def seth(obj, name, value):
    """Set attribute only if it exists (Blender-version-proof)."""
    if obj is not None and hasattr(obj, name):
        try:
            setattr(obj, name, value)
        except Exception as e:
            print(f'  (skip {name}: {e})')


def look_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()


def make_mat(name, color, roughness=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (*color, 1.0)
    bsdf.inputs['Roughness'].default_value = roughness
    return m


def add_area_light(scene, name, loc, energy, size, target=(0, 0, 1.0)):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.energy = energy
    ld.shape = 'DISK'
    ld.size = size
    lo = bpy.data.objects.new(name, ld)
    scene.collection.objects.link(lo)
    lo.location = loc
    look_at(lo, target)
    return lo


# ---------------------------------------------------------------- scene
def build_scene(softness, res_w, res_h, endframe):
    s = softness / 100.0
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = endframe
    scene.render.fps = 30
    scene.render.resolution_x = res_w
    scene.render.resolution_y = res_h
    scene.render.resolution_percentage = 100
    scene.render.engine = 'BLENDER_EEVEE_NEXT'
    try:
        scene.eevee.taa_render_samples = 32
    except Exception:
        pass
    try:
        scene.view_settings.look = 'Punchy'
        scene.view_settings.exposure = -0.2
    except Exception:
        pass

    # ---- world: soft vertical gradient (studio backdrop feel)
    world = bpy.data.worlds.new('World')
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputWorld')
    bg = nt.nodes.new('ShaderNodeBackground')
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    tex = nt.nodes.new('ShaderNodeTexCoord')
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.60, 0.65, 0.75, 1.0)   # bottom
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.93, 0.95, 0.98, 1.0)   # top
    bg.inputs['Strength'].default_value = 0.45
    nt.links.new(tex.outputs['Window'], sep.inputs['Vector'])
    nt.links.new(sep.outputs['Y'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bg.inputs['Color'])
    nt.links.new(bg.outputs['Background'], out.inputs['Surface'])

    # ---- floor with Collision physics
    floor_mat = make_mat('FloorMat', (0.80, 0.82, 0.86), 0.95)
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
    floor = bpy.context.active_object
    floor.name = 'Floor'
    floor.data.materials.append(floor_mat)
    bpy.ops.object.modifier_add(type='COLLISION')
    seth(floor.collision, 'thickness_outer', 0.02)
    seth(floor.collision, 'damping', 0.3)

    # ---- cyclorama backdrop (visual only): a grid whose back edge curves
    # up tangentially, hiding the floor's horizon line -> seamless studio.
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=16, y_subdivisions=64,
                                    size=90, location=(0, 15, -0.02))
    sweep = bpy.context.active_object
    sweep.name = 'Backdrop'
    for v in sweep.data.vertices:
        # local coords: grid centre is at world y=15, rise starts at world y=3
        if v.co.y > -12.0:
            v.co.z += (v.co.y + 12.0) ** 2 * 0.015
    sweep.data.materials.append(floor_mat)
    bpy.ops.object.shade_smooth()

    # ---- soft-body ball
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=1.0,
                                          location=(0, 0, 4.2))
    ball = bpy.context.active_object
    ball.name = 'SoftBall'
    ball.data.materials.append(make_mat('BallMat', (0.80, 0.08, 0.05), 0.30))
    bpy.ops.object.shade_smooth()
    bpy.ops.object.modifier_add(type='SOFT_BODY')
    sb = ball.soft_body
    # Softness mapping. NOTE: Goal must stay OFF for a dropped ball — goal
    # targets are the rest positions in world space, so an enabled goal
    # anchors the ball in mid-air and it only creeps down (verified by test
    # render). Stiffness contrast comes from edge/face springs instead:
    # stiff (0%) -> springs near max, ball dents briefly and bounces.
    # Jelly (100%) -> weak springs, high floor friction, a bit of plastic
    # deformation -> splat + jiggle.
    seth(sb, 'use_goal', False)
    seth(sb, 'pull', lerp(0.95, 0.15, s))
    seth(sb, 'push', lerp(0.95, 0.15, s))
    seth(sb, 'bend', lerp(2.00, 0.15, s))
    # 'damping' is a global velocity drag (default 0.5!) — at any notable
    # value the ball falls in slow motion. Keep it at 0; settling comes
    # from floor friction + plastic deformation instead.
    seth(sb, 'damping', 0.0)
    # With physics 'speed' at 1.0 the soft-body solver runs at roughly half
    # real time (measured); 2.0 gives a natural free fall at 30 fps.
    seth(sb, 'speed', 2.0)
    seth(sb, 'friction', lerp(2.0, 12.0, s))
    seth(sb, 'mass', 1.0)
    seth(sb, 'plastic', int(round(lerp(0.0, 20.0, s))))
    seth(sb, 'use_edges', True)
    seth(sb, 'use_faces', True)
    seth(sb, 'use_self_collision', True)
    seth(sb, 'ball_size', 0.22)
    seth(sb, 'ball_damp', 0.6)
    sb_mod = ball.modifiers[-1]
    pc = getattr(sb_mod, 'point_cache', None)
    if pc is not None:
        pc.frame_start = 1
        pc.frame_end = endframe

    # ---- camera (vertical-friendly framing)
    cam_data = bpy.data.cameras.new('Cam')
    cam_data.lens = 42
    cam = bpy.data.objects.new('Camera', cam_data)
    scene.collection.objects.link(cam)
    cam.location = (0, -5.6, 2.0)
    look_at(cam, (0, 0, 0.85))
    scene.camera = cam

    # ---- soft studio lighting (kept gentle so the ball's colour stays
    # saturated instead of blowing out to pastel)
    add_area_light(scene, 'Key', (4.5, -4.5, 7.0), 600, 3)
    add_area_light(scene, 'Fill', (-5.0, -2.0, 3.5), 150, 4)
    add_area_light(scene, 'Rim', (0.0, 5.0, 5.0), 450, 4)

    return scene


def bake_physics(scene):
    try:
        bpy.ops.ptcache.bake_all(bake=True)
        print('  point cache baked')
    except Exception as e:
        print(f'  bake_all failed ({e}); stepping frames instead')
        for f in range(scene.frame_start, scene.frame_end + 1):
            scene.frame_set(f)


def run_one(softness, args):
    w, h = args['res'].lower().split('x')
    scene = build_scene(softness, int(w), int(h), args['endframe'])
    os.makedirs(args['outdir'], exist_ok=True)
    bake_physics(scene)
    if args['stills']:
        scene.render.image_settings.file_format = 'PNG'
        for f in [int(x) for x in args['stills'].split(',') if x]:
            scene.frame_set(f)
            scene.render.filepath = os.path.join(
                args['outdir'], f'soft{softness:03d}_f{f:03d}.png')
            bpy.ops.render.render(write_still=True)
            print(f'  still -> {scene.render.filepath}')
    else:
        scene.render.image_settings.file_format = 'FFMPEG'
        scene.render.ffmpeg.format = 'MPEG4'
        scene.render.ffmpeg.codec = 'H264'
        scene.render.ffmpeg.constant_rate_factor = 'HIGH'
        scene.render.filepath = os.path.join(
            args['outdir'], f'softness_{softness:03d}.mp4')
        bpy.ops.render.render(animation=True)
        print(f'  video -> {scene.render.filepath}')
    print(f'DONE softness={softness}')


def main():
    args = parse_args()
    if args['series']:
        for v in range(0, 101, 10):
            run_one(v, args)
    else:
        run_one(args['softness'], args)


main()
