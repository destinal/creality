import importlib.util
import tempfile
import unittest
from pathlib import Path

from configupdater import ConfigUpdater


REPOSITORY_ROOT = Path(__file__).parents[1]
FRAGMENTS = Path(__file__).parent / "fragments"
CONFIG_HELPER_PATH = REPOSITORY_ROOT / "tools" / "config-helper.py"
SPEC = importlib.util.spec_from_file_location("config_helper", CONFIG_HELPER_PATH)
config_helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(config_helper)


class OverrideCfgTest(unittest.TestCase):
    def test_deleted_entry_does_not_create_missing_section(self):
        updater = ConfigUpdater(
            strict=False,
            allow_no_value=True,
            space_around_delimiters=False,
            delimiters=(":", "="),
        )
        with (FRAGMENTS / "existing-section.cfg").open() as config_file:
            updater.read_file(config_file)

        updated = config_helper.override_cfg(
            updater,
            FRAGMENTS / "delete-entry-from-missing-section.cfg",
        )

        self.assertFalse(updated)
        self.assertFalse(updater.has_section("missing"))
        self.assertEqual(updater["existing"]["value"].value, "unchanged")


class ReplaceSectionValueTest(unittest.TestCase):
    @staticmethod
    def updater(config):
        updater = ConfigUpdater(
            strict=False,
            allow_no_value=True,
            space_around_delimiters=False,
            delimiters=(":", "="),
        )
        updater.read_string(config)
        return updater

    def assert_z_offset_follows_section(self, updater):
        rendered = str(updater)
        self.assertIn("[load_cell_probe]\nz_offset: 0.0\n", rendered)
        self.assertNotIn("[load_cell_probe]\n\nz_offset: 0.0\n", rendered)

    def test_adds_value_to_new_section_at_end_of_file(self):
        updater = self.updater("[printer]\nkinematics: corexy\n")
        config_helper.add_section(updater, "load_cell_probe")

        updated = config_helper.replace_section_value(
            updater, "load_cell_probe", "z_offset", "0.0"
        )

        self.assertTrue(updated)
        self.assert_z_offset_follows_section(updater)
        self.assertTrue(str(updater).endswith("[load_cell_probe]\nz_offset: 0.0\n\n"))

    def test_adds_value_to_new_section_before_save_config(self):
        updater = self.updater(
            "[printer]\n"
            "kinematics: corexy\n"
            "\n"
            "#*# <---------------------- SAVE_CONFIG ---------------------->\n"
            "#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.\n"
        )
        config_helper._normalise_save_config(updater)
        config_helper.add_section(updater, "load_cell_probe")

        updated = config_helper.replace_section_value(
            updater, "load_cell_probe", "z_offset", "0.0"
        )

        self.assertTrue(updated)
        self.assert_z_offset_follows_section(updater)
        self.assertLess(
            str(updater).index("z_offset: 0.0"),
            str(updater).index("SAVE_CONFIG"),
        )

    def test_adds_value_to_existing_section_at_end_of_file(self):
        for trailing_space in ("", "\n"):
            with self.subTest(trailing_space=bool(trailing_space)):
                updater = self.updater(f"[load_cell_probe]\n{trailing_space}")

                updated = config_helper.replace_section_value(
                    updater, "load_cell_probe", "z_offset", "0.0"
                )

                self.assertTrue(updated)
                self.assert_z_offset_follows_section(updater)

    def test_adds_value_to_existing_section_before_save_config(self):
        for section_space in ("", "\n"):
            with self.subTest(section_space=bool(section_space)):
                updater = self.updater(
                    "[load_cell_probe]\n"
                    f"{section_space}"
                    "#*# <---------------------- SAVE_CONFIG ---------------------->\n"
                    "#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.\n"
                )
                config_helper._normalise_save_config(updater)

                updated = config_helper.replace_section_value(
                    updater, "load_cell_probe", "z_offset", "0.0"
                )

                self.assertTrue(updated)
                self.assert_z_offset_follows_section(updater)
                self.assertLess(
                    str(updater).index("z_offset: 0.0"),
                    str(updater).index("SAVE_CONFIG"),
                )

    def test_adds_value_after_existing_options_and_before_trailing_space(self):
        updater = self.updater("[load_cell_probe]\nfoo: bar\n\n")

        updated = config_helper.replace_section_value(
            updater, "load_cell_probe", "z_offset", "0.0"
        )

        self.assertTrue(updated)
        self.assertEqual(
            str(updater),
            "[load_cell_probe]\nfoo: bar\nz_offset: 0.0\n\n",
        )

    def test_replaces_existing_value_without_moving_it(self):
        updater = self.updater(
            "[load_cell_probe]\nz_offset: 1.5\nreference_tare_counts: -100101\n\n"
        )

        updated = config_helper.replace_section_value(
            updater, "load_cell_probe", "z_offset", "0.0"
        )

        self.assertTrue(updated)
        self.assertEqual(
            str(updater),
            "[load_cell_probe]\nz_offset: 0.0\nreference_tare_counts: -100101\n\n",
        )

    def test_handles_trailing_space_with_incorrect_container(self):
        updater = self.updater("[load_cell_probe]\n\n")
        section = updater["load_cell_probe"]
        # Reproduce the ownership mismatch reported by ConfigUpdater in the
        # installer traceback while keeping the block in the section structure.
        section.last_block._container = updater

        updated = config_helper.replace_section_value(
            updater, "load_cell_probe", "z_offset", "0.0"
        )

        self.assertTrue(updated)
        self.assert_z_offset_follows_section(updater)


