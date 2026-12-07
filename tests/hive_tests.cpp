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
 void initTestCase(){qputenv("HIVE_BRIDGE",QDir::current().absoluteFilePath("../../tests/fake_bridge.py").toUtf8());QCoreApplication::setOrganizationName("HiveTests");QCoreApplication::setApplicationName("HiveTests");QSettings::setDefaultFormat(QSettings::IniFormat);QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,config.path());QQuickStyle::setStyle("Material");}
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
