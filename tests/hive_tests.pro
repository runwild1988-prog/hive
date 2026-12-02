QT += core gui qml quick quickcontrols2 testlib network dbus
CONFIG += c++17 testcase
TARGET = hive_tests
TEMPLATE = app
SOURCES += hive_tests.cpp ../src/backend.cpp
HEADERS += ../src/backend.h
RESOURCES += ../src/resources.qrc
