#!/bin/sh
# Sets up AFC (the AFC Klipper add-on) for Creality's K1 Series CFS Upgrade Kit, the way a person
# would by hand: clone AFC, install the unit with AFC's own installer, then set this printer's
# values directly in AFC's files from k1/patches/afc/<mmu>/ (and the few printer.cfg / start_end.cfg
# changes, which SimpleAF's config overrides keep across updates).
#
# AFC's installer is used without its menus: k1/afc-bridge.py calls the function its install menu
# calls (install_afc) with the menu's choices for the unit and the kit's toolhead sensor pin, as
# AFC's own tests do. AFC is cloned at the newest commit of its DEV branch; --afc-branch /
# --afc-ref pick another. Those are AFC's internal names: if they have changed, nothing is changed,
# and the script says so and names the AFC commit it was last tested with (AFC_TESTED_REF).
#
# The unit fed through the kit's tool head:
#   cfs   a Creality CFS on the kit's USB cable (default)
#   htlf  an HTLF; its board, motors and buffer are the owner's build: set them in AFC's unit file
#
# Running it again is safe: an installed AFC keeps its unit and settings; AFC is linked into Kalico
# again (AFC's own functions, through k1/afc-bridge.py) and the kit's values are applied again.
#
# Run it again after Simple AF's installer.sh --reinstall (or --kalico, switching from Klipper):
# they clone Kalico anew, without AFC's links in klippy/extras, and Kalico then stops with "Section
# 'afc' is not a valid config section" until this script has linked AFC into it again. installer.sh
# knows nothing of AFC; --update and --kalico-branch keep Kalico's checkout, and so AFC's links.
#
# Usage: /usr/data/pellcorp/k1/install-cfs.sh [--mmu cfs|htlf] [--afc-branch BRANCH] [--afc-ref COMMIT]
#   --afc-branch  clone this branch of AFC instead of DEV (its newest commit, unless --afc-ref too)
#   --afc-ref     use this AFC commit; for an AFC cloned already, its checkout is moved to it

AFC_REPO=https://github.com/AFCProject/AFC-Klipper-Add-On.git
# the Creality CFS unit is only on AFC's DEV branch so far
AFC_BRANCH=DEV
# the AFC commit k1/afc-bridge.py was last tested with (DEV, 2026-11-29): named when AFC has changed
AFC_TESTED_REF=3ea43436fd31c7abff7601c0ae0b8193bc971480
AFC_DIR=/usr/data/AFC-Klipper-Add-On
CONFIG_DIR=/usr/data/printer_data/config
CONFIG_HELPER=/usr/data/pellcorp/tools/config-helper.py
AFC_INSTALL_LOG=/usr/data/printer_data/logs/afc-install.log
AFC_BRIDGE=/usr/data/pellcorp/k1/afc-bridge.py

