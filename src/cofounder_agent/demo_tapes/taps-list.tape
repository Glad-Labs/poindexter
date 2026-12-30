# title: External data taps
# category: integrations
# font_size: 22
# description: External data taps with their schedules and ingested record counts. Use for beats about data ingestion, integrations, or scheduled collection.

Type "poindexter taps list"
Sleep 400ms
Enter
Wait@45s /^\$ *$/
ScrollUp 60
Wait+Screen@5s /HANDLER/
Sleep 2500ms
