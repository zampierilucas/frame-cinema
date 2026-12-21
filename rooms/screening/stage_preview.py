from pathlib import Path
import argparse, hashlib, json, os, shutil, subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROJECT = ROOT / 'app'
ROOM = PROJECT / 'screening'
GODOT = Path(os.environ.get('GODOT', str(Path.home() / '.local/opt/godot-4.7.2/Godot_v4.7.2-stable_linux.x86_64')))
STAGE = ROOT / '.local/screening-stage'
LAVAPIPE = '/usr/share/vulkan/icd.d/lvp_icd.x86_64.json'
PICTURE = ROOT / '.local/screening-sources/spruit_sunrise/spruit_sunrise.jpg'
PICTURE_CROP = '3950,1424,2048,1152'
RUNTIME_FILES = ('screening_room.gd', 'screening.gdshader', 'masking.gdshader')
PART_PATTERNS = ('*.bin', '*-lighting.res', '*-screen.res', 'layer-*.res', 'screening.json')
FAIL_MARKERS = ('SCRIPT ERROR', 'SHADER ERROR', 'ERROR:')
SOURCES = [
    {'asset': 'Velour Velvet', 'url': 'https://polyhaven.com/a/velour_velvet', 'authors': 'colormass (photography), Rico Cilliers (processing)',
     'license': 'CC0', 'maps': 'diff, nor_gl, ao (2K EXR)', 'used_for': 'seats, drapes, masking, ceiling'},
    {'asset': 'Dark Paneled Wood', 'url': 'https://polyhaven.com/a/dark_paneled_wood', 'authors': 'Dimitrios Savva',
     'license': 'CC0', 'maps': 'diff, nor_gl, ao (2K EXR)', 'used_for': 'wall panels'},
    {'asset': 'Carpet 012', 'url': 'https://ambientcg.com/view?id=Carpet012', 'authors': 'ambientCG',
     'license': 'CC0 1.0 (https://docs.ambientcg.com/license/)', 'maps': 'Color, NormalGL, AmbientOcclusion (2K PNG)', 'used_for': 'floor and stage carpet'},
]


def run_godot(stage, script, environment, name, render, timeout=3600):
    log = stage / (name + '.log')
    godot = [str(GODOT), '--path', str(stage), '--xr-mode', 'off', '--audio-driver', 'Dummy',
             '--rendering-method', 'mobile', '--log-file', str(log), '--script', script]
    env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS')}
    env.update(environment)
    env['XDG_DATA_HOME'] = str(stage / 'user-data')
    if render:
        env['VK_ICD_FILENAMES'] = LAVAPIPE
        args = ['chrt', '-i', '0', 'xvfb-run', '-a', '-s', '-screen 0 1920x1080x24'] + godot + ['--display-driver', 'x11', '--resolution', '64x64']
    else:
        args = ['chrt', '-i', '0'] + godot + ['--headless']
    result = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, timeout=timeout)
    text = log.read_text(errors='replace')
    print(text[-5000:])
    bad = [line for line in text.splitlines() if any(marker in line for marker in FAIL_MARKERS)]
    if result.returncode or bad:
        raise RuntimeError(name + ' failed: return code ' + str(result.returncode) + '; ' + ' | '.join(bad[:6]))
    return text


def is_part_file(path):
    return any(path.match(pattern) for pattern in PART_PATTERNS)


def stage_runtime(stage_room, clean):
    stage_room.mkdir(parents=True, exist_ok=True)
    for name in RUNTIME_FILES:
        shutil.copy2(ROOM / name, stage_room / name)
    if clean:
        for pattern in PART_PATTERNS:
            for stale in stage_room.glob(pattern):
                stale.unlink()
    for ambient in [PROJECT / 'cinema_ambient.gd'] + sorted(PROJECT.glob('cinema_ambient*.gdshader')):
        shutil.copy2(ambient, stage_room.parent / ambient.name)


