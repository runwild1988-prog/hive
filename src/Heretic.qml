import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

Rectangle {
    id:root;objectName:"hereticWorkspace";color:"#100c1b";radius:12;border.color:"#694884"
    property var catalog:[]
    property var chats:[]
    property var messages:[]
    property var permissions:[]
    property string chat:""
    property string model:""
    property string note:qsTr("Cloud coding, inside Hive. Connect an account, pick a model, start a chat.")
    property bool engineReady:false
    property string engineHelp:qsTr("Checking the cloud coding engine…")
    property bool configuring:true
    property bool pending:false
    property bool working:false
    property var drafts:({})
    property string ticket:""
    property string newTicket:""
    property string sendingText:""
    property string sendingChat:""
    property var filtered:catalog.filter(m=>(!onlyUncensored.checked || m.uncensored) && (m.id+" "+m.label).toLowerCase().includes(search.text.toLowerCase()))
    function id(){return Date.now().toString(36)+Math.random().toString(36).slice(2)}
    function ask(action,values){
        if(action!=="read" && pending)return false
        let data=Object.assign({op:"heretic",action:action},values || {})
        if(backend.request("heretic-"+action,data)){if(action!=="read")pending=true;return true}
        return false
    }
    function read(){if(chat)ask("read",{chat:chat})}
    function enter(value){
        if(pending)return
        let next=Object.assign({},drafts);next[chat]=input.text;drafts=next
        chat=value;configuring=false;messages=[];permissions=[];ticket="";input.text=(backend.draft("heretic:"+chat).text || "");read()
    }
    onVisibleChanged:{if(visible)ask("catalog");else connect.close()}
    Timer {interval:5000;repeat:true;running:root.visible && root.engineReady && !!root.chat;onTriggered:root.read()}
    Connections {
        target:backend
        function onResult(tag,json){
            if(!tag.startsWith("heretic-"))return
            let action=tag.slice(8),v=JSON.parse(json)
            if(action!=="read" && action!=="stop")root.pending=false
            if(typeof v.available!=="undefined")root.engineReady=v.available
            if(v.message){root.engineHelp=v.message;root.note=v.message}
            if(v.error){root.note=v.error;return}
            if(v.models)root.catalog=v.models
            if(v.chats)root.chats=v.chats
            if(action==="connect"){root.note=v.message;root.ask("catalog")}
            if(action==="new"){root.newTicket="";root.enter(v.chat)}
            if(action==="read" && v.chat===root.chat){
                if(JSON.stringify(root.messages)!==JSON.stringify(v.messages)){root.messages=v.messages;Qt.callLater(()=>log.positionViewAtEnd())}
                root.permissions=v.permissions;root.working=v.working;root.model=v.model
                root.note=(v.working?qsTr("Working"):qsTr("Ready"))+" · "+v.model+(typeof v.cost==="number"?" · $"+v.cost.toFixed(4):"")
            }
            if(action==="send"){
                root.ticket="";if(root.chat===root.sendingChat && input.text===root.sendingText)input.clear()
                root.note=qsTr("Queued with the coding engine; waiting for its reply.");root.read()
            }
            if(action==="model" || action==="permission" || action==="stop")root.read()
        }
    }
    ColumnLayout {
        anchors.fill:parent;anchors.margins:18;spacing:10
        ColumnLayout {Layout.fillWidth:true
            Label {text:"HERETIC / CLOUD";color:"#b4ff57";font.pixelSize:22;font.bold:true;font.letterSpacing:2}
            Flow {Layout.fillWidth:true;Layout.minimumWidth:0;spacing:6
            Button {text:root.configuring?qsTr("Hide setup"):qsTr("Models / new chat");onClicked:root.configuring=!root.configuring}
            Button {objectName:"hereticConnect";text:qsTr("Connect account");enabled:root.engineReady;onClicked:connect.open()}
            Button {objectName:"ccwExtras";visible:root.visible && backend.providerAvailable("ccw");text:qsTr("CCW extras ↗");ToolTip.visible:hovered;ToolTip.text:qsTr("Open the optional CCW media, model lab and spending tools");onClicked:if(!backend.openProvider("ccw"))root.note=qsTr("The optional CCW app is not installed on this computer.")}
            Button {text:qsTr("Refresh models");enabled:!root.pending;onClicked:root.ask("catalog")}
            }
        }
        ColumnLayout {
            objectName:"hereticSetup";visible:!root.engineReady;Layout.fillWidth:true;spacing:10
            Label {Layout.fillWidth:true;wrapMode:Text.Wrap;color:"#f0eaff";text:root.engineHelp}
            Label {Layout.fillWidth:true;wrapMode:Text.Wrap;color:"#bbaccd";text:qsTr("1. Install OpenCode 2 using its official guide. The copied npm command requires Node.js/npm.
2. Choose Check again here—no Hive restart needed.
3. Connect a funded NanoGPT or OpenRouter account, then pick a cloud model.")}
            Flow {Layout.fillWidth:true;spacing:8
                Button {text:qsTr("Installation guide ↗");onClicked:backend.open("https://opencode.ai/docs")}
                Button {text:qsTr("Copy install command");onClicked:{backend.copy("npm install -g @opencode/cli");root.note=qsTr("Copied. Run once in your terminal, then choose Check again.")}}
                Button {objectName:"hereticCheckAgain";text:qsTr("Check again");enabled:!root.pending;onClicked:root.ask("catalog")}
            }
        }
        Label {visible:root.configuring && root.engineReady;Layout.fillWidth:true;Layout.minimumWidth:0;wrapMode:Text.Wrap;color:"#bbaccd";text:qsTr("1  Connect NanoGPT or OpenRouter   →   2  Choose a cloud model   →   3  Start a chat. No local model downloads.")}
        RowLayout {visible:root.configuring && root.engineReady;Layout.fillWidth:true
            TextField {id:search;Layout.fillWidth:true;Layout.minimumWidth:0;placeholderText:qsTr("Search cloud models…")}
            CheckBox {id:onlyUncensored;objectName:"hereticFilter";checked:true;text:qsTr("Uncensored only")}
        }
        ComboBox {id:picker;visible:root.configuring && root.engineReady;objectName:"hereticModels";Layout.fillWidth:true;Layout.minimumWidth:0;model:root.filtered;textRole:"label";valueRole:"id"}
        Label {visible:root.configuring && root.engineReady;Layout.fillWidth:true;Layout.minimumWidth:0;color:"#bbaccd";wrapMode:Text.Wrap;text:root.filtered.length?((root.filtered[picker.currentIndex] || {}).tools?"":qsTr("Chat-only model: choose a tool-capable model for coding. "))+((root.filtered[picker.currentIndex] || {}).price || ""):qsTr("No matching connected models. Connect an account or turn off the filter. Labels reflect model names, not a guarantee of behavior.")}
        RowLayout {visible:root.configuring && root.engineReady;Layout.fillWidth:true
            TextField {id:folder;Layout.fillWidth:true;Layout.minimumWidth:0;placeholderText:qsTr("Workspace folder (blank: ~/Hive Projects/Heretic)")}
            Button {objectName:"hereticNew";text:qsTr("New chat");enabled:!root.pending && picker.currentIndex>=0 && !!(root.filtered[picker.currentIndex] || {}).tools;onClicked:{if(!root.newTicket)root.newTicket=root.id();root.ask("new",{model:picker.currentValue,folder:folder.text,request:root.newTicket})}}
            Button {text:qsTr("Use model");enabled:!!root.chat && !root.pending && !root.working && picker.currentIndex>=0 && !!(root.filtered[picker.currentIndex] || {}).tools;onClicked:root.ask("model",{chat:root.chat,model:picker.currentValue})}
        }
        RowLayout {visible:!root.configuring || root.height>680;Layout.fillWidth:true;Layout.minimumWidth:0;Layout.fillHeight:true;spacing:12
            ListView {Layout.preferredWidth:root.width<700?125:180;Layout.fillHeight:true;clip:true;model:root.chats;spacing:4
                delegate:Button {required property var modelData;width:ListView.view.width;text:modelData.title;highlighted:root.chat===modelData.id;enabled:!root.pending;onClicked:root.enter(modelData.id)}
            }
            ListView {id:log;Layout.fillWidth:true;Layout.minimumWidth:0;Layout.fillHeight:true;clip:true;model:root.messages;spacing:12
                ScrollBar.vertical:ScrollBar{}
                delegate:Rectangle {required property var modelData;width:ListView.view.width-12;height:bubble.implicitHeight+24;radius:10;color:modelData.role==="user"?"#302040":"#20162e";border.color:"#694884"
                    ColumnLayout {id:bubble;anchors.top:parent.top;anchors.left:parent.left;anchors.right:parent.right;anchors.margins:12
                        Label {text:modelData.role==="user"?qsTr("You"):qsTr("Assistant");color:"#b4ff57";font.bold:true}
                        TextEdit {Layout.fillWidth:true;Layout.minimumWidth:0;readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap;textFormat:TextEdit.PlainText;text:modelData.text;color:"#f0eaff"}
                    }
                }
            }
        }
        Repeater {model:root.permissions
            RowLayout {required property var modelData;Layout.fillWidth:true
                Label {Layout.fillWidth:true;Layout.minimumWidth:0;wrapMode:Text.Wrap;textFormat:Text.PlainText;color:"#ff66d8";text:qsTr("Approval: %1\n%2").arg(modelData.action).arg((modelData.resources || []).join("\n"))}
                Button {text:qsTr("Allow once");enabled:!root.pending;onClicked:root.ask("permission",{chat:root.chat,permission:modelData.id,decision:"once"})}
                Button {text:qsTr("Deny");enabled:!root.pending;onClicked:root.ask("permission",{chat:root.chat,permission:modelData.id,decision:"reject"})}
            }
        }
        Label {Layout.fillWidth:true;Layout.minimumWidth:0;wrapMode:Text.Wrap;color:"#bbaccd";textFormat:Text.PlainText;text:root.note}
        ScrollView {visible:!!root.chat && !root.configuring;Layout.fillWidth:true;Layout.minimumWidth:0;Layout.preferredHeight:100;clip:true
            TextArea {id:input;objectName:"hereticInput";placeholderText:qsTr("Give this model a task…");wrapMode:TextEdit.Wrap;enabled:!!root.chat;onTextChanged:{if(text!==root.sendingText)root.ticket="";if(root.chat)backend.saveDraft("heretic:"+root.chat,text,[],root.ticket,false)}}
        }
        RowLayout {visible:!!root.chat && !root.configuring;Layout.fillWidth:true
            Button {objectName:"hereticSend";text:qsTr("Send task");highlighted:true;enabled:root.engineReady && !!root.chat && !!input.text.trim() && !root.pending;onClicked:{if(!root.ticket)root.ticket=root.id();root.sendingText=input.text;root.sendingChat=root.chat;root.ask("send",{chat:root.chat,text:input.text,request:root.ticket})}}
            Button {objectName:"hereticStop";text:qsTr("Stop");enabled:!!root.chat;onClicked:backend.request("heretic-stop",{op:"heretic",action:"stop",chat:root.chat})}
            Label {Layout.fillWidth:true;Layout.minimumWidth:0;wrapMode:Text.Wrap;color:"#bbaccd";text:qsTr("Uses your provider balance. Tool approvals appear here; your account and engine rules still apply.")}
        }
    }
    Dialog {id:connect;title:qsTr("Connect cloud models");modal:true;anchors.centerIn:parent;width:Math.min(540,root.width-24);standardButtons:Dialog.Cancel
        ColumnLayout {width:parent.width
            Label {Layout.fillWidth:true;Layout.minimumWidth:0;wrapMode:Text.Wrap;text:qsTr("Use a provider account with credit. Paste its API key here—not into a chat. Hive passes it privately to OpenCode's credential store.")}
            ComboBox {id:provider;model:["nano-gpt","openrouter"];Layout.fillWidth:true}
            TextField {id:key;Layout.fillWidth:true;Layout.minimumWidth:0;echoMode:TextInput.Password;placeholderText:qsTr("API key");selectByMouse:true}
            Button {text:qsTr("Save connection");enabled:!!key.text.trim() && !root.pending;onClicked:{if(root.ask("connect",{provider:provider.currentText,key:key.text})){key.clear();connect.close()}}}
        }
        onClosed:key.clear()
    }
}
