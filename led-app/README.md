# LedTest —— Kivy 安卓 APK

一个 LED 控制端的模板工程，代码写好后不用在本地装 SDK/NDK，交给 GitHub Actions 出 APK。

## 目录

```
led-app/
├─ main.py                       # 全部代码（Python + 内嵌 KV 布局）
├─ buildozer.spec                # 打包配置
├─ .gitignore
└─ .github/
   └─ workflows/
      └─ build.yml               # Actions 自动打包
```

## 桌面预览（改 UI 时用，不用打包）

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install kivy==2.3.1
python main.py
```

Windows 上会自动加载 `C:\Windows\Fonts\msyh.ttc` 当中文字体。

## 上传并出 APK

```bash
cd led-app
git init
git add .
git commit -m "init kivy led app"
git branch -M main
git remote add origin https://github.com/<你的账号>/<仓库名>.git
git push -u origin main
```

push 之后 Actions 自动开始跑；也可以到仓库 **Actions → Build Kivy APK → Run workflow** 手动触发。
跑完在对应那次运行的底部 **Artifacts → apk-artifact** 下载 zip，里面就是 `bin/` 下的 `.apk`。

- 首次构建约 25–35 分钟（要下 SDK/NDK），之后有缓存大约 8–12 分钟。
- 产物是 debug 签名，能直接装到手机上侧载；上架应用商店才需要自己做 release keystore。

## 设备端协议

App 只发两种请求，控制器实现这两个接口就行：

| 请求 | 说明 |
| --- | --- |
| `POST http://<ip>:<port>/api/led` | 下发状态，返回 2xx 即成功 |
| `GET http://<ip>:<port>/api/status` | 读取状态，返回同样结构的 JSON（可选，「读取状态」按钮用） |

body 格式：

```json
{"power": true, "brightness": 80, "r": 255, "g": 40, "b": 0}
```

`brightness` 是 0–100，`r/g/b` 是 0–255。IP 留空时 App 只做本地预览，不发任何请求。

## 已经踩过的坑

- **中文变方块**：Kivy 默认 Roboto 没有中文字形，`main.py` 里的 `register_cjk_font()` 会把系统里的 Noto CJK 注册成 Roboto 顶替，安卓和桌面都生效。
- **滑到卡死**：滑块拖动用 0.4 秒防抖，一路拖过去只发最后一次请求，可以关掉「拖动即时下发」改成纯手动。
- **requests 不用装**：网络请求走标准库 `urllib`，所以 `requirements` 只有 `python3,kivy`，APK 更小、打包更稳。
- **键盘遮挡**：`Window.softinput_mode = "below_target"`，弹出的输入法不会盖住 IP 输入框。
