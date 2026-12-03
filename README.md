# Skyward for Xiaomi 17 series

## 小米 17 Max 自用版

`0.5.47-byron.2` 供小米 17 Max（`byron`）使用。OTA 安装器与界面共用硬件 SKU 对应的配置，继续检查更新包的 `pre-device`。Skyward 更新检查指向 `Andys1114/skyward-17series`。 [版本说明与验证记录](docs/releases/v0.5.47-byron.2.md) · [维护交接](docs/HANDOFF.md)

已校验的 Recovery 镜像和 SHA-256 清单可从仓库下载。 [镜像下载目录](images/v0.5.47-byron.2/)

源码补丁以 kirklin/skyward v0.5.0 为基线，包含上游公开的 v0.5.47 改动和机型校验修复。公开补丁缺少 `blobs.rs` 和 `crypto_note.rs`。此分支补齐 protector 选择，按机型配置保留 Weaver 路径，并将解密诊断写入内核日志。

在 Linux x86_64 上准备 Rust 1.100.0 的 `aarch64-linux-android` 目标、Android NDK r29、Python 3.11+、`liblz4.so.1` 和 `flock`，然后运行下列命令。

```sh
ANDROID_NDK_HOME=/path/to/android-ndk-r29 sh scripts/build-byron-personal.sh
```

脚本校验上游源码归档和原始 v0.5.47 镜像的 SHA-256，重新编译并替换 ramdisk 中的 Recovery 可执行文件。校验完成后，IMG、ZIP 和 `SHA256SUMS` 会一起出现在 `build/byron-personal/dist/0.5.47-byron.2/`。GitHub Actions 的手动构建也使用同一脚本，产物可从运行记录下载。

升级到 `0.5.47-byron.2` 后，Recovery 解锁需手动输入锁屏凭据。恢复 EFS 需要带有本机设备绑定的备份，恢复 Boot 或 System 只可写入备份时的原槽位。Root 回滚以 Recovery 私有目录中的记录为准；以前存在共享存储里的回滚记录无法用于回滚。`0.5.47-byron.1` 的旧镜像和校验文件可继续单独保存。

小米 17 系列可用的 Skyward recovery：**解密 data + 刷第三方包/官改包 + 双系统**都通。

**一个镜像支持五台机器**，运行时按 `ro.boot.hardware.sku` 自己选配置。

