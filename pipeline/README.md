# pipeline: Shamela pages to hadith records

Run from this folder. Turns the pages of a hadith book on shamela.ws into records with numbers, text and narrator ids.
Terms are in `GLOSSARY.md`; the design and decisions are in `docs/`.
`data/` (bronze, silver, gold) stays out of git: the pulled pages are not published without
the Shamela project's agreement. Python 3.9 standard library only; the MCP server's CI does not
run these tests.

```bash
python3 fetch.py 711 --pages-file tests/gold/pages-711.txt --narrators   # a sample
caffeinate -i python3 fetch.py 711 --pages 1-9037 --narrators --limit 20000   # the whole book
python3 parse.py 711
python3 build.py 711 --review data/gold/shamela_v2/711/review.md
python3 check.py 711
python3 -m unittest discover -s tests
```

A run sends at most 1500 requests unless `--limit` raises it; raising it for a whole book is the
owner's choice. Book 711's pages alone take about 10 hours (3.9 s each, measured on 2026-11-26),
and its narrators come after. `fetch.py` can be run again: saved files are not asked for twice. It stops when the site refuses
and waits a day before trying again (`data/bronze/blocked.json`). The pages and narrator data
belong to their holders: ask the Shamela project before publishing them.
