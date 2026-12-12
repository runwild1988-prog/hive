#include "backend.h"
#include <QGuiApplication>
#include <QClipboard>
#include <QDesktopServices>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSettings>
#include <QStandardPaths>
#include <QTimer>
#include <QTcpSocket>
#include <QHostAddress>
#include <QDir>
#include <QFileInfo>
#include <QFont>
#include <QTextBlock>
#include <QTextCursor>
#include <QTextDocument>
#include <signal.h>
#include <unistd.h>
Backend::~Backend(){stopVoice();for(auto p:jobs.values()){if(p->processId()>0)::kill(-p->processId(),SIGTERM);p->waitForFinished(1000);}}
bool Backend::request(const QString &tag,const QVariantMap &data){
    if(jobs.contains(tag))return false;
    auto p=new QProcess(this);jobs.insert(tag,p);
    p->setChildProcessModifier([]{::setsid();});
    auto timer=new QTimer(p);timer->setSingleShot(true);
    connect(timer,&QTimer::timeout,this,[this,tag]{cancel(tag);});
    connect(p,&QProcess::errorOccurred,this,[this,p,tag](QProcess::ProcessError err){
        if(err==QProcess::FailedToStart){jobs.remove(tag);emit result(tag,"{\"error\":\"Could not start the local Hive adapter\"}");p->deleteLater();}
    });
    connect(p,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),this,[this,p,tag,timer](int,QProcess::ExitStatus){
        timer->stop();auto bytes=p->readAllStandardOutput();QJsonParseError err;QJsonDocument::fromJson(bytes,&err);
        if(p->property("cancelled").toBool())bytes="{\"error\":\"Local run stopped. Remote work may continue; inspect the result before retrying.\"}";
        else if(err.error!=QJsonParseError::NoError)bytes="{\"error\":\"The local adapter returned an invalid response. Check service health.\"}";
        jobs.remove(tag);emit result(tag,QString::fromUtf8(bytes));p->deleteLater();
    });
    QString bridge=qEnvironmentVariable("HIVE_BRIDGE");
    if(bridge.isEmpty()){bridge="/usr/share/hive/bridge.py";if(!QFileInfo::exists(bridge))bridge=QDir::homePath()+"/Work/hive/bridge.py";}
    p->start("/usr/bin/python",{bridge});
    p->write(QJsonDocument(QJsonObject::fromVariantMap(data)).toJson(QJsonDocument::Compact));p->closeWriteChannel();
    timer->start(data.value("op")=="worker-run"?600000:60000);return true;
}
void Backend::cancel(const QString &tag){auto p=jobs.value(tag);if(!p)return;p->setProperty("cancelled",true);if(p->processId()>0)::kill(-p->processId(),SIGTERM);QTimer::singleShot(1500,p,[p]{if(p->state()!=QProcess::NotRunning && p->processId()>0)::kill(-p->processId(),SIGKILL);});}
void Backend::copy(const QString &text){QGuiApplication::clipboard()->setText(text);}
// Chats write Markdown. Render it for reading, with raw HTML dropped and images replaced by their
// address as text, so displaying a message can never fetch anything.
QString Backend::formatted(const QString &markdown) const{
    QTextDocument doc;QFont font=QGuiApplication::font();font.setPixelSize(15);doc.setDefaultFont(font);
    // GitHub-style tables, task lists and bare links, but not ~strikethrough~: chats write paths such as ~/Work
    // and a second ~ later in the message would strike out everything between them. 0x0200 strikethrough, 0x4000 underline.
    doc.setMarkdown(markdown,QTextDocument::MarkdownFeatures((QTextDocument::MarkdownDialectGitHub & ~0x4200)|QTextDocument::MarkdownNoHTML));
    struct Image{int position;int length;QString name;};QList<Image> images;
    for(QTextBlock block=doc.begin();block!=doc.end();block=block.next())
        for(auto it=block.begin();!it.atEnd();++it){auto part=it.fragment();if(part.charFormat().isImageFormat())images.append({part.position(),part.length(),part.charFormat().toImageFormat().name()});}
    QTextCursor cursor(&doc);
    for(auto image=images.crbegin();image!=images.crend();++image){cursor.setPosition(image->position);cursor.setPosition(image->position+image->length,QTextCursor::KeepAnchor);cursor.insertText("[image: "+image->name+"]",QTextCharFormat());}
    return doc.toHtml();
}
bool Backend::open(const QString &path){QUrl url(path);if(QFileInfo(path).exists())url=QUrl::fromLocalFile(path);if(!QStringList{"file","http","https"}.contains(url.scheme()))return false;return QDesktopServices::openUrl(url);}
QVariantMap Backend::draft(const QString &key){
    QSettings s;
    if(s.contains("drafts/"+key))return s.value("drafts/"+key).toMap();
    // Preserve group drafts from the old floating panel without moving or deleting it.
    QSettings legacy(QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation)+"/common-room-drafts.ini",QSettings::IniFormat);
    auto saved=legacy.value("drafts/"+key+"/_group").toString().toUtf8();
    return QJsonDocument::fromJson(saved).object().toVariantMap();
}
void Backend::saveDraft(const QString &key,const QString &text,const QVariantList &files,const QString &request,bool quiet){QSettings s;s.setValue("drafts/"+key,QVariantMap{{"text",text},{"files",files},{"request",request},{"quiet",quiet}});s.sync();}
QString Backend::preference(const QString &key){QSettings s;return s.value("preferences/"+key).toString();}
void Backend::setPreference(const QString &key,const QString &value){QSettings s;s.setValue("preferences/"+key,value);s.sync();}

