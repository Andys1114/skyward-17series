#!/bin/sh
# 移植旧 pudding 版本。RAMDISK 为解开的原始 ramdisk，BASE_IMAGE 为对应的原始 recovery IMG。
# RAMDISK=/path/to/ramdisk BASE_IMAGE=/path/to/orig.img sh scripts/update-upstream.sh v0.3.0
# 手工解决冲突后，在相同环境中用 --build-only <tag> 继续。
# Android C/C++ 编译器与 Cargo 链接器由调用环境配置。
set -eu
export TZ=Asia/Shanghai

mode=prepare
if [ "${1:-}" = --build-only ]; then
    mode=build
    shift
fi
if [ "$#" -ne 1 ]; then
    echo "用法：RAMDISK=/path/to/ramdisk BASE_IMAGE=/path/to/orig.img $0 [--build-only] <tag>" >&2
    exit 2
fi
tag=$1
case "$tag" in
    *[!A-Za-z0-9._-]*|'') echo "无效 tag: $tag" >&2; exit 2 ;;
    v[0-9]*) ;;
    *) echo "tag 必须以 v 和版本号开头" >&2; exit 2 ;;
esac
: "${RAMDISK:?请指定解开的 ramdisk 目录}" "${BASE_IMAGE:?请指定原始 recovery IMG}"
ramdisk=$(realpath -e -- "$RAMDISK")
base=$(realpath -e -- "$BASE_IMAGE")
[ -f "$base" ] && [ -f "$ramdisk/system/bin/recovery" ] || {
    echo "底图或 ramdisk/system/bin/recovery 缺失" >&2; exit 1
}
root=$(cd "$(dirname "$0")/.." && pwd -P)
src="$root/build/skyward-${tag#v}"
out="$root/build/out"
mkdir -p "$out"
exec 9>"$out/.$tag.lock"
flock 9
if [ "$mode" = prepare ] && { [ -e "$src" ] || [ -L "$src" ]; }; then
    echo "源码目录已存在：$src。保留人工修改，请在处理完补丁后用 --build-only $tag 继续。" >&2
    exit 1
fi
if [ "$mode" = build ] && [ ! -f "$src/Cargo.toml" ]; then
    echo "找不到可继续构建的源码：$src" >&2
    exit 1
fi
for tool in cargo cpio lz4; do command -v "$tool" >/dev/null || { echo "缺少 $tool" >&2; exit 1; }; done
python3 "$root/scripts/avbwrap.py" --base "$base" selftest
stage=$(mktemp -d "$out/.pack.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
trap 'exit 1' HUP INT TERM

if [ "$mode" = prepare ]; then
    patch_file=$(printf '%s\n' "$root"/patches/skyward-pudding-*.patch | sort -V | tail -n 1)
    [ -f "$patch_file" ] || { echo "找不到 pudding 补丁" >&2; exit 1; }
    mkdir -p "$root/build/upstream"
    tarball="$root/build/upstream/skyward-$tag.tar.gz"
    if [ ! -f "$tarball" ]; then
        curl -fL --retry 3 -o "$stage/upstream.tgz" "https://codeload.github.com/kirklin/skyward/tar.gz/refs/tags/$tag"
        tar -tzf "$stage/upstream.tgz" >/dev/null
        mv -- "$stage/upstream.tgz" "$tarball"
    fi
    mkdir "$stage/source"
    tar xzf "$tarball" -C "$stage/source" --strip-components=1
    mv -T -- "$stage/source" "$src"
    cd "$src"
    if ! patch --batch --forward -p1 --dry-run < "$patch_file" > "$stage/patch.log" 2>&1; then
        cat "$stage/patch.log" >&2
        printf '请在 %s 手工移植 %s，完成后用 --build-only %s 继续。\n' "$src" "$patch_file" "$tag" >&2
        exit 1
    fi
    patch --batch --forward -p1 < "$patch_file"
fi

cd "$src"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$src/target}"
cargo build --release -p skyward --target aarch64-linux-android
binary="$CARGO_TARGET_DIR/aarch64-linux-android/release/skyward"
[ -x "$binary" ] || { echo "没有产出二进制：$binary" >&2; exit 1; }

cp -a -- "$ramdisk" "$stage/ramdisk"
dest=$(realpath -e -- "$stage/ramdisk/system/bin/recovery")
case "$dest" in
    "$stage/ramdisk/"*) ;;
    *) echo "ramdisk 中的 Recovery 路径指向暂存目录之外" >&2; exit 1 ;;
esac
install -m 755 "$binary" "$dest"
cd "$stage/ramdisk"
find . -print0 > "$stage/entries"
LC_ALL=C sort -z -o "$stage/entries" "$stage/entries"
cpio --null -o -H newc --owner=0:0 --reproducible < "$stage/entries" > "$stage/ramdisk.cpio"
lz4 -l -12 "$stage/ramdisk.cpio" "$stage/ramdisk.lz4"
python3 "$root/scripts/avbwrap.py" --base "$base" "$stage/ramdisk.lz4" "$stage/recovery.img"
image="$out/skyward-pudding-$tag.img"
mv -- "$stage/recovery.img" "$image"
sha256sum "$image"
