#!/bin/sh
set -eu

repo=$(cd "$(dirname "$0")/.." && pwd)
build_dir=${BYRON_BUILD_DIR:-"$repo/build/byron-personal"}
release=0.5.47-byron.3
: "${ANDROID_NDK_HOME:?Set ANDROID_NDK_HOME to Android NDK r29}"
ndk=$(cd "$ANDROID_NDK_HOME" && pwd)
bin="$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin"
if ! grep -qx 'Pkg.Revision = 29.0.14206865' "$ndk/source.properties" ||
    [ ! -x "$bin/aarch64-linux-android30-clang" ]; then
    echo "Android NDK r29 (Linux x86_64) not found in $ndk" >&2
    exit 1
fi

mkdir -p "$build_dir"
build_dir=$(cd "$build_dir" && pwd)
# The cached downloads and Cargo's final executable are shared by builds.
exec 9>"$build_dir/.build.lock"
flock 9

download() (
    file=$1
    url=$2
    checksum=$3
    if [ ! -f "$file" ]; then
        part=$(mktemp "$file.part.XXXXXX")
        trap 'rm -f "$part"' EXIT
        trap 'exit 1' HUP INT TERM
        curl -fL --retry 3 -o "$part" "$url"
        printf '%s  %s\n' "$checksum" "$part" | sha256sum -c -
        mv "$part" "$file"
    fi
    printf '%s  %s\n' "$checksum" "$file" | sha256sum -c -
)

upstream="$build_dir/upstream-v0.5.0.tgz"
base="$build_dir/recovery-v0.5.47.zip"
download "$upstream" https://codeload.github.com/kirklin/skyward/tar.gz/refs/tags/v0.5.0 \
    b602c65cf72299f5647ca81417d73abbd772dd3f05d91cb48a5b64204c2ad3eb
download "$base" https://github.com/mariusarva/skyward-17series/releases/download/v0.5.47/skyward-v0.5.47-17series-OS4.0.6.0.XPCCNXM.zip \
    2548ac526625f48f90927b18de6dc4aab1ec04ace155ecccc0d7f40286f261cd

source_dir=$(mktemp -d "$build_dir/src.XXXXXX")
trap 'rm -rf "$source_dir"' EXIT
trap 'exit 1' HUP INT TERM
tar xzf "$upstream" -C "$source_dir" --strip-components=1
git -C "$source_dir" init -q
git -C "$source_dir" apply --whitespace=nowarn "$repo/patches/skyward-byron-personal-v0.5.47.patch"

export SKYWARD_RELEASE="$release"
export CARGO_TARGET_DIR="$build_dir/target/byron-mapped"
export SKYWARD_SOURCE_DIR="$source_dir"
export SKYWARD_NDK_BIN="$bin"
SKYWARD_CARGO_HOME=$(realpath -m -- "${CARGO_HOME:-$HOME/.cargo}")
export SKYWARD_CARGO_HOME
export ANDROID_NDK_HOME="$ndk"

# Keep the changing physical paths out of both the binary and Cargo's
# hashed Rust flags. The wrapper adds the mappings to each compiler call.
export RUSTC_WRAPPER="$repo/scripts/byron-compiler.sh"
tools="$CARGO_TARGET_DIR/compiler"
mkdir -p "$tools"
for driver in aarch64-linux-android30-clang aarch64-linux-android30-clang++; do
    ln -sf "$RUSTC_WRAPPER" "$tools/$driver"
done
export CC_aarch64_linux_android="$tools/aarch64-linux-android30-clang"
export CXX_aarch64_linux_android="$tools/aarch64-linux-android30-clang++"
export AR_aarch64_linux_android="$bin/llvm-ar"
export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$bin/aarch64-linux-android30-clang"
(cd "$source_dir" && cargo +1.100.0 build --locked --release -p skyward --target aarch64-linux-android)

python3 "$repo/scripts/pack-byron-personal.py" "$base" \
    "$CARGO_TARGET_DIR/aarch64-linux-android/release/skyward" "$build_dir/dist" "$release" \
    --byron-config "$source_dir/devices/byron.toml"
