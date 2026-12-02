#!/usr/bin/env python3
# The bridge between k1/install-cfs.sh and AFC's installer (the AFC Klipper add-on).
#
# AFC's installer takes a unit's choices only from its menus. The menus then call one plain
# function, install_afc(), and AFC's own tests call it directly. This script calls it the same
# way: with the choices the install menu starts with for the unit, the toolhead sensor pin, the
# menu's default toggles, and a prompter that stops the install if AFC asks anything. Once AFC is
# installed it only links AFC into Klipper again with AFC's own functions (after Simple AF's
# --reinstall cloned Kalico again), and leaves AFC's config alone.
#
# These are AFC's internal names, not a published interface. All of them are looked up and their
# arguments checked before anything is changed; when one has changed the script exits with 3 and
# changes nothing, and install-cfs.sh names the AFC commit it was tested with.
#
#   afc-bridge.py install --afc DIR --klipper DIR --config DIR --unit CFS|HTLF --sensor-pin PIN
#   afc-bridge.py relink --afc DIR --klipper DIR --config DIR

import argparse
import inspect
import sys
import time
import traceback
from pathlib import Path

AFC_CHANGED = 3


class AfcChanged(Exception):
    pass


class Asked(Exception):
    pass


class NeverAsk:
    """AFC's Prompter: nothing is answered, a question stops the install"""

    def ask(self, prompt):
        raise Asked(f"AFC's installer asked: {prompt.strip()}")


def checked(func, *args, **kwargs):
    """func, once it is known to take these arguments"""
    try:
        inspect.signature(func).bind(*args, **kwargs)
    except TypeError as exc:
        raise AfcChanged(f"{func.__module__}.{func.__name__}{inspect.signature(func)}: {exc}")
    return lambda: func(*args, **kwargs)


def set_field(obj, name, value):
    if not hasattr(obj, name):
        raise AfcChanged(f"{type(obj).__name__} has no field {name}")
    setattr(obj, name, value)


def afc_context(args):
    from installer.platform_core.context import Context

    ctx = Context.create(Path(args.afc), printer_config_dir=Path(args.config),
                         klipper_dir=Path(args.klipper))
    # what AFC's startup checks decide (a ZIP download is not a git install), without its prompt
    set_field(ctx, "git_install", (Path(args.afc) / ".git").is_dir())
    ctx.afc_file, ctx.afc_config_dir, ctx.klipper_extra_path  # the paths used below
    return ctx


def prepare_install(args):
    """the install, checked: what AFC's install menu does for the unit, then install_afc()"""
    from installer.install_flow.install import InstallOptions, install_afc
    from installer.platform_core.console import Console
    from installer.platform_core.system import CommandRunner
    from installer.platform_core.toggles import default_toggles
    from installer.unit_registry.registry import UNIT_TYPES
    from installer.unit_registry.selection import UnitSelection

    ctx = afc_context(args)
    units = [unit for unit in UNIT_TYPES if unit.key == args.unit]
    if not units:
        raise AfcChanged(f"no {args.unit} unit in installer.unit_registry.registry.UNIT_TYPES")
    unit = units[0]
    # picking the unit in the menu
    sel = UnitSelection(installation_type=unit.display_name, unit_name=unit.default_name)
    unit.on_select(sel)
    # the options screen: a toolhead sensor (not ramming), and its pin
    if sel.toolhead_sensor != "Sensor":
        set_field(sel, "toolhead_sensor", "Sensor")
        unit.after_sensor_change(sel)
    set_field(sel, "toolhead_sensor_pin", args.sensor_pin)
    options = InstallOptions(selection=sel, toggles=default_toggles())
    return ctx, checked(install_afc, ctx, Console(), NeverAsk(), CommandRunner(), options)


def prepare_relink(args):
    """the relink, checked: AFC's links into Klipper and its Moonraker entry, as install_afc()
    makes them, and the repair of an old __init__.py link that AFC's update does first"""
    from installer.install_flow.install import _update_moonraker_config
    from installer.platform_core.console import Console
    from installer.platform_core.klipper_links import (
        check_init_symlink, exclude_from_klipper_git, link_extensions)
    from installer.platform_core.system import CommandRunner

    ctx = afc_context(args)
    runner = CommandRunner()
    steps = [checked(check_init_symlink, ctx, runner), checked(link_extensions, ctx)]
    if ctx.git_install:
        steps += [checked(exclude_from_klipper_git, ctx, Console()),
                  checked(_update_moonraker_config, ctx, runner)]
    return ctx, steps


def install(args, ctx, install_afc):
    if ctx.afc_file.exists():
        print(f"ERROR: AFC is installed already ({ctx.afc_file})")
        return 1
    config = ctx.afc_config_dir
    was_there = config.exists()
    try:
        print(install_afc())
    except Exception:
        traceback.print_exc(file=sys.stdout)
        print(f"ERROR: AFC's install of the {args.unit} did not finish")
        # an AFC.cfg would make install-cfs.sh take it as installed next time
        if not was_there and config.exists():
            aside = config.with_name(f"AFC.incomplete.{time.strftime('%Y%m%d%H%M%S')}")
            config.rename(aside)
            print(f"ERROR: What it wrote of {config} is in {aside}")
        return 1
    return 0


def relink(args, ctx, steps):
    if not ctx.afc_file.exists():
        print(f"ERROR: AFC is not installed ({ctx.afc_file})")
        return 1
    try:
        for step in steps:
            problem = step()
            if isinstance(problem, str):  # link_extensions: no Klipper extras directory
                print(f"ERROR: {problem}")
                return 1
    except Exception:
        traceback.print_exc(file=sys.stdout)
        print(f"ERROR: Linking AFC into {ctx.klipper_extra_path} did not finish")
        return 1
    print(f"AFC linked into {ctx.klipper_extra_path}, its config left as it is")
    return 0


def main():
    parser = argparse.ArgumentParser(description="AFC's installer without its menus")
    parser.add_argument("action", choices=["install", "relink"])
    parser.add_argument("--afc", required=True, help="AFC's checkout")
    parser.add_argument("--klipper", required=True, help="Klipper's (Kalico's) checkout")
    parser.add_argument("--config", required=True, help="the printer's config directory")
    parser.add_argument("--unit", help="install: AFC's key for the unit (CFS, HTLF, ...)")
    parser.add_argument("--sensor-pin", help="install: the toolhead filament sensor's pin")
    args = parser.parse_args()
    if args.action == "install" and not (args.unit and args.sensor_pin):
        parser.error("install needs --unit and --sensor-pin")

    sys.path.insert(0, args.afc)
    if args.action == "install":
        prepare, run = prepare_install, install
    else:
        prepare, run = prepare_relink, relink
    # nothing is changed until run()
    try:
        ctx, work = prepare(args)
    except (AfcChanged, ImportError, AttributeError, TypeError) as exc:
        print(f"ERROR: AFC's installer has changed: {type(exc).__name__}: {exc}")
        print("ERROR: Nothing was changed")
        return AFC_CHANGED
    return run(args, ctx, work)


if __name__ == "__main__":
    sys.exit(main())
