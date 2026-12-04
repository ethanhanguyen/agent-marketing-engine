Output admin-gate.gif
Set FontSize 14
Set Width 1400
Set Height 660
Set Shell zsh
Set Theme "TokyoNight"
Set TypingSpeed 0.03
Set CursorBlink false
Set Margin 20
Set Padding 10

Type "PS1='$ '; unset VIRTUAL_ENV; clear"
Enter
Sleep 500ms

Type "uv run foundation serve-admin &"
Enter
Sleep 5s
Ctrl+l
Sleep 300ms

Type "echo 'GATE-2: publish LinkedIn post for Acme?' | uv run python -c 'import sys; from foundation.events import get_recorder; print(get_recorder().request_approval(None, sys.stdin.read().strip()))' 2>/dev/null | tail -1 | tee /tmp/appr.txt"
Enter
Sleep 5s
Type "export APPROVAL_ID=$(tail -1 /tmp/appr.txt)"
Enter
Sleep 800ms
Type "curl -s 'localhost:8600/api/approvals?status=pending' | python3 -m json.tool"
Enter
Sleep 3s
Ctrl+l
Sleep 300ms

Type "curl -s -X POST localhost:8600/api/approvals/$APPROVAL_ID/decide -H 'Content-Type: application/json' -d @/tmp/decision.json | python3 -m json.tool"
Enter
Sleep 3s
Type "curl -s 'localhost:8600/api/approvals?status=approved' | python3 -m json.tool"
Enter
Sleep 3s
Sleep 1s
