# The /mcp page, redesigned to impress (label: wayfinder:prototype)

## Question

AK (2026-11-26): the /mcp page public (no sign-in) and a "wow" design beyond qaf.ai/mcp, designed by a UX/UI agent
and checked by the user-journey agent. Keep the facts of the page that "The page hadathana.app/mcp" built; redesign
the experience (hero, animated demo, use cases, connect in a minute). Static for Vercel Hobby.

## Resolution (2026-11-26) — CLOSED

Designed and built by a UX/UI agent with the user-journey agent's findings folded in; on dev (frontend 1af0e02,
merged 964186e, deployed to dev.hadathana.app). Result-first hero, the real chain of hadith 1 flowing into the
assistant (CSS only), an animated demo of two real tool conversations (verbatim tool output, labelled an example),
claude.ai path and phone note in the hero, «جرّب:» first questions, use cases, evidence per claim, a real get_hadith
response, FAQ; JSON-LD SoftwareApplication + FAQPage. Public, static. Screenshots: scratchpad/mcp-page-shots/v5-*.
Follow-up: the sample JSON's page_url is a dev link until prod answers; app/layout.tsx Noto_Sans lacks `subsets`
(breaks a webpack build; Turbopack/Vercel unaffected).
