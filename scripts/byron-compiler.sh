#!/bin/sh
set -eu

driver=${0##*/}
case "$driver" in
    aarch64-linux-android30-clang|aarch64-linux-android30-clang++)
        exec "$SKYWARD_NDK_BIN/$driver" "$@" \
            "-ffile-prefix-map=$SKYWARD_SOURCE_DIR=/usr/src/skyward" \
            "-ffile-prefix-map=$CARGO_TARGET_DIR=/usr/src/skyward-target" \
            "-ffile-prefix-map=$SKYWARD_CARGO_HOME/registry=/usr/src/cargo-registry" \
            "-ffile-prefix-map=$ANDROID_NDK_HOME=/usr/src/android-ndk"
        ;;
    *)
        # Cargo supplies rustc as the first argument to RUSTC_WRAPPER.
        exec "$@" \
            "--remap-path-prefix=$SKYWARD_SOURCE_DIR=/usr/src/skyward" \
            "--remap-path-prefix=$CARGO_TARGET_DIR=/usr/src/skyward-target" \
            "--remap-path-prefix=$SKYWARD_CARGO_HOME/registry=/usr/src/cargo-registry" \
            "--remap-path-prefix=$ANDROID_NDK_HOME=/usr/src/android-ndk"
        ;;
esac
