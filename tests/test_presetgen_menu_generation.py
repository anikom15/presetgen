import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from presetgen import copy_shader_tree, generate_menu_shaders


def _write_text(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)


class PresetGenMenuShaderTests(unittest.TestCase):
    def test_generate_menu_shaders_deduplicates_by_signature(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_root = os.path.join(temp_dir, 'source')
            output_root = os.path.join(temp_dir, 'output')
            _write_text(os.path.join(source_root, 'menus', 'menu-base.slang'), '#version 450\n')
            _write_text(os.path.join(source_root, 'menus', 'parameters', 'alpha.inc'), '// alpha\n')
            _write_text(
                os.path.join(source_root, 'core.slang'),
                '#include "menus/parameters/alpha.inc"\n',
            )

            copy_shader_tree(source_root, output_root, lambda *args, **kwargs: None)
            pipeline = SimpleNamespace(data={'shaders': {'core': 'core'}})

            first = generate_menu_shaders(
                pipeline_objs=[pipeline],
                shader_root_abs=output_root,
                parameter_root_abs=os.path.join(output_root, 'menus', 'parameters'),
                shader_ext='.slang',
                preset_owner_name='first-preset',
                vprint=lambda *args, **kwargs: None,
            )
            second = generate_menu_shaders(
                pipeline_objs=[pipeline],
                shader_root_abs=output_root,
                parameter_root_abs=os.path.join(output_root, 'menus', 'parameters'),
                shader_ext='.slang',
                preset_owner_name='second-preset',
                vprint=lambda *args, **kwargs: None,
            )
            formatted = generate_menu_shaders(
                pipeline_objs=[pipeline],
                shader_root_abs=output_root,
                parameter_root_abs=os.path.join(output_root, 'menus', 'parameters'),
                shader_ext='.slang',
                preset_owner_name='formatted-preset',
                vprint=lambda *args, **kwargs: None,
                menu_shader_format='R8G8B8A8_UNORM',
            )

            self.assertEqual(first['with_ext'], second['with_ext'])
            self.assertNotEqual(first['with_ext'], formatted['with_ext'])
            manifest_path = os.path.join(output_root, 'menus', 'menu-manifest.json')
            with open(manifest_path, 'r', encoding='utf-8') as f:
                manifest = json.load(f)
            self.assertEqual(len(manifest['entries']), 2)

    def test_generate_menu_shaders_creates_distinct_files_for_distinct_includes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_root = os.path.join(temp_dir, 'source')
            output_root = os.path.join(temp_dir, 'output')
            _write_text(os.path.join(source_root, 'menus', 'menu-base.slang'), '#version 450\n')
            _write_text(os.path.join(source_root, 'menus', 'parameters', 'alpha.inc'), '// alpha\n')
            _write_text(os.path.join(source_root, 'menus', 'parameters', 'beta.inc'), '// beta\n')
            _write_text(
                os.path.join(source_root, 'core-a.slang'),
                '#include "menus/parameters/alpha.inc"\n',
            )
            _write_text(
                os.path.join(source_root, 'core-b.slang'),
                '#include "menus/parameters/beta.inc"\n',
            )

            copy_shader_tree(source_root, output_root, lambda *args, **kwargs: None)
            pipeline_a = SimpleNamespace(data={'shaders': {'core': 'core-a'}})
            pipeline_b = SimpleNamespace(data={'shaders': {'core': 'core-b'}})

            map_a = generate_menu_shaders(
                pipeline_objs=[pipeline_a],
                shader_root_abs=output_root,
                parameter_root_abs=os.path.join(output_root, 'menus', 'parameters'),
                shader_ext='.slang',
                preset_owner_name='preset-a',
                vprint=lambda *args, **kwargs: None,
            )
            map_b = generate_menu_shaders(
                pipeline_objs=[pipeline_b],
                shader_root_abs=output_root,
                parameter_root_abs=os.path.join(output_root, 'menus', 'parameters'),
                shader_ext='.slang',
                preset_owner_name='preset-b',
                vprint=lambda *args, **kwargs: None,
            )

            self.assertNotEqual(map_a['with_ext'], map_b['with_ext'])
            manifest_path = os.path.join(output_root, 'menus', 'menu-manifest.json')
            with open(manifest_path, 'r', encoding='utf-8') as f:
                manifest = json.load(f)
            self.assertEqual(len(manifest['entries']), 2)

    def test_generate_menu_shaders_is_thread_safe_for_shared_output(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_root = os.path.join(temp_dir, 'source')
            output_root = os.path.join(temp_dir, 'output')
            _write_text(os.path.join(source_root, 'menus', 'menu-base.slang'), '#version 450\n')
            _write_text(os.path.join(source_root, 'menus', 'parameters', 'alpha.inc'), '// alpha\n')
            _write_text(
                os.path.join(source_root, 'core.slang'),
                '#include "menus/parameters/alpha.inc"\n',
            )

            copy_shader_tree(source_root, output_root, lambda *args, **kwargs: None)
            pipeline = SimpleNamespace(data={'shaders': {'core': 'core'}})

            def run_one(idx):
                mapping = generate_menu_shaders(
                    pipeline_objs=[pipeline],
                    shader_root_abs=output_root,
                    parameter_root_abs=os.path.join(output_root, 'menus', 'parameters'),
                    shader_ext='.slang',
                    preset_owner_name=f'parallel-{idx}',
                    vprint=lambda *args, **kwargs: None,
                )
                return mapping['with_ext']

            with ThreadPoolExecutor(max_workers=8) as executor:
                generated = list(executor.map(run_one, range(24)))

            self.assertEqual(len(set(generated)), 1)
            manifest_path = os.path.join(output_root, 'menus', 'menu-manifest.json')
            with open(manifest_path, 'r', encoding='utf-8') as f:
                manifest = json.load(f)
            self.assertEqual(len(manifest['entries']), 1)
            generated_shader = os.path.join(output_root, generated[0].replace('/', os.sep))
            self.assertTrue(os.path.exists(generated_shader))

    def test_copy_shader_tree_preserves_existing_output_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_root = os.path.join(temp_dir, 'source')
            output_root = os.path.join(temp_dir, 'output')
            _write_text(os.path.join(source_root, 'common.slang'), '#version 450\n')
            _write_text(os.path.join(output_root, 'menus', 'menu-existing.slang'), '// keep\n')

            def run_copy(_):
                copy_shader_tree(source_root, output_root, lambda *args, **kwargs: None)

            with ThreadPoolExecutor(max_workers=6) as executor:
                list(executor.map(run_copy, range(16)))

            self.assertTrue(os.path.exists(os.path.join(output_root, 'common.slang')))
            self.assertTrue(os.path.exists(os.path.join(output_root, 'menus', 'menu-existing.slang')))

    def test_copy_shader_tree_recopies_when_content_changes_even_if_mtime_is_same(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_root = os.path.join(temp_dir, 'source')
            output_root = os.path.join(temp_dir, 'output')
            source_path = os.path.join(source_root, 'common.slang')
            output_path = os.path.join(output_root, 'common.slang')
            _write_text(source_path, 'original\n')
            os.makedirs(output_root, exist_ok=True)
            _write_text(output_path, 'original\n')
            os.utime(output_path, ns=(123456789, 123456789))
            os.utime(source_path, ns=(123456789, 123456789))

            _write_text(source_path, 'updated\n')
            copy_shader_tree(source_root, output_root, lambda *args, **kwargs: None)

            with open(output_path, 'r', encoding='utf-8') as fh:
                self.assertEqual(fh.read(), 'updated\n')

    def test_generate_menu_shaders_inlines_stock_menu_base_for_non_slang_extensions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_root = os.path.join(temp_dir, 'source')
            output_root = os.path.join(temp_dir, 'output')
            _write_text(
                os.path.join(source_root, 'menus', 'menu-base.slang'),
                '#version 450\nvoid main() {}\n',
            )
            _write_text(os.path.join(source_root, 'menus', 'parameters', 'alpha.inc'), '// alpha\n')
            _write_text(
                os.path.join(source_root, 'core.frag'),
                '#include "menus/parameters/alpha.inc"\n',
            )

            copy_shader_tree(source_root, output_root, lambda *args, **kwargs: None)
            pipeline = SimpleNamespace(data={'shaders': {'core': 'core.frag'}})
            mapping = generate_menu_shaders(
                pipeline_objs=[pipeline],
                shader_root_abs=output_root,
                parameter_root_abs=os.path.join(output_root, 'menus', 'parameters'),
                shader_ext='.frag',
                preset_owner_name='preset',
                vprint=lambda *args, **kwargs: None,
                menu_shader_format='R8G8B8A8_UNORM',
                include_debug_header=True,
            )

            generated_shader = os.path.join(output_root, mapping['with_ext'].replace('/', os.sep))
            with open(generated_shader, 'r', encoding='utf-8') as fh:
                contents = fh.read()
            self.assertIn('#pragma format R8G8B8A8_UNORM', contents)
            self.assertIn('#pragma parameter DEBUG_MENU_HEADER ', contents)
            self.assertIn('void main()', contents)
            self.assertNotIn('#include "menu-base.slang"', contents)
            self.assertNotIn('#include "menus/menu-base.slang"', contents)
            self.assertNotIn('#include "menus/menu-base.frag"', contents)

    def test_debug_header_follows_parameter_includes_and_updates_existing_shader(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            shader_root = os.path.join(temp_dir, 'shaders')
            parameters = os.path.join(shader_root, 'menus', 'parameters')
            _write_text(os.path.join(shader_root, 'menus', 'menu-base.slang'),
                        '#version 450\n#pragma stage vertex\n')
            _write_text(os.path.join(parameters, 'alpha.inc'), '// alpha\n')
            _write_text(os.path.join(parameters, 'beta.inc'), '// beta\n')
            _write_text(os.path.join(shader_root, 'core.slang'),
                        '#include "menus/parameters/beta.inc"\n'
                        '#include "menus/parameters/alpha.inc"\n')
            pipeline = SimpleNamespace(data={'shaders': {'core': 'core'}})

            def generate(include_debug_header):
                return generate_menu_shaders(
                    pipeline_objs=[pipeline],
                    shader_root_abs=shader_root,
                    parameter_root_abs=parameters,
                    shader_ext='.slang',
                    preset_owner_name='preset',
                    vprint=lambda *args, **kwargs: None,
                    include_debug_header=include_debug_header,
                )

            mapping = generate(True)
            path = os.path.join(shader_root, mapping['with_ext'].replace('/', os.sep))
            with open(path, 'r', encoding='utf-8') as f:
                contents = f.read()
            header = '#pragma parameter DEBUG_MENU_HEADER "=== Debug Menu ===" 0.0 0.0 0.0 0.0'
            lines = contents.splitlines()
            self.assertLess(lines.index('#include "parameters/alpha.inc"'), lines.index(header))
            self.assertLess(lines.index('#include "parameters/beta.inc"'), lines.index(header))
            self.assertLess(lines.index(header), lines.index('#pragma stage vertex'))
            self.assertEqual(lines.count(header), 1)

            old_lines = [line for line in lines if line != header]
            old_lines.insert(2, header)
            _write_text(path, '\n'.join(old_lines) + '\n')
            self.assertEqual(generate(True), mapping)
            with open(path, 'r', encoding='utf-8') as f:
                self.assertEqual(f.read(), contents)

            without_header = generate(False)
            without_path = os.path.join(shader_root, without_header['with_ext'].replace('/', os.sep))
            with open(without_path, 'r', encoding='utf-8') as f:
                self.assertNotIn(header, f.read())

    def test_main_automatically_prepends_menu_shader(self):
        repo_root = os.path.normpath(os.path.join(os.path.dirname(__file__), '..'))
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = os.path.join(temp_dir, 'out')
            cmd = [
                sys.executable,
                os.path.join(repo_root, 'presetgen.py'),
                '-i',
                os.path.join(repo_root, 'example_preset.json'),
                '-o',
                output_dir,
                '-c',
                os.path.join(repo_root, 'example_presetgen.json'),
            ]
            subprocess.run(cmd, check=True, capture_output=True, text=True)
            preset_out = os.path.join(output_dir, 'presets', 'professional', 'sfc.slangp')
            with open(preset_out, 'r', encoding='utf-8') as f:
                lines = [line.strip() for line in f.readlines() if line.strip()]
            self.assertIn('shader0 = ../../shaders/menus/', ''.join(lines))
            self.assertIn('alias0 = "Menu"', lines)
            menu_shader_ref = next(line.split(' = ', 1)[1] for line in lines if line.startswith('shader0 = '))
            menu_shader = os.path.normpath(os.path.join(os.path.dirname(preset_out), menu_shader_ref))
            with open(menu_shader, 'r', encoding='utf-8') as f:
                menu_shader_source = f.read()
            self.assertIn('#pragma format R8G8B8A8_UNORM', menu_shader_source)
            self.assertIn('#pragma parameter DEBUG_MENU_HEADER ', menu_shader_source)
            self.assertIn('layout(location = 0) in vec4 Position;', menu_shader_source)
            shaders_line = next(line for line in lines if line.startswith('shaders = '))
            shader_count = int(shaders_line.split('=', 1)[1].strip())
            shader_lines = [line for line in lines if line.startswith('shader') and line[6:7].isdigit() and ' = ' in line]
            self.assertEqual(len(shader_lines), shader_count)


if __name__ == '__main__':
    unittest.main()
