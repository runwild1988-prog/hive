#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickStyle>
#include <QLocalServer>
#include <QLocalSocket>
#include <QLockFile>
#include <QStandardPaths>
#include <QTimer>
#include <QQuickWindow>
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>
#include <sys/stat.h>
#include "backend.h"
int main(int argc,char **argv){
    ::umask(0077);
    QGuiApplication app(argc,argv);app.setApplicationName("hive");app.setOrganizationName("Hive");app.setApplicationVersion("0.2.1");app.setDesktopFileName("hive");
    if(qEnvironmentVariableIsSet("HIVE_BEE_PANEL"))app.setApplicationName("hive-bee-preview");
    auto args=app.arguments();QString room;int pos=args.indexOf("--room");if(pos>=0 && pos+1<args.size())room=args[pos+1];
    QString view;pos=args.indexOf("--view");if(pos>=0 && pos+1<args.size())view=args[pos+1];
    QString chat;pos=args.indexOf("--chat");if(pos>=0 && pos+1<args.size())chat=args[pos+1];
    auto runtime=QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation);
    const QString instance=qEnvironmentVariableIsSet("HIVE_BEE_PANEL")?"/hive-bee-preview":"/hive-app";
    QLockFile lock(runtime+instance+".lock");QLocalServer server;
    bool testing=args.contains("--smoke");
    if(!testing){
        if(!lock.tryLock(0)){QLocalSocket client;client.connectToServer(runtime+instance+".sock");if(client.waitForConnected(2000)){client.write(QJsonDocument(QJsonObject{{"room",room},{"view",view},{"chat",chat}}).toJson(QJsonDocument::Compact)+"\n");client.waitForBytesWritten(1000);return 0;}return 1;}
        QLocalServer::removeServer(runtime+instance+".sock");server.listen(runtime+instance+".sock");
    }
    QQuickStyle::setStyle("Material");Backend backend;QQmlApplicationEngine engine;engine.rootContext()->setContextProperty("backend",&backend);engine.rootContext()->setContextProperty("initialRoom",room);engine.rootContext()->setContextProperty("initialView",view);engine.rootContext()->setContextProperty("initialChat",chat);
    engine.load(QUrl("qrc:/Main.qml"));if(engine.rootObjects().isEmpty())return 1;
    auto window=qobject_cast<QQuickWindow*>(engine.rootObjects().first());
    QObject::connect(&server,&QLocalServer::newConnection,&app,[&]{auto c=server.nextPendingConnection();QObject::connect(c,&QLocalSocket::readyRead,&backend,[&,c]{if(!c->canReadLine())return;auto target=QJsonDocument::fromJson(c->readLine()).object();window->showNormal();window->raise();window->requestActivate();emit backend.navigate(target["room"].toString(),target["view"].toString(),target["chat"].toString());c->disconnectFromServer();});QObject::connect(c,&QLocalSocket::disconnected,c,&QObject::deleteLater);});
    if(testing){
        int viewIndex=args.indexOf("--view");if(viewIndex>=0 && viewIndex+1<args.size())QTimer::singleShot(500,&app,[&,viewIndex]{auto name=args[viewIndex+1];
            // Settings and New project load their data first, so they open through the same call the buttons use.
            if(name=="Settings" || name=="NewProject")QMetaObject::invokeMethod(window,"editGroup",Q_ARG(QVariant,name=="NewProject"));
            else if(name=="Guide"){if(auto guide=window->findChild<QObject*>("guide"))QMetaObject::invokeMethod(guide,"open");}
            else QMetaObject::invokeMethod(window,"showPage",Q_ARG(QVariant,name));});
        QTimer::singleShot(2000,&app,[&]{int shot=args.indexOf("--screenshot");if(shot>=0 && shot+1<args.size())window->grabWindow().save(args[shot+1]);app.quit();});}
    return app.exec();
}
