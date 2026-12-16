# -*- coding: utf-8 -*-
"""
LedTest —— 用 Kivy + Buildozer 打成安卓 APK 的 LED 控制端（单文件版本）

功能
  * 灯珠本地预览：电源 / 亮度 / RGB，改完立刻看效果
  * 通过 HTTP 把状态下发到 ESP32 / ESP8266 / 树莓派等控制器
  * 自动记住上次的 IP、端口、颜色、亮度（存在 App 私有目录）

设备端只需实现两个接口
  POST http://<ip>:<port>/api/led      下发状态，返回 2xx 即成功
       body: {"power": true, "brightness": 80, "r": 255, "g": 40, "b": 0}
  GET  http://<ip>:<port>/api/status   读取状态，返回同样的 JSON（可选）

说明：只用标准库 urllib 发请求，所以 buildozer.spec 里 requirements 只需要
python3,kivy，不用额外的 requests / pyjnius。
"""

import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.properties import (
    BooleanProperty,
    ListProperty,
    NumericProperty,
    StringProperty,
)
from kivy.storage.jsonstore import JsonStore
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.widget import Widget

API_SET = "/api/led"
API_GET = "/api/status"
TIMEOUT = 4.0
PUSH_DELAY = 0.4  # 拖动滑块的防抖时间（秒）

# Kivy 自带的 Roboto 没有中文字形，不换字体的话安卓上中文全是方块。
# 按顺序找第一个存在的字体，注册成 Roboto 顶替默认字体。
CJK_FONTS = (
    "/system/fonts/NotoSansCJK-Regular.ttc",
    "/system/fonts/NotoSansCJKsc-Regular.otf",
    "/system/fonts/NotoSansSC-Regular.otf",
    "/system/fonts/DroidSansFallback.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
)


def register_cjk_font():
    for path in CJK_FONTS:
        if not os.path.exists(path):
            continue
        try:
            LabelBase.register(name="Roboto", fn_regular=path)
            return path
        except Exception:
            continue
    return None


