# 小米 17 Max 自用 Recovery 维护交接

## 当前版本

维护仓库为 `Andys1114/skyward-17series`，开发入口为默认分支 `main`。`v0.5.47-byron.2` 标签指向 `55bca98252ce347aae04c0959cf3a1c7be6643ad`，用于重建本次发布的镜像。适用机型为小米 17 Max（`byron`）。 [版本说明与验证记录](releases/v0.5.47-byron.2.md)

截至 2026 年 12 月 3 日，主机端通过 1,133 项测试，跳过 2 项外网探测。Android Release 已编译和打包，已核验 Android Boot v4、AVB Recovery 摘要、`byron` 配置、AArch64 可执行文件和 ZIP 内镜像的一致性。真机刷写、OTA 安装和 GitHub Actions 运行仍待验证。

镜像和 SHA-256 清单已放入仓库的版本目录。Release 目前是草稿，当前云环境的上传请求收到 `uploads.github.com` 的 HTTP 401。 [镜像下载目录](../images/v0.5.47-byron.2/) · [Release 草稿](https://github.com/Andys1114/skyward-17series/releases/tag/untagged-b781c6dcc205560a12a5)

## 源码和构建入口

| 项目 | 当前来源 |
| --- | --- |
| Rust 源码基线 | `kirklin/skyward` 的 `v0.5.0` 源码归档 |
| 小米 17 系列底包 | `mariusarva/skyward-17series` 的 `v0.5.47`，基于 `OS4.0.6.0.XPCCNXM` |
| 自用版源码改动 | [skyward-byron-personal-v0.5.47.patch](../patches/skyward-byron-personal-v0.5.47.patch)，含 Git 二进制补丁 |
| 构建和打包 | [build-byron-personal.sh](../scripts/build-byron-personal.sh) · [pack-byron-personal.py](../scripts/pack-byron-personal.py) |
| GitHub Actions | [Build byron personal recovery](../.github/workflows/build.yml)，手动触发，使用只读仓库权限并上传 Actions Artifact `skyward-byron-personal` |

历史移植审计和 `scripts/update-upstream.sh` 记录的是较早版本的 `pudding` 流程。维护本版时以表中的自用版补丁和构建脚本为准。 [历史移植审计](audit/README.md)

在 Linux x86_64 上准备 Git、curl、`flock`、Python 3.11+、`liblz4.so.1`、Android NDK r29（`29.0.14206865`）和 Rust 1.100.0。以下命令从仓库根目录运行。

```sh
rustup toolchain install 1.100.0 --profile minimal --target aarch64-linux-android
ANDROID_NDK_HOME=/path/to/android-ndk-r29 sh scripts/build-byron-personal.sh
(cd build/byron-personal/dist/0.5.47-byron.2 && sha256sum -c SHA256SUMS)
```

`BYRON_BUILD_DIR` 可指定缓存和产物目录，默认是 `build/byron-personal/`。构建脚本校验两个归档的 SHA-256 后再展开源码和打补丁，打包时替换底包中的 `system/bin/recovery`，验证完成后一起放入 `dist/<版本号>/`。同版本、同内容可以重跑。需要保留不同内容的构建时，使用独立的 `BYRON_BUILD_DIR` 比较，并为要发布的内容分配新版本号。

## 修改源码和迁移上游

仓库保存的是补丁。先从构建脚本校验过的归档重建源码，再修改展开目录。以下命令使用默认构建目录的缓存。

```sh
repo_dir=$(pwd)
source_dir=$(mktemp -d)
source_archive="${BYRON_BUILD_DIR:-$repo_dir/build/byron-personal}/upstream-v0.5.0.tgz"
patch_file="$repo_dir/patches/skyward-byron-personal-v0.5.47.patch"
tar -xzf "$source_archive" -C "$source_dir" --strip-components=1
git -C "$source_dir" init -q
git -C "$source_dir" add --all --force
base_tree=$(git -C "$source_dir" write-tree)
git -C "$source_dir" apply --whitespace=nowarn "$patch_file"
```

修改后从展开目录运行主机测试。主机需要 C/C++ 编译器、`lz4` 命令及可用的环回套接字。下面是本次验证使用的测试范围。

```sh
CARGO_TARGET_DIR="$repo_dir/build/byron-host-tests" \
  cargo +1.100.0 test --manifest-path "$source_dir/Cargo.toml" \
  --workspace --locked --no-fail-fast -- \
  --skip nothing_listening_reaches_nothing \
  --skip a_network_whose_server_says_nothing_falls_back_to_a_public_one
```

检查暂存文件后，以原始树为基线重新生成完整 Git 二进制补丁，并在第二份干净源码上验证它能应用。

```sh
git -C "$source_dir" add --all
git -C "$source_dir" diff --cached --stat "$base_tree"
candidate_patch=$(mktemp)
git -C "$source_dir" diff --cached --binary --no-renames "$base_tree" > "$candidate_patch"
check_dir=$(mktemp -d)
tar -xzf "$source_archive" -C "$check_dir" --strip-components=1
git -C "$check_dir" init -q
git -C "$check_dir" apply --check --whitespace=nowarn "$candidate_patch"
```

验证后将候选补丁放回仓库。迁移到新上游时，在新版本的干净源码上逐项移植，更新构建脚本中的归档地址、输入摘要和补丁路径。重点复核 OTA 与界面共用硬件 SKU、待验证快照的保护、分区写入检查及锁屏凭据处理。底包更新时也要重新核对 `byron` 配置和打包校验。

## 发布和验收

每次发版把通过验证的 `main` 提交与版本标签绑定。构建版本号、标签、附件名和版本说明要一致。将同一构建目录的 IMG、含同一 IMG 的 ZIP 与 `SHA256SUMS` 一起上传，再核对 GitHub 上的附件名称、大小和摘要。对于 `v0.5.47-byron.2`，使用已有草稿继续上传和发布。

| `v0.5.47-byron.2` 附件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `skyward-v0.5.47-byron.2-byron-personal.img` | 104857600 | `bad2ff89657479473f5ebb1b74b7ae5929a8acc00f4608e29aab8d12e84ecc01` |
| `skyward-v0.5.47-byron.2-byron-personal.zip` | 51019068 | `0a433c6fdebc0dfd52fba6409a39dac041803cfc6ef95410a380159b83bd87cb` |

真机验收时，记录 Recovery 版本、HyperOS 版本、当前槽位与脱敏日志。核对启动后的 `byron` 机型和手动解锁，检查对应机型 OTA 的安装确认、首次启动和快照合并。对该版本的备份、Root 回滚和无线传输约束，以版本说明为准。 [版本说明与验证记录](releases/v0.5.47-byron.2.md)