def write_package(metadata):
    files = {f.name: {'bytes': f.stat().st_size, 'sha256': hashlib.sha256(f.read_bytes()).hexdigest()}
             for f in sorted(ROOM.iterdir()) if f.is_file() and f.name != 'package.json' and not f.name.endswith('.uid')}
    (ROOM / 'package.json').write_text(json.dumps({
        'schema': 1, 'revision': metadata['revision'], 'name': 'Screening Room',
        'status': 'development; not run on the headset yet',
        'geometry': 'authored metre-scale 3D; no panorama', 'triangles': metadata['triangles'],
        'static_meshes': len(metadata['parts']) + 1, 'source': 'rooms/screening/build_interior.py',
        'lighting': 'Cycles CPU bake of lamp light and screen light only; tiling albedo and normal maps at real scale',
        'sources': SOURCES, 'files': files}, indent=2) + '\n')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--bake', type=Path, required=True)
    p.add_argument('--install', action='store_true', help='Copy the packed bake into app/screening, write package.json and the thumbnail')
    p.add_argument('--skip-pack', action='store_true', help='Reuse the textures already packed in the stage')
    p.add_argument('--output', type=Path, help='Render folder (default .local/screening-preview/stage, or .local/screening-preview with --install)')
    p.add_argument('--stage', type=Path)
    p.add_argument('--no-picture', action='store_true', help='Dark panel on the preview screen instead of Spruit Sunrise')
    args = p.parse_args()
    bake = args.bake.resolve()
    bake.relative_to(ROOT.resolve())
    if args.install and args.skip_pack:
        raise SystemExit('--install needs a fresh pack; drop --skip-pack')
    stage = args.stage.resolve() if args.stage else STAGE
    stage.mkdir(parents=True, exist_ok=True)
    stage_room = stage / 'screening'
    output = args.output.resolve() if args.output else ROOT / ('.local/screening-preview' if args.install else '.local/screening-preview/stage')
    output.mkdir(parents=True, exist_ok=True)
    (stage / 'project.godot').write_text('config_version=5\n[application]\nconfig/name="Screening Room preview"\n'
                                         'config/use_custom_user_dir=true\nconfig/custom_user_dir_name="screening-preview"\n'
                                         '[rendering]\nrenderer/rendering_method="mobile"\ntextures/default_filters/use_nearest_mipmap_filter=false\n'
                                         '[display]\nwindow/size/viewport_width=64\nwindow/size/viewport_height=64\n')
    stage_runtime(stage_room, clean=not args.skip_pack)
    metadata = json.loads((bake / 'screening.json').read_text())
    if not args.skip_pack:
        shutil.copyfile(HERE / 'pack_textures.gd', stage / 'pack_textures.gd')
        run_godot(stage, 'res://pack_textures.gd', {'SCREENING_BAKE': str(bake), 'SCREENING_DEST': str(stage_room)}, 'pack', False)
        for name in ['screening.json'] + [q.name for q in bake.glob('*.bin')]:
            shutil.copyfile(bake / name, stage_room / name)
    elif not (stage_room / 'screening.json').exists():
        raise SystemExit('--skip-pack needs a previously packed stage')
    shutil.copyfile(HERE / 'preview.gd', stage / 'preview.gd')
    environment = {'SCREENING_PREVIEW_OUT': str(output)}
    if not args.no_picture and PICTURE.exists():
        environment.update(SCREENING_PREVIEW_PICTURE=str(PICTURE), SCREENING_PREVIEW_CROP=PICTURE_CROP)
    for key in ('SCREENING_PREVIEW_SHOTS', 'SCREENING_PREVIEW_AMBIENT_MODE', 'SCREENING_PREVIEW_AMBIENT_BRIGHTNESS'):
        if key in os.environ:
            environment[key] = os.environ[key]
    run_godot(stage, 'res://preview.gd', environment, 'render', True)
    if args.install:
        names = [q.name for q in stage_room.iterdir() if q.is_file() and is_part_file(q)]
        ROOM.mkdir(exist_ok=True)
        for stale in ROOM.iterdir():
            if stale.is_file() and is_part_file(stale):
                stale.unlink()
        for name in names:
            shutil.copyfile(stage_room / name, ROOM / name)
        write_package(metadata)
        (PROJECT / 'environments').mkdir(exist_ok=True)
        shutil.copyfile(output / 'screening_room-thumb.png', PROJECT / 'environments/screening_room-thumb.png')
        print('STAGE_INSTALLED', len(names), 'files into', ROOM, flush=True)
    print('STAGE_PREVIEW_OK', str(output), '(installed)' if args.install else '(stage-only; app project untouched)', flush=True)


if __name__ == '__main__':
    main()
