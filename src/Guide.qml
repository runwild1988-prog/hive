import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The built-in Guide: works with no AI and no network. It answers from HelpTopics, puts the topics for the
// screen you are on first, and lists what needs attention right now with a button that takes you there.
Popup {
    id:guide
    required property var app
    property var now:[]            // live findings from the bridge's "guide" check
    property bool checking:false
    property int expanded:-1         // index into shown of the answer that is expanded
    readonly property var all:helpTopics.topics
    readonly property var shown:{
        let words=ask.text.toLowerCase().split(/\s+/).filter(w=>w.length>1)
        let here=app.page
        let scored=all.map((t,i)=>{
            let text=(t.q+" "+t.words+" "+t.a).toLowerCase()
            let hits=words.filter(w=>text.includes(w)).length
            let title=words.filter(w=>(t.q+" "+t.words).toLowerCase().includes(w)).length
            return {t:t,i:i,score:words.length?hits*2+title:(t.pages.includes(here)?1:0),hits:hits}
        })
        if(words.length)scored=scored.filter(s=>s.hits>0)
        return scored.sort((a,b)=>b.score-a.score || a.i-b.i).map(s=>s.t)
    }
    function check(){if(app.started && app.api("guide",{op:"guide",room:app.roomId}))checking=true}
    function go(target){
        close()
        if(app.signInFor(target))app.signIn(app.signInFor(target))
        else if(target==="new")app.editGroup(true)
        else if(target==="settings")app.editGroup(false)
        else if(target==="assistants")app.showAssistants()
        else if(target)app.showPage(target)
    }
    HelpTopics {id:helpTopics}
    Connections {
        target:backend
        function onResult(tag,json){
            if(tag!=="guide")return
            guide.checking=false
            try{let value=JSON.parse(json);guide.now=Array.isArray(value)?value:[]}catch(e){guide.now=[]}
        }
    }
    x:parent?parent.width-width:0;y:0;width:parent?Math.min(460,parent.width*0.46):460;height:parent?parent.height:600
    modal:false;focus:true;padding:16;closePolicy:Popup.CloseOnEscape
    onOpened:{expanded=-1;ask.forceActiveFocus();check()}
    onClosed:ask.clear()
    background:Rectangle {color:guide.app.theme.sidebar;border.color:guide.app.theme.line}
    contentItem:ColumnLayout {
        spacing:10
        RowLayout {Layout.fillWidth:true
            Label {text:qsTr("Guide");font.pixelSize:20;font.bold:true;Layout.fillWidth:true}
            Button {flat:true;text:qsTr("Close");onClicked:guide.close()}
        }
        TextField {
            id:ask;objectName:"guideAsk";Layout.fillWidth:true;placeholderText:qsTr("Ask how to do something…")
            onTextChanged:guide.expanded=text.trim()?0:-1
        }
        ScrollView {
            id:scroll;Layout.fillWidth:true;Layout.fillHeight:true;clip:true;contentWidth:availableWidth
            ColumnLayout {
                width:scroll.availableWidth;spacing:8
                // ── Right now ────────────────────────────────────────────────
                Label {visible:!ask.text.trim();text:qsTr("Right now");font.bold:true;color:guide.app.theme.cyan}
                Label {
                    objectName:"guideCalm";visible:!ask.text.trim() && !guide.now.length;Layout.fillWidth:true;wrapMode:Text.Wrap;color:guide.app.theme.muted;textFormat:Text.PlainText
                    text:guide.checking?qsTr("Checking…"):!guide.app.started?qsTr("Finish setup first: enter your name and choose Set up Hive."):qsTr("Nothing needs you. Everything Hive can check is working.")
                }
                Repeater {
                    model:ask.text.trim()?[]:guide.now
                    Rectangle {
                        required property var modelData
                        Layout.fillWidth:true;implicitHeight:finding.implicitHeight+18;radius:8
                        color:modelData.level==="problem"?"#3d2039":guide.app.theme.panel;border.color:guide.app.theme.line
                        ColumnLayout {id:finding;anchors.fill:parent;anchors.margins:9;spacing:4
                            Label {Layout.fillWidth:true;wrapMode:Text.Wrap;font.bold:true;textFormat:Text.PlainText;text:modelData.title}
                            Label {Layout.fillWidth:true;wrapMode:Text.Wrap;textFormat:Text.PlainText;color:guide.app.theme.muted;text:modelData.detail}
                            Button {visible:!!modelData.go;text:modelData.label || qsTr("Show me");onClicked:guide.go(modelData.go)}
                        }
                    }
                }
                // ── Answers ──────────────────────────────────────────────────
                Label {text:ask.text.trim()?qsTr("Answers"):qsTr("How do I…");font.bold:true;color:guide.app.theme.cyan;topPadding:6}
                Label {
                    objectName:"guideNone";visible:!!ask.text.trim() && !guide.shown.length;Layout.fillWidth:true;wrapMode:Text.Wrap;color:guide.app.theme.muted;textFormat:Text.PlainText
                    text:qsTr("No built-in answer matches that. Try fewer or different words, such as \"reply\", \"add\" or \"long\".")
                }
                Repeater {
                    model:guide.shown
                    Rectangle {
                        required property var modelData
                        required property int index
                        readonly property bool open:guide.expanded===index
                        Layout.fillWidth:true;implicitHeight:topic.implicitHeight+16;radius:8
                        color:open?guide.app.theme.raised:guide.app.theme.panel;border.color:guide.app.theme.line
                        ColumnLayout {id:topic;anchors.fill:parent;anchors.margins:8;spacing:6
                            Label {Layout.fillWidth:true;wrapMode:Text.Wrap;font.bold:open;textFormat:Text.PlainText;text:modelData.q}
                            Label {visible:open;Layout.fillWidth:true;wrapMode:Text.Wrap;textFormat:Text.PlainText;color:guide.app.theme.text;text:modelData.a}
                            Button {visible:open && !!modelData.go && guide.app.started;text:modelData.label || qsTr("Show me");onClicked:guide.go(modelData.go)}
                        }
                        MouseArea {anchors.fill:parent;z:-1;cursorShape:Qt.PointingHandCursor;onClicked:guide.expanded=parent.open?-1:parent.index}
                    }
                }
            }
        }
        Label {Layout.fillWidth:true;wrapMode:Text.Wrap;font.pixelSize:11;color:guide.app.theme.muted;textFormat:Text.PlainText
            text:qsTr("This Guide is built in: it needs no AI, no account and no internet.")}
    }
}
