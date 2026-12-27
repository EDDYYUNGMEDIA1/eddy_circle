[app]
title = Eddy Circle
package.name = eddycircle
package.domain = com.eddyyungmedia
source.dir = .
source.include_exts = py
version = 1.0
requirements = python3,flask,werkzeug,jinja2,markupsafe,itsdangerous,click,blinker
p4a.bootstrap = webview
p4a.port = 5000
android.permissions = INTERNET
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

[buildozer]
log_level = 2
