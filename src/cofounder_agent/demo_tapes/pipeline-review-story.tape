# title: Published posts and the gates behind them
# category: process
# font_size: 26
# description: Two commands telling one story — posts that passed review with
#   the quality score each one got, then the QA reviewer chain that scored
#   them. Use for beats about quality gates, automated review, or what happens
#   between "written" and "published".
#
# It opened on the drafts waiting for sign-off until 2026-12-30. When nothing
# is waiting the CLI prints "(no tasks)", which is not footage and fails the
# bake. Published posts are always there.
#
# Deliberately ID-free. Drilling into one task (`pipeline qa <id>`) is the
# richer shot, but a hardcoded id rots the moment that task is archived and the
# clip would then bake into a "not found" error. Anything referencing a
# specific row belongs in a tape only once the id can be resolved at bake time.
#
# `pipeline list-paused` was the original opener and is NOT used: it renders
# "(no paused pipelines)" on a healthy install, and an empty state is not
# footage.

Type "poindexter tasks list --status published --limit 5"
Sleep 400ms
Enter
Wait+Screen@45s /Tasks:/
Sleep 5s

Type "clear"
Enter
Type "poindexter qa-gates list"
Sleep 400ms
Enter
Wait@45s /^\$ *$/
ScrollUp 60
Wait+Screen@5s /REVIEWER/
Sleep 5s
