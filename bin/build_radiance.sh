#!/usr/bin/env bash
#
# build_radiance.sh -- configure, build and install Radiance into ~/.radiance.
#
#   build_radiance.sh                 build (4 jobs) + install
#   build_radiance.sh -j 8            more parallelism
#   build_radiance.sh --test          run the fast tests before installing
#   build_radiance.sh --clean         wipe the build tree first (full rebuild)
#   build_radiance.sh --no-install    build only, leave ~/.radiance alone
#   build_radiance.sh --no-hip        host CPU backend, no device kernels
#   build_radiance.sh --gpu-arch      specify gpu architecture ex. gfx1201
#   build_radiance.sh --debug         CMAKE_BUILD_TYPE=Debug
#   build_radiance.sh --force         install even with a radiance process running
#
# Environment overrides: REPO, PREFIX, BUILD_DIR, JOBS.
#
# Two things this script is deliberate about:
#
#  1. The install prefix is passed on *every* configure, not just the first. Radiance compiles the
#     plugin search path in from CMAKE_INSTALL_PREFIX, so a tree configured with some other prefix
#     installs to the wrong place and loads plugins from there (README, "Build from Source").
#
#  2. It will not install while a radiance process is running, unless you say --force. Installing
#     replaces the binaries and the plugin .so files under the prefix; a live server has them
#     mapped, so the copy fails partway (or, worse, succeeds and leaves a half-old/half-new tree).
#     Stop llama-swap, or wait for the model to unload, first.
#
# This does not call the repo's ./build.sh: that one always runs the fast tests and never installs,
# and it does not pass an install prefix. Same cmake underneath, minus the surprises.
#
set -euo pipefail

REPO=${REPO:-$HOME/radiance}
PREFIX=${PREFIX:-$HOME/.radiance}
BUILD_DIR=${BUILD_DIR:-$REPO/build}
JOBS=${JOBS:-4}

CLEAN=0
DO_INSTALL=1
DO_TEST=0
FORCE=0
CMAKE_ARGS=()

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'build_radiance: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        -j|--jobs)     shift; JOBS=${1?--jobs needs a number} ;;
        -j*)           JOBS=${1#-j} ;;
        --clean|-c)    CLEAN=1 ;;
        --test)        DO_TEST=1 ;;
        --no-install)  DO_INSTALL=0 ;;
        --no-hip)      CMAKE_ARGS+=(-DRAD_WITH_HIP=OFF) ;;
        --debug)       CMAKE_ARGS+=(-DCMAKE_BUILD_TYPE=Debug) ;;
        --force)       FORCE=1 ;;
        --gpu-arch)    shift; CMAKE_ARGS+=(-DRAD_GPU_TARGETS=${1?--gpu-arch needs an argument ex. gfx1201}) ;;
        # Prints this file's own header comment, so help cannot drift from the code below it.
        -h|--help)     awk 'NR>2 {if (!/^#/) exit; sub(/^# ?/, ""); print}' "$0"; exit 0 ;;
        *)             die "unknown option $1 (try --help)" ;;
    esac
    shift
done

[ -d "$REPO" ]        || die "no such repo: $REPO"
[ -f "$REPO/CMakeLists.txt" ] || die "$REPO is not the radiance tree"
command -v cmake >/dev/null || die "cmake not found"
command -v ninja >/dev/null || die "ninja not found"

VERSION=$(sed -n 's/^project(radiance VERSION \([0-9.]*\).*/\1/p' "$REPO/CMakeLists.txt" | head -1)
GITREF=$(git -C "$REPO" describe --tags --always --dirty 2>/dev/null || echo unknown)

say "radiance $VERSION ($GITREF)"
say "repo $REPO -> prefix $PREFIX, $JOBS job(s)"

# ------------------------------------------------------------------ running server guard
if [ "$DO_INSTALL" = 1 ]; then
    running=$(pgrep -x radiance 2>/dev/null || true)
    if [ -n "$running" ]; then
        printf 'A radiance process is running (pid%s):\n' \
            "$(echo "$running" | sed 's/^/ /' | paste -sd, -)"
        ps -o pid=,etime=,rss= -p "$(echo "$running" | paste -sd, -)" 2>/dev/null \
            | awk '{printf "  pid %s  up %s  rss %.1f GB\n", $1, $2, $3/1048576}'
        if [ "$FORCE" != 1 ]; then
            if [ -t 0 ]; then
                printf 'Installing over it can fail partway or leave a mixed tree.\n'
                printf 'Stop it (llama-swap will restart it), then re-run. Install anyway? [y/N] '
                read -r answer
                case "$answer" in
                    y|Y|yes|YES) ;;
                    *) die "not installing; stop the server and re-run, or pass --force" ;;
                esac
            else
                die "refusing to install with a radiance process running; stop it first or pass --force"
            fi
        else
            printf '%s\n' '--force given, installing anyway.'
        fi
    fi
fi

# ------------------------------------------------------------------ configure
# The prefix goes on the command line every time, so --clean (or a tree configured elsewhere by
# hand) still lands in $PREFIX. RAD_GPU_TARGETS is left to the tree's own detection: hipcc plus an
# enumerated card gives that card's architecture, which is what you want on the box you build on.
say "configuring"
[ "$CLEAN" = 1 ] && rm -rf "$BUILD_DIR"
cmake -S "$REPO" -B "$BUILD_DIR" -G Ninja \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    "${CMAKE_ARGS[@]}"

# ------------------------------------------------------------------ build
say "building with $JOBS job(s)"
start=$SECONDS
cmake --build "$BUILD_DIR" -j "$JOBS"
printf 'built in %dm%02ds\n' $((SECONDS - start) / 60) $((SECONDS - start) % 60)

# ------------------------------------------------------------------ tests
if [ "$DO_TEST" = 1 ]; then
    say "fast tests"
    ctest --test-dir "$BUILD_DIR" -L '^fast$' -j2 --no-tests=error --output-on-failure
fi

# ------------------------------------------------------------------ install
if [ "$DO_INSTALL" != 1 ]; then
    say "done (no install; binaries are in $BUILD_DIR/bin)"
    exit 0
fi

say "installing to $PREFIX"
cmake --install "$BUILD_DIR"

# ------------------------------------------------------------------ verify
say "verifying"
printf '%s\n' "$VERSION ($GITREF)" > "$PREFIX/VERSION"
# rad-info reads the search path compiled in at configure time: this is the check that the install
# really is the one the binaries look for, and that the plugins are all there for this GPU.
"$PREFIX/bin/rad-info" --plugins 2>&1 | head -8
printf '\ninstalled %s files under %s\n' \
    "$(find "$PREFIX" -type f | wc -l)" "$PREFIX"
