[app]
title = LedTest
package.name = ledtest
package.domain = com.leddemo
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,ttf,pyc
version = 0.1
requirements = python3,kivy==2.3.1
p4a.branch = v2024.01.21
android.archs = arm64-v8a,armeabi-v7a
android.permissions = INTERNET
android.api = 33
android.minapi = 24
android.ndk = 25b
android.accept_sdk_license = True
orientation = portrait
fullscreen = 0

[buildozer]
log_level = 2
warn_on_root = 1
