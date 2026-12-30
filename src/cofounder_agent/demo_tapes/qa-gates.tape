# title: The QA gate chain with pass rates
# category: qa
# font_size: 26
# description: The ordered QA reviewer chain with run and rejection counts per gate. Use for beats about quality control, anti-hallucination, or automated review.

Type "poindexter qa-gates list"
Sleep 400ms
Enter
Wait@45s /^\$ *$/
ScrollUp 60
Wait+Screen@5s /REVIEWER/
Sleep 2500ms
