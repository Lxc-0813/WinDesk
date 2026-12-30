#!/bin/sh
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
cd "$ROOT"
mkdir -p .build
d=$(mktemp -d "$PWD/.build/client.XXXXXXXX")
worker=""
cleanup() {
    if [ -n "$worker" ]; then
        kill "$worker" 2>/dev/null || true
        wait "$worker" || true
    fi
    rm -rf "$d"
}
trap cleanup EXIT
app="$d/Test.app/Contents"
mkdir -p "$app/MacOS" "$app/Resources"
cp backend/desk.py backend/workbench.py backend/project_io.py backend/macenv.py backend/common.py backend/hosts.py backend/files_git.py backend/governance.py backend/ecosystem.py backend/automation.py backend/memory.py backend/agents.py backend/orchestrator.py backend/companion.py "$app/Resources/"
if [ ! -x /Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex ]; then
cat > "$d/mock-codex" <<'MOCKCODEX'
#!/usr/bin/python3
import json, sys

endpoint = "http://127.0.0.1:1/v1"
model = "windesk-offline"
args = sys.argv[1:]
for i, arg in enumerate(args):
    if arg == "-c" and i + 1 < len(args):
        kv = args[i + 1]
        if kv.startswith("model_providers.windesk_cc.base_url="):
            endpoint = json.loads(kv.split("=", 1)[1])
        elif kv.startswith("model="):
            model = json.loads(kv.split("=", 1)[1])

for line in sys.stdin:
    try:
        q = json.loads(line)
    except ValueError:
        continue
    if "id" not in q:
        continue
    m = q.get("method", "")
    if m == "initialize":
        res = {"serverInfo": {"name": "mock-codex"}}
    elif m == "account/read":
        res = {"account": None, "requiresOpenaiAuth": False}
    elif m == "config/read":
        res = {
            "config": {
                "model_provider": "windesk_cc",
                "model": model,
                "cli_auth_credentials_store": "ephemeral",
                "model_providers": {
                    "windesk_cc": {
                        "base_url": endpoint,
                        "requires_openai_auth": False,
                    }
                },
            }
        }
    else:
        res = {}
    print(json.dumps({"id": q["id"], "result": res}), flush=True)
MOCKCODEX
chmod +x "$d/mock-codex"
/usr/bin/python3 -c '
from pathlib import Path
import sys
p = Path(sys.argv[1])
mock = sys.argv[2]
txt = p.read_text()
old = "CLI = Path(\x27/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex\x27)"
assert old in txt, "CLI line not found"
p.write_text(txt.replace(old, f"CLI = Path({mock!r})", 1))
' "$app/Resources/macenv.py" "$d/mock-codex"
fi
cp host.example.json "$app/Resources/host.json"
cp tests/mock.py "$app/Resources/mock.py"
echo 'exec /usr/bin/python3 -I "${0:h}/mock.py"' > "$app/Resources/ssh.zsh"
mkdir "$d/worker"
cp backend/desk.py backend/common.py backend/resident.py backend/governance.py backend/desktop_ipc.py backend/desktop_win32.py backend/desktop_browser.py backend/desktop_service.py backend/desktop_agent.py scripts/windows/desktop-relay.ps1 tests/mock.py "$d/worker/"
cp host.example.json "$d/worker/host.json"
cp "$app/Resources/ssh.zsh" "$d/worker/"
cat > "$app/Resources/ssh.zsh" <<'RELAY'
if [[ "$1" == resident ]]; then
  exec /usr/bin/python3 -I "$HOME/worker/resident.py" relay
