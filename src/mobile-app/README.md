# 嗨趣 手机 App

Flutter 工程，第一版只出安卓包。方案在 `docs/superpowers/specs/2026-12-29-mobile-app-design.md`，设计稿在 `docs/designs/mobile_app_202612/`。

## 环境

| 工具 | 版本 |
| --- | --- |
| Flutter | 3.50.4（Dart 3.14.4） |
| JDK | Temurin 17.0.21 |
| 安卓 SDK | 平台 36 和 35、build-tools 36.0.0、NDK 28.2.13676358、CMake 3.22.1（平台 35 和 CMake 是 `path_provider` 带的 `jni` 要的） |
| 安卓模拟器 | `haiqu_a36`（安卓 16，arm64） |

全部装在 `~/development`，每个终端先跑：

```sh
source ~/development/env.sh
```

## 跑起来

```sh
emulator -avd haiqu_a36 -no-snapshot -no-boot-anim -no-audio
adb reverse tcp:8080 tcp:8080
flutter run
```

App 默认连 `http://127.0.0.1:8080`，`adb reverse` 把它接到电脑上的 8080。不要用 `10.0.2.2`，后端会拒。模拟器重启以后 `adb reverse` 要再跑一次。用完 `adb emu kill`。

## 功能

底部四个标签：待办、工作台、助手、我的。每个功能是 `lib/features/` 下的一个模块，在 `lib/app/feature_registry.dart` 登记自己认得的入口和去向；有哪些入口、待办里有什么，由服务器按权限给。

| 模块 | 做什么 |
| --- | --- |
| `outsourcing` 外发 | 看丝印、车缝的外发单（列表、只看超期、搜索、单子详情）；在丝印厂登记拉货，在车缝单上登记发料（裁床直发）和回货 |
| `wages` 工价审批 | 看等我批的工价，批准或者退回；怎么显示、轮到谁都由服务器给 |
| `assistant` 助手 | 底部的一个标签，开通了的人才有：提问、看回答、停止、看以前的对话，和电脑上是同一份对话 |

拉货、发料、回货发出去之前先存在手机上，有了准信才删，一个人同时只存一笔。没收到结果就关掉的那一笔，再打开 App 或再进这三张表单时先问服务器登记上没有（`lib/features/outsourcing/pending_record.dart`）。三张表单共用 `record_form.dart`、`record_form_page.dart`。

助手带路给的是电脑端的地址。手机上有哪一页，由那个模块在自己的 `module.dart` 里登记 `webPaths`；没登记的，按钮后面写“在电脑上办”。

## 检查

```sh
flutter analyze
flutter test
dart run tool/check_styles.dart
dart run tool/gen_tokens.dart --check
```

- 颜色、字号、间距、圆角只在 `design/tokens.json` 改，改完跑 `dart run tool/gen_tokens.dart`。
- 页面（`lib/features/`）只拼 `lib/design/components/` 的组件，`check_styles.dart` 会查。
- 样子有意改了，跑 `flutter test --update-goldens` 换掉 `test/goldens/` 的基准图，换之前和设计稿并排看。
- 截图里出现方块，是测试字体里没有这个字，照 `tool/subset_test_font.py` 开头写的重做一份。

## 出包

调试包（连本机，不给人用）：

```sh
flutter build apk --debug
```

正式包要带正式站地址，只许 HTTPS：

```sh
flutter build apk --release --dart-define=API_BASE=https://正式站地址
```

正式包的签名还没配，签名文件和密码不进仓库。