mmu=cfs
afc_branch=
afc_ref=
while [ $# -gt 0 ]; do
  if [ "$1" = "--mmu" ] && [ -n "$2" ]; then
    mmu=$2
    shift 2
  elif [ "$1" = "--afc-branch" ] && [ -n "$2" ]; then
    afc_branch=$2
    shift 2
  elif [ "$1" = "--afc-ref" ] && [ -n "$2" ]; then
    afc_ref=$2
    shift 2
  else
    echo "Usage: $0 [--mmu cfs|htlf] [--afc-branch BRANCH] [--afc-ref COMMIT]"
    exit 1
  fi
done

MODEL=$(/usr/bin/get_sn_mac.sh model 2> /dev/null)
if [ "$MODEL" = "CR-K1" ] || [ "$MODEL" = "K1C" ] || [ "$MODEL" = "K1 SE" ]; then
  model=k1
elif [ "$MODEL" = "CR-K1 Max" ]; then
  model=k1m
else
  echo "FATAL: The K1 CFS upgrade kit is for the K1, K1C, K1 SE and K1 Max, not for $MODEL"
  exit 1
fi

if [ ! -f /usr/data/pellcorp.done ]; then
  echo "FATAL: Install Simple AF first"
  exit 1
fi

PATCHES=/usr/data/pellcorp/k1/patches/afc/$mmu
if [ "$mmu" = "cfs" ]; then
  unit_key=CFS
  unit_section="AFC_CFS"
elif [ "$mmu" = "htlf" ]; then
  unit_key=HTLF
  unit_section="AFC_HTLF"
else
  echo "FATAL: Unknown --mmu $mmu, one of: cfs, htlf"
  exit 1
fi
if [ ! -f $PATCHES/AFC_Macro_Vars.cfg.$model ]; then
  echo "FATAL: There are no CFS kit values for your printer ($MODEL) yet"
  exit 1
fi

# is a [<unit_section> ...] configured in AFC's files?
unit_configured() {
  grep -qs "^\[$unit_section " $CONFIG_DIR/AFC/*.cfg
}

# the Python AFC's installer runs with (AFC's include/py_installer.sh): Kalico's, else python3 or
# python, 3.8 or newer
afc_python() {
  local python
  for python in /usr/share/klippy-env/bin/python $HOME/klippy-env/bin/python python3 python; do
    if command -v $python > /dev/null 2>&1 && \
        $python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2> /dev/null; then
      command -v $python
      return 0
    fi
  done
  return 1
}

# k1/afc-bridge.py with AFC's Python and paths; its output goes to the log
afc_bridge() {
  # where this run starts in the log, for afc_bridge_failed
  afc_log_start=$(cat $AFC_INSTALL_LOG 2> /dev/null | wc -l)
  echo "--- $(date) afc-bridge.py $1 (AFC $(git -C $AFC_DIR rev-parse --short HEAD))" >> $AFC_INSTALL_LOG
  $AFC_PYTHON $AFC_BRIDGE "$@" --afc $AFC_DIR --klipper /usr/data/klipper --config $CONFIG_DIR >> $AFC_INSTALL_LOG 2>&1
}

# why the bridge failed, and what to do
afc_bridge_failed() {
  local code=$1
  tail -n +$((afc_log_start + 1)) $AFC_INSTALL_LOG | tail -20
  if [ $code -eq 3 ]; then
    echo "ERROR: AFC's installer in $AFC_DIR (commit $(git -C $AFC_DIR rev-parse --short HEAD)) is not what k1/afc-bridge.py"
    echo "ERROR: was tested with: AFC $AFC_TESTED_REF. To use that AFC, run:"
  else
    echo "ERROR: If AFC changed since the commit this was tested with, try that one:"
  fi
  echo "  $0 --mmu $mmu --afc-ref $AFC_TESTED_REF"
}

install_afc() {
  echo "INFO: Installing AFC for the $unit_key (AFC's installer, log in $AFC_INSTALL_LOG) ..."
  # the toolhead sensor is the kit's, as the patch for AFC_Hardware.cfg has it
  local pin=$($CONFIG_HELPER --file $PATCHES/AFC_Hardware.cfg --get-section-entry "AFC_extruder extruder" pin_tool_start)
  afc_bridge install --unit $unit_key --sensor-pin "$pin"
  local code=$?
  if [ $code -ne 0 ] || [ ! -f $CONFIG_DIR/AFC/AFC.cfg ] || ! unit_configured; then
    afc_bridge_failed $code
    echo "ERROR: AFC's installer did not set up the $unit_key"
    return 1
  fi
  return 0
}

# patch file -> the file it applies to: AFC's own file when there is one, else Simple AF's
patch_target() {
  local name=$1
  name=${name%.$model}
  if [ -f $CONFIG_DIR/AFC/$name ]; then
    echo $CONFIG_DIR/AFC/$name
  elif [ -f $CONFIG_DIR/$name ]; then
    echo $CONFIG_DIR/$name
  fi
}

apply_patch() {
  local patch=$1
  local target=$(patch_target $(basename $patch))
  if [ -z "$target" ]; then
    echo "ERROR: $(basename $patch) has no file to apply to in $CONFIG_DIR/AFC or $CONFIG_DIR"
    return 1
  fi
  # a section AFC's installer did not write (e.g. a renamed unit) must not be added half empty
  if [ "$(dirname $target)" = "$CONFIG_DIR/AFC" ]; then
    $CONFIG_HELPER --file $patch --sections | while read -r section; do
      case "$section" in
        "gcode_macro _CFS_LEAVE_PURGE") ;;
        *) $CONFIG_HELPER --file $target --section-exists "$section" || { echo "ERROR: [$section] is not in $target"; exit 1; } ;;
      esac
    done || return 1
  fi
  echo "INFO: Applying $(basename $patch) to $target"
  $CONFIG_HELPER --file $target --patches $patch --uncomment --add-macros --quiet
}

AFC_PYTHON=$(afc_python)
if [ -z "$AFC_PYTHON" ]; then
  echo "FATAL: AFC's installer needs Python 3.8 or newer, which was not found"
  exit 1
fi

if [ ! -d $AFC_DIR/.git ]; then
  # DEV's newest commit, unless another branch or commit was asked for
  echo "INFO: Cloning AFC (${afc_branch:-$AFC_BRANCH}${afc_ref:+ at $afc_ref}) ..."
  git clone -b ${afc_branch:-$AFC_BRANCH} $AFC_REPO $AFC_DIR || exit $?
  # with --afc-ref the branch stays checked out (moved back to the commit), so AFC's own updates still work
  if [ -n "$afc_ref" ] && ! git -C $AFC_DIR reset -q --hard $afc_ref; then
    echo "FATAL: AFC has no commit $afc_ref"
    rm -rf $AFC_DIR
    exit 1
  fi
elif [ -n "$afc_ref" ]; then
  echo "INFO: Moving AFC's checkout in $AFC_DIR to $afc_ref ..."
  git -C $AFC_DIR rev-parse -q --verify "$afc_ref^{commit}" > /dev/null || git -C $AFC_DIR fetch -q origin || exit $?
  git -C $AFC_DIR reset -q --keep $afc_ref || exit $?
elif [ -n "$afc_branch" ]; then
  echo "WARNING: AFC is cloned already ($AFC_DIR): --afc-branch is only used for a new clone"
fi
# AFC's documentation refers to ~/AFC-Klipper-Add-On
ln -sf $AFC_DIR /root

if [ ! -f $CONFIG_DIR/AFC/AFC.cfg ]; then
  install_afc || exit 1
elif ! unit_configured; then
  echo "FATAL: AFC is installed without a $unit_key unit ([$unit_section ...] in $CONFIG_DIR/AFC): add it with AFC's installer first"
  exit 1
else
  echo "INFO: AFC is installed: its unit and settings are kept, AFC is linked into Kalico and the kit's values are applied again"
  afc_bridge relink || {
    afc_bridge_failed $?
    echo "ERROR: AFC could not be linked into Kalico"
    exit 1
  }
fi

if [ "$mmu" = "cfs" ] && [ ! -e /dev/serial/by-id/usb-1a86_USB_Serial-if00-port0 ]; then
  echo "WARNING: The CFS kit's USB cable (/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0) is not plugged in"
fi

# every model's file first, then this model's
for patch in $(ls $PATCHES/*.cfg) $(ls $PATCHES/*.cfg.$model); do
  apply_patch $patch || exit 1
done

echo "INFO: Restarting Kalico ..."
sudo systemctl restart klipper
exit 0