fi
exec /usr/bin/python3 -I "${0:h}/mock.py"
RELAY
HOME="$d" /usr/bin/python3 -I "$d/worker/resident.py" serve &
worker=$!
cat > "$d/Test.swift" <<'SWIFT'
import SwiftUI
import AppKit
@main struct Integration {
    @MainActor static func main(){
        print("Test",home,Bundle.main.resourceURL!)
        precondition(home.path.contains("client."))
        let s=Desk();s.resident=false
        func waitFor(_ label:String,_ fn:()->Bool){
            let d=Date().addingTimeInterval(13)
            while Date()<d{
                RunLoop.current.run(until:Date().addingTimeInterval(0.06));s.refresh()
                if fn(){print(label,"ok");return}
            }
            print(label,s.notice,s.latest?.stage ?? "",s.turns.flatMap{$0.events.map{$0.text}})
            exit(1)
        }
        let list=SuggestedReplies("如果是，使用什么系统？\n- 是，macOS\n- 是，Windows\n- 是，Linux\n- 不确定或不认识这台设备")!
        precondition(list.labels.count==4)
        precondition(SuggestedReplies("已完成\n- 文件一\n- 文件二")==nil)
        precondition(SuggestedReplies("哪个？\n• 选项 A\n• 选项 B")?.labels.count==2)
        precondition(SuggestedReplies("系统？\n1. macOS\n2. Windows")?.labels.count==2)
        s.ping()
        waitFor("init"){s.online}
        s.draft="测试中文";s.send()
        waitFor("stream"){s.busy && s.turns.first?.events.contains(where:{$0.text=="你好"})==true}
        waitFor("done"){s.latest?.status=="returned" && s.turns.last?.events.last?.text=="答复1"}
        let tid=s.selected
        s.draft="第二次";s.writable=true;s.send()
        waitFor("resume"){s.selected==tid && s.turns.count==2 && s.turns.last?.events.last?.text=="答复2"}
        s.newChat();precondition(!s.writable && s.turns.isEmpty)
        s.choose(initial,tid);precondition(s.turns.count==2)
        s.draft="slow";s.send()
        waitFor("running"){s.busy && s.turns.count==3 && s.latest?.turn_id != nil}
        let turn=s.latest!.turn_id
        s.useChoice(list.labels[1],among:list.labels)
        s.useChoice(list.labels[0],among:list.labels)
        precondition(s.draft=="是，macOS" && s.canSteer && s.canSend)
        s.send()
        waitFor("steer ack"){!s.sending && s.draft.isEmpty && s.turns.last!.events.contains(where:{$0.text=="已补充 是，macOS"})}
        precondition(s.turns.count==3 && s.latest?.turn_id==turn && s.selected==tid)
        s.draft="reject";s.send()
        waitFor("rejected input retained"){!s.sending && s.notice.contains("任务已结束") && s.draft=="reject"}
        s.stop()
        waitFor("stop"){s.latest?.status=="interrupted"}
        precondition(!s.turns.flatMap{$0.events}.contains(where:{$0.text.contains("PRIVATE_SAMPLE")}))
        s.draft="ask";s.send()
        waitFor("waiting for answers"){s.prompt?.fields.count==2}
        let prompt=s.prompt!
        precondition(!s.canSteer)
        s.live(prompt,answers:["os":"invalid","extra":"中文回答"])
        waitFor("invalid option"){!s.sending && s.notice.contains("选项") && s.prompt != nil}
        s.live(prompt,answers:["os":"macOS","extra":"中文回答"])
        waitFor("answers accepted"){!s.sending && s.prompt==nil && s.latest?.status=="returned" && s.turns.last?.events.last?.text=="已收到回答"}
        precondition(s.turns.count==4)
        let marker = "::browser-complete{title=\"Encountered browser startup failure\"}"
        func event(_ value:String, _ kind:String="message", _ state:String="done")->Event? {
            Event(id:1,kind:kind,label:"Windows",text:value,state:state).presented
        }
        precondition(event(marker)?.kind=="browserError")
        precondition(event("::browser-com","message","running")==nil)
        precondition(event(marker,"command")?.text==marker && event(marker,"prompt")?.text==marker)
        let code="~~~\n"+marker+"\n~~~"
        precondition(event(code)?.text==code)
        precondition(event("前\n"+marker+"\n后")?.text=="前\nWindows 浏览器启动失败，未能打开网页。\n后")
        s.draft="drop-outage";s.send()
        waitFor("lost SSH"){s.lostJob != nil}
        s.draft="保留草稿"
        let job=s.latest!.job_id
        waitFor("offline"){s.tick();return !s.recovering && s.recoveryText.contains("自动重连")}
        precondition(!s.canSend && s.draft=="保留草稿")
        waitFor("recover after retry"){s.tick();return s.latest?.status=="returned" && !s.recovering}
        precondition(s.selected==tid && s.latest?.job_id==job && s.draft=="保留草稿")
        precondition(s.turns.count==5 && s.turns.last?.events.last?.text=="接回测试")
        precondition(s.turns.last?.events.contains(where:{$0.kind=="browserError"})==true)
        s.send()
        waitFor("no replay, same thread"){s.selected==tid && s.turns.count==6 && s.turns.last?.events.last?.text=="答复6"}
        s.draft="drop-interrupt";s.send()
        waitFor("lost before restart"){s.lostJob != nil}
        let after=Desk();after.resident=false
        after.openWindow()
        waitFor("restore on reopen"){after.tick();return after.latest?.status=="interrupted" && !after.recovering}
        precondition(after.turns.count==7 && after.selected==tid)
        after.draft="drop-mismatch";after.send()
        waitFor("mismatched turn"){after.tick();return after.canConfirm && !after.recovering}
        after.draft="继续原对话"
        precondition(!after.canSend && after.lostJob != nil)
        after.acceptUnverified()
        precondition(after.canSend && after.selected==tid && !after.busy && !after.sending)
        let localURL=home.appendingPathComponent("项目 Mac")
        try! FileManager.default.createDirectory(at:localURL,withIntermediateDirectories:true)
        s.addMac(localURL)
        waitFor("Mac isolation"){s.project.isMac && !s.checkingMac}
        precondition(!s.writable && s.turns.isEmpty && s.project.id != initial.id)
        let project=s.project
        s.draft="Mac 草稿"
        s.choose(initial,tid)
        precondition(!s.project.isMac && s.draft != "Mac 草稿")
        s.choose(project)
        precondition(s.draft=="Mac 草稿" && s.turns.isEmpty)
        let online=Desk();online.resident=true
        online.choose(initial)
        online.draft="常驻测试"
        online.send()
        waitFor("resident accepted"){online.latest?.instance != nil && !online.sending}
        let residentJob=online.latest!.job_id
        Thread.sleep(forTimeInterval:3)
        let reopened=Desk()
        reopened.openWindow()
        waitFor("resident restore after reopen"){
            reopened.tick()
            return reopened.latest?.job_id==residentJob && reopened.latest?.status=="returned"
        }
        precondition(reopened.turns.last?.events.contains(where:{$0.text=="答复1"})==true)
        print("PASS")
    }
}
SWIFT
swiftc -DTESTING -swift-version 5 -parse-as-library -module-cache-path "$PWD/.build/module-cache" macos/Core.swift "$d/Test.swift" -o "$app/MacOS/Test"
HOME="$d" "$app/MacOS/Test"
