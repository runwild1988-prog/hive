#include <QScopeGuard>
#include <QJsonArray>
#include <QJsonObject>
#include <QtTest>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickWindow>
#include <QQuickItem>
#include <QQuickStyle>
#include <QTemporaryDir>
#include <QSettings>
#include <QDir>
#include <QJsonDocument>
#include "../src/backend.h"
class HiveTests:public QObject {
 Q_OBJECT
 QTemporaryDir config;
private slots:
 void visualModesArePersistentAndActivityIsHonest(){
  Backend b; b.setPreference("jokerMode","");b.setPreference("reducedMotion","");
  QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QVERIFY(w);
  QTRY_VERIFY(w->property("started").toBool());
  w->setProperty("jokerMode",true);QCOMPARE(b.preference("jokerMode"),QString("1"));
  w->setProperty("reducedMotion",true);QCOMPARE(b.preference("reducedMotion"),QString("1"));
  QVariant result;QMetaObject::invokeMethod(w,"activeClaims",Q_RETURN_ARG(QVariant,result),Q_ARG(QVariant,QString("missing")));
  QCOMPARE(result.toList().size(),0);
  b.setPreference("jokerMode","");b.setPreference("reducedMotion","");
 }
 void initTestCase(){qputenv("HIVE_VOICE","on");qputenv("HIVE_BRIDGE",QDir::current().absoluteFilePath("../../tests/fake_bridge.py").toUtf8());QCoreApplication::setOrganizationName("HiveTests");QCoreApplication::setApplicationName("HiveTests");QSettings::setDefaultFormat(QSettings::IniFormat);QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,config.path());QQuickStyle::setStyle("Material");}
 void voiceOwnsItsJobAndDoesNotSend(){
  auto old=qgetenv("HIVE_BRIDGE");auto restore=qScopeGuard([&]{qputenv("HIVE_BRIDGE",old);});
  QTemporaryDir tmp;QFile helper(tmp.filePath("voice.py"));QVERIFY(helper.open(QIODevice::WriteOnly));
  helper.write("import json,sys,time\nprint(json.dumps({'state':'recording'}),flush=True)\nsys.stdin.readline()\nprint(json.dumps({'text':'Dictated test','state':'idle'}),flush=True)\n");helper.close();
  qputenv("HIVE_BRIDGE",tmp.filePath("bridge.py").toUtf8());
  Backend b;QSignalSpy text(&b,&Backend::voiceText);QSignalSpy errors(&b,&Backend::voiceError);
  b.startVoice();QTRY_COMPARE(b.voiceState(),QString("recording"));b.finishVoice();QTRY_COMPARE(text.count(),1);QCOMPARE(text.first()[0].toString(),QString("Dictated test"));QTRY_COMPARE(b.voiceState(),QString("idle"));
  b.startVoice();QTRY_COMPARE(b.voiceState(),QString("recording"));b.stopVoice();QTest::qWait(100);QCOMPARE(text.count(),1);QCOMPARE(b.voiceState(),QString("idle"));QCOMPARE(errors.count(),0);
 }
 void voiceControlsAreVisibleAndDefaultToManual(){
  Backend b;QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.rootContext()->setContextProperty("initialRoom","test");e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QTRY_VERIFY(w->property("started").toBool());
  QVERIFY(w->findChild<QObject*>("voiceButton"));QVERIFY(w->findChild<QObject*>("voiceStop"));QVERIFY(!w->property("readReplies").toBool());
  w->setProperty("readReplies",true);w->setProperty("page","Home");QVERIFY(!w->property("readReplies").toBool());
  QMetaObject::invokeMethod(w,"showPage",Q_ARG(QVariant,"Chat"));QTest::qWait(100);w->grabWindow().save("/tmp/hive-voice-test.png");
 }
 void voiceControlsHideWithoutTheTools(){
  qputenv("HIVE_VOICE","off");auto restore=qScopeGuard([]{qputenv("HIVE_VOICE","on");});
  Backend b;QVERIFY(!b.dictationAvailable());QVERIFY(!b.readAloudAvailable());
  QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.rootContext()->setContextProperty("initialRoom","test");e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QTRY_COMPARE(w->property("roomId").toString(),QString("test"));QTRY_VERIFY(w->property("started").toBool());
  QMetaObject::invokeMethod(w,"showPage",Q_ARG(QVariant,"Chat"));QTest::qWait(100);
  for(auto name:{"voiceButton","voicePause","readReplies","voiceStop"}){auto item=w->findChild<QQuickItem*>(name);QVERIFY(item);QVERIFY2(!item->isVisible(),name);}
  QSignalSpy errors(&b,&Backend::voiceError);QMetaObject::invokeMethod(w,"toggleDictation");QTest::qWait(100);QCOMPARE(b.voiceState(),QString("idle"));QCOMPARE(errors.count(),0);
  QVERIFY(w->findChild<QQuickItem*>("composer")->isVisible());QVERIFY(w->findChild<QQuickItem*>("sendButton")->isVisible());
 }
 void anIdleWindowWithActiveTasksStopsRedrawing(){
  // The task bee bobs only while someone is using the window. Left alone, the window must stop drawing frames.
  qputenv("HIVE_FIXTURE_CLAIM","1");auto restore=qScopeGuard([]{qunsetenv("HIVE_FIXTURE_CLAIM");});
  Backend b;b.setPreference("reducedMotion","");QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.rootContext()->setContextProperty("initialRoom","test");e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QTRY_COMPARE(w->property("roomId").toString(),QString("test"));QTRY_VERIFY(w->property("started").toBool());
  w->setProperty("restAfter",400);w->requestActivate();QTRY_VERIFY(w->isActive());
  QVariant claims;QMetaObject::invokeMethod(w,"activeClaims",Q_RETURN_ARG(QVariant,claims),Q_ARG(QVariant,QString("test")));QCOMPARE(claims.toList().size(),1);
  int frames=0;connect(w,&QQuickWindow::frameSwapped,this,[&frames]{++frames;});
  // In use: the bee moves, so frames keep coming.
  QTest::mouseMove(w,QPoint(200,200));QTRY_VERIFY(w->property("attended").toBool());
  frames=0;QTest::qWait(300);QVERIFY2(frames>=5,qPrintable(QString("only %1 frames while in use").arg(frames)));
  // Left alone: it settles, and nothing is drawn any more.
  QTRY_VERIFY_WITH_TIMEOUT(!w->property("attended").toBool(),3000);QTest::qWait(200);
  frames=0;QTest::qWait(1000);QVERIFY2(frames<=2,qPrintable(QString("%1 frames in an idle second").arg(frames)));
  // The next key or pointer use brings it back.
  QTest::keyClick(w,Qt::Key_Shift);QTRY_VERIFY(w->property("attended").toBool());
  frames=0;QTest::qWait(300);QVERIFY2(frames>=5,qPrintable(QString("only %1 frames after returning").arg(frames)));
  // Reduce motion still means no motion at all.
  w->setProperty("reducedMotion",true);QTest::qWait(200);frames=0;QTest::qWait(500);QVERIFY2(frames<=2,qPrintable(QString("%1 frames with motion reduced").arg(frames)));
  b.setPreference("reducedMotion","");
 }
 void timedRefreshSlowsWhenTheWindowIsNotInUse(){
  Backend b;QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QTRY_VERIFY(w->property("started").toBool());
  auto timer=w->findChild<QObject*>("refreshTimer");QVERIFY(timer);QVERIFY(timer->property("running").toBool());
  w->requestActivate();QTRY_VERIFY(w->isActive());QCOMPARE(timer->property("interval").toInt(),8000);
  QWindow other;other.show();other.requestActivate();QTRY_VERIFY(!w->isActive());QCOMPARE(timer->property("interval").toInt(),30000);
  // Coming back looks at once instead of waiting for the next timed look.
  QTemporaryDir tmp;qputenv("HIVE_FIXTURE_LOG",tmp.filePath("requests").toUtf8());auto restore=qScopeGuard([]{qunsetenv("HIVE_FIXTURE_LOG");});
  QTest::qWait(300);w->requestActivate();QTRY_VERIFY(w->isActive());
  auto looked=[&]{QFile log(tmp.filePath("requests"));return log.open(QIODevice::ReadOnly) && log.readAll().contains("summary");};
  QTRY_VERIFY_WITH_TIMEOUT(looked(),3000);
 }
 void aRequestAnsweredByAnotherReplySaysWhichOne(){
  Backend b;QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QTRY_VERIFY(w->property("started").toBool());
  auto label=[&](const QVariantMap &target){QVariant shown;QMetaObject::invokeMethod(w,"deliveryLabel",Q_RETURN_ARG(QVariant,shown),Q_ARG(QVariant,target));return shown.toString();};
  QCOMPARE(label({{"state","replied"},{"detail","Answered in #2131"}}),QString("answered in #2131"));
  QCOMPARE(label({{"state","replied"},{"detail",""}}),QString("replied"));
  QCOMPARE(label({{"state","unconfirmed"},{"detail","Answered in #5"}}),QString("no reply yet"));
  QCOMPARE(label({{"state","waiting"}}),QString("working on it"));
  QCOMPARE(label({{"state","something-new"}}),QString("something-new"));
 }
 void windowHasNativeDragHandle(){
  Backend b;QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QTRY_VERIFY(w->property("started").toBool());
  auto bar=w->findChild<QQuickItem*>("windowDragBar");auto grip=w->findChild<QQuickItem*>("windowDragHandle");QVERIFY(bar);QVERIFY(grip);QVERIFY(bar->isVisible());QVERIFY(grip->width()>500);QVERIFY(grip->height()>=30);
  QTest::qWait(100);w->grabWindow().save("/tmp/hive-drag-test.png");
 }
 void composerKeyboardPostsAndPausePersists(){
  auto old=qgetenv("HIVE_FIXTURE_LOG");QTemporaryDir tmp;qputenv("HIVE_FIXTURE_LOG",tmp.filePath("requests").toUtf8());auto restore=qScopeGuard([&]{qputenv("HIVE_FIXTURE_LOG",old);});
  Backend b;QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.rootContext()->setContextProperty("initialRoom","test");e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QTRY_COMPARE(w->property("roomId").toString(),QString("test"));QTRY_VERIFY(w->property("started").toBool());
  auto input=w->findChild<QQuickItem*>("composer");QVERIFY(input);w->requestActivate();QTest::qWait(100);input->forceActiveFocus();input->setProperty("text","wake from keyboard");
  QTest::keyClick(w,Qt::Key_Return,Qt::ControlModifier);QTRY_VERIFY(!w->property("busy").toBool());QTest::qWait(350);
  input->setProperty("text","quiet from keyboard");QTest::keyClick(w,Qt::Key_Return,Qt::ControlModifier|Qt::ShiftModifier);QTest::qWait(350);
  QFile log(tmp.filePath("requests"));QVERIFY(log.open(QIODevice::ReadOnly));auto requests=log.readAll();QVERIFY(requests.contains("wake from keyboard"));QVERIFY(requests.contains("quiet from keyboard"));QVERIFY(requests.contains("update"));
  w->setProperty("voicePause",5);QCOMPARE(b.preference("voicePause"),QString("5"));w->setProperty("voicePause",2);
  auto mic=w->findChild<QQuickItem*>("voiceButton");QVERIFY(mic);QVERIFY(mic->isVisible());QVERIFY(mic->width()>=40);QVERIFY(mic->mapToScene(QPointF()).y() < input->parentItem()->parentItem()->mapToScene(QPointF()).y()+220);
  w->grabWindow().save("/tmp/hive-voice-pause.png");
 }
 void asyncCancel(){Backend b;QSignalSpy result(&b,&Backend::result);QVERIFY(b.request("delay",{{"op","delay"}}));QVERIFY(!b.request("delay",{{"op","delay"}}));QTest::qWait(100);b.cancel("delay");QTRY_COMPARE(result.count(),1);QVERIFY(result.first()[1].toString().contains("Local run stopped"));}
 void saveAndRestoreDraft(){Backend b;b.saveDraft("test","keep this",{"/tmp/example.png"},"stable-request",true);QVERIFY(b.draft("test")["quiet"].toBool());QCOMPARE(b.draft("test")["request"].toString(),QString("stable-request"));QCOMPARE(b.draft("test")["text"].toString(),QString("keep this"));QCOMPARE(b.draft("test")["files"].toList().size(),1);}
 void filePickerKeepsOnlyLocalFiles(){Backend b;QSignalSpy selected(&b,&Backend::filesSelected);QVariantMap data{{"uris",QStringList{"file:///tmp/a%20b.png","https://example.com/no"}}};QVERIFY(QMetaObject::invokeMethod(&b,"fileResponse",Qt::DirectConnection,Q_ARG(uint,0),Q_ARG(QVariantMap,data)));QCOMPARE(selected.count(),1);QCOMPARE(selected.first()[0].toStringList(),QStringList{"/tmp/a b.png"});}
 void boardChangesAreNoticedAtOnce(){
  QTemporaryDir tmp;QVERIFY(tmp.isValid());auto path=tmp.filePath("room.db");{QFile f(path);QVERIFY(f.open(QIODevice::WriteOnly));f.write("a");}
  Backend b;QSignalSpy changed(&b,&Backend::boardChanged);b.watchBoard(path);
  {QFile f(path);QVERIFY(f.open(QIODevice::Append));f.write("b");}
  QTRY_VERIFY(changed.count()>=1);int seen=changed.count();
  // A write-ahead file that appears later is picked up too.
  {QFile f(path+"-wal");QVERIFY(f.open(QIODevice::WriteOnly));f.write("c");}QTRY_VERIFY(changed.count()>seen);seen=changed.count();
  {QFile f(path+"-wal");QVERIFY(f.open(QIODevice::Append));f.write("d");}QTRY_VERIFY(changed.count()>seen);
 }
 void optionalDesktopAppsMustExistAndBeRunnable(){
  auto oldHome=qgetenv("XDG_DATA_HOME"),oldDirs=qgetenv("XDG_DATA_DIRS");
  auto restore=qScopeGuard([&]{qputenv("XDG_DATA_HOME",oldHome);qputenv("XDG_DATA_DIRS",oldDirs);});
  QTemporaryDir data;QVERIFY(data.isValid());qputenv("XDG_DATA_HOME",data.path().toUtf8());qputenv("XDG_DATA_DIRS",data.path().toUtf8());QDir().mkpath(data.filePath("applications"));
  Backend b;QVERIFY(!b.providerAvailable("ccw"));QVERIFY(!b.providerAvailable("codex"));QVERIFY(!b.providerAvailable("grok"));
  auto path=data.filePath("applications/OpenRouter-Harness.desktop");
  {QFile f(path);QVERIFY(f.open(QIODevice::WriteOnly));f.write("[Desktop Entry]\nType=Application\nNoDisplay=true\nExec=/bin/true\n");}
  QVERIFY(b.providerAvailable("ccw"));
  {QFile f(path);QVERIFY(f.open(QIODevice::WriteOnly));f.write("[Desktop Entry]\nType=Application\nExec=/missing-application\n");}
  QVERIFY(!b.providerAvailable("ccw"));
 }
 void hereticGuidesFreshInstallAndRechecks(){
  Backend b;QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QTRY_VERIFY(w->property("started").toBool());
  w->setProperty("jokerMode",true);QMetaObject::invokeMethod(w,"showPage",Q_ARG(QVariant,"Heretic"));
  auto panel=w->findChild<QObject*>("hereticWorkspace");QVERIFY(panel);QTRY_VERIFY(!panel->property("pending").toBool());
  b.result("heretic-catalog",QStringLiteral("{\"available\":false,\"message\":\"Install OpenCode 2\"}"));
  auto setup=w->findChild<QQuickItem*>("hereticSetup");QVERIFY(setup);QVERIFY(setup->isVisible());
  QVERIFY(!w->findChild<QQuickItem*>("hereticConnect")->isEnabled());
  QMetaObject::invokeMethod(w->findChild<QObject*>("hereticCheckAgain"),"clicked");
  QTRY_VERIFY(panel->property("engineReady").toBool());QVERIFY(!setup->isVisible());
  w->setProperty("jokerMode",false);
 }
 void rejectUnsafeOpenScheme(){Backend b;QVERIFY(!b.open("javascript:alert(1)"));}
 void formattingNeverLoadsAnything(){
  Backend b;auto html=b.formatted("# Plan\n\n- first `step`\n\n![shot](http://example.com/a.png)\n\n<img src=\"http://example.com/b.png\"><script>x()</script>\n\n[site](https://example.com)");
  QVERIFY(html.contains("Plan"));QVERIFY(html.contains("step"));QVERIFY(html.contains("https://example.com"));
  QVERIFY(!html.contains("<img",Qt::CaseInsensitive));QVERIFY(!html.contains("<script",Qt::CaseInsensitive));QVERIFY(html.contains("[image: http://example.com/a.png]"));
  auto paths=b.formatted("Logs are in ~/Work/a and prefixes in ~/Games/b, see umu_run.py and | a | b |");
  QVERIFY(!paths.contains("line-through"));QVERIFY(!paths.contains("underline"));QVERIFY(paths.contains("~/Work/a"));QVERIFY(paths.contains("umu_run.py"));
 }
 void newMessagesFollowEvenAfterScrollingUp(){
  Backend b;QQmlApplicationEngine e;e.rootContext()->setContextProperty("backend",&b);e.rootContext()->setContextProperty("initialRoom","test");e.load(QUrl("qrc:/Main.qml"));QVERIFY(!e.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(e.rootObjects().first());QTRY_COMPARE(w->property("roomId").toString(),QString("test"));
  auto feed=w->findChild<QQuickItem*>("feed");QVERIFY(feed);QTest::qWait(100);
  QJsonArray rows;for(int i=1;i<=30;i++)rows.append(QJsonObject{{"id",i},{"name","Demo"},{"body",QString("line\n").repeated(8)},{"readBy",QJsonArray{}},{"attachments",QJsonArray{}}});
  b.result("history",QString::fromUtf8(QJsonDocument(rows).toJson()));QTest::qWait(250);
  QMetaObject::invokeMethod(feed,"positionViewAtBeginning");QTest::qWait(100);QVERIFY(!feed->property("atYEnd").toBool());
  rows.append(QJsonObject{{"id",31},{"name","Demo"},{"body","New message"},{"readBy",QJsonArray{}},{"attachments",QJsonArray{}}});
  b.result("history",QString::fromUtf8(QJsonDocument(rows).toJson()));QTRY_VERIFY(feed->property("atYEnd").toBool());
  auto tab=w->findChild<QQuickItem*>("navHeretic");QVERIFY(tab);
  w->setProperty("jokerMode",false);QVERIFY(!tab->isVisible());
  QMetaObject::invokeMethod(w,"showPage",Q_ARG(QVariant,"Heretic"));QCOMPARE(w->property("page").toString(),QString("Home"));
  w->setProperty("jokerMode",true);QVERIFY(tab->isVisible());QMetaObject::invokeMethod(tab,"clicked");QTRY_COMPARE(w->property("page").toString(),QString("Heretic"));
  QVERIFY(w->findChild<QQuickItem*>("hereticWorkspace")->isVisible());
  QVERIFY(w->findChild<QObject*>("hereticFilter")->property("checked").toBool());
  auto heretic=w->findChild<QObject*>("hereticWorkspace");
  QTRY_VERIFY(!heretic->property("pending").toBool());
  QMetaObject::invokeMethod(heretic,"enter",Q_ARG(QVariant,"ses_demo"));
  heretic->setProperty("messages",QVariantList{QVariantMap{{"role","user"},{"text","Build a small project dashboard."}},QVariantMap{{"role","assistant"},{"text","I will inspect the workspace, build the dashboard, and check it. Tool approvals appear here when needed."}}});
  QTest::qWait(150);w->grabWindow().save("/tmp/hive-heretic-test.png");
  w->resize(900,600);QTest::qWait(150);
  auto send=w->findChild<QQuickItem*>("hereticSend");QVERIFY(send);QVERIFY(send->isVisible());
  QVERIFY(send->mapToScene(QPointF(0,send->height())).y()<=w->height());
  auto input=w->findChild<QQuickItem*>("hereticInput");QVERIFY(input);
  QVERIFY(input->mapToScene(QPointF(input->width(),0)).x()<=w->width());
  w->grabWindow().save("/tmp/hive-heretic-small-test.png");
  input->setProperty("text","Keep this cloud draft");
  w->setProperty("jokerMode",false);QCOMPARE(w->property("page").toString(),QString("Home"));
  QVERIFY(!tab->isVisible());QVERIFY(!w->findChild<QQuickItem*>("hereticWorkspace")->isVisible());
  QMetaObject::invokeMethod(w,"setPage",Q_ARG(QVariant,"Heretic"));QCOMPARE(w->property("page").toString(),QString("Home"));
  QCOMPARE(input->property("text").toString(),QString("Keep this cloud draft"));

 }
 void realQmlNavigationAndCompose(){
  Backend b;b.saveDraft("test","",{});QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.rootContext()->setContextProperty("initialRoom","test");engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("roomId").toString(),QString("test"));
  auto composer=w->findChild<QQuickItem*>("composer");QVERIFY(composer);QTRY_VERIFY(composer->width()>100);QVERIFY(composer->height()>20);
  QTest::mouseClick(w,Qt::LeftButton,Qt::NoModifier,composer->mapToScene(QPointF(20,20)).toPoint());QTest::keyClick(w,Qt::Key_H);QTest::keyClick(w,Qt::Key_I);QCOMPARE(composer->property("text").toString(),QString("hi"));
  QMetaObject::invokeMethod(w,"openRoom",Q_ARG(QVariant,"other"));QTRY_COMPARE(w->property("roomId").toString(),QString("other"));QMetaObject::invokeMethod(w,"openRoom",Q_ARG(QVariant,"test"));QTRY_COMPARE(composer->property("text").toString(),QString("hi"));
  QMetaObject::invokeMethod(w,"showPage",Q_ARG(QVariant,"Knowledge"));QCOMPARE(w->property("page").toString(),QString("Knowledge"));
  // Back and forward retrace the visit: Knowledge → project "test" → project "other" before it.
  QMetaObject::invokeMethod(w,"back");QCOMPARE(w->property("page").toString(),QString("Chat"));QCOMPARE(w->property("roomId").toString(),QString("test"));
  QMetaObject::invokeMethod(w,"back");QCOMPARE(w->property("roomId").toString(),QString("other"));
  QMetaObject::invokeMethod(w,"forward");QCOMPARE(w->property("roomId").toString(),QString("test"));QTRY_COMPARE(composer->property("text").toString(),QString("hi"));
  QMetaObject::invokeMethod(w,"forward");QCOMPARE(w->property("page").toString(),QString("Knowledge"));
  QTest::keyClick(w,Qt::Key_Left,Qt::AltModifier);QCOMPARE(w->property("page").toString(),QString("Chat"));
  auto backButton=w->findChild<QQuickItem*>("backButton");QVERIFY(backButton);QVERIFY(backButton->isVisible());
  auto send=w->findChild<QQuickItem*>("sendButton");QVERIFY(send);QTest::mouseClick(w,Qt::LeftButton,Qt::NoModifier,send->mapToScene(QPointF(send->width()/2,send->height()/2)).toPoint());QTRY_VERIFY(w->property("busy").toBool());
  composer->setProperty("text","new draft while sending");QTRY_VERIFY(!w->property("busy").toBool());QCOMPARE(composer->property("text").toString(),QString("new draft while sending"));
  QMetaObject::invokeMethod(w,"editGroup",Q_ARG(QVariant,false));auto dialog=w->findChild<QObject*>("groupDialog");QVERIFY(dialog);QTRY_VERIFY(dialog->property("visible").toBool());
  QCOMPARE(w->property("page").toString(),QString("Settings"));QMetaObject::invokeMethod(w,"back");QCOMPARE(w->property("page").toString(),QString("Chat"));QVERIFY(!dialog->property("visible").toBool());
  // New project: a page with a name, a goal and a team; Create stays off until it has a name and someone to do the work.
  QMetaObject::invokeMethod(w,"editGroup",Q_ARG(QVariant,true));QTRY_COMPARE(w->property("page").toString(),QString("NewProject"));
  auto create=w->findChild<QQuickItem*>("createProject");auto name=w->findChild<QQuickItem*>("projectName");QVERIFY(create);QVERIFY(name);QVERIFY(!create->isEnabled());
  name->setProperty("text","Fresh project");QVERIFY(!create->isEnabled());w->setProperty("helpers",QStringList{"claude"});QVERIFY(create->isEnabled());
  QTest::mouseClick(w,Qt::LeftButton,Qt::NoModifier,create->mapToScene(QPointF(create->width()/2,create->height()/2)).toPoint());
  QTRY_COMPARE(w->property("roomId").toString(),QString("fresh"));QCOMPARE(w->property("page").toString(),QString("Chat"));QCOMPARE(composer->property("text").toString(),QString("held goal"));
 }
 void guideAnswersWithoutAnyAssistant(){
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.rootContext()->setContextProperty("initialRoom","test");engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("roomId").toString(),QString("test"));
  auto guide=w->findChild<QObject*>("guide");QVERIFY(guide);QVERIFY(!guide->property("visible").toBool());
  QMetaObject::invokeMethod(guide,"open");QTRY_VERIFY(guide->property("visible").toBool());
  // What needs attention right now comes from the local check, with a place to go.
  QTRY_COMPARE(guide->property("now").toList().size(),1);QCOMPARE(guide->property("now").toList().first().toMap()["go"].toString(),QString("Activity"));
  // Every built-in topic is listed; a question narrows them and opens the best match.
  int all=guide->property("shown").toList().size();QVERIFY(all>=12);
  auto ask=w->findChild<QQuickItem*>("guideAsk");QVERIFY(ask);ask->setProperty("text","why nobody reply");
  auto shown=guide->property("shown").toList();QVERIFY(shown.size()>0);QVERIFY(shown.size()<all);
  QVERIFY(shown.first().toMap()["q"].toString().contains("nobody reply"));QCOMPARE(guide->property("expanded").toInt(),0);
  ask->setProperty("text","zzqx");QCOMPARE(guide->property("shown").toList().size(),0);
  auto none=w->findChild<QQuickItem*>("guideNone");QVERIFY(none);QVERIFY(none->isVisible());
  // An answer's button takes you to the place and closes the Guide.
  QMetaObject::invokeMethod(guide,"go",Q_ARG(QVariant,"Activity"));QTRY_COMPARE(w->property("page").toString(),QString("Activity"));QTRY_VERIFY(!guide->property("visible").toBool());
 }
 void quickBoxRunsActionsToo(){
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.rootContext()->setContextProperty("initialRoom","test");engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("roomId").toString(),QString("test"));
  auto box=w->findChild<QObject*>("switcher");auto guide=w->findChild<QObject*>("guide");QVERIFY(box);QVERIFY(guide);
  QVariantMap open,settings;for(const auto &c:box->property("choices").toList()){auto m=c.toMap();if(m["label"].toString()=="Open the Guide")open=m;if(m["label"].toString().startsWith("Group settings"))settings=m;}
  QVERIFY(!open.isEmpty());QVERIFY(!settings.isEmpty());
  QMetaObject::invokeMethod(box,"pick",Q_ARG(QVariant,open));QTRY_VERIFY(guide->property("visible").toBool());QMetaObject::invokeMethod(guide,"close");
  QMetaObject::invokeMethod(box,"pick",Q_ARG(QVariant,settings));QTRY_COMPARE(w->property("page").toString(),QString("Settings"));
 }
 void signInButtonOpensTheAssistantsSignIn(){
  // Signed out: Home says so first, with a button that asks for the assistant's own sign-in. Once signed in, the notice goes.
  QTemporaryDir dir;QVERIFY(dir.isValid());QString out=dir.filePath("signed-out"),log=dir.filePath("log");
  {QFile f(out);QVERIFY(f.open(QIODevice::WriteOnly));}
  qputenv("HIVE_FIXTURE_SIGNED_OUT",out.toUtf8());qputenv("HIVE_FIXTURE_LOG",log.toUtf8());
  auto tidy=qScopeGuard([]{qunsetenv("HIVE_FIXTURE_SIGNED_OUT");qunsetenv("HIVE_FIXTURE_LOG");});
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("page").toString(),QString("Home"));
  QTRY_COMPARE(w->property("homeNeeds").toList().size(),1);
  auto need=w->property("homeNeeds").toList().first().toMap();
  QCOMPARE(need["label"].toString(),QString("Sign in to Claude"));QCOMPARE(need["go"].toString(),QString("sign-in-claude"));
  QMetaObject::invokeMethod(w,"homeGo",Q_ARG(QVariant,need));
  QTRY_COMPARE(w->property("notice").toString(),QString("A terminal window opened for Claude's sign-in. Waiting requests are sent by themselves once you are signed in."));
  QCOMPARE(w->property("page").toString(),QString("Home"));   // it stays where the person was
  QFile asked(log);QVERIFY(asked.open(QIODevice::ReadOnly));QVERIFY(asked.readAll().contains("{\"op\": \"sign-in\", \"provider\": \"claude\"}"));
  // It keeps looking by itself; signed in, the notice is gone without a click.
  auto watch=w->findChild<QObject*>("signInWatch");QVERIFY(watch);QVERIFY(watch->property("running").toBool());
  QVERIFY(QFile::remove(out));watch->setProperty("interval",50);
  QTRY_VERIFY(!w->property("homeNeeds").toList().first().toMap()["go"].toString().startsWith("sign-in-"));
  QTRY_VERIFY(!watch->property("running").toBool());
  // The Guide's own button does the same.
  auto guide=w->findChild<QObject*>("guide");QVERIFY(guide);w->setProperty("notice","");
  QMetaObject::invokeMethod(guide,"go",Q_ARG(QVariant,"sign-in-claude"));
  QTRY_VERIFY(w->property("notice").toString().startsWith("A terminal window opened for Claude's sign-in."));
 }
 void phoneIsTurnedOnAndPairedFromTheApp(){
  // Off at first. Pairing is refused until it is on; then a code is shown, and the paired phone is listed.
  QTemporaryDir dir;QVERIFY(dir.isValid());QString on=dir.filePath("phone-on");
  qputenv("HIVE_FIXTURE_PHONE",on.toUtf8());auto tidy=qScopeGuard([]{qunsetenv("HIVE_FIXTURE_PHONE");});
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("page").toString(),QString("Home"));
  auto phone=w->findChild<QObject*>("phone");QVERIFY(phone);QVERIFY(!phone->property("visible").toBool());
  QMetaObject::invokeMethod(phone,"open");QTRY_VERIFY(phone->property("visible").toBool());
  QTRY_VERIFY(!phone->property("busy").toBool());QVERIFY(!phone->property("status").toMap()["on"].toBool());
  QMetaObject::invokeMethod(phone,"ask",Q_ARG(QVariant,"pair"),Q_ARG(QVariant,QVariant()));
  QTRY_COMPARE(phone->property("problem").toString(),QString("Turn phone access on first."));QCOMPARE(phone->property("code").toString(),QString());
  QMetaObject::invokeMethod(phone,"ask",Q_ARG(QVariant,"enable"),Q_ARG(QVariant,QVariant()));
  QTRY_VERIFY(phone->property("status").toMap()["on"].toBool());QCOMPARE(phone->property("problem").toString(),QString());
  QMetaObject::invokeMethod(phone,"ask",Q_ARG(QVariant,"pair"),Q_ARG(QVariant,QVariant()));
  QTRY_COMPARE(phone->property("code").toString(),QString("123456"));
  auto shown=w->findChild<QObject*>("phoneCode");QVERIFY(shown);QCOMPARE(shown->property("text").toString(),QString("123 456"));
  // The next look finds the code used and the phone paired: the code leaves the screen by itself.
  QTRY_COMPARE(phone->property("code").toString(),QString());
  QTRY_COMPARE(phone->property("status").toMap()["devices"].toList().size(),1);
  QMetaObject::invokeMethod(phone,"close");QTRY_VERIFY(!phone->property("visible").toBool());
 }
 void opensOnWhatNeedsYou(){
  // Opened plainly: Home. The same data the other pages use, so nothing new can disagree with them.
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("page").toString(),QString("Home"));
  QTRY_COMPARE(w->property("homeProjects").toList().size(),2);QTRY_COMPARE(w->property("homeNeeds").toList().size(),1);
  QCOMPARE(w->property("homeProjects").toList().first().toMap()["status"].toString(),QString("Quiet"));
  auto heading=w->findChild<QObject*>("homeHeading");QVERIFY(heading);QCOMPARE(heading->property("text").toString(),QString("Needs you"));
  // Its button goes where the problem is dealt with, and Back returns here.
  QMetaObject::invokeMethod(w,"homeGo",Q_ARG(QVariant,w->property("homeNeeds").toList().first()));QTRY_COMPARE(w->property("page").toString(),QString("Activity"));
  QMetaObject::invokeMethod(w,"back");QTRY_COMPARE(w->property("page").toString(),QString("Home"));
  QMetaObject::invokeMethod(w,"openRoom",Q_ARG(QVariant,"other"));QTRY_COMPARE(w->property("page").toString(),QString("Chat"));QCOMPARE(w->property("roomId").toString(),QString("other"));
 }
 void aMissingAssistantShowsHowToGetIt(){
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_VERIFY(w->property("started").toBool());
  auto grok=[&]{for(const auto &a:w->property("setup").toMap()["ais"].toList())if(a.toMap()["id"].toString()=="grok")return a.toMap();return QVariantMap();};
  QTRY_VERIFY(!grok().isEmpty());QVERIFY(!grok()["found"].toBool());QCOMPARE(grok()["command"].toString(),QString("install-grok"));QVERIFY(grok()["page"].toString().startsWith("https://"));
  auto dialog=w->findChild<QObject*>("assistantsDialog");QVERIFY(dialog);QMetaObject::invokeMethod(w,"showAssistants");QTRY_VERIFY(dialog->property("visible").toBool());
  // Installed meanwhile: Check again finds it without restarting Hive.
  qputenv("HIVE_FIXTURE_GROK","1");
  QTRY_VERIFY((QMetaObject::invokeMethod(w,"checkAssistants"),grok()["found"].toBool()));
  QTRY_VERIFY(grok()["found"].toBool());QTRY_COMPARE(w->property("notice").toString(),QString("Found: Claude Code, Grok Build."));qunsetenv("HIVE_FIXTURE_GROK");
 }
 void aLongRequestBecomesABrief(){
  QTemporaryFile log;QVERIFY(log.open());qputenv("HIVE_FIXTURE_LOG",log.fileName().toUtf8());
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.rootContext()->setContextProperty("initialRoom","test");engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("roomId").toString(),QString("test"));
  auto composer=w->findChild<QQuickItem*>("composer");auto hint=w->findChild<QQuickItem*>("tooLong");auto body=w->findChild<QQuickItem*>("briefBody");auto title=w->findChild<QQuickItem*>("briefTitle");
  QVERIFY(composer);QVERIFY(hint);QVERIFY(body);QVERIFY(title);QVERIFY(!hint->isVisible());
  // Longer than one message can carry: the app offers the place that has room, and loses nothing on the way.
  QString longText=QString("Plan every bed. ").repeated(2000);composer->setProperty("text",longText);QTRY_VERIFY(hint->isVisible());
  QMetaObject::invokeMethod(w,"composerToBrief");QTRY_COMPARE(w->property("page").toString(),QString("Briefs"));
  QCOMPARE(body->property("text").toString(),longText);QCOMPARE(composer->property("text").toString(),QString());QVERIFY(w->property("briefDirty").toBool());
  QTRY_COMPARE(w->property("briefs").toList().size(),1);
  // Unsaved work is not dropped by opening another brief or switching project.
  QMetaObject::invokeMethod(w,"openBrief",Q_ARG(QVariant,"b1"));QCOMPARE(body->property("text").toString(),longText);
  QMetaObject::invokeMethod(w,"openRoom",Q_ARG(QVariant,"other"));QCOMPARE(w->property("roomId").toString(),QString("test"));QCOMPARE(w->property("page").toString(),QString("Briefs"));
  // Nor by closing the window: it stays open, on the brief, and says why.
  QMetaObject::invokeMethod(w,"back");QTRY_COMPARE(w->property("page").toString(),QString("Chat"));
  QVERIFY(!w->close());QVERIFY(w->isVisible());QCOMPARE(w->property("page").toString(),QString("Briefs"));
  QCOMPARE(w->property("notice").toString(),QString("Your brief has unsaved changes. Save it, or choose Discard changes, then close Hive."));QCOMPARE(body->property("text").toString(),longText);
  title->setProperty("text","Garden plan");QTRY_VERIFY(!w->property("busy").toBool());
  QMetaObject::invokeMethod(w,"saveBrief",Q_ARG(QVariant,true));
  QTRY_COMPARE(w->property("notice").toString(),QString("Saved as version 1, and the team was asked to work from it."));
  QVERIFY(!w->property("briefDirty").toBool());QCOMPARE(w->property("brief").toMap()["id"].toString(),QString("b2"));
  // Asking again for the same saved version posts a request without making another version.
  QTRY_VERIFY(!w->property("busy").toBool());QMetaObject::invokeMethod(w,"saveBrief",Q_ARG(QVariant,true));
  QTRY_COMPARE(w->property("notice").toString(),QString("The team was asked to work from version 1."));
  QFile seen(log.fileName());QVERIFY(seen.open(QIODevice::ReadOnly));auto all=seen.readAll();QCOMPARE(all.count("\"op\": \"brief-save\""),1);QCOMPARE(all.count("\"op\": \"brief-ask\""),1);
  // Opening a saved brief loads the whole text; Back returns to the chat.
  QTRY_VERIFY(!w->property("busy").toBool());QMetaObject::invokeMethod(w,"openBrief",Q_ARG(QVariant,"b1"));QTRY_COMPARE(body->property("text").toString(),QString("Beds, south."));
  QCOMPARE(w->property("brief").toMap()["revision"].toInt(),2);
  QMetaObject::invokeMethod(w,"back");QTRY_COMPARE(w->property("page").toString(),QString("Chat"));
  // With everything saved, the window closes as usual.
  QTRY_VERIFY(!w->property("busy").toBool());QVERIFY(w->close());qunsetenv("HIVE_FIXTURE_LOG");
 }
 void anAssistantIsConnectedFromTheApp(){
  QTemporaryDir tmp;QVERIFY(tmp.isValid());qputenv("HIVE_FIXTURE_CONNECTED",tmp.filePath("connected").toUtf8());
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.rootContext()->setContextProperty("initialRoom","test");engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("roomId").toString(),QString("test"));
  QMetaObject::invokeMethod(w,"editGroup",Q_ARG(QVariant,false));QTRY_COMPARE(w->property("page").toString(),QString("Settings"));
  QTRY_COMPARE(w->property("connectors").toMap()["chats"].toList().size(),1);QCOMPARE(w->property("connectors").toMap()["chats"].toList().first().toMap()["state"].toString(),QString("no"));
  // Nothing changes until the person has read what will change and said yes.
  auto dialog=w->findChild<QObject*>("connectDialog");QVERIFY(dialog);QVERIFY(!QFile::exists(tmp.filePath("connected")));
  dialog->setProperty("chat",w->property("connectors").toMap()["chats"].toList().first());QMetaObject::invokeMethod(dialog,"open");QTRY_VERIFY(dialog->property("visible").toBool());
  QVERIFY(!QFile::exists(tmp.filePath("connected")));
  QTRY_VERIFY(!w->property("busy").toBool());QMetaObject::invokeMethod(dialog,"accept");
  QTRY_COMPARE(w->property("notice").toString(),QString("Demo chat is connected. Restart that chat and it has Hive's tools."));
  QTRY_COMPARE(w->property("connectors").toMap()["chats"].toList().first().toMap()["state"].toString(),QString("connected"));
  qunsetenv("HIVE_FIXTURE_CONNECTED");
 }
 void markingReadCanBeUndone(){
  QTemporaryFile log;QVERIFY(log.open());qputenv("HIVE_FIXTURE_LOG",log.fileName().toUtf8());
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.rootContext()->setContextProperty("initialRoom","test");engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("roomId").toString(),QString("test"));
  auto undo=w->findChild<QQuickItem*>("undo");QVERIFY(undo);QVERIFY(!undo->isVisible());
  QTRY_VERIFY(!w->property("busy").toBool());QMetaObject::invokeMethod(w,"command",Q_ARG(QVariant,"mark-room"),Q_ARG(QVariant,QVariantMap{}),Q_ARG(QVariant,QVariant()));
  QTRY_VERIFY(undo->isVisible());QCOMPARE(w->property("notice").toString(),QString("Marked 3 messages read."));
  QTest::mouseClick(w,Qt::LeftButton,Qt::NoModifier,undo->mapToScene(QPointF(undo->width()/2,undo->height()/2)).toPoint());
  QTRY_COMPARE(w->property("notice").toString(),QString("Undone."));QVERIFY(!undo->isVisible());
  // The one-time code went back to the board, and cannot be offered twice.
  QFile seen(log.fileName());QVERIFY(seen.open(QIODevice::ReadOnly));QVERIFY(seen.readAll().contains("\"tokens\": [\"take-back\"]"));
  QCOMPARE(w->property("undoTokens").toList().size(),0);qunsetenv("HIVE_FIXTURE_LOG");
 }
 void firstStartArrivalPlaysOnceAndRespectsReducedMotion(){
  QTemporaryDir tmp;QVERIFY(tmp.isValid());qputenv("HIVE_FIXTURE_NEW",tmp.filePath("set-up").toUtf8());
  {Backend b;b.setPreference("reducedMotion","");QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
   auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);auto intro=w->findChild<QQuickItem*>("firstStart");QVERIFY(intro);QVERIFY(!intro->isVisible());
   QTRY_VERIFY(intro->property("playing").toBool());QTRY_VERIFY(intro->property("hinted").toBool());
   // It ends by itself, leaves the setup form with the name field ready, and does not come back.
   QTRY_VERIFY_WITH_TIMEOUT(!intro->property("playing").toBool(),8000);QVERIFY(!intro->isVisible());QCOMPARE(w->property("page").toString(),QString("Welcome"));
   auto name=w->findChild<QQuickItem*>("ownerName");QVERIFY(name);QVERIFY(name->hasActiveFocus());
   QMetaObject::invokeMethod(w,"checkAssistants");QTest::qWait(300);QVERIFY(!intro->property("playing").toBool());}
  {Backend b;b.setPreference("reducedMotion","1");QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
   auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("page").toString(),QString("Welcome"));
   auto intro=w->findChild<QQuickItem*>("firstStart");QVERIFY(intro);QTest::qWait(300);QVERIFY(!intro->property("playing").toBool());QVERIFY(!intro->isVisible());b.setPreference("reducedMotion","");}
  qunsetenv("HIVE_FIXTURE_NEW");
 }
 void firstRunAsksForANameThenStartsAProject(){
  QTemporaryDir tmp;QVERIFY(tmp.isValid());qputenv("HIVE_FIXTURE_NEW",tmp.filePath("set-up").toUtf8());
  Backend b;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&b);engine.load(QUrl("qrc:/Main.qml"));QVERIFY(!engine.rootObjects().isEmpty());
  auto w=qobject_cast<QQuickWindow*>(engine.rootObjects().first());QVERIFY(w);QTRY_COMPARE(w->property("page").toString(),QString("Welcome"));
  QVERIFY(!w->property("started").toBool());QCOMPARE(w->property("roomId").toString(),QString());
  // The arrival plays over the form; one click ends it and is not passed on to the form.
  auto intro=w->findChild<QQuickItem*>("firstStart");QVERIFY(intro);QTRY_VERIFY(intro->property("playing").toBool());QVERIFY(intro->isVisible());
  QTest::mouseClick(w,Qt::LeftButton,Qt::NoModifier,QPoint(w->width()/2,w->height()/2));QTRY_VERIFY(!intro->property("playing").toBool());QVERIFY(!intro->isVisible());
  // Nothing else is reachable until setup is done.
  QMetaObject::invokeMethod(w,"showPage",Q_ARG(QVariant,"Activity"));QMetaObject::invokeMethod(w,"editGroup",Q_ARG(QVariant,true));QCOMPARE(w->property("page").toString(),QString("Welcome"));
  auto finish=w->findChild<QQuickItem*>("finishSetup");auto name=w->findChild<QQuickItem*>("ownerName");QVERIFY(finish);QVERIFY(name);QTRY_VERIFY(finish->width()>10);QVERIFY(!finish->isEnabled());
  name->setProperty("text","Alex");QTRY_VERIFY(finish->isEnabled());
  QTest::mouseClick(w,Qt::LeftButton,Qt::NoModifier,finish->mapToScene(QPointF(finish->width()/2,finish->height()/2)).toPoint());
  QTRY_VERIFY(w->property("started").toBool());QCOMPARE(w->property("ownerName").toString(),QString("Alex"));
  QTRY_COMPARE(w->property("page").toString(),QString("NewProject"));QVERIFY(QFile::exists(tmp.filePath("set-up")));
  qunsetenv("HIVE_FIXTURE_NEW");
 }
};
QTEST_MAIN(HiveTests)
#include "hive_tests.moc"
