# title: Declarative data retention policies
# category: data
# font_size: 22
# description: Table of retention policies with TTLs, run counts, and rows deleted. Use for beats about data hygiene, automated cleanup, or declarative configuration.

Type "poindexter retention list"
Sleep 400ms
Enter
Wait@45s /^\$ *$/
ScrollUp 60
Wait+Screen@5s /HANDLER/
Sleep 2500ms