KV = """
#:import dp kivy.metrics.dp

<LedPreview>:
    canvas:
        Color:
            rgba: 0.09, 0.10, 0.13, 1
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(20)]
        Color:
            rgba: (root.preview_rgb[0], root.preview_rgb[1], root.preview_rgb[2], 0.10 + 0.24 * root.level) if root.powered else (0.16, 0.17, 0.19, 0.08)
        Ellipse:
            pos: self.center_x - self.height * 0.46, self.center_y - self.height * 0.46
            size: self.height * 0.92, self.height * 0.92
        Color:
            rgba: (root.preview_rgb[0] * (0.45 + 0.55 * root.level), root.preview_rgb[1] * (0.45 + 0.55 * root.level), root.preview_rgb[2] * (0.45 + 0.55 * root.level), 1) if root.powered else (0.20, 0.21, 0.24, 1)
        Ellipse:
            pos: self.center_x - self.height * 0.28, self.center_y - self.height * 0.28
            size: self.height * 0.56, self.height * 0.56
        Color:
            rgba: (1, 1, 1, 0.50) if root.powered else (0, 0, 0, 0)
        Ellipse:
            pos: self.center_x - self.height * 0.11, self.center_y + self.height * 0.06
            size: self.height * 0.18, self.height * 0.18

<LedRoot>:
    orientation: "vertical"
    canvas.before:
        Color:
            rgba: 0.05, 0.055, 0.07, 1
        Rectangle:
            pos: self.pos
            size: self.size

    ScrollView:
        bar_width: dp(3)
        scroll_type: ["bars", "content"]

        BoxLayout:
            orientation: "vertical"
            size_hint_y: None
            height: self.minimum_height
            padding: dp(14), dp(12), dp(14), dp(12)
            spacing: dp(10)

            Label:
                text: "LED 控制器"
                size_hint_y: None
                height: dp(38)
                font_size: 22
                bold: True
                halign: "left"
                valign: "middle"
                text_size: self.size

            LedPreview:
                size_hint_y: None
                height: dp(180)
                preview_rgb: root.preview_rgb
                powered: root.powered
                level: root.level

            BoxLayout:
                size_hint_y: None
                height: dp(56)
                Label:
                    text: "电源"
                    font_size: 16
                    halign: "left"
                    valign: "middle"
                    text_size: self.size
                Switch:
                    id: sw_power
                    active: root.powered
                    on_active: root.powered = self.active
                    size_hint_x: None
                    width: dp(80)
                Label:
                    text: ("开" if root.powered else "关")
                    size_hint_x: None
                    width: dp(32)
                    font_size: 15
                    color: 0.78, 0.82, 0.90, 1
                    halign: "right"
                    valign: "middle"
                    text_size: self.size

            BoxLayout:
                size_hint_y: None
                height: dp(44)
                spacing: dp(6)
                Label:
                    text: "亮度"
                    size_hint_x: None
                    width: dp(48)
                    font_size: 15
                    halign: "left"
                    valign: "middle"
                    text_size: self.size
                Slider:
                    id: s_level
                    min: 0
                    max: 1
                    step: 0.01
                    value: root.level
                    on_value: root.level = self.value
                    cursor_size: dp(18), dp(18)
                Label:
                    text: str(int(root.level * 100)) + "%"
                    size_hint_x: None
                    width: dp(48)
                    font_size: 15
                    halign: "right"
                    valign: "middle"
                    text_size: self.size

            Label:
                text: "颜色通道"
                size_hint_y: None
                height: dp(26)
                font_size: 13
                color: 0.55, 0.60, 0.68, 1
                halign: "left"
                valign: "middle"
                text_size: self.size

            BoxLayout:
                size_hint_y: None
                height: dp(42)
                spacing: dp(6)
                Label:
                    text: "R"
                    size_hint_x: None
                    width: dp(24)
                    font_size: 15
                    color: 0.95, 0.42, 0.42, 1
                    halign: "left"
                    valign: "middle"
                    text_size: self.size
                Slider:
                    id: s_r
                    min: 0
                    max: 255
                    step: 1
                    value: root.red
                    on_value: root.red = self.value
                    cursor_size: dp(16), dp(16)
                Label:
                    text: str(int(root.red))
                    size_hint_x: None
                    width: dp(40)
                    font_size: 14
                    halign: "right"
                    valign: "middle"
                    text_size: self.size

            BoxLayout:
                size_hint_y: None
                height: dp(42)
                spacing: dp(6)
                Label:
                    text: "G"
                    size_hint_x: None
                    width: dp(24)
                    font_size: 15
                    color: 0.42, 0.92, 0.55, 1
                    halign: "left"
                    valign: "middle"
                    text_size: self.size
                Slider:
                    id: s_g
                    min: 0
                    max: 255
                    step: 1
                    value: root.green
                    on_value: root.green = self.value
                    cursor_size: dp(16), dp(16)
                Label:
                    text: str(int(root.green))
                    size_hint_x: None
                    width: dp(40)
                    font_size: 14
                    halign: "right"
                    valign: "middle"
                    text_size: self.size

            BoxLayout:
                size_hint_y: None
                height: dp(42)
                spacing: dp(6)
                Label:
                    text: "B"
                    size_hint_x: None
                    width: dp(24)
                    font_size: 15
                    color: 0.42, 0.66, 0.98, 1
                    halign: "left"
                    valign: "middle"
                    text_size: self.size
                Slider:
                    id: s_b
                    min: 0
                    max: 255
                    step: 1
                    value: root.blue
                    on_value: root.blue = self.value
                    cursor_size: dp(16), dp(16)
                Label:
                    text: str(int(root.blue))
                    size_hint_x: None
                    width: dp(40)
                    font_size: 14
                    halign: "right"
                    valign: "middle"
                    text_size: self.size

            BoxLayout:
                size_hint_y: None
                height: dp(50)
                spacing: dp(8)
                Button:
                    text: "红"
                    background_normal: ""
                    background_color: 0.90, 0.26, 0.26, 1
                    font_size: 15
                    on_release: root.apply_preset(255, 0, 0)
                Button:
                    text: "绿"
                    background_normal: ""
                    background_color: 0.24, 0.76, 0.36, 1
                    font_size: 15
                    on_release: root.apply_preset(0, 255, 0)
                Button:
                    text: "蓝"
                    background_normal: ""
                    background_color: 0.20, 0.50, 0.95, 1
                    font_size: 15
                    on_release: root.apply_preset(0, 0, 255)
                Button:
                    text: "白"
                    background_normal: ""
                    background_color: 0.88, 0.90, 0.94, 1
                    font_color: 0.1, 0.1, 0.12, 1
                    font_size: 15
                    on_release: root.apply_preset(255, 255, 255)
                Button:
                    text: "暖白"
                    background_normal: ""
                    background_color: 1.0, 0.74, 0.45, 1
                    font_color: 0.1, 0.1, 0.12, 1
                    font_size: 15
                    on_release: root.apply_preset(255, 180, 90)
                Button:
                    text: "紫"
                    background_normal: ""
                    background_color: 0.62, 0.36, 0.92, 1
                    font_size: 15
                    on_release: root.apply_preset(160, 60, 255)

            Label:
                text: "设备地址（留空只做本地预览）"
                size_hint_y: None
                height: dp(26)
                font_size: 13
                color: 0.55, 0.60, 0.68, 1
                halign: "left"
                valign: "middle"
                text_size: self.size

            BoxLayout:
                size_hint_y: None
                height: dp(50)
                spacing: dp(8)
                Label:
                    text: "IP"
                    size_hint_x: None
                    width: dp(26)
                    font_size: 15
                    halign: "left"
                    valign: "middle"
                    text_size: self.size
                TextInput:
                    id: ti_host
                    text: root.host
                    on_text: root.host = self.text
                    hint_text: "192.168.1.50"
                    multiline: False
                    font_size: 16
                    padding: dp(10), dp(13)
                    background_normal: ""
                    background_active: ""
                    background_color: 0.13, 0.14, 0.18, 1
                    foreground_color: 1, 1, 1, 1
                    cursor_color: 0.40, 0.80, 1, 1
                    hint_text_color: 0.42, 0.47, 0.55, 1

            BoxLayout:
                size_hint_y: None
                height: dp(50)
                spacing: dp(8)
                Label:
                    text: "端口"
                    size_hint_x: None
                    width: dp(40)
                    font_size: 15
                    halign: "left"
                    valign: "middle"
                    text_size: self.size
                TextInput:
                    id: ti_port
                    text: root.port
                    on_text: root.port = self.text
                    hint_text: "8080"
                    multiline: False
                    input_filter: "int"
                    font_size: 16
                    padding: dp(10), dp(13)
                    background_normal: ""
                    background_active: ""
                    background_color: 0.13, 0.14, 0.18, 1
                    foreground_color: 1, 1, 1, 1
                    cursor_color: 0.40, 0.80, 1, 1
                    hint_text_color: 0.42, 0.47, 0.55, 1

            BoxLayout:
                size_hint_y: None
                height: dp(54)
                spacing: dp(10)
                Button:
                    text: "下发"
                    font_size: 17
                    bold: True
                    background_normal: ""
                    background_color: 0.16, 0.60, 0.94, 1
                    on_release: root.push()
                Button:
                    text: "读取状态"
                    font_size: 17
                    background_normal: ""
                    background_color: 0.18, 0.20, 0.26, 1
                    on_release: root.query()

            BoxLayout:
                size_hint_y: None
                height: dp(44)
                Label:
                    text: "拖动即时下发"
                    font_size: 14
                    color: 0.68, 0.72, 0.80, 1
                    halign: "left"
                    valign: "middle"
                    text_size: self.size
                Switch:
                    active: root.auto_push
                    on_active: root.auto_push = self.active
                    size_hint_x: None
                    width: dp(80)

    Label:
        text: root.status
        size_hint_y: None
        height: dp(32)
        font_size: 13
        color: root.status_color
        halign: "center"
        valign: "middle"
        text_size: self.size
"""