class UncommentTest(unittest.TestCase):
    @staticmethod
    def updater(path=FRAGMENTS / "commented-entries.cfg"):
        updater = ConfigUpdater(
            strict=False,
            allow_no_value=True,
            space_around_delimiters=False,
            delimiters=(":", "="),
        )
        with path.open() as config_file:
            updater.read_file(config_file)
        return updater

    def test_a_commented_entry_is_set_in_its_place(self):
        updater = self.updater()

        updated = config_helper.replace_section_value(
            updater, "gcode_macro _POOP_VARS", "variable_min_z", "30", uncomment=True
        )

        self.assertTrue(updated)
        self.assertIn(
            "variable_purge_loc_xy             : -99, -99    # (x,y) Location of where to purge\n"
            "variable_min_z                    : 30        # Minimum Z for travel to and from purge\n"
            "# Choose a Y within the printer's travel range.\n"
            "# variable_safe_loc_y             : <Y>\n",
            str(updater),
        )
        self.assertEqual(updater["gcode_macro _POOP_VARS"]["variable_min_z"].value.split()[0], "30")

    def test_a_commented_entry_after_other_comment_lines_keeps_them(self):
        updater = self.updater()

        config_helper.replace_section_value(
            updater, "gcode_macro _POOP_VARS", "variable_safe_loc_y", "212", uncomment=True
        )

        self.assertIn(
            "# variable_min_z                  : 0         # Minimum Z for travel to and from purge\n"
            "# Choose a Y within the printer's travel range.\n"
            "variable_safe_loc_y               : 212\n"
            "variable_purge_spd                : 6.5       # Speed, in mm/s, of the purge.\n",
            str(updater),
        )

    def test_an_unaligned_commented_entry(self):
        updater = self.updater()

        config_helper.replace_section_value(
            updater, "gcode_macro _POOP_VARS", "variable_purge_length_modifier", "0.6", uncomment=True
        )

        self.assertIn("variable_purge_length_modifier     : 0.6\n", str(updater))
        self.assertNotIn("#variable_purge_length_modifier", str(updater))

    def test_examples_for_another_section_are_not_taken(self):
        updater = self.updater()

        config_helper.replace_section_value(
            updater, "gcode_macro _PARK_VARS", "variable_safe_loc_y", "212", uncomment=True
        )

        rendered = str(updater)
        self.assertIn("# variable_safe_loc_y     : 250\n", rendered)
        self.assertEqual(updater["gcode_macro _PARK_VARS"]["variable_safe_loc_y"].value.strip(), "212")

    def test_an_entry_holding_the_value_is_left_as_it_is(self):
        updater = self.updater()
        before = str(updater)

        updated = config_helper.replace_section_value(
            updater, "gcode_macro _POOP_VARS", "variable_purge_spd", "6.5", uncomment=True
        )

        self.assertFalse(updated)
        self.assertEqual(str(updater), before)

    def test_a_changed_value_keeps_the_comment(self):
        updater = self.updater()

        updated = config_helper.replace_section_value(
            updater, "gcode_macro _POOP_VARS", "variable_purge_loc_xy", "148, 225.3", uncomment=True
        )

        self.assertTrue(updated)
        self.assertIn(
            "variable_purge_loc_xy             : 148, 225.3  # (x,y) Location of where to purge\n",
            str(updater),
        )

    def test_without_uncomment_a_new_entry_is_appended(self):
        updater = self.updater()

        config_helper.replace_section_value(updater, "gcode_macro _POOP_VARS", "variable_min_z", "30")

        rendered = str(updater)
        self.assertIn("# variable_min_z                  : 0 ", rendered)
        self.assertIn("variable_min_z: 30\n", rendered)

    def test_patches_apply_once(self):
        updater = self.updater()
        patch = FRAGMENTS / "commented-entries-patch.cfg"

        self.assertTrue(config_helper.override_cfg(updater, patch, uncomment=True))
        once = str(updater)
        self.assertFalse(config_helper.override_cfg(updater, patch, uncomment=True))

        self.assertEqual(str(updater), once)
        self.assertEqual(once.count("variable_min_z "), 2)
        self.assertNotIn("# variable_min_z ", once.split("[gcode_macro _PARK_VARS]")[0])
        reread = self.updater()
        reread.read_string(once)
        self.assertEqual(reread["gcode_macro _PARK_VARS"]["variable_min_z"].value.split()[0], "30")


class AddMacrosTest(unittest.TestCase):
    PATCH = (
        "[gcode_macro _LEAVE]\n"
        "description: Leave the chute\n"
        "gcode:\n"
        "  {% if 'y' in printer.toolhead.homed_axes %}\n"
        "    G1 Y212\n"
        "  {% endif %}\n"
    )

    def apply(self, tmp, add_macros):
        updater = ConfigUpdater(
            strict=False,
            allow_no_value=True,
            space_around_delimiters=False,
            delimiters=(":", "="),
        )
        updater.read_string("[gcode_macro _VARS]\nvariable_a: 1\n")
        patch = Path(tmp) / "patch.cfg"
        patch.write_text(self.PATCH)
        updated = config_helper.override_cfg(updater, patch, add_macros=add_macros)
        return updated, str(updater)

    def test_a_missing_macro_is_skipped_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            updated, rendered = self.apply(tmp, False)
        self.assertFalse(updated)
        self.assertNotIn("_LEAVE", rendered)

    def test_a_missing_macro_is_added_with_add_macros(self):
        with tempfile.TemporaryDirectory() as tmp:
            updated, rendered = self.apply(tmp, True)
        self.assertTrue(updated)
        self.assertTrue(rendered.endswith("\n\n" + self.PATCH) or rendered.endswith("\n\n" + self.PATCH + "\n"))


if __name__ == "__main__":
    unittest.main()