基于 [kirklin/skyward](https://github.com/kirklin/skyward) v0.5.0（GPL-3.0）自编译。

## 支持机型

| codename | 机型 | 马达 | 安全元件 |
| --- | --- | --- | --- |
| `pudding` | Xiaomi 17 | qcom-hv-haptics | ST54 |
| `pandora` | 17 Pro | qcom-hv-haptics | NXP |
| `popsicle` | 17 Pro Max | Cirrus CS40L26 | NXP |
| `byron` | 17 Max | qcom-hv-haptics | 待确认 |
| `nezha` | 17 Ultra | qcom-hv-haptics | 待确认 |

镜像里带五份 `device-<sku>.toml`，开机按 SKU 选；日志第一行会写明选了哪份：

```
the configuration for popsicle is /skyward/device-popsicle.toml
```

## 解密：真根因

pudding 长期解不开，报 `IWeaver is not running` 或
`the call failed in the driver with error -2147483646`。

**根因不在密码、权限或协议**：pudding 的 eSE 是 ST54，接口 `/dev/st54spi_gpio`，
而 recovery 的 `[modules] load` 里只有 `stm_nfc_i2c`、**没有 `stm_st54se_gpio`**。于是

```
android.hardware.secure_element-service.qti: STM device node /dev/st54spi_gpio does not exist
```

eSE 不出现 → OMAPI 空转 → Thales weaver 注册不上 → 只能退回 gatekeeper；
而 gatekeeper 在这批机器上对安全世界的调用**永远回 `[255,255,255,255,…]`**
（`header length 4294967295`），同一毫秒内侧的 keymint 却能拿到真版本 ——
200 / 900 / 1800 ms 重试、先用 keymint 预热 TA，全都救不回来。

补上驱动后整条链走通：

```
stm_st54se_gpio → eSE1 → se_omapi → weaver(Thales / NXP) → weaver_first 解 sp
```

**gatekeeper 全程不参与**，约 4.8 秒解开。17 Pro Max 走 NXP 那条（`nxp-nci`）同样通。

**不再需要「先去系统里重设一次锁屏密码」。**

## 其它已修

- **背屏机型触控**：17 Pro / 17 Pro Max 有背屏，枚举时先到的常是背屏那块；原来
  「第一个 direct+multitouch 就当主屏」，改成比坐标范围面积，大的那块才是主屏
- **震动**：17PM 的 CS40L26 需要 ramdisk 里有 `cs40l26*` 十个固件，否则 probe 失败、
  根本没有 force-feedback 设备；它只收自带波形（`custom_len = 2`、`[bank, index]`），
  播放时长看 `replay.length`，强度走 `FF_GAIN`。震动初始化失败也**不再拦 UI**
  （曾因一个 `?` 导致黑屏）
- **点哪都震**：松手时只要这一下真做成了什么，就补一次马达轻点，不再只有返回键有
- **首页出厂布局**：置顶 WiFi 与 Skyward 更新，两栏「刷机备份 / 文件模块 / 系统设置」，
  其余六条在「其他」；每栏的图标与颜色也定好，点「恢复默认顺序」即回到这套
- **手势密码**：解密页给九宫格；凭据按 AOSP 的 `patternToByteArray` 算，即点号加字符
  `'1'`（`"1258"` 的 ASCII），与 PIN 同一种形式；换过锁屏方式的机器会挑**同一 handle
  的兄弟** blob，不再串到上一个 handle 上
- **开机 0.4 秒黑屏**：解锁页壁纸原来是 4 MB 原图，改成缩到 540×1200 存 PNG（约 139 KB），
  换壁纸与升级都会自动重生成
- **界面接「前景」**：Toast、下拉面板、文件列表都跟随主题色；文件管理页（含路径条）
  统一用主题卡片色作整页背景，滚动时不再出现壁纸图案重复
- **大壁纸保护**：原图超过屏幕两倍先降采样，内存降到约 1/4

## 安装

zip 就是镜像，recovery 的「版本更新」页可直接用；也可解出 img 用 fastboot 刷 recovery 分区。

首次从旧版本升级（仓库改名前的那几版）需要手动刷一次——旧版的更新检查写的是
`mariusarva/skyward-pudding`，改名后 GitHub 返回 301，它不跟随重定向。这一版起指向新仓库，
以后能在 rec 里直接升级。

### 更新包怎么命名

更新检查按文件名挑包：先找 `skyward-<tag>-<机型代号>-…zip`（给这台机器单独做的那份），
找不到再找 `skyward-<tag>-17series-…zip`（系列包，一个包五台机器用，运行时按
`ro.boot.hardware.sku` 选配置）。两份都在时取机型名那份。

所以**每个版本只挂一份 `17series`**（v0.5.33 起就是这么发的）。v0.5.31 那一版还额外挂过
`pudding` 名，是给 ≤ v0.5.30 的旧版过渡用的——它们的更新检查只认机型代号。

## 源码与补丁

`patches/` 下按版本放补丁。v0.5.24 那份是**相对 v0.5.23 树的增量**（87 文件）；
完整复现需要先打 v0.5.22 的全量补丁（相对上游 v0.5.0）再依次叠加。

## 已知问题

- 文件管理页背景是**整页单色**（主题卡片色），不透出壁纸——这是为了消掉滚动时的
  图案重复而做的取舍，只影响观感，不影响刷机与解密
- `byron` / `nezha` 的安全元件类型尚未确认（三种驱动都加载着，实际用哪条要看真机日志）

## 授权

GPL-3.0，与上游一致。
