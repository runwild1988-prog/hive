QT += core gui qml quick quickcontrols2 network dbus
CONFIG += c++17 release
TARGET = hive
TEMPLATE = app
SOURCES += src/main.cpp src/backend.cpp
HEADERS += src/backend.h
RESOURCES += src/resources.qrc
