#pragma once
#include <QObject>
#include <QVariantMap>
#include <QProcess>
#include <QHash>
#include <QFileSystemWatcher>
class Backend : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString optionalPanel READ optionalPanel CONSTANT)
    Q_PROPERTY(QString voiceState READ voiceState NOTIFY voiceChanged)
public:
    using QObject::QObject;
    QString optionalPanel() const;
    ~Backend();
    QString voiceState() const {return speechState;}
    Q_INVOKABLE void startVoice(int pauseSeconds=2);
    Q_INVOKABLE void finishVoice();
    Q_INVOKABLE void stopVoice();
    Q_INVOKABLE void speak(const QString &text);
    Q_INVOKABLE bool dictationAvailable() const;
    Q_INVOKABLE bool readAloudAvailable() const;
    Q_INVOKABLE bool request(const QString &tag,const QVariantMap &data);
    Q_INVOKABLE void cancel(const QString &tag);
    Q_INVOKABLE bool providerAvailable(const QString &provider) const;
    Q_INVOKABLE bool openProvider(const QString &provider);
    Q_INVOKABLE void chooseFiles();
    Q_INVOKABLE void copy(const QString &text);
    Q_INVOKABLE QString formatted(const QString &markdown) const;
    Q_INVOKABLE bool open(const QString &path);
    Q_INVOKABLE QVariantMap draft(const QString &key);
    Q_INVOKABLE void saveDraft(const QString &key,const QString &text,const QVariantList &files,const QString &request=QString(),bool quiet=false);
    Q_INVOKABLE QString preference(const QString &key);
    Q_INVOKABLE void setPreference(const QString &key,const QString &value);
    // Tell the window the moment the board file changes, so new messages do not wait for the next timed refresh.
    Q_INVOKABLE void watchBoard(const QString &database);
    // Tell the window when the person uses it (pointer or keys), so decorative motion can rest when nobody is there.
    Q_INVOKABLE void watchInput();
signals:
    void voiceChanged();
    void voiceTiming(double seconds,double remaining);
    void voiceText(QString text);
    void voiceError(QString text);
    void result(QString tag,QString json);
    void navigate(QString room,QString view,QString chat);
    void filesSelected(QStringList paths);
    void boardChanged();
    void input();
protected:
    bool eventFilter(QObject *watched,QEvent *event) override;
private slots:
    void fileResponse(uint response,const QVariantMap &results);
private:
    QProcess *speech=nullptr;
    QString speechState="idle";
    void runVoice(const QString &action,const QString &text=QString(),int pauseSeconds=2);
    QHash<QString,QProcess*> jobs;
    QFileSystemWatcher *watcher=nullptr;
    QString board;
    void rewatch();
    bool watchingInput=false;
    qint64 lastInput=0;
};