void Backend::rewatch(){
    // The write-ahead file comes and goes; watch whichever of the three exist right now.
    for(const auto &path:{board,board+"-wal",QFileInfo(board).absolutePath()})
        if(QFileInfo::exists(path) && !watcher->files().contains(path) && !watcher->directories().contains(path))watcher->addPath(path);
}
void Backend::watchBoard(const QString &database){
    if(database.isEmpty() || database==board)return;
    board=database;
    if(watcher)watcher->deleteLater();
    watcher=new QFileSystemWatcher(this);
    auto changed=[this]{rewatch();emit boardChanged();};
    connect(watcher,&QFileSystemWatcher::fileChanged,this,changed);
    connect(watcher,&QFileSystemWatcher::directoryChanged,this,changed);
    rewatch();
}
#include <QEvent>
#include <QDateTime>
// An animation that never stops makes the whole window redraw at the screen's full rate, all day.
// The window therefore asks to hear about use, and rests its motion a little after the last of it.
void Backend::watchInput(){if(watchingInput)return;watchingInput=true;qApp->installEventFilter(this);}
bool Backend::eventFilter(QObject *,QEvent *event){
    switch(event->type()){
    case QEvent::MouseMove:case QEvent::MouseButtonPress:case QEvent::Wheel:case QEvent::KeyPress:case QEvent::TouchBegin:case QEvent::TouchUpdate:case QEvent::TabletMove:{
        // One event passes here several times on its way down; twice a second is plenty.
        auto now=QDateTime::currentMSecsSinceEpoch();
        if(now-lastInput>=500){lastInput=now;emit input();}
        break;}
    default:break;
    }
    return false;
}
#include <QDBusConnection>
#include <QDBusInterface>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusObjectPath>
#include <QDBusMetaType>
#include <QUuid>
void Backend::chooseFiles(){
    auto bus=QDBusConnection::sessionBus();QString token="hive"+QUuid::createUuid().toString(QUuid::Id128);
    QString sender=bus.baseService().mid(1).replace('.','_');
    QString path="/org/freedesktop/portal/desktop/request/"+sender+"/"+token;
    bus.connect("org.freedesktop.portal.Desktop",path,"org.freedesktop.portal.Request","Response",this,SLOT(fileResponse(uint,QVariantMap)));
    QDBusInterface chooser("org.freedesktop.portal.Desktop","/org/freedesktop/portal/desktop","org.freedesktop.portal.FileChooser",bus);
    auto call=chooser.asyncCall("OpenFile",QString(),tr("Attach files"),QVariantMap{{"handle_token",token},{"multiple",true},{"modal",true}});
    auto watcher=new QDBusPendingCallWatcher(call,this);
    connect(watcher,&QDBusPendingCallWatcher::finished,this,[this,watcher]{QDBusPendingReply<QDBusObjectPath> reply=*watcher;if(reply.isError())emit result("picker","{\"error\":\"The system file picker is unavailable. You can still drag files into the message box.\"}");watcher->deleteLater();});
}
void Backend::fileResponse(uint response,const QVariantMap &results){if(response!=0)return;QStringList paths;for(const auto &uri:qdbus_cast<QStringList>(results.value("uris"))){auto url=QUrl(uri);if(url.isLocalFile())paths.append(url.toLocalFile());}emit filesSelected(paths);}

bool Backend::providerAvailable(const QString &provider) const{
    if(provider=="claude")return !QStandardPaths::findExecutable("claude").isEmpty();
    const QString desktop=provider=="ccw"?"OpenRouter-Harness":provider=="codex"?"chatgpt":provider=="grok"?"grok-bot":"";
    if(desktop.isEmpty() || QStandardPaths::findExecutable("gtk-launch").isEmpty())return false;
    const auto path=QStandardPaths::locate(QStandardPaths::GenericDataLocation,"applications/"+desktop+".desktop");
    if(path.isEmpty())return false;
    QSettings entry(path,QSettings::IniFormat);entry.beginGroup("Desktop Entry");
    if(entry.value("Hidden",false).toBool())return false;
    auto command=entry.value("TryExec").toString();
    if(command.isEmpty()){
        auto parts=QProcess::splitCommand(entry.value("Exec").toString());
        if(parts.isEmpty())return false;
        command=parts.first();
    }
    return command.startsWith('/')?QFileInfo(command).isExecutable():!QStandardPaths::findExecutable(command).isEmpty();
}

