# title: System health score
# category: ops
# description: A 0-100 health score followed by grouped probe results, worst first. Use for beats about self-healing, monitoring, or knowing when something is broken.

Type "poindexter doctor"
Sleep 400ms
Enter
Wait@45s /^\$ *$/
ScrollUp 60
Wait+Screen@5s /Health score/
Sleep 2500ms