class LedPreview(Widget):
    """灯珠预览：一个发光圆 + 高光点，全部用 canvas 画，不占任何图片资源。"""

    preview_rgb = ListProperty([1.0, 0.0, 0.0])
    powered = BooleanProperty(False)
    level = NumericProperty(1.0)


class LedRoot(BoxLayout):
    powered = BooleanProperty(False)
    level = NumericProperty(0.8)
    red = NumericProperty(255)
    green = NumericProperty(0)
    blue = NumericProperty(0)
    host = StringProperty("")
    port = StringProperty("8080")
    auto_push = BooleanProperty(True)

    status = StringProperty("就绪 · 填好设备 IP 后点“下发”")
    status_color = ListProperty([0.62, 0.67, 0.75, 1])
    preview_rgb = ListProperty([1.0, 0.0, 0.0])

    def __init__(self, **kwargs):
        self._pending = None
        self._ready = False
        super().__init__(**kwargs)
        self._refresh_preview()

    # ---------- 生命周期 ----------
    def on_kv_post(self, base_widget):
        self.load_settings()
        self._ready = True

    # ---------- 属性变化 ----------
    def on_red(self, *_):
        self._changed()

    def on_green(self, *_):
        self._changed()

    def on_blue(self, *_):
        self._changed()

    def on_level(self, *_):
        self._changed()

    def on_powered(self, *_):
        self._changed()

    def _changed(self):
        self._refresh_preview()
        self._debounce()

    def _refresh_preview(self):
        self.preview_rgb = [
            max(0.0, min(1.0, self.red / 255.0)),
            max(0.0, min(1.0, self.green / 255.0)),
            max(0.0, min(1.0, self.blue / 255.0)),
        ]

    def _debounce(self):
        """滑块一路拖过去只发最后一次，避免每帧都打请求。"""
        if not self._ready or not self.auto_push:
            return
        if self._pending is not None:
            self._pending.cancel()
        self._pending = Clock.schedule_once(lambda dt: self.push(), PUSH_DELAY)

    # ---------- 交互 ----------
    def apply_preset(self, r, g, b):
        self.red, self.green, self.blue = r, g, b
        self.powered = True
        self._changed()
        self._flush_push()

    def _flush_push(self):
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None
        if self._ready:
            self.push()

    def _endpoint(self, path):
        raw = (self.host or "").strip()
        if not raw:
            return None
        if not raw.lower().startswith(("http://", "https://")):
            raw = "http://" + raw
        try:
            parts = urllib.parse.urlsplit(raw)
            hostname = parts.hostname
            port = parts.port
        except ValueError:
            return None
        if not hostname:
            return None
        port = port or (self.port or "").strip()
        netloc = hostname if not port else "%s:%s" % (hostname, port)
        return "%s://%s%s" % (parts.scheme or "http", netloc, path)

    def payload(self):
        return {
            "power": bool(self.powered),
            "brightness": int(round(self.level * 100)),
            "r": int(round(self.red)),
            "g": int(round(self.green)),
            "b": int(round(self.blue)),
        }

    def push(self):
        self._pending = None
        data = self.payload()
        url = self._endpoint(API_SET)
        self.save_settings()
        if url is None:
            self._set_status("未填设备地址 · 当前只是本地预览", level="warn")
            return
        self._set_status("下发中…", level="warn")
        threading.Thread(target=self._do_post, args=(url, data), daemon=True).start()

    def query(self):
        url = self._endpoint(API_GET)
        if url is None:
            self._set_status("未填设备地址 · 没法读取", level="err")
            return
        self._set_status("读取中…", level="warn")
        threading.Thread(target=self._do_get, args=(url,), daemon=True).start()

    # ---------- 网络（子线程里跑，结果丢回主线程） ----------
    def _do_post(self, url, data):
        body = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                code = resp.getcode()
                resp.read()
            self._set_status("已下发 · HTTP %s" % code, level="ok")
        except urllib.error.HTTPError as exc:
            self._set_status("设备返回 HTTP %s" % exc.code, level="err")
        except Exception as exc:
            self._set_status("下发失败 · %s" % self._short(exc), level="err")

    def _do_get(self, url):
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT) as resp:
                raw = resp.read().decode("utf-8", "ignore")
            data = json.loads(raw)
        except urllib.error.HTTPError as exc:
            self._set_status("设备返回 HTTP %s" % exc.code, level="err")
            return
        except Exception as exc:
            self._set_status("读取失败 · %s" % self._short(exc), level="err")
            return
        self._apply_remote(data)

    @mainthread
    def _apply_remote(self, data):
        self._ready = False
        try:
            if "power" in data:
                self.powered = bool(data["power"])
            if "brightness" in data:
                self.level = max(0.0, min(1.0, float(data["brightness"]) / 100.0))
            for key, attr in (("r", "red"), ("g", "green"), ("b", "blue")):
                if key in data:
                    setattr(self, attr, max(0.0, min(255.0, float(data[key]))))
        except (TypeError, ValueError):
            self._ready = True
            self._set_status("设备返回的数据格式不对", level="err")
            return
        self._ready = True
        self._changed()
        self._set_status("已同步设备当前状态", level="ok")

    @staticmethod
    def _short(exc, limit=60):
        text = str(exc).strip() or exc.__class__.__name__
        return text if len(text) <= limit else text[:limit] + "…"

    @mainthread
    def _set_status(self, text, level="info"):
        self.status = text
        self.status_color = {
            "ok": [0.36, 0.86, 0.56, 1],
            "warn": [0.85, 0.80, 0.45, 1],
            "err": [0.94, 0.44, 0.44, 1],
            "info": [0.62, 0.67, 0.75, 1],
        }.get(level, [0.62, 0.67, 0.75, 1])

    # ---------- 记忆上次的配置 ----------
    def _store(self):
        app = App.get_running_app()
        return getattr(app, "store", None)

    def load_settings(self):
        store = self._store()
        if store is None or not store.exists("cfg"):
            return
        data = store.get("cfg")
        self.host = data.get("host", "")
        self.port = str(data.get("port", "8080"))
        self.red = float(data.get("r", 255))
        self.green = float(data.get("g", 0))
        self.blue = float(data.get("b", 0))
        self.level = float(data.get("level", 0.8))
        self.powered = bool(data.get("powered", False))
        self.auto_push = bool(data.get("auto_push", True))
        self._refresh_preview()

    def save_settings(self):
        store = self._store()
        if store is None:
            return
        try:
            store.put(
                "cfg",
                host=self.host,
                port=self.port,
                r=int(round(self.red)),
                g=int(round(self.green)),
                b=int(round(self.blue)),
                level=float(self.level),
                powered=bool(self.powered),
                auto_push=bool(self.auto_push),
            )
        except Exception:
            pass


class LedTestApp(App):
    title = "LED 控制器"

    def build(self):
        Window.clearcolor = (0.05, 0.055, 0.07, 1)
        Window.softinput_mode = "below_target"  # 安卓弹键盘时不遮住输入框
        register_cjk_font()
        self.store = JsonStore(os.path.join(self.user_data_dir, "ledtest.json"))
        return LedRoot()

    def on_stop(self):
        try:
            self.root.save_settings()
        except Exception:
            pass


Builder.load_string(KV)

if __name__ == "__main__":
    LedTestApp().run()
