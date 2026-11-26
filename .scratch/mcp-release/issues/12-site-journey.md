# Hadathana's overall user journey (label: wayfinder:grilling)

## Question

AK (2026-11-26): improve the whole journey (first visit, search, hadith, narrator, chatbot, sign-up and credits,
return visit) and how a visitor discovers /mcp. Which frictions, ranked by impact, are fixed in this release?

## Resolution (2026-11-26, orchestrator after the user-journey agent's walk) — CLOSED

Fixed in this release (branch journey-fixes, ds-flash): /mcp discovery (header «حدثنا في مساعدك», a home card,
links on the hadith page), the chat bubble covering content on phones, home's search before the graph on phones,
signed-out chat suggestions lead to sign-in with the question kept, the avatar that still read «الراوي», register
copy/title, result numbers in Arabic-Indic digits, the share button hydration error, the مُبلِّغ card hidden when
accounts are closed. Moved to fog: meaning search on the site and «روايات أخرى لهذا الحديث» (wait on the embeddings
decision). Not checked: return visit and the credit limit signed in.