bool Backend::openProvider(const QString &provider){
    if(!providerAvailable(provider))return false;
    if(provider=="ccw"){
        if(QStandardPaths::locate(QStandardPaths::GenericDataLocation,"applications/OpenRouter-Harness.desktop").isEmpty())return false;
        return QProcess::startDetached("gtk-launch",{"OpenRouter-Harness"});
    }
    if(provider=="claude")return QProcess::startDetached("claude",{"--desktop"});
    if(provider=="codex")return QProcess::startDetached("gtk-launch",{"chatgpt"});
    if(provider=="grok")return QProcess::startDetached("gtk-launch",{"grok-bot"});
    return false;
}

static QString voiceScript(){
    QString bridge=qEnvironmentVariable("HIVE_BRIDGE");
    if(bridge.isEmpty()){bridge="/usr/share/hive/bridge.py";if(!QFileInfo::exists(bridge))bridge=QDir::homePath()+"/Work/hive/bridge.py";}
    return QFileInfo(bridge).absolutePath()+"/voice.py";
}
// Voice is optional. The window asks these before it shows any voice control, so a computer
// without the tools sees none. HIVE_VOICE=on/off is for the tests, which have no microphone.
static int voiceForced(){auto v=qEnvironmentVariable("HIVE_VOICE");return v=="on"?1:v=="off"?0:-1;}
bool Backend::dictationAvailable() const {
    if(voiceForced()>=0)return voiceForced();
    return QFileInfo::exists(voiceScript()) && !QStandardPaths::findExecutable("ffmpeg").isEmpty() && !QStandardPaths::findExecutable("superwhisper").isEmpty();
}
bool Backend::readAloudAvailable() const {
    if(voiceForced()>=0)return voiceForced();
    if(!QFileInfo::exists(voiceScript()) || QStandardPaths::findExecutable("ffplay").isEmpty())return false;
    QTcpSocket probe;probe.connectToHost(QHostAddress::LocalHost,47900);   // the local voice service, when this computer has one
    return probe.waitForConnected(150);
}
// Voice is separate from the short-lived board request adapter. Stop affects only this job's process group.
void Backend::runVoice(const QString &action,const QString &text,int pauseSeconds){
    stopVoice();
    auto script=voiceScript();
    if(!QFileInfo::exists(script)){emit voiceError(tr("The voice adapter is not installed."));return;}
    auto p=new QProcess(this);speech=p;speechState="starting";emit voiceChanged();
    p->setChildProcessModifier([]{::setsid();});
    connect(p,&QProcess::readyReadStandardOutput,this,[this,p]{
        while(p->canReadLine()){
            auto data=QJsonDocument::fromJson(p->readLine()).object();
            if(speech!=p)continue;
            if(data.contains("state")){speechState=data["state"].toString();emit voiceChanged();}
            if(data.contains("seconds"))emit voiceTiming(data["seconds"].toDouble(),data["remaining"].toDouble(-1));
            if(data.contains("text"))emit voiceText(data["text"].toString());
            if(data.contains("error"))emit voiceError(data["error"].toString());
        }
    });
    connect(p,&QProcess::errorOccurred,this,[this,p](QProcess::ProcessError error){if(speech==p && error==QProcess::FailedToStart){speech=nullptr;speechState="idle";emit voiceChanged();emit voiceError(tr("Could not start voice."));p->deleteLater();}});
    connect(p,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),this,[this,p](int code,QProcess::ExitStatus){if(speech==p){speech=nullptr;speechState="idle";emit voiceChanged();if(code)emit voiceError(tr("Voice stopped unexpectedly."));}p->deleteLater();});
    QStringList args{script,action};if(action=="listen")args.append(QString::number(pauseSeconds));
    p->start("/usr/bin/python",args);
    if(action=="speak"){p->write(text.toUtf8());p->closeWriteChannel();}
}
void Backend::startVoice(int pauseSeconds){runVoice("listen",QString(),pauseSeconds);}
void Backend::finishVoice(){if(speech && speechState=="recording"){speechState="transcribing";emit voiceChanged();speech->write("stop\n");}}
void Backend::speak(const QString &text){QTextDocument doc;doc.setMarkdown(text,QTextDocument::MarkdownNoHTML);runVoice("speak",doc.toPlainText());}
void Backend::stopVoice(){if(!speech)return;auto p=speech;speech=nullptr;if(p->processId()>0)::kill(-p->processId(),SIGTERM);if(!p->waitForFinished(1000) && p->processId()>0){::kill(-p->processId(),SIGKILL);p->waitForFinished(1000);}speechState="idle";emit voiceChanged();}

// Opt-in local extension: ordinary Hive starts without loading any Bee code.
QString Backend::optionalPanel() const {
    const QString path=qEnvironmentVariable("HIVE_BEE_PANEL");
    const QFileInfo file(path);
    if(path.isEmpty() || !file.isAbsolute() || !file.isFile() || !file.isReadable())return {};
    return QUrl::fromLocalFile(file.absoluteFilePath()).toString();
}
