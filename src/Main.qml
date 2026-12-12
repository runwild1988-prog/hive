import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts
import QtCore

ApplicationWindow {
    id: app
    width:1180;height:820;minimumWidth:900;minimumHeight:600;visible:true
    title:qsTr("Hive — your AI workspace")
    header: Rectangle {
        objectName:"windowDragBar";height:32;color:app.theme.sidebar
        Label {anchors.left:parent.left;anchors.leftMargin:14;anchors.verticalCenter:parent.verticalCenter;text:qsTr("⠿  Hive · drag to move");color:app.theme.muted;font.pixelSize:12}
        Label {anchors.right:parent.right;anchors.rightMargin:14;anchors.verticalCenter:parent.verticalCenter;text:qsTr("Across screens: drag · Workspaces: Super + Shift + number");color:app.theme.muted;font.pixelSize:11}
        MouseArea {
            objectName:"windowDragHandle";anchors.fill:parent;cursorShape:Qt.SizeAllCursor;acceptedButtons:Qt.LeftButton
            onPressed:mouse=>{if(!app.startSystemMove())app.say(qsTr("Hold Super and drag the window, or use Super + Shift + Ctrl + an arrow to move it to another screen."))}
            Accessible.role:Accessible.Grip;Accessible.name:qsTr("Move Hive window")
        }
        Rectangle {anchors.bottom:parent.bottom;width:parent.width;height:1;color:app.theme.line}
    }
    // A restrained cyber-terminal palette drawn from the original bee artwork.
    property int providerRevision:0
    // Coming back to the window: look at once, since the timed look is slower while it is not in use.
    onActiveChanged:if(active){providerRevision++;noticed();refresh()}
    property bool jokerMode: backend.preference("jokerMode")==="1"
    property bool reducedMotion: backend.preference("reducedMotion")==="1"
    onJokerModeChanged: {
        backend.setPreference("jokerMode",jokerMode?"1":"")
        if(!jokerMode && page==="Heretic")setPage("Home")
    }
    onReducedMotionChanged: backend.setPreference("reducedMotion",reducedMotion?"1":"")
    readonly property var theme: jokerMode ? ({base:"#100c1b",sidebar:"#171021",panel:"#20162e",raised:"#302040",line:"#694884",text:"#f0eaff",muted:"#bbaccd",cyan:"#b4ff57",violet:"#bd78ff",pink:"#ff66d8",lime:"#b4ff57"}) : ({base:"#0d1018",sidebar:"#111520",panel:"#151b29",raised:"#1b2334",line:"#303b51",text:"#e1e8f5",muted:"#9aaac3",cyan:"#66e3ed",violet:"#b39af5",pink:"#ef83d5",lime:"#b5e78b"})
    color:theme.base;Material.theme:Material.Dark;Material.accent:theme.cyan;Material.primary:theme.raised
    Material.foreground:theme.text
    font.family:"JetBrains Mono";font.pixelSize:13
    palette.windowText:theme.text
    palette.text:theme.text
    palette.highlight:theme.violet
    palette.highlightedText:theme.base

    component BeeLogo: Canvas {
        property string artwork:"qrc:/assets/hive-bee.png"
        onArtworkChanged:loadImage(artwork)
        Component.onCompleted:loadImage(artwork)
        onImageLoaded:requestPaint()
        onWidthChanged:requestPaint()
        onHeightChanged:requestPaint()
        onPaint:{let c=getContext("2d");c.reset();c.save();c.beginPath();c.arc(width/2,height/2,Math.min(width,height)/2-1,0,Math.PI*2);c.clip();if(isImageLoaded(artwork))c.drawImage(artwork,0,0,width,height);c.restore()}
        Accessible.name:qsTr("Hive cyber-bee logo")
    }
    function activeClaims(id) {
        let r=(summary.rooms || []).find(r=>r.id===id)
        return r ? (r.claims || []).filter(c=>!c.stale) : []
    }
    component WorkBee: Item {
        id:workerBee
        property int count:0
        // Only while someone is at the window: an endless animation redraws the whole window at the screen's rate.
        readonly property bool animate:app.active && app.attended && !app.reducedMotion && visible
        implicitWidth:32;implicitHeight:32;visible:count>0
        // Reuse the actual logo, so the activity mark stays recognizable at small sizes.
        Item {id:bee;anchors.horizontalCenter:parent.horizontalCenter;width:28;height:28;y:2
            Image {anchors.fill:parent;source:"qrc:/assets/hive-worker-bee.png";fillMode:Image.PreserveAspectFit;mipmap:true}
            SequentialAnimation on y {running:workerBee.animate;loops:Animation.Infinite
                NumberAnimation {to:0;duration:1100;easing.type:Easing.InOutSine}
                NumberAnimation {to:3;duration:1100;easing.type:Easing.InOutSine}
                onRunningChanged:if(!running)bee.y=2
            }
        }
        HoverHandler {id:beeHover}
        ToolTip.visible:beeHover.hovered
        ToolTip.text:qsTr("%1 active task claims — reported work, not live model activity").arg(count)
        Accessible.name:ToolTip.text
    }
    // Decorative motion rests a little after the last pointer or key use, and resumes with the next.
    property bool attended:false
    property int restAfter:20000
    function noticed(){attended=true;attention.restart()}
    Timer {id:attention;interval:app.restAfter;onTriggered:app.attended=false}
    // Short decorative displacement, never a flashing full-window effect.
    property bool glitch:false
    Timer {id:jokerTimer;interval:18000+Math.random()*27000;running:app.jokerMode && !app.reducedMotion && app.active;repeat:true
        onTriggered:{app.glitch=true;glitchEnd.restart();interval=18000+Math.random()*27000}}
    Timer {id:glitchEnd;interval:110;onTriggered:app.glitch=false}
    Rectangle {z:1000;visible:app.glitch && app.jokerMode && !app.reducedMotion && app.active;x:width*0.16;y:app.height*0.19;width:app.width*0.42;height:2;color:app.theme.pink;opacity:0.45}

    // ── Where you are ────────────────────────────────────────────────────────
    // Main views: Home, Chat, Knowledge, Workers, Activity. Pages opened from them: Record, Result, Settings, NewProject.
    // Welcome is shown once, on a computer where Hive has not been set up yet.
    readonly property string beePanelSource:backend.optionalPanel
    property string page:"Chat"
    property bool started:false      // false until we know this install is set up
    property string ownerName:""     // the person this install belongs to
    property var setup:({ready:true,ais:[]})
    property string roomId:""
    property string roomName:""
    property var trail:[]        // places to go back to
    property var ahead:[]        // places to go forward to after going back
    property bool restoring:false
    property bool initialDone:false
    readonly property bool subPage:["Record","Result","Settings","NewProject","Briefs"].includes(page)
    readonly property bool overlayOpen:markAllDialog.visible || retryDialog.visible || dismissAllDialog.visible || workerDialog.visible || noteDialog.visible || appSettings.visible || hookDialog.visible || testDialog.visible || deleteDialog.visible || switcher.visible

    // ── Data from the local services ────────────────────────────────────────
    property var summary:({rooms:[],total:0})
    property string summaryText:""
    property var projects:({})          // group id → the knowledge project it is indexed under
    property var messages:[]
    property var found:null             // chat search results, or null when showing the conversation
    property bool noOlder:false
    property bool loadingOlder:false
    property var knowledge:[]
    property string knowledgeProject:""
    property var record:({})
    property var workers:({catalog:[],reports:[]})
    property var selectedReport:({})
    property var health:({services:[],sources:[],backups:[]})
    property var config:({existing:[],catalog:[],names:[],providers:[],limits:{read_delay:0,reply_timeout:300,expiry_hours:168,claim_hours:48}})
    property var selected:[]            // existing chats ticked in the picker
    property var helpers:[]             // built-in helpers ticked: codex, claude, grok
    property bool briefAvailable:false
    property var connectors:({available:false,chats:[]})   // per connected chat: the line that gives it Hive's tools and rules

    // ── Transient state ─────────────────────────────────────────────────────
    property string notice:""
    property bool noticeIsError:false
    property bool unreadOnly:false
    property bool busy:false
    property bool workerBusy:false
    property var files:[]
    property bool loadingDraft:false
    property string requestId:""
    property string historyRoom:""
    property bool historyMode:false
    property bool refreshingCatalog:false
    property bool creating:false
    property string searchRequested:""
    property string commandAction:""
    property string commandRoom:""
    property string sentText:""
    property string sentFiles:""
    property string hookRoute:""
    property string pickerTarget:"chat"
    property string previewText:""
    property string previewFor:""
    property bool showTiming:false
    property bool showAllSources:false
    property bool chatSearchOpen:false
    property int composerHeight:0
    property string ccw:backend.preference("ccw")
    property bool rich:backend.preference("plainMessages")!=="1"

    readonly property var selectedRoom:summary.rooms.find(r=>r.id===roomId) || ({claims:[],issues:[],responders:[]})
    readonly property var responders:selectedRoom.responders || []
    readonly property var sortedRooms:(summary.rooms || []).slice().sort((a,b)=>(Date.parse(b.last || "") || 0)-(Date.parse(a.last || "") || 0))
    readonly property string projectName:projects[roomId] || roomName
    readonly property var shownMessages:found!==null?found:messages
    readonly property string recipients:quiet.checked?qsTr("Post only: nobody is woken.")
        :!responders.length?qsTr("Nobody is connected to this group, so nothing is woken.")
        :composer.text.includes("@")?(previewFor===composer.text && previewText?previewText:qsTr("Checking who this notifies…"))
        :qsTr("Wakes everyone: %1").arg(responders.join(", "))

    readonly property var kindLabels:({"update":qsTr("Post only"),"read-notice":qsTr("Notice"),"claim":qsTr("Task claimed"),"finish":qsTr("Task done"),"release":qsTr("Task released")})
    readonly property var stateLabels:({"queued":qsTr("queued"),"sending":qsTr("sending"),"waiting":qsTr("working on it"),"replied":qsTr("replied"),"read":qsTr("read"),"unconfirmed":qsTr("no reply yet"),"expired":qsTr("expired"),"dismissed":qsTr("dismissed"),"cancelled":qsTr("cancelled"),"failed":qsTr("failed"),"uncertain":qsTr("uncertain")})
    readonly property var serviceLabels:({"common-room-replies.service":qsTr("Message dispatcher"),"common-room-widget.service":qsTr("Floating bee"),"hivedot-sync.timer":qsTr("Knowledge refresh"),"hivedot-discovery.timer":qsTr("Project discovery")})
    readonly property var workerInfo:({
        "orange-pi-health":[qsTr("Orange Pi check"),qsTr("Reads the Orange Pi's status page and reports whether the PC heartbeat is current.")],
        "video-export-qa":[qsTr("Video export check"),qsTr("Checks a finished export against its approved handoff file.")],
        "x299-video-decode":[qsTr("Video decode on X299"),qsTr("Decodes a final video on the X299 server to confirm it plays end to end.")]})

    // ── Small helpers ───────────────────────────────────────────────────────
    // How one assistant stands on a request. A request its assistant named as answered by another reply says which one.
    function deliveryLabel(t){
        let covered=/^Answered in #(\d+)$/.exec(String((t && t.detail) || ""))
        if(t && t.state==="replied" && covered)return qsTr("answered in #%1").arg(covered[1])
        return t?(stateLabels[t.state] || t.state):""
    }
    function unread(id){return (summary.unread || []).filter(r=>r.room===id).reduce((n,r)=>n+r.n,0)}
    function age(seconds){return seconds>86400?Math.floor(seconds/86400)+"d":seconds>3600?Math.floor(seconds/3600)+"h":Math.floor(seconds/60)+"m"}
    function ago(iso){let t=Date.parse(iso || "");return t?age(Math.max(60,(Date.now()-t)/1000)):""}
    function when(iso){
        let d=new Date(iso || "")
        if(isNaN(d.getTime()))return ""
        return d.toDateString()===new Date().toDateString()?d.toLocaleTimeString(Qt.locale(),"h:mm AP"):d.toLocaleString(Qt.locale(),"MMM d, h:mm AP")
    }
    property var undoTokens:[]          // what the last mark-as-read or dismissal can be taken back with, while its notice shows
    function say(text,isError,undo){undoTokens=undo || [];notice=text;noticeIsError=!!isError;if(text && !isError)noticeTimer.restart();else noticeTimer.stop()}
    function undoLast(){let tokens=undoTokens;if(!tokens.length)return;submit("undo",{op:"undo",tokens:tokens})}
    function reportLine(report){
        if(!report)return ""
        if(report.error)return qsTr("Could not run: %1").arg(report.error)
        if(Array.isArray(report.problems))return report.problems.length?report.problems.join("; "):qsTr("No problems found")
        if(report.heartbeat)return qsTr("Heartbeat %1").arg(report.heartbeat)
        return qsTr("Completed")
    }
    function describe(value,indent){
        // A report as plain "name: value" lines.
        let pad=indent || "",lines=[]
        for(let key of Object.keys(value || {})){
            let item=value[key],label=pad+key.replace(/_/g," ")
            if(item!==null && typeof item==="object" && !Array.isArray(item)){lines.push(label+":");lines.push(describe(item,pad+"    "))}
            else if(Array.isArray(item))lines.push(label+": "+(item.length?item.map(v=>typeof v==="object"?JSON.stringify(v):v).join(", "):qsTr("none")))
            else lines.push(label+": "+(item===null?qsTr("not available"):item))
        }
        return lines.join("\n")
    }

    // ── Talking to the local services ───────────────────────────────────────
    function api(tag,data){return backend.request(tag,data)}
    function submit(action,data){
        // Every change goes through here, so the app always knows which change a reply belongs to.
        if(!api("command",data)){say(qsTr("Please wait for the current change to finish"),true);return false}
        commandAction=action;commandRoom=data.room || roomId;sentText=String(data.value || "");sentFiles=JSON.stringify(data.attach || []);busy=true;say("")
        return true
    }
    function command(action,extra,room){return submit(action,Object.assign({op:"room",action:action,room:room || roomId},extra || {}))}
    function refresh(){
        if(!started)return
        api("summary",{op:"room",action:"summary"})
        if(page==="Home")loadHome()
        if(page==="Chat" && roomId && found===null)loadHistory()
        if(page==="Workers")api("workers",{op:"workers"})
        if(page==="Activity")api("health",{op:"health"})
    }
    function loadHistory(){if(api("history",{op:"room",action:unreadOnly?"inbox":"history",room:roomId})){historyRoom=roomId;historyMode=unreadOnly}}
    function loadOlder(){if(!messages.length || loadingOlder || unreadOnly)return;if(api("older",{op:"room",action:"history",room:roomId,before:messages[0].id})){loadingOlder=true;historyRoom=roomId}}
    function searchChat(){let text=chatSearch.text.trim();if(!text){found=null;return}api("chatsearch",{op:"room",action:"search",room:roomId,value:text})}
    function closeChatSearch(){chatSearchOpen=false;chatSearch.text="";found=null;loadHistory()}
    function search(){
        let key=JSON.stringify([searchBox.text,knowledgeProject,toolsOnly.checked,roomId])
        if(api("knowledge",{op:"knowledge",query:searchBox.text,project:knowledgeProject,room:roomId,tools:toolsOnly.checked,browse:!!knowledgeProject}))searchRequested=key
    }
    function saveDraft(){if(!loadingDraft && roomId)backend.saveDraft(roomId,composer.text,files,requestId,quiet.checked)}
    property var spokenQueue:[]
    function nextSpoken(){if(readReplies && active && page==="Chat" && backend.voiceState==="idle" && spokenQueue.length){let next=spokenQueue[0];spokenQueue=spokenQueue.slice(1);backend.speak(next)}}
    property bool readReplies:false
    onReadRepliesChanged:{if(!readReplies)spokenQueue=[]}
    property int voicePause:[0,1,2,3,5].includes(Number(backend.preference("voicePause"))) && backend.preference("voicePause")!==""?Number(backend.preference("voicePause")):2
    property real voiceSeconds:0
    property real voiceRemaining:-1
    onVoicePauseChanged:backend.setPreference("voicePause",String(voicePause))
    function toggleDictation(){
        if(!canDictate)return
        if(backend.voiceState==="recording")backend.finishVoice()
        else if(backend.voiceState==="idle" && roomId){voiceRoom=roomId;voiceSeconds=0;voiceRemaining=-1;backend.startVoice(voicePause)}
    }
    function postWithWake(wake){
        if(!roomId || busy || !["idle","speaking"].includes(backend.voiceState) || (!composer.text.trim() && !files.length))return
        if(quiet.checked===wake){quiet.checked=!wake;requestId=""}
        send()
    }
    property string voiceRoom:""
    // Voice depends on optional tools. A computer without them shows no voice controls at all.
    property bool canDictate:backend.dictationAvailable()
    property bool canReadAloud:backend.readAloudAvailable()
    onRoomIdChanged:{backend.stopVoice();readReplies=false}
    onPageChanged:{if(page!=="Chat"){backend.stopVoice();readReplies=false}else{canDictate=backend.dictationAvailable();canReadAloud=backend.readAloudAvailable()}}
    Connections {
        target:backend
        function onVoiceTiming(seconds,remaining){app.voiceSeconds=seconds;app.voiceRemaining=remaining}
        function onVoiceText(text){if(app.voiceRoom===app.roomId){composer.text+=(composer.text && !composer.text.endsWith(" ")?" ":"")+text;composer.forceActiveFocus()}}
        function onVoiceError(text){app.spokenQueue=[];app.readReplies=false;app.say(text,true)}
        function onVoiceChanged(){if(backend.voiceState==="idle")Qt.callLater(app.nextSpoken)}
    }
    function send(){if(backend.voiceState==="recording" || backend.voiceState==="transcribing")return;if(!requestId)requestId=Date.now()+"-"+Math.random();saveDraft();command(quiet.checked?"update":"post",{value:composer.text,attach:files,request:requestId})}

    // ── Navigation: every move can be undone with Back ──────────────────────
    function snapshot(){return {page:page,room:roomId,project:knowledgeProject,query:searchBox.text,tools:toolsOnly.checked,record:record,result:selectedReport}}
    function remember(){
        // Settings and New project are forms, not places: Back leaves them and never returns into them.
        if(restoring || (!roomId && page!=="Home") || page==="Settings" || page==="NewProject")return
        trail=trail.concat([snapshot()]).slice(-40);ahead=[]
    }
    function restore(place){
        restoring=true
        if(place.room && place.room!==roomId && summary.rooms.some(r=>r.id===place.room))enterRoom(place.room)
        knowledgeProject=place.project || "";searchBox.text=place.query || "";toolsOnly.checked=!!place.tools
        record=place.record || ({});selectedReport=place.result || ({})
        setPage(place.page)
        restoring=false
    }
    function back(){
        if(busy){say(qsTr("Please wait for the current change to finish"),true);return}
        if(!started)return
        if(!trail.length){if(subPage)setPage("Chat");return}
        saveDraft()
        let place=trail[trail.length-1],leaving=snapshot()
        trail=trail.slice(0,-1)
        if(leaving.page!=="Settings" && leaving.page!=="NewProject")ahead=ahead.concat([leaving])
        restore(place)
    }
    function forward(){
        if(busy || !ahead.length)return
        saveDraft()
        let place=ahead[ahead.length-1],leaving=snapshot()
        ahead=ahead.slice(0,-1);trail=trail.concat([leaving])
        restore(place)
    }
    function setPage(name){
        if(name==="Heretic" && !jokerMode)name="Home"
        if(name==="Bee" && !beePanelSource)name="Home"
        page=name
        if(name==="Home")loadHome()
        if(name==="Briefs")api("briefs",{op:"briefs",room:roomId})
        if(name==="Knowledge")search()
        if(name==="Workers")api("workers",{op:"workers"})
        if(name==="Activity")api("health",{op:"health"})
        if(name==="Chat" && roomId && found===null)loadHistory()
    }
    function showPage(name){if(name===page || !started)return;saveDraft();remember();say("");setPage(name)}
    Timer {id:latestSettle;interval:120;onTriggered:{feed.forceLayout();feed.positionViewAtEnd()}}
    // ── Briefs: long documents kept with a project ─────────────────────────────────
    property var briefs:[]
    property var brief:({id:"",revision:0})     // the one open in the editor; no id means not saved yet
    property bool briefDirty:false
    function openBriefs(){if(!roomId || !started)return;saveDraft();remember();say("");setPage("Briefs")}
    function newBrief(text){
        if(briefDirty && !text){say(qsTr("This brief has unsaved changes. Save it first, or choose Discard changes."),true);return}
        brief={id:"",revision:0};briefTitle.text="";briefBody.text=text || "";briefDirty=!!text;briefTitle.forceActiveFocus()
    }
    function openBrief(id){
        if(briefDirty){say(qsTr("This brief has unsaved changes. Save it first, or choose Discard changes."),true);return}
        api("brief-open",{op:"brief-open",room:roomId,id:id})
    }
    function discardBrief(){briefDirty=false;if(brief.id)openBrief(brief.id);else newBrief()}
    function saveBrief(ask){
        let title=briefTitle.text.trim()
        if(!briefDirty && brief.id){if(ask)submit("brief-ask",{op:"brief-ask",room:roomId,id:brief.id,revision:brief.revision,title:title,characters:briefBody.length});return}
        let data={op:"brief-save",room:roomId,title:title,body:briefBody.text,ask:!!ask}
        if(brief.id){data.id=brief.id;data.base_revision=brief.revision}
        submit("brief-save",data)
    }
    function composerToBrief(){
        if(briefDirty){say(qsTr("A brief with unsaved changes is already open. Save it first, or discard its changes."),true);return}
        let text=composer.text;openBriefs();newBrief(text);composer.clear()
    }
    // ── Home: what needs you, then who is doing what ──────────────────────────────────
    property var homeFindings:[]        // install-level findings from the Guide's checks (no assistant, delivery stopped, old backups)
    function plural(n,one,many){return (n===1?one:many).arg(n)}
    readonly property var homeProjects:sortedRooms.map(r=>{
        let targets=r.wakeTargets || [],first=t=>String(t).split(" · ")[0]
        let working=targets.filter(t=>["waiting","queued","sending"].includes(t.state)).map(t=>first(t.target))
        let tasks=(r.claims || []).map(c=>({who:first(c.name || ""),title:c.title,stale:!!c.stale}))
        let stuck=(r.issues || []).filter(i=>!["waiting","queued","sending"].includes(i.state)).length   // still being worked on is not stuck
        let status=stuck?plural(stuck,qsTr("%1 request never got a confirmed answer"),qsTr("%1 requests never got a confirmed answer"))
            :working.length?qsTr("Working now: %1").arg(working.join(", "))
            :tasks.length?plural(tasks.length,qsTr("%1 task in progress"),qsTr("%1 tasks in progress"))
            :!(r.responders || []).length?qsTr("No assistant in this project")
            :targets.length?qsTr("Latest request answered"):qsTr("Quiet")
        return {id:r.id,name:r.name,unread:unread(r.id),ago:ago(r.last),status:status,tasks:tasks.slice(0,4),more:Math.max(0,tasks.length-4),stuck:stuck,working:working.length}
    })
    readonly property var homeNeeds:homeFindings
        .concat(homeProjects.filter(p=>p.stuck).map(p=>({level:"problem",title:p.name+": "+p.status,detail:qsTr("The assistant may have been closed or signed out. Review it: retry, or dismiss it if it no longer matters."),go:"Activity",label:qsTr("Review")})))
        .concat(homeProjects.filter(p=>p.unread).map(p=>({level:"tip",title:plural(p.unread,qsTr("%1 new message in "),qsTr("%1 new messages in "))+p.name,detail:p.working?qsTr("Assistants are still working there."):qsTr("Written since you last looked."),room:p.id,label:qsTr("Read")})))
    // Asks again which assistants are installed, without restarting Hive.
    function checkAssistants(){api("assistants",{op:"setup-status"})}
    function showAssistants(){checkAssistants();assistantsDialog.open()}
    // Opens the assistant's own sign-in in a terminal window (bridge.py sign_in). Then looks again every few seconds, so the
    // notice goes away by itself once the person has signed in.
    function signIn(provider){api("sign-in",{op:"sign-in",provider:provider})}
    function signInFor(go){return String(go || "").indexOf("sign-in-")===0?String(go).slice(8):""}
    function homeGo(item){
        if(item.room)openRoom(item.room)
        else if(signInFor(item.go))signIn(signInFor(item.go))
        else if(item.go==="assistants")showAssistants()
        else if(item.go==="new")editGroup(true)
        else if(item.go==="settings")editGroup(false)
        else if(item.go)showPage(item.go)
    }
    function loadHome(){if(started)api("home",{op:"guide",home:true})}

    function enterRoom(id){
        unreadOnly=false;found=null;chatSearchOpen=false;noOlder=false;loadingOlder=false;previewText=""
        roomId=id;roomName=summary.rooms.find(r=>r.id===id)?.name || id
        loadingDraft=true
        let draft=backend.draft(id)
        composer.text=draft.text || "";files=draft.files || [];quiet.checked=!!draft.quiet
        loadingDraft=false
        messages=[];requestId=draft.request || ""
        backend.setPreference("lastRoom",id)
        loadHistory()
    }
    function openRoom(id){
        if(busy){say(qsTr("Please wait for the current change to finish"),true);return}
        if((id===roomId && page==="Chat") || !started)return
        if(briefDirty && id!==roomId){say(qsTr("Your brief has unsaved changes. Save it, or discard them, before switching projects."),true);return}
        if(id!==roomId){briefs=[];brief={id:"",revision:0};briefTitle.text="";briefBody.text=""}
        saveDraft();remember();enterRoom(id);page="Chat"
    }
    function editGroup(create){
        if(busy || !started)return
        refreshingCatalog=false;creating=create;selected=[];helpers=[];showTiming=false
        if(create){groupName.text="";goalText.text="";folderPath.text="";kickoff.checked=true}
        if(api("settings",{op:"room",action:"settings",room:roomId}))busy=true
        connectors={available:false,chats:[]}
        if(!create && roomId)api("connectors",{op:"connectors",room:roomId})
    }
    function toggle(list,value,on){return on?(list.includes(value)?list:list.concat([value])):list.filter(v=>v!==value)}
    function quote(message){
        let first=String(message.body || "").split("\n")[0].slice(0,200)
        composer.text="> "+message.name+" #"+message.id+": "+first+"\n"+composer.text
        composer.cursorPosition=composer.length;composer.forceActiveFocus()
    }
    function noteFrom(message){
        noteProject.text=projectName;noteText.text=String(message.body || "").slice(0,4000);noteEvidence.text=projectName+" #"+message.id
        noteDialog.open()
    }

    Component.onCompleted:{backend.watchInput();api("setup-status",{op:"setup-status"})}
    onClosing:close=>{
        saveDraft()
        // A brief can be a million characters of someone's work; closing the window must not drop it silently.
        if(briefDirty){close.accepted=false;if(page!=="Briefs")setPage("Briefs");say(qsTr("Your brief has unsaved changes. Save it, or choose Discard changes, then close Hive."),true);return}
        if(busy || workerBusy){close.accepted=false;say(qsTr("A request is still running. Wait for it to finish, or stop the local worker from Workers before closing."),true)}
    }
    onFilesChanged:saveDraft()
    // Board changes arrive at once through the file watch; this timed look only keeps ages and service states current,
    // so it can be slower while the window is not the one in use.
    Timer {objectName:"refreshTimer";interval:app.active?8000:30000;repeat:true;running:true;onTriggered:app.refresh()}
    // Several writes arrive together when a chat replies; wait a moment and refresh once.
    Timer {id:changeDelay;interval:400;onTriggered:app.refresh()}
    Timer {id:searchDelay;interval:350;onTriggered:app.search()}
    Timer {id:noticeTimer;interval:app.undoTokens.length?20000:7000;onTriggered:app.say("")}
    // After Sign in was chosen: look again every five seconds, for five minutes at most.
    Timer {id:signInWatch;objectName:"signInWatch";property int left:0;interval:5000;repeat:true
        onTriggered:{if(--left<=0)stop();app.loadHome();if(guide.visible)guide.check();app.refresh()}}
    Timer {id:previewDelay;interval:300;onTriggered:{
        if(!composer.text.includes("@") || quiet.checked || !app.roomId)return
        if(app.api("preview",{op:"room",action:"preview",room:app.roomId,value:composer.text.slice(0,20000)}))app.previewFor=composer.text;else restart()
    }}

    Connections {
        target:backend
        function onBoardChanged(){changeDelay.restart()}
        function onInput(){app.noticed()}
        function onFilesSelected(paths){if(app.pickerTarget==="worker")mediaInput.text=paths[0] || "";else app.files=app.files.concat(paths);app.pickerTarget="chat"}
        function onNavigate(room,view,chat){
            if(app.busy){app.say(qsTr("Please wait for the current change to finish"),true);return}
            if(room)app.openRoom(room)
            if(["Home","Chat","Knowledge","Workers","Activity","Heretic","Bee"].includes(view))app.showPage(view)
            if(view==="Settings")app.editGroup(false)
            if(chat && !composer.text.startsWith("@"+chat+" "))composer.text="@"+chat+" "+composer.text
        }
        function onResult(tag,json){
            let value
            try{value=JSON.parse(json)}catch(e){value={error:qsTr("Invalid response")}}
            if(["command","settings","hook","brief-settings","note","enroll"].includes(tag))app.busy=false
            if(tag==="worker-run")app.workerBusy=false
            if(tag==="older")app.loadingOlder=false
            if(tag==="preview"){
                // Who a message would wake. A mistyped name is shown beside the message box, not as an error banner.
                app.previewText=value.error?value.error:(Array.isArray(value) && value.length?qsTr("Wakes: %1").arg(value.join(", ")):qsTr("Wakes nobody"))
                return
            }
            if(tag==="home"){
                if(Array.isArray(value)){app.homeFindings=value;if(signInWatch.running && !value.some(f=>app.signInFor(f.go)))signInWatch.stop()}
                return
            }
            if(tag==="sign-in"){
                if(value.error){app.say(value.error,true);return}
                app.say(qsTr("A terminal window opened for %1's sign-in. Waiting requests are sent by themselves once you are signed in.").arg(value.name || ""))
                signInWatch.left=60;signInWatch.restart();return
            }
            if(tag==="briefs"){if(Array.isArray(value))app.briefs=value;return}
            if(tag==="brief-open"){
                if(value.error){app.say(value.error,true);return}
                app.brief={id:value.id,revision:value.revision};briefTitle.text=value.title;briefBody.text=value.text;app.briefDirty=false;return
            }
            if(tag==="connectors"){app.connectors=value.error?{available:false,chats:[]}:value;return}
            if(tag==="context"){app.projects=value.projects || ({});if(value.owner)app.ownerName=value.owner;return}
            if(tag==="assistants"){
                if(value.error || !value.ais)return
                let had=(app.setup.ais || []).filter(a=>a.found).length,has=value.ais.filter(a=>a.found).length
                app.setup=Object.assign({},app.setup,{ais:value.ais})
                if(has>had)app.say(qsTr("Found: %1.").arg(value.ais.filter(a=>a.found).map(a=>a.name).join(", ")))
                else if(!has)app.say(qsTr("Still none found. If you just installed one, open it once and sign in first."),true)
                if(app.started)app.loadHome()
                return
            }
            if(tag==="setup-status" || tag==="setup"){
                if(tag==="setup"){
                    app.busy=false
                    if(value.error){app.say(value.error,true);return}
                }
                // No clear "not set up" answer (an error, or an older helper) means an existing install: carry on as before.
                if(!value.error && value.ready===false){app.setup=value;app.page="Welcome";return}
                if(!value.error)app.setup=value
                app.ownerName=value.owner || app.ownerName;app.started=true
                if(value.database)backend.watchBoard(value.database)
                // Opened plainly, Hive starts on what needs you. Opened for one project or view (a notification, the floating button), it goes there.
                if(app.page==="Chat" && !(typeof initialRoom!=="undefined" && initialRoom) && !(typeof initialView!=="undefined" && initialView))app.page="Home"
                app.refresh();app.api("context",{op:"context"})
                if(app.page==="Welcome"){
                    app.page="Chat";app.say(value.warning || qsTr("Hive is ready. Start your first project."),!!value.warning)
                    app.editGroup(true)
                }
                return
            }
            if(value.error){app.say(value.error,true);return}
            if(tag==="summary"){
                // An unchanged answer is not applied again: every list that shows it would be rebuilt for nothing.
                if(json!==app.summaryText){app.summaryText=json;app.summary=value}
                if(!app.roomId && value.rooms.length){
                    let last=backend.preference("lastRoom")
                    let first=(typeof initialRoom!=="undefined" && value.rooms.some(r=>r.id===initialRoom))?initialRoom:(value.rooms.some(r=>r.id===last)?last:app.sortedRooms[0].id)
                    app.enterRoom(first)
                    if(!app.initialDone && typeof initialView!=="undefined" && ["Knowledge","Workers","Activity","Heretic","Bee"].includes(initialView))app.setPage(initialView)
                    if(!app.initialDone && typeof initialView!=="undefined" && initialView==="Settings")app.editGroup(false)
                    if(!app.initialDone && typeof initialChat!=="undefined" && initialChat && !composer.text.startsWith("@"+initialChat+" "))composer.text="@"+initialChat+" "+composer.text
                    app.initialDone=true
                }
            }
            if(tag==="history" && (app.historyRoom!==app.roomId || app.historyMode!==app.unreadOnly))Qt.callLater(app.loadHistory)
            if(tag==="history" && app.historyRoom===app.roomId && app.historyMode===app.unreadOnly && app.found===null){
                // Keep earlier messages that were loaded on request; add or update the latest ones.
                let merged=value
                if(!app.unreadOnly && app.messages.length){
                    let byId={}
                    for(let m of app.messages)byId[m.id]=m
                    for(let m of value)byId[m.id]=m
                    merged=Object.keys(byId).map(Number).sort((a,b)=>a-b).map(id=>byId[id])
                }
                if(JSON.stringify(app.messages)!==JSON.stringify(merged)){
                    let oldLast=app.messages.length?app.messages[app.messages.length-1].id:0
                    let newLast=merged.length?merged[merged.length-1].id:0
                    let follow=newLast>oldLast || feed.atYEnd || !app.messages.length,pos=feed.contentY
                    if(app.readReplies && oldLast>0 && app.active){
                        let fresh=merged.filter(m=>m.id>oldLast && m.name!==app.ownerName && (!m.kind || m.kind==="message"))
                        if(fresh.length){app.spokenQueue=app.spokenQueue.concat(fresh.map(m=>m.name+": "+m.body)).slice(-20);Qt.callLater(app.nextSpoken)}
                    }
                    app.messages=merged
                    Qt.callLater(()=>{if(follow){feed.forceLayout();feed.positionViewAtEnd();latestSettle.restart()}else feed.contentY=pos})
                }
            }
            if(tag==="older" && app.historyRoom===app.roomId){
                if(value.length<30)app.noOlder=true
                if(value.length){app.messages=value.concat(app.messages);Qt.callLater(()=>feed.positionViewAtIndex(value.length,ListView.Beginning))}
            }
            if(tag==="chatsearch"){app.found=value;Qt.callLater(()=>feed.positionViewAtEnd())}
            if(tag==="settings"){
                app.config=value
                if(!app.refreshingCatalog){
                    app.selected=app.creating?[]:value.existing
                    app.helpers=app.creating?[]:(value.providers || [])
                    enabledGroup.checked=value.enabled
                    maxTurns.value=value.maxturns;refreshSeconds.value=value.refresh
                    readDelay.value=value.limits.read_delay;replyTimeout.value=value.limits.reply_timeout
                    expireHours.value=value.limits.expiry_hours;claimHours.value=value.limits.claim_hours
                    app.remember();app.say("");app.page=app.creating?"NewProject":"Settings"
                    if(app.creating)groupName.forceActiveFocus()
                }
                app.refreshingCatalog=false
                if(!app.creating)app.api("brief-settings",{op:"brief-settings",room:app.roomId})
            }
            if(tag==="command"){
                let did=app.commandAction
                if(value.id && ["post","update"].includes(did) && app.roomId===app.commandRoom && composer.text===app.sentText && JSON.stringify(app.files)===app.sentFiles){composer.clear();app.files=[];app.requestId="";app.saveDraft()}
                if(did==="start-project"){
                    app.summaryText="";app.summary=Object.assign({},app.summary,{rooms:app.summary.rooms.concat([{id:value.room,name:value.name,claims:[],issues:[],responders:[]}])})
                    app.trail=[];app.ahead=[]
                    app.enterRoom(value.room);app.page="Chat"
                    if(value.draft){composer.text=value.draft;composer.forceActiveFocus()}
                    app.api("context",{op:"context"})
                }
                if(did==="configure" && app.page==="Settings")app.back()
                if(did==="connect" || did==="disconnect")app.api("connectors",{op:"connectors",room:app.commandRoom})
                if(did==="brief-save"){app.brief={id:value.id,revision:value.revision};app.briefDirty=false;app.api("briefs",{op:"briefs",room:app.commandRoom})}
                if(did==="delete"){
                    app.trail=app.trail.filter(p=>p.room!==app.commandRoom);app.ahead=[]
                    app.roomId="";app.roomName="";app.messages=[];app.page="Chat"
                    if(backend.preference("lastRoom")===app.commandRoom)backend.setPreference("lastRoom","")
                }
                app.refresh()
                app.say(value.warning || (did==="start-project"?(value.kickoff?qsTr("Project created and the first message is on its way to the team."):qsTr("Project created."))
                    :did==="invite"?qsTr("Invitation copied. Paste it into that chat.")
                    :did==="delete"?qsTr("Group deleted. Its indexed knowledge is kept.")
                    :did==="dismiss-expired"?qsTr("Dismissed %1 expired alerts. Their history is kept.").arg(value.dismissed || 0)
                    :["mark-room","mark-all"].includes(did)?qsTr("Marked %1 messages read.").arg(value.marked || 0)
                    :did==="ack"?qsTr("Marked read.")
                    :did==="brief-save"?(value.asked?qsTr("Saved as version %1, and the team was asked to work from it.").arg(value.revision):qsTr("Saved as version %1. Nobody was woken.").arg(value.revision))
                    :did==="brief-ask"?qsTr("The team was asked to work from version %1.").arg(value.revision)
                    :did==="connect"?qsTr("%1 is connected. Restart that chat and it has Hive's tools.").arg(value.chat)
                    :did==="disconnect"?qsTr("%1 is disconnected. It keeps working through its wake messages.").arg(value.chat)
                    :did==="undo"?(value.late?qsTr("Undone, except %1 that had changed since.").arg(value.late):qsTr("Undone."))
                    :did==="dismiss"?qsTr("Dismissed. Its history is kept.")
                    :value.id?qsTr("Posted."):qsTr("Saved.")),!!value.warning,value.warning?[]:[].concat(value.undo || []))
            }
            if(tag==="hook"){hookDialog.close();hookKey.clear();if(!app.selected.includes(app.hookRoute))app.selected=app.selected.concat([app.hookRoute]);app.refreshingCatalog=true;app.api("settings",{op:"room",action:"settings",room:app.roomId})}
            if(tag==="knowledge"){if(app.searchRequested===JSON.stringify([searchBox.text,app.knowledgeProject,toolsOnly.checked,app.roomId]))app.knowledge=value;else Qt.callLater(app.search)}
            if(tag==="enroll"){app.api("brief-settings",{op:"brief-settings",room:app.roomId});app.api("context",{op:"context"});app.say(qsTr("Group connected. Its messages enter shared knowledge on the next refresh, about a minute."))}
            if(tag==="brief-settings"){app.briefAvailable=!!value.available;briefEnabled.checked=!!value.enabled;briefCount.value=value.limit || 3}
            if(tag==="note"){noteDialog.close();noteText.clear();noteEvidence.clear();app.say(qsTr("Note saved."));if(app.page==="Knowledge")app.search()}
            if(tag==="document"){app.remember();app.record=value;app.page="Record"}
            if(tag==="health")app.health=value
            if(tag==="workers")app.workers=value
            if(tag==="worker-run"){app.remember();app.selectedReport=value;app.page="Result";app.api("workers",{op:"workers"})}
        }
    }

    component Small:Label {color:"#9aaac3";wrapMode:Text.Wrap;font.pixelSize:12;textFormat:Text.PlainText}
    component Action:Button {
        id:actionControl;flat:true;hoverEnabled:true;leftPadding:12;rightPadding:12;implicitHeight:36
        contentItem:Text {text:actionControl.text;font:actionControl.font;textFormat:Text.PlainText;elide:Text.ElideRight;verticalAlignment:Text.AlignVCenter;horizontalAlignment:Text.AlignHCenter;color:!actionControl.enabled?"#64718a":actionControl.highlighted?app.theme.cyan:app.theme.text}
        background:Rectangle {radius:7;color:actionControl.down?"#29334c":actionControl.highlighted?"#202b40":actionControl.hovered?"#1c2334":"transparent";border.color:actionControl.activeFocus?app.theme.cyan:actionControl.highlighted?"#44577b":"transparent";Behavior on color {ColorAnimation {duration:120}}}
    }
    component Card:Rectangle {color:app.theme.panel;radius:9;border.color:app.theme.line}
    component Heading:Label {font.pixelSize:19;font.bold:true;topPadding:6}
    component Tag:Rectangle {
        property alias text:tagLabel.text
        visible:!!tagLabel.text;color:"#28233e";radius:8;implicitWidth:tagLabel.implicitWidth+14;implicitHeight:tagLabel.implicitHeight+6
        Label {id:tagLabel;anchors.centerIn:parent;font.pixelSize:11;color:"#c9b9fa";textFormat:Text.PlainText}
    }
    // Which assistants this computer has and, for a missing one, where its maker explains installing it.
    component AssistantList:ColumnLayout {
        spacing:6
        Repeater {
            model:app.setup.ais || []
            RowLayout {required property var modelData;spacing:8;Layout.fillWidth:true
                Tag {text:modelData.found?qsTr("Found"):qsTr("Not installed")}
                Label {text:modelData.name;textFormat:Text.PlainText;opacity:modelData.found?1:0.6;Layout.minimumWidth:110}
                Action {visible:!modelData.found && !!modelData.page;text:qsTr("How to get it ↗");implicitHeight:30;onClicked:if(!backend.open(modelData.page))app.say(qsTr("Could not open %1").arg(modelData.page),true)}
                Action {visible:!modelData.found && !!modelData.command;text:qsTr("Copy install command");implicitHeight:30;onClicked:{backend.copy(modelData.command);app.say(qsTr("Copied. Paste it into a terminal."))}}
            }
        }
        RowLayout {visible:(app.setup.ais || []).some(a=>!a.found);spacing:8;Layout.fillWidth:true
            Small {Layout.fillWidth:true;text:qsTr("Each assistant comes from its own maker and needs its own account with them. Install one, open it once and sign in, then choose Check again.")}
            Action {text:qsTr("Check again");onClicked:app.checkAssistants()}
        }
    }
    // The list of existing chats, shared by Settings and New project.
    component ChatPicker:ColumnLayout {
        spacing:8
        Small {Layout.fillWidth:true;text:qsTr("Tick the conversations that should work in this group. They keep their own history and tools.")}
        TextField {id:pickerSearch;Layout.fillWidth:true;placeholderText:qsTr("Search chat name, provider or ID")}
        ListView {
            id:pickerList
            Layout.fillWidth:true;Layout.preferredHeight:Math.min(220,Math.max(66,count*66));clip:true
            // Chats already in the group are listed first, in the order they were when the page opened.
            model:(app.config.catalog || []).filter(c=>(c.label+" "+c.provider+" "+c.chat).toLowerCase().includes(pickerSearch.text.toLowerCase()))
                .sort((a,b)=>(app.config.existing || []).includes(b.id)-(app.config.existing || []).includes(a.id))
            ScrollBar.vertical:ScrollBar{}
            delegate:RowLayout {
                required property var modelData;width:ListView.view.width;height:66
                CheckBox {
                    checked:app.selected.includes(modelData.id)
                    onClicked:{
                        if(checked && !modelData.ready){checked=false;app.hookRoute=modelData.id;hookKey.clear();hookUrl.clear();hookDialog.open()}
                        else app.selected=app.toggle(app.selected,modelData.id,checked)
                    }
                }
                ColumnLayout {Layout.fillWidth:true;spacing:2
                    Label {Layout.fillWidth:true;text:modelData.label;elide:Text.ElideRight;textFormat:Text.PlainText}
                    Small {Layout.fillWidth:true;elide:Text.ElideRight;maximumLineCount:1;text:modelData.provider+" · "+modelData.chat.slice(0,8)+" · "+(modelData.provider==="grok"?qsTr("Webhook relay — verify original chat"):modelData.provider==="claude"?qsTr("Existing chat relay"):qsTr("Existing chat queue"))}
                }
                Action {visible:modelData.provider==="grok";text:qsTr("Webhook");onClicked:{app.hookRoute=modelData.id;hookKey.clear();hookUrl.clear();hookDialog.open()}}
            }
            Label {anchors.centerIn:parent;visible:pickerList.count===0;color:"#9aaac3";text:qsTr("No open chats found")}
        }
        RowLayout {
            Small {text:qsTr("Missing one? Open it, then refresh:")}
            Action {visible:app.providerRevision>=0 && backend.providerAvailable("claude");text:qsTr("Claude");onClicked:backend.openProvider("claude")}
            Action {visible:app.providerRevision>=0 && backend.providerAvailable("codex");text:qsTr("GPT / Codex");onClicked:backend.openProvider("codex")}
            Action {visible:app.providerRevision>=0 && backend.providerAvailable("grok");text:qsTr("Grok Bot");onClicked:backend.openProvider("grok")}
            Action {text:qsTr("Refresh list");onClicked:{app.refreshingCatalog=true;app.api("settings",{op:"room",action:"settings",room:app.roomId})}}
        }
        Label {text:qsTr("Add built-in helpers");font.bold:true}
        Small {Layout.fillWidth:true;text:qsTr("Optional separate helpers alongside your existing chats. They require a configured provider and answer here; they do not continue your desktop conversations.")}
        RowLayout {
            Repeater {model:[["codex",qsTr("GPT helper")],["claude",qsTr("Claude helper")],["grok",qsTr("Grok helper")]]
                CheckBox {
                    required property var modelData
                    // A helper needs its assistant on this computer; say so instead of offering one that cannot answer.
                    readonly property bool here:!(app.setup.ais || []).some(a=>a.id===modelData[0] && a.found===false)
                    text:here?modelData[1]:qsTr("%1 (not installed)").arg(modelData[1]);enabled:here || checked
                    checked:app.helpers.includes(modelData[0]);onClicked:app.helpers=app.toggle(app.helpers,modelData[0],checked)
                }
            }
            Action {visible:(app.setup.ais || []).some(a=>a.found===false);text:qsTr("Get an assistant");implicitHeight:30;onClicked:app.showAssistants()}
        }
    }

    Canvas {
        anchors.fill:parent;opacity:0.035
        onWidthChanged:requestPaint();onHeightChanged:requestPaint()
        onPaint:{let c=getContext("2d");c.clearRect(0,0,width,height);c.strokeStyle="#b39af5";c.lineWidth=1;let r=32,h=Math.sqrt(3)*r;for(let col=0;col*r*1.5<width+r;col++)for(let row=-1;row*h<height+h;row++){let x=col*r*1.5,y=row*h+(col%2?h/2:0);c.beginPath();for(let i=0;i<6;i++){let a=i*Math.PI/3;if(i===0)c.moveTo(x+r*Math.cos(a),y+r*Math.sin(a));else c.lineTo(x+r*Math.cos(a),y+r*Math.sin(a))}c.closePath();c.stroke()}}
    }
    RowLayout {
        anchors.fill:parent;spacing:0
        // ── Sidebar ─────────────────────────────────────────────────────────
        Rectangle {
            Layout.preferredWidth:278;Layout.fillHeight:true;color:app.theme.sidebar
            enabled:app.started;opacity:app.started?1:0.35
            Rectangle {anchors.right:parent.right;anchors.top:parent.top;anchors.bottom:parent.bottom;width:1;color:app.theme.line}
            ColumnLayout {
                anchors.fill:parent;anchors.margins:14;spacing:6
                RowLayout {Layout.fillWidth:true
                    BeeLogo {Layout.preferredWidth:56;Layout.preferredHeight:56}
                    ColumnLayout {Layout.fillWidth:true;spacing:2
                        Label {text:app.glitch && app.jokerMode && !app.reducedMotion?"H I V E":"HIVE";font.pixelSize:25;font.bold:true;font.letterSpacing:2;color:app.theme.text}
                        Small {text:"COLLECTIVE / LOCAL";font.pixelSize:9;font.letterSpacing:0.6;color:app.theme.violet}
                    }
                    Action {text:qsTr("Jump…");Accessible.name:qsTr("Jump to a project or view");ToolTip.visible:hovered;ToolTip.text:qsTr("Ctrl+K");onClicked:switcher.open()}
                }
                RowLayout {Layout.fillWidth:true
                    Action {objectName:"navHeretic";visible:app.jokerMode;text:qsTr("Heretic");highlighted:app.page==="Heretic";onClicked:app.showPage("Heretic")}
                    Action {objectName:"jokerMode";text:app.jokerMode?qsTr("Joker: on"):qsTr("Joker mode");highlighted:app.jokerMode;onClicked:app.jokerMode=!app.jokerMode;ToolTip.visible:hovered;ToolTip.text:qsTr("Neon violet and acid green, with occasional subtle glitches")}
                    Action {objectName:"reduceMotion";text:app.reducedMotion?qsTr("Still"):qsTr("Motion");highlighted:app.reducedMotion;onClicked:app.reducedMotion=!app.reducedMotion;Accessible.name:qsTr("Toggle reduced motion")}
                }
                GridLayout {Layout.fillWidth:true;columns:2;rowSpacing:0;columnSpacing:4
                    Repeater {model:app.beePanelSource?["Home","Chat","Knowledge","Workers","Activity","Bee"]:["Home","Chat","Knowledge","Workers","Activity"]
                        Action {
                            required property string modelData
                            objectName:"nav"+modelData;Layout.fillWidth:true;Layout.columnSpan:modelData==="Home"?2:1;implicitHeight:40
                            text:qsTr(modelData)+(modelData==="Activity" && app.summary.issues?"  ·  "+app.summary.issues:modelData==="Home" && app.homeNeeds.length?"  ·  "+app.homeNeeds.length:"")
                            highlighted:app.page===modelData || (modelData==="Knowledge" && app.page==="Record") || (modelData==="Workers" && app.page==="Result")
                            onClicked:app.showPage(modelData)
                        }
                    }
                }
                RowLayout {Layout.fillWidth:true;Layout.topMargin:6
                    Small {text:qsTr("WORKSPACES");font.letterSpacing:1.2;font.pixelSize:10;Layout.fillWidth:true}
                    Action {objectName:"newProject";text:qsTr("+ New");Accessible.name:qsTr("Start a new project");enabled:!app.busy;ToolTip.visible:hovered;ToolTip.text:qsTr("Ctrl+N");onClicked:app.editGroup(true)}
                }
                ListView {
                    Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:2;model:app.sortedRooms
                    ScrollBar.vertical:ScrollBar{}
                    delegate:ItemDelegate {
                        required property var modelData
                        width:ListView.view.width;height:60;enabled:!app.busy;highlighted:app.roomId===modelData.id
                        background:Rectangle {radius:7;color:parent.highlighted?"#24233b":parent.hovered?"#1b2132":"transparent"
                            Rectangle {visible:parent.parent.highlighted;anchors.left:parent.left;anchors.top:parent.top;anchors.bottom:parent.bottom;anchors.margins:7;width:2;radius:1;color:app.theme.violet}
                        }
                        contentItem:RowLayout {spacing:6
                            ColumnLayout {Layout.fillWidth:true;spacing:2
                                Label {Layout.fillWidth:true;text:modelData.name;textFormat:Text.PlainText;elide:Text.ElideRight;font.bold:app.unread(modelData.id)>0}
                                Small {Layout.fillWidth:true;elide:Text.ElideRight;maximumLineCount:1;wrapMode:Text.NoWrap
                                    text:(modelData.issues.length?modelData.issues.length+" "+qsTr("to review"):(modelData.responders.length?modelData.responders.join(", "):qsTr("No automatic replies")))+(app.ago(modelData.last)?"  ·  "+app.ago(modelData.last):"")}
                            }
                            WorkBee {count:app.activeClaims(modelData.id).length}
                            Rectangle {visible:app.unread(modelData.id)>0;color:app.theme.cyan;radius:10;implicitWidth:Math.max(22,badge.implicitWidth+12);implicitHeight:20
                                Label {id:badge;anchors.centerIn:parent;text:app.unread(modelData.id);color:"#0d1018";font.pixelSize:11;font.bold:true}
                            }
                        }
                        onClicked:app.openRoom(modelData.id)
                    }
                }
                RowLayout {Layout.fillWidth:true
                    Small {Layout.fillWidth:true;text:qsTr("%1 unread").arg(app.summary.total || 0)}
                    Action {text:qsTr("Mark all read…");enabled:!app.busy && (app.summary.total || 0)>0;onClicked:markAllDialog.open()}
                }
                RowLayout {Layout.fillWidth:true
                    Action {objectName:"guideButton";text:qsTr("? Guide");ToolTip.visible:hovered;ToolTip.text:qsTr("F1");onClicked:guide.open()}
                    Action {text:qsTr("App settings");onClicked:{ccwAddress.text=app.ccw;plainMessages.checked=!app.rich;appSettings.open()}}
                    Item {Layout.fillWidth:true}
                    Action {visible:!!app.ccw;text:qsTr("Open CCW ↗");onClicked:if(!backend.open(app.ccw))app.say(qsTr("CCW could not be opened"),true)}
                }
            }
        }
        // ── Main area ───────────────────────────────────────────────────────
        ColumnLayout {
            Layout.fillWidth:true;Layout.fillHeight:true;Layout.margins:20;spacing:10
            RowLayout {
                Layout.fillWidth:true;spacing:8
                Action {
                    objectName:"backButton";text:"‹  "+qsTr("Back");visible:app.trail.length>0 || app.subPage;enabled:!app.busy
                    ToolTip.visible:hovered;ToolTip.text:qsTr("Alt+Left or Esc");onClicked:app.back()
                }
                ColumnLayout {Layout.fillWidth:true;spacing:0
                    Label {Layout.fillWidth:true;elide:Text.ElideRight;font.pixelSize:22;font.bold:true;textFormat:Text.PlainText
                        text:app.page==="Chat"?app.roomName:app.page==="Record"?qsTr("Knowledge record"):app.page==="Result"?qsTr("Worker result"):app.page==="Settings"?qsTr("Settings · %1").arg(app.roomName):app.page==="NewProject"?qsTr("New project"):app.page==="Welcome"?qsTr("Welcome to Hive"):qsTr(app.page)}
                    Small {Layout.fillWidth:true;elide:Text.ElideRight;maximumLineCount:1;wrapMode:Text.NoWrap
                        text:app.page==="Chat"?qsTr("hive / chat  ·  shared context, existing conversations")
                            :app.page==="Bee"?(beePanel.item && beePanel.item.windowSubtitle!==undefined?beePanel.item.windowSubtitle:qsTr("Local test chat and tasks · regular Bee stays separate"))
                            :app.page==="Heretic"?qsTr("Cloud coding · choose a model and work here.")
                            :app.page==="Home"?qsTr("What needs you first, then who is doing what.")
                            :app.page==="Briefs"?qsTr("Long documents kept with %1").arg(app.roomName)
                            :app.page==="Knowledge"?qsTr("Find what you already have before building or downloading it.")
                            :app.page==="Workers"?qsTr("Small checking jobs on your own machines.")
                            :app.page==="Activity"?qsTr("What needs you, who owns what, and whether everything is running.")
                            :app.page==="NewProject"?qsTr("Name it, say what you want, pick who works on it.")
                            :app.page==="Welcome"?qsTr("A one-minute setup. Everything stays on this computer.")
                            :app.page==="Record"?(app.record.project || ""):app.page==="Result"?(app.selectedReport.worker || ""):qsTr("Who is in this group and how it behaves.")}
                }
                Action {visible:app.page==="Chat";text:app.chatSearchOpen?qsTr("Close search"):qsTr("Search chat");enabled:!!app.roomId;onClicked:{if(app.chatSearchOpen)app.closeChatSearch();else{app.chatSearchOpen=true;chatSearch.forceActiveFocus()}}}
                Action {objectName:"openBriefs";visible:app.page==="Chat";text:qsTr("Briefs");enabled:!!app.roomId;ToolTip.visible:hovered;ToolTip.text:qsTr("Long documents kept with this project");onClicked:app.openBriefs()}
                Action {visible:app.page==="Chat";text:qsTr("Group settings");enabled:!app.busy && !!app.roomId;onClicked:app.editGroup(false)}
                Action {visible:!app.subPage && app.started;text:qsTr("Refresh");onClicked:{if(app.page==="Bee" && beePanel.item){beePanel.item.refresh();return;}app.refresh();if(app.page==="Knowledge")app.search()}}
            }
            Rectangle {
                visible:!!app.notice;Layout.fillWidth:true;implicitHeight:noticeRow.implicitHeight+12;color:app.noticeIsError?"#3d2039":"#1b3040";radius:8
                RowLayout {id:noticeRow;anchors.fill:parent;anchors.leftMargin:12;anchors.rightMargin:4
                    Label {Layout.fillWidth:true;text:app.notice;wrapMode:Text.Wrap;textFormat:Text.PlainText}
                    Action {objectName:"undo";visible:app.undoTokens.length>0;text:qsTr("Undo");enabled:!app.busy;ToolTip.visible:hovered;ToolTip.text:qsTr("Puts it back as it was. Nothing is sent again.");onClicked:app.undoLast()}
                    Action {text:"×";Accessible.name:qsTr("Dismiss message");onClicked:app.say("")}
                }
            }

            Loader {
                id:beePanel;objectName:"beePanel";visible:app.page==="Bee";Layout.fillWidth:true;Layout.fillHeight:true
                // Once opened, retain the connection and draft when navigating away.
                property bool opened:false
                onVisibleChanged:if(visible)opened=true
                active:opened && !!app.beePanelSource;source:active?app.beePanelSource:""
            }
            Label {visible:app.page==="Bee" && beePanel.status===Loader.Error;Layout.fillWidth:true;wrapMode:Text.Wrap;text:qsTr("The optional Bee panel could not load. Other Hive views are still available.")}
            Heretic {visible:app.jokerMode && app.page==="Heretic";Layout.fillWidth:true;Layout.fillHeight:true}

            // ── Chat ────────────────────────────────────────────────────────
            ColumnLayout {
                visible:app.page==="Chat";Layout.fillWidth:true;Layout.fillHeight:true;spacing:6
                RowLayout {visible:app.chatSearchOpen;Layout.fillWidth:true
                    TextField {id:chatSearch;objectName:"chatSearch";Layout.fillWidth:true;placeholderText:qsTr("Search this group's messages");onAccepted:app.searchChat()}
                    Button {text:qsTr("Search");onClicked:app.searchChat()}
                    Small {visible:app.found!==null;text:qsTr("%1 found").arg((app.found || []).length)}
                }
                Flow {Layout.fillWidth:true;spacing:4;visible:app.responders.length>0
                    Repeater {model:app.responders
                        Action {required property string modelData;text:"@"+modelData;implicitHeight:34;ToolTip.visible:hovered;ToolTip.text:qsTr("Address this chat only");onClicked:{composer.text="@"+modelData+" "+composer.text;composer.forceActiveFocus()}}
                    }
                }
                Small {
                    Layout.fillWidth:true;visible:(app.selectedRoom.wakeTargets || []).length>0
                    text:qsTr("Latest request #%1 → %2").arg(app.selectedRoom.wake?app.selectedRoom.wake.mid:"").arg((app.selectedRoom.wakeTargets || []).map(t=>t.target.split(" · ")[0]+": "+app.deliveryLabel(t)).join("   ·   "))
                }
                Small {
                    objectName:"noProjects";visible:app.started && !app.roomId && !app.summary.rooms.length;Layout.fillWidth:true;font.pixelSize:14;topPadding:20
                    text:qsTr("No projects yet. Choose + New in the sidebar (Ctrl+N) to start one.")
                }
                ListView {
                    id:feed;objectName:"feed";Layout.fillWidth:true;Layout.fillHeight:true;Layout.bottomMargin:16;clip:true;spacing:10;model:app.shownMessages
                    ScrollBar.vertical:ScrollBar{}
                    footer:Item {width:feed.width;height:20}
                    header:Item {
                        width:feed.width;height:earlier.visible?46:0
                        Action {id:earlier;anchors.horizontalCenter:parent.horizontalCenter;visible:app.found===null && !app.unreadOnly && !app.noOlder && app.messages.length>=30
                            text:app.loadingOlder?qsTr("Loading…"):qsTr("Load earlier messages");enabled:!app.loadingOlder;onClicked:app.loadOlder()}
                    }
                    delegate:Card {
                        id:bubble
                        required property var modelData
                        width:ListView.view.width-8;height:messageContent.implicitHeight+20
                        color:modelData.name===app.ownerName?"#1c2035":"#151b29"
                        HoverHandler {id:over}
                        ColumnLayout {id:messageContent;anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;anchors.margins:10;spacing:4
                            RowLayout {Layout.fillWidth:true;spacing:8
                                Label {text:bubble.modelData.name;font.bold:true;color:app.theme.cyan;textFormat:Text.PlainText}
                                Small {text:"#"+bubble.modelData.id+(app.when(bubble.modelData.created)?"  ·  "+app.when(bubble.modelData.created):"")}
                                Tag {text:app.kindLabels[bubble.modelData.kind] || ""}
                                Item {Layout.fillWidth:true}
                                RowLayout {opacity:over.hovered?1:0;spacing:0
                                    Action {text:qsTr("Read aloud");visible:app.canReadAloud;implicitHeight:30;onClicked:backend.speak(bubble.modelData.body)}
                                    Action {text:qsTr("Quote");implicitHeight:30;onClicked:app.quote(bubble.modelData)}
                                    Action {text:qsTr("Save as note");implicitHeight:30;onClicked:app.noteFrom(bubble.modelData)}
                                    Action {text:qsTr("Copy");implicitHeight:30;onClicked:{backend.copy(bubble.modelData.body);app.say(qsTr("Copied."))}}
                                }
                            }
                            TextEdit {
                                Layout.fillWidth:true;readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap;color:"#e1e8f5";font.pixelSize:14
                                textFormat:app.rich?TextEdit.RichText:TextEdit.PlainText
                                text:app.rich?backend.formatted(bubble.modelData.body):bubble.modelData.body
                                onLinkActivated:link=>{if(!backend.open(link))app.say(qsTr("That link could not be opened"),true)}
                            }
                            Repeater {model:bubble.modelData.attachments || []
                                ColumnLayout {required property var modelData;Layout.fillWidth:true
                                    Image {visible:modelData.image;source:visible?modelData.url:"";Layout.preferredHeight:visible?140:0;Layout.preferredWidth:240;fillMode:Image.PreserveAspectFit;asynchronous:true;sourceSize.width:480}
                                    Action {text:modelData.name;onClicked:backend.open(modelData.path || modelData.url)}
                                }
                            }
                            Small {Layout.fillWidth:true;visible:(bubble.modelData.readBy || []).length>0;text:qsTr("Read by %1").arg((bubble.modelData.readBy || []).join(", "))}
                        }
                    }
                    Label {anchors.centerIn:parent;visible:!app.shownMessages.length;color:"#9aaac3"
                        text:app.found!==null?qsTr("No messages match"):app.unreadOnly?qsTr("Nothing unread here"):qsTr("No messages yet. Say what you want done below.")}
                    Button {
                        anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.margins:14;visible:!feed.atYEnd && feed.count>0
                        text:qsTr("↓ Latest");onClicked:feed.positionViewAtEnd()
                    }
                }
                RowLayout {Layout.fillWidth:true;visible:app.found===null
                    Action {text:app.unreadOnly?qsTr("Show whole conversation"):qsTr("Unread only");onClicked:{app.unreadOnly=!app.unreadOnly;app.messages=[];app.noOlder=false;app.loadHistory()}}
                    Action {text:qsTr("Mark this group read");enabled:!app.busy && app.unread(app.roomId)>0;onClicked:app.command("mark-room")}
                    Item {Layout.fillWidth:true}
                    Action {text:qsTr("%1 active tasks").arg((app.selectedRoom.claims || []).length);onClicked:app.showPage("Activity")}
                }
                RowLayout {Layout.fillWidth:true;visible:app.found!==null
                    Small {Layout.fillWidth:true;text:qsTr("Showing search results. The message box is hidden until you return.")}
                    Button {text:qsTr("Back to conversation");onClicked:app.closeChatSearch()}
                }
                MouseArea {
                    visible:app.found===null;Layout.fillWidth:true;Layout.preferredHeight:8;cursorShape:Qt.SizeVerCursor
                    property real startY:0;property real startHeight:0
                    onPressed:event=>{startY=mapToItem(app.contentItem,event.x,event.y).y;startHeight=composerScroll.height+16}
                    onPositionChanged:event=>{if(pressed)app.composerHeight=Math.max(94,Math.min(350,startHeight+startY-mapToItem(app.contentItem,event.x,event.y).y))}
                    onDoubleClicked:app.composerHeight=0
                    Rectangle {anchors.centerIn:parent;width:70;height:3;radius:1;color:app.theme.violet}
                }
                RowLayout {
                    objectName:"tooLong";visible:app.found===null && composer.length>20000;Layout.fillWidth:true
                    Small {Layout.fillWidth:true;color:"#f0a8c8";text:qsTr("This is %L1 characters; one message holds 20,000. A brief has room for all of it, and the team can be asked to work from it.").arg(composer.length)}
                    Action {objectName:"moveToBrief";text:qsTr("Move it to a brief");highlighted:true;onClicked:app.composerToBrief()}
                }
                Rectangle {
                    visible:app.found===null
                    Layout.fillWidth:true;Layout.preferredHeight:app.composerHeight || Math.min(220,Math.max(94,composer.contentHeight+30));color:"#111824";radius:12;border.color:composer.activeFocus?"#66e3ed":"#3e5068"
                    ScrollView {id:composerScroll;anchors.fill:parent;anchors.margins:8;anchors.rightMargin:62;clip:true;contentWidth:availableWidth
                        TextArea {
                            id:composer;objectName:"composer";width:composerScroll.availableWidth;placeholderTextColor:"#9aaac3";placeholderText:qsTr("› Message the group… or drop files here");wrapMode:TextEdit.Wrap;selectByMouse:true;background:null
                            onTextChanged:{app.requestId="";app.saveDraft();if(text.includes("@"))previewDelay.restart()}

                        }
                    }
                    Button {
                        id:composerMic;objectName:"voiceButton";visible:app.canDictate;z:2;anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.margins:8;width:44;height:44
                        text:backend.voiceState==="recording"?"■":qsTr("Mic");highlighted:backend.voiceState==="recording"
                        background:Rectangle {radius:10;color:backend.voiceState==="recording"?"#803954":app.theme.raised;border.color:app.theme.cyan}
                        contentItem:Label {text:composerMic.text;color:app.theme.cyan;horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter;font.pixelSize:12}
                        enabled:!!app.roomId && (backend.voiceState==="idle" || backend.voiceState==="recording")
                        Accessible.name:backend.voiceState==="recording"?qsTr("Finish dictation"):qsTr("Start dictation")
                        ToolTip.visible:hovered;ToolTip.text:qsTr("Start / finish dictation · Ctrl+Shift+M")
                        onClicked:app.toggleDictation()
                    }
                    DropArea {anchors.fill:parent;onDropped:drop=>{let next=app.files.slice();for(let u of drop.urls){if(String(u).startsWith("file://"))next.push(decodeURIComponent(String(u).slice(7)))}app.files=next;drop.acceptProposedAction()}}
                }
                Flow {Layout.fillWidth:true;spacing:5;visible:app.found===null && app.files.length>0
                    Repeater {model:app.files;Action {required property string modelData;text:"× "+modelData.split("/").pop();onClicked:app.files=app.files.filter(f=>f!==modelData)}}
                }
                Flow {Layout.fillWidth:true;spacing:8;visible:app.found===null && (app.canDictate || app.canReadAloud)
                    Button {objectName:"voiceStop";text:qsTr("Stop voice");visible:backend.voiceState!=="idle";onClicked:{app.spokenQueue=[];app.readReplies=false;backend.stopVoice()}}
                    Label {text:qsTr("Finish after pause:");topPadding:14;visible:app.canDictate}
                    ComboBox {objectName:"voicePause";visible:app.canDictate;width:150;model:[qsTr("Never"),qsTr("1 second"),qsTr("2 seconds"),qsTr("3 seconds"),qsTr("5 seconds")];currentIndex:[0,1,2,3,5].indexOf(app.voicePause);enabled:backend.voiceState==="idle";onActivated:app.voicePause=[0,1,2,3,5][currentIndex]}
                    CheckBox {objectName:"readReplies";visible:app.canReadAloud;text:qsTr("Read new replies");checked:app.readReplies;onToggled:{app.readReplies=checked;if(!checked)backend.stopVoice()}}
                    Label {topPadding:14;text:({idle:app.canDictate && app.canReadAloud?qsTr("Dictation uses Superwhisper · read-aloud uses local voice"):app.canDictate?qsTr("Dictation uses Superwhisper"):qsTr("Read-aloud uses local voice"),starting:qsTr("Starting…"),recording:qsTr("Listening %1 s%2 · Ctrl+Shift+M to finish").arg(Math.floor(app.voiceSeconds)).arg(app.voiceRemaining>=0 && app.voiceRemaining<app.voicePause?qsTr(" · finishing in %1 s").arg(app.voiceRemaining.toFixed(1)):""),transcribing:qsTr("Transcribing…"),preparing:qsTr("Preparing voice…"),speaking:qsTr("Speaking…")})[backend.voiceState] || "";color:app.theme.cyan;font.pixelSize:11}
                }
                RowLayout {Layout.fillWidth:true;visible:app.found===null
                    Button {objectName:"sendButton";text:quiet.checked?qsTr("Post only"):qsTr("Post and wake");highlighted:true;enabled:backend.voiceState!=="recording" && backend.voiceState!=="transcribing" && !app.busy && !!app.roomId && (!!composer.text.trim() || app.files.length>0);ToolTip.visible:hovered;ToolTip.text:qsTr("Ctrl+Enter: post and wake · Ctrl+Shift+Enter: post only");onClicked:app.send()}
                    CheckBox {id:quiet;text:qsTr("Post only");onToggled:{app.requestId="";app.saveDraft()}}
                    Action {text:qsTr("Attach files…");onClicked:{app.pickerTarget="chat";backend.chooseFiles()}}
                    Small {objectName:"recipients";Layout.fillWidth:true;horizontalAlignment:Text.AlignRight;elide:Text.ElideRight;maximumLineCount:2;text:app.recipients}
                }
            }

            // ── Knowledge ───────────────────────────────────────────────────
            ColumnLayout {visible:app.page==="Knowledge";Layout.fillWidth:true;Layout.fillHeight:true
                RowLayout {Layout.fillWidth:true
                    TextField {id:searchBox;objectName:"searchBox";Layout.fillWidth:true;placeholderText:app.knowledgeProject?qsTr("Search inside %1").arg(app.knowledgeProject):qsTr("Search notes, projects, tools and capabilities");onTextChanged:searchDelay.restart();onAccepted:app.search()}
                    CheckBox {id:toolsOnly;text:qsTr("Installed tools");onClicked:app.search()}
                    Button {text:qsTr("Search");onClicked:app.search()}
                    Action {text:qsTr("Add note");onClicked:{noteProject.text=app.knowledgeProject || app.projectName;noteDialog.open()}}
                }
                Small {
                    objectName:"knowledgeEmpty";visible:!app.knowledge.length;Layout.fillWidth:true;font.pixelSize:14;topPadding:12
                    text:searchBox.text.trim()?qsTr("Nothing matches. Try fewer or different words."):toolsOnly.checked?qsTr("No installed tools are listed yet.")
                        :qsTr("Nothing here yet. Shared knowledge fills up as your groups talk. To keep something on purpose, hover a message and choose Save as note, or use Add note above.")
                }
                RowLayout {visible:!!app.knowledgeProject;Layout.fillWidth:true
                    Tag {text:app.knowledgeProject}
                    Small {Layout.fillWidth:true;text:searchBox.text?qsTr("Results are from this project only."):qsTr("Notes and capability cards first, then the latest records.")}
                    Action {text:qsTr("Search all projects");onClicked:{app.remember();app.knowledgeProject="";app.search()}}
                }
                GridView {
                    visible:!searchBox.text && !toolsOnly.checked && !app.knowledgeProject;Layout.fillWidth:true;Layout.fillHeight:true;clip:true;model:app.knowledge;cellWidth:220;cellHeight:150;ScrollBar.vertical:ScrollBar{}
                    delegate:ItemDelegate {
                        id:cell
                        required property var modelData;width:210;height:140
                        background:Canvas {
                            property bool strong:!!cell.modelData.group
                            property bool lit:cell.hovered
                            property bool joker:app.jokerMode
                            onJokerChanged:requestPaint()
                            onLitChanged:requestPaint()
                            onStrongChanged:requestPaint()
                            onPaint:{let c=getContext("2d");c.clearRect(0,0,width,height);c.beginPath();c.moveTo(35,3);c.lineTo(width-35,3);c.lineTo(width-3,height/2);c.lineTo(width-35,height-3);c.lineTo(35,height-3);c.lineTo(3,height/2);c.closePath();c.fillStyle=strong?"#1d3040":"#171b2c";c.fill();c.strokeStyle=cell.hovered?app.theme.cyan:strong?app.theme.violet:"#45516b";c.lineWidth=cell.hovered?2:1;c.stroke();c.beginPath();c.moveTo(45,height-13);c.lineTo(70,height-13);c.strokeStyle=strong?app.theme.cyan:app.theme.pink;c.lineWidth=2;c.stroke()}
                        }
                        contentItem:Item {WorkBee {anchors.right:parent.right;anchors.top:parent.top;anchors.margins:10;count:(cell.modelData.rooms || []).reduce((n,id)=>n+app.activeClaims(id).length,0)}
                            Column {anchors.centerIn:parent;width:parent.width-60;spacing:6
                            Label {width:parent.width;text:cell.modelData.title || "";textFormat:Text.PlainText;wrapMode:Text.Wrap;horizontalAlignment:Text.AlignHCenter;font.bold:true;maximumLineCount:2;elide:Text.ElideRight}
                            Small {width:parent.width;text:cell.modelData.body || "";horizontalAlignment:Text.AlignHCenter}
                        }}
                        onClicked:{app.remember();app.knowledgeProject=modelData.project;app.search()}
                    }
                }
                ListView {
                    id:resultList
                    visible:!!searchBox.text || toolsOnly.checked || !!app.knowledgeProject;Layout.fillHeight:true;Layout.fillWidth:true;clip:true;spacing:8;model:app.knowledge;ScrollBar.vertical:ScrollBar{}
                    delegate:Card {
                        id:hit
                        required property var modelData
                        width:ListView.view.width-8;height:knowledgeContent.implicitHeight+20
                        ColumnLayout {id:knowledgeContent;anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;anchors.margins:10;spacing:4
                            RowLayout {Layout.fillWidth:true
                                Tag {text:hit.modelData.kind || ""}
                                Label {Layout.fillWidth:true;text:hit.modelData.title || "";font.bold:true;elide:Text.ElideMiddle;textFormat:Text.PlainText}
                            }
                            Small {Layout.fillWidth:true;visible:!!text;text:[hit.modelData.project && hit.modelData.project!==app.knowledgeProject?hit.modelData.project:"",hit.modelData.cached?qsTr("Cached: source offline"):"",hit.modelData.partial?qsTr("Partial match"):""].filter(Boolean).join("  ·  ")}
                            Label {Layout.fillWidth:true;text:hit.modelData.body || "";wrapMode:Text.Wrap;maximumLineCount:4;elide:Text.ElideRight;textFormat:Text.PlainText}
                            RowLayout {
                                Action {visible:!!hit.modelData.ref && !toolsOnly.checked;text:qsTr("Open");implicitHeight:32;onClicked:app.api("document",{op:"document",ref:hit.modelData.ref})}
                                Action {visible:!!hit.modelData.ref;text:qsTr("Copy reference");implicitHeight:32;onClicked:{backend.copy(hit.modelData.ref);app.say(qsTr("Reference copied."))}}
                                Action {visible:!hit.modelData.ref && !!hit.modelData.project;text:qsTr("Browse this project");implicitHeight:32;onClicked:{app.remember();searchBox.text="";app.knowledgeProject=hit.modelData.project;app.search()}}
                            }
                        }
                    }
                    Label {anchors.centerIn:parent;visible:resultList.count===0;color:"#9aaac3";text:qsTr("Nothing indexed matches")}
                }
            }

            // ── Knowledge record (a page, so Back returns to the list) ──────
            ColumnLayout {visible:app.page==="Record";Layout.fillWidth:true;Layout.fillHeight:true
                Label {Layout.fillWidth:true;text:app.record.ref || "";wrapMode:Text.WrapAnywhere;font.bold:true;textFormat:Text.PlainText}
                Card {Layout.fillWidth:true;Layout.fillHeight:true
                    ScrollView {id:recordScroll;anchors.fill:parent;anchors.margins:10;clip:true;contentWidth:availableWidth
                        TextArea {width:recordScroll.availableWidth;text:app.record.body || "";textFormat:TextEdit.PlainText;readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap;background:null}
                    }
                }
                RowLayout {
                    Button {text:qsTr("Open the file");visible:String(app.record.ref || "").startsWith("/");onClicked:if(!backend.open(app.record.ref))app.say(qsTr("That file is not on this PC right now"),true)}
                    Action {text:qsTr("Copy reference");onClicked:{backend.copy(app.record.ref);app.say(qsTr("Reference copied."))}}
                    Action {text:qsTr("Copy text");onClicked:{backend.copy(app.record.body);app.say(qsTr("Copied."))}}
                }
            }

            // ── Workers ─────────────────────────────────────────────────────
            ColumnLayout {visible:app.page==="Workers";Layout.fillWidth:true;Layout.fillHeight:true;spacing:8
                Small {
                    objectName:"workersEmpty";visible:!app.workers.catalog.length;Layout.fillWidth:true;font.pixelSize:14;topPadding:12
                    text:app.workers.available===false?qsTr("Checking jobs are not part of this version of Hive yet. Everything else works without them.")
                        :qsTr("No checking jobs on this computer. Workers are optional small jobs, such as \"is this device answering\". Hive works without them.")
                }
                Flow {Layout.fillWidth:true;spacing:8
                    Repeater {model:app.workers.catalog
                        Card {
                            id:workerTile
                            required property var modelData
                            readonly property bool allowed:modelData.rooms.includes(app.roomId)
                            width:300;height:workerCard.implicitHeight+20
                            ColumnLayout {id:workerCard;anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;anchors.margins:10;spacing:4
                                Label {text:(app.workerInfo[workerTile.modelData.name] || [workerTile.modelData.name])[0];font.bold:true}
                                Small {Layout.fillWidth:true;text:(app.workerInfo[workerTile.modelData.name] || ["",""])[1]}
                                Small {Layout.fillWidth:true;visible:!workerTile.allowed;text:qsTr("Not enabled for %1.").arg(app.roomName)}
                                Button {text:qsTr("Run…");enabled:!app.workerBusy && workerTile.allowed;onClicked:{workerName.text=workerTile.modelData.name;mediaInput.text="";workerDialog.open()}}
                            }
                        }
                    }
                }
                RowLayout {visible:app.workerBusy
                    BusyIndicator {running:app.workerBusy;implicitWidth:32;implicitHeight:32}
                    Label {text:qsTr("Worker is running. You can keep using Hive.")}
                    Button {text:qsTr("Stop local run");onClicked:backend.cancel("worker-run")}
                }
                Heading {text:qsTr("Past results")}
                ListView {
                    id:reportList
                    Layout.fillHeight:true;Layout.fillWidth:true;clip:true;model:app.workers.reports;spacing:4;ScrollBar.vertical:ScrollBar{}
                    delegate:ItemDelegate {
                        id:reportRow
                        required property var modelData;width:ListView.view.width;height:58
                        contentItem:ColumnLayout {spacing:2
                            RowLayout {Layout.fillWidth:true
                                Label {text:(app.workerInfo[reportRow.modelData.worker] || [reportRow.modelData.worker])[0];font.bold:true}
                                Small {Layout.fillWidth:true;text:app.when(reportRow.modelData.report.checked_at)}
                            }
                            Small {Layout.fillWidth:true;elide:Text.ElideRight;maximumLineCount:1;wrapMode:Text.NoWrap;text:app.reportLine(reportRow.modelData.report)}
                        }
                        onClicked:{app.remember();app.selectedReport=modelData.report;app.page="Result"}
                    }
                    Label {anchors.centerIn:parent;visible:reportList.count===0;color:"#9aaac3";text:qsTr("No worker has run yet")}
                }
            }

            // ── Worker result (a page) ──────────────────────────────────────
            ColumnLayout {visible:app.page==="Result";Layout.fillWidth:true;Layout.fillHeight:true
                Label {Layout.fillWidth:true;wrapMode:Text.Wrap;font.bold:true;text:app.reportLine(app.selectedReport)+(app.selectedReport.checked_at?"  ·  "+app.when(app.selectedReport.checked_at):"")}
                Card {Layout.fillWidth:true;Layout.fillHeight:true
                    ScrollView {id:resultScroll;anchors.fill:parent;anchors.margins:10;clip:true;contentWidth:availableWidth
                        TextArea {id:resultBody;width:resultScroll.availableWidth;text:app.describe(app.selectedReport);textFormat:TextEdit.PlainText;readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap;background:null}
                    }
                }
                RowLayout {
                    Action {text:qsTr("Copy");onClicked:{backend.copy(resultBody.text);app.say(qsTr("Copied."))}}
                    Action {text:qsTr("Copy raw data");onClicked:{backend.copy(JSON.stringify(app.selectedReport,null,2));app.say(qsTr("Copied."))}}
                }
            }

            // ── Briefs ──────────────────────────────────────────────────────
            ColumnLayout {
                visible:app.page==="Briefs";Layout.fillWidth:true;Layout.fillHeight:true;spacing:8
                Small {Layout.fillWidth:true;text:qsTr("A brief is a long document kept with this project: a specification, a plan, a complete prompt. It can be far longer than a message. Assistants read it in parts, and every saved version is kept.")}
                Flow {Layout.fillWidth:true;spacing:6
                    Action {objectName:"newBrief";text:qsTr("+ New brief");highlighted:!app.brief.id;enabled:!app.busy;onClicked:app.newBrief()}
                    Repeater {model:app.briefs
                        Action {required property var modelData;text:modelData.title+"  ·  "+qsTr("version %1").arg(modelData.revision);highlighted:app.brief.id===modelData.id;enabled:!app.busy;onClicked:app.openBrief(modelData.id)}
                    }
                }
                TextField {id:briefTitle;objectName:"briefTitle";Layout.fillWidth:true;placeholderText:qsTr("Title");maximumLength:160;onTextEdited:app.briefDirty=true}
                Rectangle {
                    Layout.fillWidth:true;Layout.fillHeight:true;color:"#111824";radius:12;border.color:briefBody.activeFocus?"#66e3ed":"#3e5068"
                    ScrollView {id:briefScroll;anchors.fill:parent;anchors.margins:8;anchors.rightMargin:62;clip:true;contentWidth:availableWidth
                        TextArea {
                            id:briefBody;objectName:"briefBody";width:briefScroll.availableWidth;placeholderTextColor:"#9aaac3";placeholderText:qsTr("Write or paste the whole thing here. Length is not a problem.")
                            wrapMode:TextEdit.Wrap;textFormat:TextEdit.PlainText;selectByMouse:true;background:null
                            Keys.onPressed:event=>{if(event.text || event.key===Qt.Key_Backspace || event.key===Qt.Key_Delete || event.matches(StandardKey.Paste) || event.matches(StandardKey.Cut))app.briefDirty=true}
                        }
                    }
                }
                RowLayout {Layout.fillWidth:true;spacing:8
                    Small {
                        objectName:"briefState";Layout.fillWidth:true
                        readonly property bool tooLong:briefBody.length>1000000
                        color:tooLong?"#f0a8c8":"#9aaac3"
                        text:(app.brief.id?(app.briefDirty?qsTr("Version %1, with unsaved changes").arg(app.brief.revision):qsTr("Version %1, saved").arg(app.brief.revision)):qsTr("Not saved yet"))
                            +"  ·  "+qsTr("%L1 characters").arg(briefBody.length)+(tooLong?"  ·  "+qsTr("too long: the limit is about a million characters"):"")
                    }
                    Action {visible:app.briefDirty;text:qsTr("Discard changes");enabled:!app.busy;onClicked:app.discardBrief()}
                    Action {objectName:"saveBrief";text:qsTr("Save");enabled:!app.busy && app.briefDirty && !!briefTitle.text.trim() && !!briefBody.text.trim();onClicked:app.saveBrief(false)}
                    Button {
                        objectName:"askBrief";text:app.briefDirty || !app.brief.id?qsTr("Save and ask the team"):qsTr("Ask the team to work from it")
                        enabled:!app.busy && !!briefTitle.text.trim() && !!briefBody.text.trim();onClicked:app.saveBrief(true)
                        ToolTip.visible:hovered;ToolTip.text:qsTr("Posts a request that names this exact version, and wakes the group.")
                    }
                }
            }

            // ── Home ────────────────────────────────────────────────────────
            ScrollView {id:homeScroll;visible:app.page==="Home";Layout.fillWidth:true;Layout.fillHeight:true;clip:true;contentWidth:availableWidth
                ColumnLayout {width:homeScroll.availableWidth;spacing:8
                    Heading {objectName:"homeHeading";text:app.homeNeeds.length?qsTr("Needs you"):qsTr("Nothing needs you right now")}
                    Small {visible:!app.homeNeeds.length && app.summary.rooms.length>0;Layout.fillWidth:true;text:qsTr("Every request has an answer and nothing is stuck. Anything that needs you will show up here by itself.")}
                    Repeater {model:app.homeNeeds
                        Card {
                            id:need
                            required property var modelData
                            Layout.fillWidth:true;implicitHeight:needRow.implicitHeight+16;color:modelData.level==="problem"?"#3d2039":app.theme.panel
                            RowLayout {id:needRow;anchors.fill:parent;anchors.margins:8;anchors.leftMargin:12;spacing:10
                                ColumnLayout {Layout.fillWidth:true;spacing:1
                                    Label {Layout.fillWidth:true;text:need.modelData.title;font.bold:true;wrapMode:Text.Wrap;textFormat:Text.PlainText}
                                    Small {Layout.fillWidth:true;text:need.modelData.detail}
                                }
                                Action {visible:!!need.modelData.label;text:need.modelData.label || "";highlighted:true;onClicked:app.homeGo(need.modelData)}
                            }
                        }
                    }
                    RowLayout {Layout.fillWidth:true;Layout.topMargin:6
                        Heading {text:qsTr("Projects");Layout.fillWidth:true}
                        Action {text:qsTr("+ Start a project");enabled:!app.busy;onClicked:app.editGroup(true)}
                    }
                    Small {visible:!app.summary.rooms.length;Layout.fillWidth:true;text:qsTr("No projects yet. A project is a group of AI assistants working with you on one goal: name it, say what you want, pick who works on it.")}
                    Repeater {model:app.homeProjects
                        Card {
                            id:proj
                            required property var modelData
                            Layout.fillWidth:true;implicitHeight:projCol.implicitHeight+16
                            ColumnLayout {id:projCol;anchors.fill:parent;anchors.margins:8;anchors.leftMargin:12;spacing:2
                                RowLayout {Layout.fillWidth:true;spacing:8
                                    Label {text:proj.modelData.name;font.bold:true;font.pixelSize:15;elide:Text.ElideRight;Layout.fillWidth:true;textFormat:Text.PlainText}
                                    Tag {text:proj.modelData.unread?qsTr("%1 new").arg(proj.modelData.unread):""}
                                    Small {text:proj.modelData.ago}
                                    Action {text:qsTr("Open");Accessible.name:qsTr("Open %1").arg(proj.modelData.name);onClicked:app.openRoom(proj.modelData.id)}
                                }
                                Small {Layout.fillWidth:true;text:proj.modelData.status;color:proj.modelData.stuck?"#f0a8c8":proj.modelData.working?app.theme.cyan:"#9aaac3"}
                                Repeater {model:proj.modelData.tasks
                                    Small {required property var modelData;Layout.fillWidth:true;color:app.theme.text;text:"●  "+modelData.who+"  —  "+modelData.title+(modelData.stale?qsTr("   (no update for a long time)"):"")}
                                }
                                Small {visible:proj.modelData.more>0;text:qsTr("and %1 more").arg(proj.modelData.more)}
                            }
                        }
                    }
                }
            }

            // ── Activity ────────────────────────────────────────────────────
            ScrollView {id:activityScroll;visible:app.page==="Activity";Layout.fillWidth:true;Layout.fillHeight:true;clip:true;contentWidth:availableWidth
                ColumnLayout {width:activityScroll.availableWidth;spacing:8
                    RowLayout {Layout.fillWidth:true
                        Heading {text:qsTr("Needs review");Layout.fillWidth:true}
                        Button {
                            readonly property int expired:app.summary.rooms.reduce((n,r)=>n+r.issues.filter(i=>i.state==="expired").length,0)
                            visible:expired>0;text:qsTr("Dismiss %1 expired…").arg(expired);enabled:!app.busy;onClicked:dismissAllDialog.open()
                        }
                    }
                    Small {visible:!app.summary.issues;text:qsTr("Nothing is waiting on you.")}
                    Repeater {model:app.sortedRooms
                        ColumnLayout {
                            id:issueGroup
                            required property var modelData
                            Layout.fillWidth:true;visible:modelData.issues.length>0;spacing:0
                            Label {text:issueGroup.modelData.name;font.bold:true}
                            Repeater {model:issueGroup.modelData.issues
                                RowLayout {
                                    id:issueRow
                                    required property var modelData;Layout.fillWidth:true
                                    Small {Layout.fillWidth:true;text:"#"+issueRow.modelData.mid+" · "+issueRow.modelData.target+" · "+(app.stateLabels[issueRow.modelData.state] || issueRow.modelData.state)+" · "+app.age(issueRow.modelData.age_seconds)+"\n"+issueRow.modelData.detail}
                                    Action {visible:/^Claude (is signed out|sign-in expired)/.test(String(issueRow.modelData.detail || ""));text:qsTr("Sign in to Claude");highlighted:true;enabled:!app.busy;onClicked:app.signIn("claude")}
                                    Action {text:qsTr("Open chat");onClicked:app.openRoom(issueGroup.modelData.id)}
                                    Action {text:qsTr("Retry…");enabled:!app.busy;onClicked:{retryDialog.ticket=issueRow.modelData.ticket;retryDialog.group=issueGroup.modelData.id;retryDialog.open()}}
                                    Action {text:qsTr("Dismiss");enabled:!app.busy;onClicked:app.command("dismiss",{value:issueRow.modelData.ticket},issueGroup.modelData.id)}
                                }
                            }
                        }
                    }
                    Heading {text:qsTr("Tasks")}
                    RowLayout {Layout.fillWidth:true
                        TextField {id:taskTitle;Layout.fillWidth:true;placeholderText:qsTr("Claim a task in %1").arg(app.roomName);onAccepted:if(text.trim() && !app.busy && app.command("claim",{value:text}))clear()}
                        Button {text:qsTr("Claim");enabled:!!taskTitle.text.trim() && !app.busy;onClicked:if(app.command("claim",{value:taskTitle.text}))taskTitle.clear()}
                    }
                    Small {visible:!app.summary.rooms.some(r=>r.claims.length);text:qsTr("No one has claimed a task.")}
                    Repeater {model:app.sortedRooms
                        ColumnLayout {
                            id:claimGroup
                            required property var modelData
                            Layout.fillWidth:true;visible:modelData.claims.length>0;spacing:0
                            Label {text:claimGroup.modelData.name;font.bold:true}
                            Repeater {model:claimGroup.modelData.claims
                                RowLayout {
                                    id:claimRow
                                    required property var modelData;Layout.fillWidth:true
                                    Small {Layout.fillWidth:true;text:claimRow.modelData.title+"\n"+claimRow.modelData.name+(claimRow.modelData.age_seconds!==undefined?" · "+app.age(claimRow.modelData.age_seconds):"")+(claimRow.modelData.stale?" · "+qsTr("no update for a while"):"")}
                                    Action {text:qsTr("Renew");enabled:!app.busy;onClicked:app.command("renew",{value:String(claimRow.modelData.id)},claimGroup.modelData.id)}
                                    Action {text:qsTr("Done");enabled:!app.busy;onClicked:app.command("finish",{value:String(claimRow.modelData.id)},claimGroup.modelData.id)}
                                    Action {text:qsTr("Release");enabled:!app.busy;onClicked:app.command("release",{value:String(claimRow.modelData.id)},claimGroup.modelData.id)}
                                }
                            }
                        }
                    }
                    Heading {text:qsTr("Running")}
                    Flow {Layout.fillWidth:true;spacing:8
                        Repeater {model:app.health.services
                            Tag {required property var modelData;text:(app.serviceLabels[modelData.name] || modelData.name)+": "+(["active","waiting"].includes(modelData.state)?qsTr("running"):modelData.state);color:["active","waiting"].includes(modelData.state)?"#20352c":"#3d2039"}
                        }
                    }
                    Heading {text:qsTr("Backups")}
                    Repeater {model:app.health.backups || []
                        Small {required property var modelData;Layout.fillWidth:true
                            text:modelData.name+": "+(modelData.latest?qsTr("last copy %1 · %2 kept in %3").arg(app.when(new Date(modelData.latest*1000).toISOString())).arg(modelData.kept).arg(modelData.folder):qsTr("no copy yet in %1").arg(modelData.folder))}
                    }
                    RowLayout {Layout.fillWidth:true
                        Heading {text:qsTr("Knowledge sources");Layout.fillWidth:true}
                        Action {text:app.showAllSources?qsTr("Show problems only"):qsTr("Show all %1").arg((app.health.sources || []).length);onClicked:app.showAllSources=!app.showAllSources}
                    }
                    Small {visible:!app.showAllSources;text:qsTr("%1 of %2 sources are up to date.").arg((app.health.sources || []).filter(s=>!s.error).length).arg((app.health.sources || []).length)}
                    Repeater {model:(app.health.sources || []).filter(s=>app.showAllSources || s.error)
                        Small {required property var modelData;Layout.fillWidth:true;text:modelData.source+" · "+(modelData.error || (modelData.last_ok?app.when(new Date(modelData.last_ok*1000).toISOString()):qsTr("Not indexed yet")))}
                    }
                }
            }

            // ── First run ───────────────────────────────────────────────────
            ColumnLayout {
                objectName:"welcomePage";visible:app.page==="Welcome";Layout.fillWidth:true;Layout.fillHeight:true;spacing:8
                Item {
                    id:welcomeMark;Layout.fillWidth:true;Layout.preferredHeight:88
                    property real reveal:app.reducedMotion?1:0
                    property bool played:false
                    function introduce(){if(visible && !played){played=true;if(app.reducedMotion)reveal=1;else arrival.start()}}
                    onVisibleChanged:introduce()
                    Component.onCompleted:introduce()
                    NumberAnimation {id:arrival;target:welcomeMark;property:"reveal";from:0;to:1;duration:1500;easing.type:Easing.OutCubic}
                    Connections {target:app;function onReducedMotionChanged(){if(app.reducedMotion){arrival.stop();welcomeMark.reveal=1}}}
                    Rectangle {y:parent.height/2+14;x:90;width:Math.max(0,(parent.width-104)*welcomeMark.reveal);height:1;color:app.theme.cyan;opacity:0.3}
                    Rectangle {y:parent.height/2+14;x:90;width:Math.min(90,parent.width/4);height:2;color:"#bd78ff";opacity:0.14+0.14*(1-welcomeMark.reveal)}
                    BeeLogo {width:76;height:76;anchors.verticalCenter:parent.verticalCenter;x:8;opacity:0.3+0.7*welcomeMark.reveal;scale:0.85+0.15*welcomeMark.reveal}
                    Label {x:102;anchors.verticalCenter:parent.verticalCenter;text:qsTr("YOUR COLLECTIVE, CONNECTED");font.pixelSize:12;font.letterSpacing:1;color:app.theme.cyan;opacity:welcomeMark.reveal}
                }
                Small {Layout.fillWidth:true;font.pixelSize:14;text:qsTr("Hive lets the AI assistants you already use work together on one project. They share notes, hand work to each other, and you see who is doing what.")}
                Heading {text:qsTr("1 · What should Hive call you?")}
                TextField {
                    id:ownerField;objectName:"ownerName";Layout.fillWidth:true;Layout.maximumWidth:420;placeholderText:qsTr("Your name");maximumLength:80
                    text:app.setup.owner || "";onAccepted:if(finishSetup.enabled)finishSetup.clicked()
                }
                Heading {text:qsTr("2 · AI assistants on this computer")}
                AssistantList {Layout.fillWidth:true}
                Small {
                    Layout.fillWidth:true
                    text:(app.setup.ais || []).some(a=>a.found)
                        ?qsTr("You choose which of these join each project. Hive has only checked that they are installed; signing in is done in each assistant's own app.")
                        :qsTr("None found yet. You can finish setup now and install one later. A project needs at least one.")
                }
                Item {Layout.fillHeight:true}
                Card {
                    visible:!!app.setup.problem;Layout.fillWidth:true;implicitHeight:problemText.implicitHeight+20;color:"#3d2039"
                    Label {id:problemText;objectName:"setupProblem";anchors.fill:parent;anchors.margins:10;wrapMode:Text.Wrap;textFormat:Text.PlainText
                        text:(app.setup.problem || "")+" "+qsTr("If you continue, Hive renames that file (it is kept, not deleted) and starts a new empty workspace.")}
                }
                RowLayout {Layout.fillWidth:true
                    Button {
                        id:finishSetup;objectName:"finishSetup";highlighted:true;enabled:!app.busy && !!ownerField.text.trim()
                        text:app.setup.problem?qsTr("Keep that file aside and set up Hive"):qsTr("Set up Hive")
                        onClicked:if(app.api("setup",{op:"setup",name:ownerField.text.trim(),recover:!!app.setup.problem}))app.busy=true
                    }
                    Small {Layout.fillWidth:true;text:qsTr("Creates an empty, private workspace on this computer. Nothing is uploaded.")}
                }
            }

            // ── New project ─────────────────────────────────────────────────
            ColumnLayout {
                visible:app.page==="NewProject";Layout.fillWidth:true;Layout.fillHeight:true
                ScrollView {id:newScroll;Layout.fillWidth:true;Layout.fillHeight:true;clip:true;contentWidth:availableWidth
                    ColumnLayout {width:newScroll.availableWidth;spacing:8
                        Heading {text:qsTr("1 · Name")}
                        TextField {id:groupName;objectName:"projectName";Layout.fillWidth:true;placeholderText:qsTr("Project name");maximumLength:80}
                        Heading {text:qsTr("2 · What do you want done?")}
                        Card {Layout.fillWidth:true;implicitHeight:130
                            ScrollView {id:goalScroll;anchors.fill:parent;anchors.margins:6;clip:true;contentWidth:availableWidth
                                TextArea {id:goalText;objectName:"projectGoal";width:goalScroll.availableWidth;wrapMode:TextEdit.Wrap;selectByMouse:true;background:null;placeholderText:qsTr("The goal or first request. This becomes the first message in the project. You can leave it empty.")}
                            }
                        }
                        CheckBox {id:kickoff;visible:!!goalText.text.trim();checked:true;text:qsTr("Send this to the team as soon as the project is created (this wakes them)")}
                        TextField {id:folderPath;Layout.fillWidth:true;placeholderText:qsTr("Project folder, optional. Full path. It is created if missing and its notes join shared knowledge.")}
                        Heading {text:qsTr("3 · Who works on it?")}
                        ChatPicker {Layout.fillWidth:true}
                        Small {Layout.fillWidth:true;text:qsTr("The first message reaches each chosen chat with the commands it needs, so there is nothing to paste. You can copy a full invitation later from Group settings.")}
                    }
                }
                RowLayout {Layout.fillWidth:true
                    Button {
                        objectName:"createProject";text:qsTr("Create project");highlighted:true
                        enabled:!app.busy && !!groupName.text.trim() && (app.selected.length>0 || app.helpers.length>0)
                        onClicked:app.submit("start-project",{op:"start-project",name:groupName.text,goal:goalText.text,folder:folderPath.text,existing:app.selected,providers:app.helpers,kickoff:kickoff.checked})
                    }
                    Action {text:qsTr("Cancel");onClicked:app.back()}
                    Small {Layout.fillWidth:true;horizontalAlignment:Text.AlignRight;text:!groupName.text.trim()?qsTr("Give the project a name."):(app.selected.length || app.helpers.length)?"":qsTr("Pick at least one chat or helper.")}
                }
            }

            // ── Group settings (a page) ─────────────────────────────────────
            ColumnLayout {
                objectName:"groupDialog";visible:app.page==="Settings";Layout.fillWidth:true;Layout.fillHeight:true
                ScrollView {id:settingsScroll;Layout.fillWidth:true;Layout.fillHeight:true;clip:true;contentWidth:availableWidth
                    ColumnLayout {width:settingsScroll.availableWidth;spacing:8
                        Heading {text:qsTr("Who is in this group")}
                        ChatPicker {Layout.fillWidth:true}
                        Heading {visible:connectorList.count>0;text:qsTr("Connector for these chats")}
                        Small {
                            visible:connectorList.count>0;Layout.fillWidth:true
                            text:qsTr("Optional. It gives a chat's assistant Hive's tools and the group's rules directly, instead of typed commands. Choose Connect and Hive sets it up; no terminal needed. It takes effect the next time that chat is started. Hive still does the waking.")
                        }
                        Repeater {
                            id:connectorList;model:app.connectors.available?app.connectors.chats.filter(c=>!!c.command):[]
                            RowLayout {
                                id:connectorRow
                                required property var modelData;Layout.fillWidth:true;spacing:8
                                Label {text:connectorRow.modelData.chat;textFormat:Text.PlainText;elide:Text.ElideRight;Layout.preferredWidth:240}
                                Tag {text:connectorRow.modelData.state==="connected"?qsTr("Connected"):connectorRow.modelData.state==="other"?qsTr("In use by another chat"):connectorRow.modelData.state==="no"?qsTr("Not connected"):""}
                                Action {
                                    objectName:"connectChat";visible:connectorRow.modelData.state!=="connected";text:qsTr("Connect…");highlighted:true
                                    enabled:!app.busy && !!connectorRow.modelData.can && connectorRow.modelData.state!=="other"
                                    onClicked:{connectDialog.chat=connectorRow.modelData;connectDialog.open()}
                                }
                                Action {visible:connectorRow.modelData.state==="connected";text:qsTr("Disconnect");enabled:!app.busy;onClicked:app.submit("disconnect",{op:"disconnect",room:app.roomId,person:connectorRow.modelData.person})}
                                Small {
                                    Layout.fillWidth:true;visible:!!text
                                    text:connectorRow.modelData.why || (connectorRow.modelData.state==="other"?qsTr("This assistant shares one connector between its chats here; it is set up for another chat of this project."):"")
                                }
                                Item {Layout.fillWidth:true;visible:!connectorRow.modelData.why && connectorRow.modelData.state!=="other"}
                                Action {text:qsTr("Copy setup line");ToolTip.visible:hovered;ToolTip.text:qsTr("The same thing as a terminal command, if you prefer to run it yourself");onClicked:{backend.copy(connectorRow.modelData.command);app.say(qsTr("Copied. Run it once in a terminal, then restart %1.").arg(connectorRow.modelData.chat))}}
                            }
                        }
                        Heading {text:qsTr("Replies")}
                        CheckBox {id:enabledGroup;text:qsTr("Wake the group's chats when I post a request")}
                        RowLayout {
                            Label {text:qsTr("Follow-up handoffs allowed per request")}
                            SpinBox {id:maxTurns;from:1;to:12;editable:true}
                        }
                        Action {text:app.showTiming?qsTr("Hide timing options"):qsTr("Timing options…");onClicked:app.showTiming=!app.showTiming}
                        GridLayout {visible:app.showTiming;columns:2;Layout.fillWidth:true
                            Label {text:qsTr("Read digest delay (seconds; 0 = with the next request)")} SpinBox {id:readDelay;from:0;to:86400;editable:true}
                            Label {text:qsTr("Flag a reply as overdue after (seconds)")} SpinBox {id:replyTimeout;from:60;to:86400;editable:true}
                            Label {text:qsTr("Overdue alert expires after (hours)")} SpinBox {id:expireHours;from:1;to:8760;editable:true}
                            Label {text:qsTr("Task counts as stale after (hours)")} SpinBox {id:claimHours;from:1;to:8760;editable:true}
                            Label {text:qsTr("Floating bee refresh (seconds, all groups)")} SpinBox {id:refreshSeconds;from:2;to:120;editable:true}
                        }
                        Heading {text:qsTr("Shared knowledge")}
                        RowLayout {visible:app.briefAvailable
                            CheckBox {id:briefEnabled;text:qsTr("Send relevant notes with each request, up to")}
                            SpinBox {id:briefCount;from:1;to:8;editable:true}
                            Action {text:qsTr("Apply");enabled:!app.busy;onClicked:app.busy=app.api("brief-settings",{op:"brief-settings",room:app.roomId,update:true,enabled:briefEnabled.checked,limit:briefCount.value})}
                        }
                        Small {visible:!app.briefAvailable;Layout.fillWidth:true;text:qsTr("This group's messages are not in shared knowledge yet.")}
                        Button {visible:!app.briefAvailable;text:qsTr("Connect this group to shared knowledge");enabled:!app.busy;onClicked:app.busy=app.api("enroll",{op:"enroll",room:app.roomId})}
                        Heading {visible:(app.config.names || []).length>0;text:qsTr("Invitations and tests")}
                        Small {visible:(app.config.names || []).length>0;Layout.fillWidth:true;text:qsTr("A chat learns the group's commands from its first request. An invitation explains the conventions in full; a test asks for one reply.")}
                        Repeater {model:app.config.names || []
                            RowLayout {required property string modelData;Layout.fillWidth:true
                                Label {Layout.fillWidth:true;text:modelData;textFormat:Text.PlainText;elide:Text.ElideRight}
                                Action {text:qsTr("Copy invitation");enabled:!app.busy;onClicked:app.command("invite",{value:modelData})}
                                Action {text:qsTr("Test…");enabled:!app.busy;onClicked:{testDialog.chat=modelData;testDialog.open()}}
                            }
                        }
                        Heading {text:qsTr("Remove")}
                        Action {text:qsTr("Delete this group…");onClicked:{deleteName.clear();deleteDialog.open()}}
                    }
                }
                RowLayout {Layout.fillWidth:true
                    Button {
                        text:qsTr("Save");highlighted:true;enabled:!app.busy
                        onClicked:app.command("configure",{value:JSON.stringify({name:"",providers:app.helpers,existing:app.selected,enabled:enabledGroup.checked,maxturns:maxTurns.value,refresh:refreshSeconds.value,limits:{read_delay:readDelay.value,reply_timeout:replyTimeout.value,expiry_hours:expireHours.value,claim_hours:claimHours.value}})})
                    }
                    Action {text:qsTr("Cancel");onClicked:app.back()}
                    Small {Layout.fillWidth:true;horizontalAlignment:Text.AlignRight;text:qsTr("Saving does not send any message.")}
                }
            }
        }
    }
    // The mouse's back and forward buttons work anywhere in the window. Other clicks pass straight through.
    MouseArea {anchors.fill:parent;z:1000;acceptedButtons:Qt.BackButton | Qt.ForwardButton;onClicked:mouse=>{if(mouse.button===Qt.BackButton)app.back();else app.forward()}}

    // ── Built-in Guide (F1) ─────────────────────────────────────────────────
    Guide {id:guide;objectName:"guide";app:app}
    Phone {id:phoneDialog;objectName:"phone";app:app}
    // First start only: a short arrival over the setup form (FirstStart.qml). Not in --smoke runs, so their pictures show the form.
    FirstStart {id:firstStart;objectName:"firstStart";anchors.fill:parent;z:900;base:app.theme.base;accent:app.theme.cyan;ink:app.theme.text;muted:app.theme.muted
        property bool shown:false
        readonly property bool wanted:app.page==="Welcome" && !app.reducedMotion && Qt.application.arguments.indexOf("--smoke")<0
        onWantedChanged:if(wanted && !shown){shown=true;play()}
        // Hand over to the form: its own small bee settles in as this one leaves.
        onFinished:{ownerField.forceActiveFocus();if(!app.reducedMotion)arrival.restart()}
    }

    // ── Jump to anything (Ctrl+K) ───────────────────────────────────────────
    Popup {
        id:switcher;objectName:"switcher";modal:true;focus:true;anchors.centerIn:parent;width:520;padding:12
        readonly property var choices:app.sortedRooms.map(r=>({label:r.name,hint:app.unread(r.id)?qsTr("%1 unread").arg(app.unread(r.id)):qsTr("Project"),room:r.id}))
            .concat(["Home","Chat","Knowledge","Workers","Activity"].map(p=>({label:qsTr(p),hint:qsTr("View"),view:p})))
            .concat([{label:qsTr("New project…"),hint:qsTr("Start"),create:true}])
            // Things to do, not only places to go.
            .concat([{label:qsTr("Open the Guide"),hint:qsTr("Help · F1"),run:()=>guide.open()},
                     {label:qsTr("Search knowledge"),hint:qsTr("Do"),run:()=>{app.showPage("Knowledge");searchBox.forceActiveFocus()}},
                     {label:qsTr("Search this chat"),hint:qsTr("Do"),inGroup:true,run:()=>{app.showPage("Chat");app.chatSearchOpen=true;chatSearch.forceActiveFocus()}},
                     {label:qsTr("Group settings: add or remove assistants"),hint:qsTr("Do"),inGroup:true,run:()=>app.editGroup(false)},
                     {label:qsTr("Mark this group read"),hint:qsTr("Do"),inGroup:true,run:()=>app.command("mark-room",{})},
                     {label:qsTr("App settings"),hint:qsTr("Do"),run:()=>{ccwAddress.text=app.ccw;plainMessages.checked=!app.rich;appSettings.open()}},
                     {label:qsTr("Hive on your phone"),hint:qsTr("Do"),run:()=>phoneDialog.open()}]
                .filter(c=>!!app.roomId || !c.inGroup))
            .filter(c=>c.label.toLowerCase().includes(jump.text.trim().toLowerCase()))
        function pick(choice){
            if(!choice)return
            close()
            if(choice.run)choice.run();else if(choice.room)app.openRoom(choice.room);else if(choice.view)app.showPage(choice.view);else app.editGroup(true)
        }
        onOpened:{jump.clear();jump.forceActiveFocus();jumpList.currentIndex=0}
        ColumnLayout {anchors.fill:parent;spacing:6
            TextField {
                id:jump;Layout.fillWidth:true;placeholderText:qsTr("Jump to a project or view, or do something")
                onTextChanged:jumpList.currentIndex=0
                onAccepted:switcher.pick(switcher.choices[jumpList.currentIndex])
                Keys.onDownPressed:jumpList.currentIndex=Math.min(jumpList.count-1,jumpList.currentIndex+1)
                Keys.onUpPressed:jumpList.currentIndex=Math.max(0,jumpList.currentIndex-1)
            }
            ListView {
                id:jumpList;Layout.fillWidth:true;Layout.preferredHeight:Math.min(360,count*42);clip:true;model:switcher.choices
                delegate:ItemDelegate {
                    id:choiceRow
                    required property var modelData;required property int index
                    width:ListView.view.width;height:42;highlighted:ListView.isCurrentItem
                    contentItem:RowLayout {
                        Label {Layout.fillWidth:true;text:choiceRow.modelData.label;elide:Text.ElideRight;textFormat:Text.PlainText}
                        Small {text:choiceRow.modelData.hint}
                    }
                    onClicked:switcher.pick(modelData)
                }
            }
        }
    }

    // ── Confirmations and short forms stay as dialogs ───────────────────────
    Dialog {id:markAllDialog;title:qsTr("Mark all your messages read?");anchors.centerIn:parent;modal:true;standardButtons:Dialog.Yes|Dialog.No
        Label {text:qsTr("This affects your unread messages in every group, not other chats’ receipts.")}
        onAccepted:app.command("mark-all")
    }
    Dialog {id:retryDialog;property string ticket:"";property string group:"";title:qsTr("Retry this handoff?");anchors.centerIn:parent;width:520;modal:true;standardButtons:Dialog.Yes|Dialog.No
        Label {width:parent.width;wrapMode:Text.Wrap;text:qsTr("The chat may already have received it. Check its work first. This retries using the same delivery ID.")}
        onAccepted:app.command("retry",{value:ticket},group)
    }
    Dialog {id:dismissAllDialog;title:qsTr("Dismiss every expired alert?");anchors.centerIn:parent;width:520;modal:true;standardButtons:Dialog.Yes|Dialog.No
        Label {width:parent.width;wrapMode:Text.Wrap;text:qsTr("These are requests whose reply never arrived and whose alert has expired. Dismissing keeps their history and sends nothing. Newer alerts are left alone.")}
        onAccepted:app.submit("dismiss-expired",{op:"dismiss-expired"})
    }
    Dialog {id:workerDialog;title:(app.workerInfo[workerName.text] || [qsTr("Run worker")])[0];anchors.centerIn:parent;width:620;modal:true;standardButtons:Dialog.Ok|Dialog.Cancel
        ColumnLayout {width:parent.width
            Label {id:workerName;visible:false}
            Small {Layout.fillWidth:true;text:workerName.text==="orange-pi-health"?qsTr("Reads the existing Orange Pi status endpoint."):workerName.text==="video-export-qa"?qsTr("Choose the approved handoff JSON file, or paste its contents. The worker validates it before processing."):qsTr("Enter the exported video’s absolute path, accessible to the configured worker.")}
            TextArea {id:mediaInput;visible:workerName.text!=="orange-pi-health";Layout.fillWidth:true;Layout.preferredHeight:140;wrapMode:TextEdit.Wrap;placeholderText:qsTr("Media path or handoff JSON")}
            Action {visible:workerName.text!=="orange-pi-health";text:qsTr("Choose file…");onClicked:{app.pickerTarget="worker";backend.chooseFiles()}}
            Small {text:qsTr("This starts a real worker job. It does not start an AI chat.")}
        }
        onAccepted:if(app.api("worker-run",{op:"worker-run",room:app.roomId,name:workerName.text,media:mediaInput.text,request:"hive-"+Date.now()+"-"+Math.random()}))app.workerBusy=true
    }
    Dialog {id:noteDialog;title:qsTr("Save shared knowledge");anchors.centerIn:parent;width:650;modal:true;standardButtons:Dialog.Save|Dialog.Cancel
        ColumnLayout {width:parent.width
            TextField {id:noteProject;Layout.fillWidth:true;placeholderText:qsTr("Project")}
            TextArea {id:noteText;Layout.fillWidth:true;Layout.preferredHeight:180;wrapMode:TextEdit.Wrap;placeholderText:qsTr("What matters: a reusable tool, a decision, or a verified result")}
            TextField {id:noteEvidence;Layout.fillWidth:true;placeholderText:qsTr("Evidence: file, message reference or source")}
        }
        onAccepted:app.busy=app.api("note",{op:"note",project:noteProject.text,room:app.roomId,text:noteText.text,evidence:noteEvidence.text})
    }
    Dialog {id:appSettings;title:qsTr("App settings");anchors.centerIn:parent;width:620;modal:true;standardButtons:Dialog.Save|Dialog.Cancel
        ColumnLayout {width:parent.width
            CheckBox {id:plainMessages;text:qsTr("Show messages as plain text, without headings, lists and code formatting")}
            Label {text:qsTr("Optional CCW attachment")}
            Small {Layout.fillWidth:true;text:qsTr("Enter your CCW address to show an Open CCW shortcut. Leave blank to keep it detached. Bee is an optional local extension.")}
            TextField {id:ccwAddress;Layout.fillWidth:true;placeholderText:"http://127.0.0.1:…"}
            Button {objectName:"openPhone";text:qsTr("Hive on your phone…");onClicked:{appSettings.reject();phoneDialog.open()}}
            Small {text:qsTr("Hive runs locally. Closing this window does not stop its services.")}
        }
        onAccepted:{
            app.rich=!plainMessages.checked;backend.setPreference("plainMessages",plainMessages.checked?"1":"")
            let value=ccwAddress.text.trim()
            if(value && !/^https?:\/\//.test(value)){app.say(qsTr("Use an http or https address for CCW"),true);return}
            app.ccw=value;backend.setPreference("ccw",value)
        }
    }
    Dialog {id:hookDialog;title:qsTr("Connect this Grok chat’s webhook");anchors.centerIn:parent;width:650;modal:true;standardButtons:Dialog.Save|Dialog.Cancel
        ColumnLayout {width:parent.width
            Small {Layout.fillWidth:true;text:qsTr("Use the URL and key from this chat’s own routine. They stay on this PC and never go into a board message.")}
            TextField {id:hookUrl;Layout.fillWidth:true;placeholderText:qsTr("Webhook URL")}
            TextField {id:hookKey;Layout.fillWidth:true;placeholderText:qsTr("Webhook key");echoMode:TextInput.Password}
        }
        onAccepted:{app.busy=app.api("hook",{op:"hook",route:app.hookRoute,url:hookUrl.text.trim(),key:hookKey.text.trim()});hookKey.clear()}
        onRejected:hookKey.clear()
    }
    Dialog {
        id:assistantsDialog;objectName:"assistantsDialog";title:qsTr("AI assistants on this computer");anchors.centerIn:parent;width:Math.min(640,app.width-40);modal:true;standardButtons:Dialog.Close
        ColumnLayout {width:parent.width
            Small {Layout.fillWidth:true;color:app.theme.text;text:qsTr("Hive does not contain an AI. It works with the assistants below; a project needs at least one.")}
            AssistantList {Layout.fillWidth:true}
        }
    }
    Dialog {
        id:connectDialog;objectName:"connectDialog";property var chat:({});title:qsTr("Connect %1 to Hive?").arg(chat.chat || "");anchors.centerIn:parent;width:600;modal:true;standardButtons:Dialog.Yes|Dialog.No
        ColumnLayout {width:parent.width
            Label {
                Layout.fillWidth:true;wrapMode:Text.Wrap;textFormat:Text.PlainText
                text:qsTr("Hive will add its connector to that assistant's own settings. This is what changes:")
            }
            Small {Layout.fillWidth:true;color:app.theme.text;text:"•  "+qsTr("Who gets Hive's tools: %1.").arg(connectDialog.chat.reach || "")}
            Small {Layout.fillWidth:true;color:app.theme.text;text:"•  "+qsTr("They can read and write in this project as \"%1\", and get the group's rules when they start.").arg(connectDialog.chat.chat || "")}
            Small {Layout.fillWidth:true;color:app.theme.text;text:"•  "+qsTr("It takes effect the next time that chat is started. You can disconnect here at any time.")}
        }
        onAccepted:app.submit("connect",{op:"connect",room:app.roomId,person:chat.person})
    }
    Dialog {id:testDialog;property string chat:"";title:qsTr("Send a connection test?");anchors.centerIn:parent;width:540;modal:true;standardButtons:Dialog.Yes|Dialog.No
        Label {width:parent.width;wrapMode:Text.Wrap;text:qsTr("This wakes %1 and uses its account. A queued request is not proof of a reply. Check the reply in Chat or any failure in Activity.").arg(testDialog.chat)}
        onAccepted:app.command("post",{to_chat:chat,value:qsTr("Hive connection test only. Reply once with your chat name and whether this reached the original conversation, a relay, or a separate run. Do not start other work."),request:"hive-test-"+Date.now()})
    }
    Dialog {id:deleteDialog;title:qsTr("Delete project group?");anchors.centerIn:parent;width:560;modal:true;standardButtons:Dialog.Yes|Dialog.No
        ColumnLayout {width:parent.width
            Label {Layout.fillWidth:true;wrapMode:Text.Wrap;text:qsTr("This deletes the group’s messages, files and pending wakes. Indexed knowledge and backups are retained. Type %1 to confirm.").arg(app.roomName)}
            TextField {id:deleteName;Layout.fillWidth:true}
        }
        onAccepted:if(deleteName.text===app.roomName)app.command("delete",{value:app.roomName});else app.say(qsTr("Group name did not match; nothing deleted"),true)
    }

    Shortcut {sequence:"Ctrl+Shift+M";enabled:app.canDictate && app.page==="Chat" && !!app.roomId && app.found===null && !app.overlayOpen;onActivated:app.toggleDictation()}
    Shortcut {sequences:["Ctrl+Return","Ctrl+Enter"];enabled:app.page==="Chat" && app.found===null && !app.overlayOpen;onActivated:app.postWithWake(true)}
    Shortcut {sequences:["Ctrl+Shift+Return","Ctrl+Shift+Enter"];enabled:app.page==="Chat" && app.found===null && !app.overlayOpen;onActivated:app.postWithWake(false)}
    Shortcut {sequence:"Ctrl+0";onActivated:app.showPage("Home")}
    Shortcut {sequence:"Ctrl+1";onActivated:app.showPage("Chat")}
    Shortcut {sequence:"Ctrl+2";onActivated:app.showPage("Knowledge")}
    Shortcut {sequence:"Ctrl+3";onActivated:app.showPage("Workers")}
    Shortcut {sequence:"Ctrl+4";onActivated:app.showPage("Activity")}
    Shortcut {sequence:"Ctrl+K";enabled:app.started;onActivated:switcher.open()}
    Shortcut {sequence:"Ctrl+N";enabled:!app.busy;onActivated:app.editGroup(true)}
    Shortcut {sequence:"Ctrl+F";onActivated:{if(app.page==="Chat"){app.chatSearchOpen=true;chatSearch.forceActiveFocus()}else{app.showPage("Knowledge");searchBox.forceActiveFocus()}}}
    Shortcut {sequence:"Ctrl+Shift+F";onActivated:{app.showPage("Knowledge");searchBox.forceActiveFocus()}}
    Shortcut {sequences:["Alt+Left"];onActivated:app.back()}
    Shortcut {sequences:["Alt+Right"];onActivated:app.forward()}
    Shortcut {sequence:"Escape";enabled:!app.overlayOpen && (app.trail.length>0 || app.subPage || app.chatSearchOpen);onActivated:{if(app.chatSearchOpen && app.page==="Chat")app.closeChatSearch();else app.back()}}
    Shortcut {sequence:"F1";onActivated:guide.visible?guide.close():guide.open()}
    Shortcut {sequence:"Ctrl+Q";onActivated:app.close()}
}
