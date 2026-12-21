# Tomato Novel Downloader Mobile（安卓 APK / iOS IPA 套壳）

[![Upstream](https://img.shields.io/badge/Upstream-%40zhongbai2333%2FTomato--Novel--Downloader-blue?logo=github)](https://github.com/zhongbai2333/Tomato-Novel-Downloader)

> **应用显示名**：`番茄小说下载器`。**项目名**为 Tomato Novel Downloader Mobile，仅 GitHub 仓库、文档、工程名和发布产物使用新名字，App 桌面名称和界面品牌保持原样。
>
> **项目版本**：当前为 `v1.0.1`，独立于上游内核版本（上游仍为 `v2.5.2`）。仓库根目录的 `VERSION` 是版本号唯一来源；后续每次修改都会递增版本号（如 `v1.0.1`、`v1.0.2`）并重新构建发布，不再沿用上游版本号。

> **上游项目**：本项目基于 [@zhongbai2333](https://github.com/zhongbai2333) 的 **[Tomato-Novel-Downloader](https://github.com/zhongbai2333/Tomato-Novel-Downloader)**（v2.5.2，Rust 重写版番茄小说下载器）改造而来。核心下载引擎、Web UI、配置格式均来自上游，本仓库只做 Android / iOS 移动端封装与自动构建，版权与主要功劳归上游作者所有。原项目支持 Windows / Linux / macOS / Android 命令行，本项目让它能在手机上以 App 形式直接使用。

## 下载安装包

| 平台 | 文件 | 说明 |
| --- | --- | --- |
| Android | [`releases/TomatoNovelDownloaderMobile-Android-v1.0.1.apk`](releases/TomatoNovelDownloaderMobile-Android-v1.0.1.apk) | 约 8.5 MB，内置 arm64-v8a + armeabi-v7a 官方核心，固定签名可直接安装（Android 8.0+） |
| iOS | [`releases/TomatoNovelDownloaderMobile-iOS-v1.0.1-unsigned.ipa`](releases/TomatoNovelDownloaderMobile-iOS-v1.0.1-unsigned.ipa) | 约 6.1 MB，arm64，**未签名**，需用 Sideloadly / AltStore / SideStore 自签安装（iOS 15+） |

两个文件同时保存在仓库 `releases/` 目录和 `build-latest` Release 附件里，每次推送 `main` 自动重新构建并覆盖更新。

把 [zhongbai2333/Tomato-Novel-Downloader](https://github.com/zhongbai2333/Tomato-Novel-Downloader)（v2.5.2，Rust 重写版）封装成手机 App：

- **Android**：WebView 套壳，内置官方 Android 原生二进制（`TomatoNovelDownloader-Android_arm64 / arm32`），App 启动时在本地 `127.0.0.1:18423` 拉起 `--server` Web UI，用 WebView 打开；前台服务保活，下载文件保存到系统「下载/TomatoNovel」。
- **iOS**：把上游源码编译为 iOS 静态库（`aarch64-apple-ios`），暴露 `tomato_ios_start()` C 接口，Swift WKWebView 套壳 App 进程内启动本地 axum 服务；未签名 IPA，需要自签（Sideloadly / AltStore / SideStore 等）。

## 目录结构

```
.
├── .github/workflows/build.yml   # 自动构建 APK + 未签名 IPA，产物发布到 build-latest Release
├── android/                      # Android 套壳工程（Gradle 8.7 + AGP 8.5.2，无第三方依赖）
├── ios/                          # iOS 套壳工程（XcodeGen 生成 Xcode 工程）
│   ├── project.yml
│   ├── App/                      # Swift 源码、Info.plist、桥接头文件
│   └── rust/ios_ffi.rs           # Rust 侧 FFI 入口（注入上游源码）
├── releases/                     # 最近一次构建的 APK / IPA（由 Actions 自动提交更新）
├── VERSION                       # 项目自身版本号（当前 1.0.1，独立于上游内核版本）
├── mobile/mobile.css             # 移动端界面适配样式（iOS 追加进 app.css，Android 注入 WebView）
├── scripts/make_icons.py         # 生成 iOS AppIcon 与 Android 各密度启动图标
├── scripts/apply_version.py      # 同步 / 递增项目版本号（--bump 自动递增 patch）
├── scripts/build_android_appjs.py# 生成安卓兼容的 app.js 并写入项目版本号
├── scripts/search_ux_patch.py    # 双端搜索加载状态与结果反馈补丁
├── scripts/prepare_ios_rust.py   # 把上游 main.rs 改造成 lib + FFI 的补丁脚本
└── README.md
```

## 构建（GitHub Actions）

推送到 `main` 后自动运行 `.github/workflows/build.yml`：

| Job | Runner | 产物 |
| --- | --- | --- |
| `android` | `ubuntu-latest` | `TomatoNovelDownloaderMobile-Android-v1.0.1.apk`（arm64-v8a + armeabi-v7a，固定发布密钥签名，可直接安装并覆盖升级） |
| `ios` | `macos-15` | `TomatoNovelDownloaderMobile-iOS-v1.0.1-unsigned.ipa`（arm64，未签名） |

成功产物会更新到仓库 `releases/` 目录和 `build-latest` 正式 Release（Latest）的 Assets；App 图标由 `scripts/make_icons.py` 在构建时生成并自动提交；失败时 Job 会自动创建 Issue 附带日志尾部。

### 版本号规则

- 上游内核版本由 Workflow 的 `TND_VERSION` 固定（当前 `v2.5.2`），只用于下载上游源码与官方二进制。
- 项目自身版本由仓库根目录 `VERSION` 管理，当前 `1.0.1`；Android `versionName/versionCode`、iOS `MARKETING_VERSION/CURRENT_PROJECT_VERSION`、App 状态页版本号、APK/IPA 文件名和 Release 标题全部跟随它。
- **之后每次修改项目，都先执行 `python3 scripts/apply_version.py --bump` 递增版本号**（`1.0.1 → 1.0.2 → 1.0.3 …`），再推送构建；Release 会自动清理旧版本资产，只保留当前版本 APK / IPA。

### Android 实现要点

- 官方 Android 二进制从上游 Release 下载并校验 SHA-256，重命名为 `jniLibs/<abi>/libTomatoCore.so` 打包；`useLegacyPackaging=true` + `extractNativeLibs=true` 保证它被解压到 `nativeLibraryDir` 并可直接 `exec`（Android 10+ 的 W^X 限制只针对可写目录）。
- `ProcessBuilder` 启动参数：`--server --data-dir <filesDir>/tomato`，工作目录为 `filesDir`；环境变量 `CARGO=1` 让上游跳过启动时的 GitHub 自更新检查，`TOMATO_WEB_ADDR=127.0.0.1:18423`，`TMPDIR` 指向 App 缓存目录。
- `ServerService`：`dataSync` 类型前台服务 + Partial WakeLock，退后台/息屏时保持服务与下载运行。
- `DownloadHelper`：接管 WebView 的下载链接（带 WebView Cookie），保存到公共下载目录 `Download/TomatoNovel`（Android 10+ 走 MediaStore）。
- 启动图标：`mipmap-anydpi-v26` 自适应图标 + 各密度 PNG（`ic_launcher / ic_launcher_round / ic_launcher_foreground`），由 `scripts/make_icons.py` 生成，桌面必定显示图标。
- 固定签名：仓库内置 `android/app/tomato-release.jks.b64`，Gradle 构建时解码为固定密钥签名 APK，后续版本签名一致，可直接覆盖安装；首次从旧的临时签名版本切换到该版本需要卸载一次。
- 移动端界面：`mobile/mobile.css` 作为 asset 打进 APK，`MainActivity` 在页面加载完成后注入，侧边栏变为顶部胶囊导航，长路径/URL 自动换行，表格在卡片内横向滚动，输入框 16px 防止聚焦缩放。
- 搜索交互：`scripts/search_ux_patch.py` 为双端补上「搜索中…」按钮状态、加载行、结果数量/耗时与失败提示，并防止连续点击时旧结果覆盖新结果。
- 最小系统 Android 8.0（API 26）。

### iOS 实现要点

- 上游 `src/main.rs` → `src/lib.rs`，暴露 `cli_main_from(args)`；新增 `src/ios_ffi.rs`（`tomato_ios_start(data_dir)` 起 `--server` 线程）；Cargo 增加 `[lib] crate-type = ["rlib", "staticlib"]`。
- 构建使用 `Cargo_no_official.toml`（`no-official-api` 模式）+ `docker` feature（禁用自更新）。⚠️ **上游默认的 `official-api` 依赖是非开源的 `Tomato-Novel-Official-API` crate，公开源码无法编译官方 API 模式**。因此 iOS 版：
  - 目录/书籍信息：网页解析可用；
  - 搜索：由 `prepare_ios_rust.py` 的公共搜索接口回退提供，可用；
  - 正文：需在 Web UI「配置 → 完整配置 → 第三方 API → 正文 API 地址」里填入可用的第三方 `api_endpoints` 才能下载；
  - 不能用的功能不再显示：设置中已移除官方 API 开关、段评、评论图片/头像、有声书、下载后自动打开和旧版 CLI UI；状态页的「检查封装版更新」改为检查本仓库 GitHub Release 的 `build-info.txt`，自更新按钮隐藏。
  - Android 版内置的是官方预编译二进制，不受此限制，搜索/正文开箱即用。
- 启动图标：`App/Assets.xcassets/AppIcon.appiconset` 提供完整尺寸 AppIcon（含 1024×1024），已开启 `ASSETCATALOG_COMPILER_APPICON_NAME=AppIcon` 并在 Info.plist 写入 `CFBundleIconName`，修复安装后桌面无图标的问题。
- 移动端界面：`prepare_ios_rust.py` 会把 `mobile/mobile.css` 追加到上游 `app.css` 再编译进静态库并打上 `tnm-ios` 标记，iOS 上直接生效，不再有文字溢出屏幕。
- Swift 侧：App 启动后调 `tomato_ios_start(Documents 路径)`，轮询 `http://127.0.0.1:18423/` 就绪后 WKWebView 加载；`Content-Disposition: attachment` 响应交给 `WKDownload` 保存到 Documents；Info.plist 开启 `UIFileSharingEnabled` / `LSSupportsOpeningDocumentsInPlace`，可在「文件」App 中查看。

## 本地构建

```bash
# Android（需 JDK 17 + Android SDK + Gradle 8.7+）
cd android
# 先把官方二进制放到 app/src/main/jniLibs/{arm64-v8a,armeabi-v7a}/libTomatoCore.so
gradle assembleRelease

# iOS（需 macOS + Xcode + Rust）
# 见 .github/workflows/build.yml 的 ios job 步骤
```

## 安装与签名

- **APK**：直接安装即可。首次从旧临时签名版本切换到本版本时需先卸载旧版一次；之后同一签名可直接覆盖升级。部分手机需要允许「安装未知来源应用」。
- **IPA**：未签名包不能直接安装，用 Sideloadly / AltStore / SideStore 等自签工具注入 Apple ID 后安装（免费账号 7 天需续签，付费开发者账号 1 年）。

## 免责声明

本项目仅为学习 Rust 网络爬虫 / 移动端封装技术之用途。下载内容仅供个人阅读，请勿传播；一切版权与法律责任由使用者自行承担，与上游作者及本项目无关。上游代码采用 MIT 许可。
