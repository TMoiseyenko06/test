# Etsy Niche Automation

Find under-served **digital-product** niches on Etsy, use an LLM to figure out
the *specific product gap*, generate the missing product (design + copy + files),
and create a **draft** Etsy listing — as automated as you want it to be.

> **Status: working foundation.** The full pipeline runs today in `--dry-run`
> mode with zero API keys and zero cost. Plugging in real keys turns on real
> research, real image generation, and real Etsy drafts. Read
> [Reality check](#reality-check--please-read) before you rely on it commercially.

---

## The idea in one picture

```
 SEED KEYWORDS                RESEARCH                       GENERATE            LIST
 "digital planner"   ┌──────────────────────────┐   ┌────────────────────┐  ┌─────────────┐
 "printable art"  →  │ 1. LLM expands to niches  │ → │ LLM writes a       │→ │ Etsy DRAFT  │
 "resume template"   │ 2. Google Trends = demand │   │  product brief     │  │ listing     │
        ...          │ 3. Etsy API   = competition│   │ Image model draws  │  │ (you review │
                     │ 4. score = demand ↑,      │   │  the design        │  │  & publish) │
                     │    competition ↓, $ ↑      │   │ Bundle → ZIP + PDF │  │             │
                     │ 5. LLM names the GAP       │   └────────────────────┘  └─────────────┘
                     └──────────────────────────┘
```

A good opportunity = **people want it (demand) but the current listings are thin
or generic (a gap)**, and there's enough price to be worth making.

---

## Quick start (no keys, no cost)

```bash
python -m pip install -e .            # or: pip install -r requirements.txt
python -m etsy_automation run --dry-run
```

This runs the entire pipeline against **mock** providers: it invents niches,
fabricates demand/competition numbers deterministically, "generates" a
placeholder design, bundles a real ZIP + printing-instructions PDF on disk
(under `data/products/…`), and prints what the Etsy draft *would* be. Nothing
leaves your machine. It's the fastest way to understand the shape of the thing.

Then check what you have configured:

```bash
python -m etsy_automation status
```

---

## Commands

| Command | What it does |
|---|---|
| `status` | Show which credentials are set and what each stage needs. |
| `research [--dry-run] [--top N]` | Find & rank niche opportunities; saves JSON to `data/`. |
| `generate [--dry-run] [--from FILE]` | Build products for opportunities (design + files). |
| `list [--dry-run] [--from FILE]` | Generate **and** create Etsy draft listings. |
| `run [--dry-run] [--top N]` | The whole pipeline end to end. |

`--from data/research-*.json` lets you research once and re-generate without
re-spending on the LLM.

---

## Going live: the three keys

You can adopt these one at a time. Each unlocks more of the pipeline.

### 1. OpenRouter (research + design) — start here
Powers the LLM reasoning **and** the image generation from a single key.

1. Get a key: <https://openrouter.ai/keys>
2. `cp .env.example .env` and set `OPENROUTER_API_KEY=...`
3. Pick models in `.env` (`OPENROUTER_LLM_MODEL`, `OPENROUTER_IMAGE_MODEL`).
   The default image model is an image-capable one (e.g. Gemini "Nano Banana").

Now `research` and `generate` use real data and real designs. Still $0 to Etsy.

### 2. Etsy app key (real competition data)
Just the app **keystring** (`x-api-key`) — no seller approval needed — lets the
research stage pull **real** active-listing counts / prices / favorites.

1. Create an app: <https://www.etsy.com/developers/your-apps>
2. Set `ETSY_API_KEY=...` (the keystring) in `.env`.

### 3. Etsy OAuth (create draft listings)
To *write* listings you need OAuth tokens and Etsy's approval of your app's
write access (this can take **several days** — plan for it).

1. Add `http://localhost:3003/callback` as a callback URL in your app settings.
2. Set `ETSY_API_KEY` and `ETSY_API_SECRET` in `.env`.
3. Run the one-time bootstrap:
   ```bash
   python scripts/etsy_oauth_setup.py
   ```
   It opens a browser, you authorize, and it prints
   `ETSY_ACCESS_TOKEN` / `ETSY_REFRESH_TOKEN` / `ETSY_SHOP_ID` to paste into `.env`.
4. `ETSY_PUBLISH_MODE` stays `draft` (recommended). Set it to `publish` only
   when you're confident and understand the risk below.

Check progress any time with `python -m etsy_automation status`.

---

## How the pieces fit

```
src/etsy_automation/
├── config.py            # merges .env secrets + config.yaml knobs
├── cli.py / __main__.py # the `python -m etsy_automation ...` entry point
├── pipeline.py          # orchestrates research → generate → list
├── llm/
│   └── openrouter.py    # one client for chat (JSON) + image generation
├── research/
│   ├── gap_analysis.py  # LLM: expand seeds → niches, and name the GAP
│   ├── demand.py        # Google Trends demand proxy (pytrends)
│   ├── etsy_market.py   # Etsy API competition (listing counts, price, favs)
│   ├── scoring.py       # composite 0-1 opportunity score
│   └── pipeline.py      # ties research together (+ mock/dry-run path)
├── products/
│   ├── models.py        # ProductSpec  ← built from an Opportunity's gap
│   └── wall_art.py      # image gen → multi-size PNGs → ZIP + instructions PDF
└── etsy/
    ├── client.py        # authed Etsy v3 client w/ token auto-refresh
    └── listings.py      # createDraftListing + upload image + upload file
```

**Everything is swappable by design:**
- *Demand source* — `research/demand.py`. Swap Google Trends for a paid tool
  (eRank/EverBee) by implementing the same `demand_for(keywords) -> {kw: score}`.
- *Product type* — `products/`. `wall_art.py` is the first generator; add
  `pdf_printable.py`, `canva.py`, etc. and point `products.type` at it in config.
- *Image backend* — currently OpenRouter. A different engine (e.g. Higgsfield
  for photoreal mockups/video) drops in behind the same `generate_image()` call.

Tunable knobs (seed keywords, scoring weights, sizes, price guardrails) live in
`config.example.yaml` → copy to `config.yaml`.

---

## Reality check — please read

This is a real business-automation tool, so here are the real constraints:

1. **Etsy has no "search volume" API.** Demand is *approximated* from Google
   Trends (Google searches, not Etsy searches). Treat scores as a *relative
   ranking* of candidates, not a market-size guarantee. Validate top picks
   manually before investing.
2. **Etsy write access needs approval** and can take days. Build/test the rest
   while you wait.
3. **Etsy policy on AI-generated & bulk listings is strict and evolving.**
   Mass auto-publishing AI products is the single fastest way to get a shop
   suspended. That's why this ships **draft-first** — a human gate is a feature,
   not a limitation. Keep it that way until you know your niche and quality bar.
4. **Scraping Etsy** (to get richer demand data) violates Etsy's Terms of
   Service. This project deliberately uses only the official API. Don't bolt on
   a scraper without understanding the account-ban risk.
5. **Costs are per-call.** Every niche analyzed and every image generated costs
   OpenRouter credits. Use `--top` to bound runs and `--dry-run` to rehearse.

Use this to *accelerate a real shop you run*, not to spam the marketplace.

---

## Roadmap

- [x] Research: LLM niche expansion + Trends/Etsy signals + scoring + gap analysis
- [x] Generate: wall-art generator (design → multi-size bundle + PDF)
- [x] List: Etsy draft creation with image + digital-file upload
- [ ] More generators: PDF planners, SVG, Canva templates
- [ ] Lifestyle mockups (art-in-a-room) for better listing images
- [ ] Alternate demand sources (eRank/EverBee) behind the same interface
- [ ] Result cache + cost tracking
- [ ] A/B listing copy and automatic tag optimization

---

## Configuration reference

- Secrets → `.env` (copy from `.env.example`). Never committed.
- Behaviour → `config.yaml` (copy from `config.example.yaml`).
- Outputs → `data/` (git-ignored): saved research JSON + generated products.
