# financetoday

Annual reports, read against last year and the industry.

Search any company that files annual figures with the SEC and see:

- **Overview:** what changed from last year, and every ratio against its industry
- **Company:** what it does, stores or branches, countries, employees, and sales by region and product, plus a short guide to its industry
- **Stock and P/E:** price against the S&P 500, P/E over five years, reaction to results, valuation against the industry
- **5 years:** this year compared with the previous five
- **Management:** why the numbers moved in management's words, leadership changes, key announcements
- **Wording changes:** what is new, removed or reworded in Risk Factors and MD&A
- **Future outlook:** the company's guidance and forward-looking statements, plus a what-if panel

![Start page](docs/home.png)
![Overview, demo mode](docs/screenshot.png)
![5 years, demo mode](docs/years.png)

*Demo mode: lululemon's figures are real, the peer companies are invented.*

## Run it

Needs [Python](https://www.python.org/downloads/) 3.10 or newer.

- **Windows:** double-click `start.bat`
- **Mac or Linux:** run `python3 start.py` in this folder

The first run installs what the app needs and asks for your name and email, because the SEC asks every tool to identify itself. They are saved in `.10k-lens/settings.env` in your user folder, outside the project, so they are never uploaded and new versions keep them. The page then opens in your browser. Close the window to stop the app.

**Demo mode, no connection needed:** `python start.py demo`. Only LULU is included.

**Data check:** `python -m app.check` tries a sample of companies across industries and lists missing line items. `python -m app.check KO PEP` checks only those.

**Stock prices:** SEC filings have no prices. The app asks for a free [Tiingo](https://www.tiingo.com/) token the first time and saves it in the same settings file. The free plan is for personal use, so don't publish a public site that shows its prices without a suitable licence. It allows 50 requests an hour, and each new company uses up to 10.

**Optional AI summaries:** the app works without AI. To add short written summaries, get a key from the [Claude Console](https://platform.claude.com) and add this line to `.10k-lens/settings.env` in your user folder. Each summary costs a small amount on your own account.

```
ANTHROPIC_API_KEY=your-key
```

**Tests:** `python -m pytest`

## Reading the text

The app also compares Risk Factors and MD&A with last year's 10-K. It matches each paragraph with its closest one from LY, even if it moved, then labels it new, removed, reworded, or changed only in its figures. Each passage links to its place in the filing. This part uses no AI.

Section finding was tested on 20 large companies' real 10-Ks from the edgartools test files. It found Risk Factors in all 20 and MD&A in 19. IBM keeps its MD&A in a separate exhibit.

## Industry baskets

Over 7,200 companies are sorted into 78 baskets. When you open a company, the app starts with the 12 most similar ones: same basket, closest business description, similar size. You can add or remove companies, or switch to another basket.

Baskets use the SEC's permanent company number, not the ticker. Victoria's Secret and Shoe Carnival both changed tickers in June 2026, which would have broken a list of tickers.

## Design decisions

- **Half a number is worse than none.** Abercrombie reports selling costs and G&A separately. G&A alone would have shown SG&A at a fraction of its real level, so the app uses the two together or leaves the ratio blank.
- **Code does the math, not AI.** Every ratio is a plain function in `app/ratios.py`, and each row shows its formula and inputs. In live mode, inputs taken from a filing link back to it.
- **The fiscal year label comes from the right filing.** The SEC's `fy` field describes the filing, not the number next to it. One 10-K holds three years of revenue, all marked with the same `fy`. Reading it literally puts figures in the wrong year.
- **Latest figure wins, revisions are shown.** If a company revises a past number by more than 0.5%, the page says so.
- **Extra weeks are flagged.** Many retailers have a 53-week year every five or six years, which distorts growth. Inventory days use the real number of days.
- **Medians, not averages.** One loss-making peer can wreck an average. The company is excluded from its own benchmark, and fewer than five peers gives no ranking.
- **Peers are matched on fiscal year end**, within about six months.
- **Banks get their own ratios**, such as the efficiency ratio and loans to deposits. Gross margin and inventory days mean nothing for a bank.
- **Foreign companies stay in their own currency.** TSMC's filing has three years in Taiwan dollars and one in US dollars, so picking US dollars would lose the trend.
- **Sales splits must add up.** Filings mix levels, such as Americas and United States, so adding every region counts some sales twice. The app looks for the set of regions that adds up to total sales, and shows nothing if there isn't one.
- **P/E uses the last four quarters.** lululemon earned $13.26 a share in its last annual report but $12.15 over the four quarters to August 2026. The annual figure would make the stock look cheaper than it was.
- **No hindsight in the P/E history.** Each day uses only the earnings filed by that day, and old per-share figures are adjusted for later stock splits.
- **Doubtful figures are left out.** If earnings per share times shares doesn't match net income, as with Berkshire Hathaway's share classes, the P/E is blank instead of wrong. Foreign companies are left out because one US share can stand for several home shares.
- **Quotes before summaries.** The text tabs show the company's own sentences with links. The optional AI summary must back each point with an exact quote, and the app drops any point whose quote isn't in the filing.
- **The what-if panel is not a forecast.** It applies the user's assumptions, or the company's own best and worst years, to this year's figures.
- **Operating income is calculated only when a company never reports it.** Nike is one example. The page labels it as calculated.
- **Return on equity is split into margin, turnover and leverage** using logs, so the parts add up to the full change.

## Known limits

- Gross margins are not fully comparable: some retailers put store rent and buying costs in cost of goods sold.
- Funds, shell companies and very new listings have no annual figures, so they can't be shown.
- Foreign companies that file a 20-F or 40-F get ratios but not the three text tabs, because their reports are laid out differently.
- Insurers and property trusts use the general ratios.
- Passages are found by rules, which can miss or mislabel some.
- The wording comparison reads the main 10-K document only, not exhibits.
- XBRL tags vary. `python -m app.check` shows what is missing for each company, and new tags go in `app/concepts.py`.

## Next

1. Put it online
2. Quarterly reports
3. Text tabs for foreign filers

## Layout

| File | Job |
|---|---|
| `app/sec.py` | SEC requests, speed limit, cache |
| `app/concepts.py` | Line items and their XBRL tags |
| `app/financials.py` | Raw facts to clean fiscal years |
| `app/ratios.py` | Ratios and the return on equity split |
| `app/insights.py` | Rules behind "What changed" |
| `app/peers.py` | Industry baskets and comparison |
| `app/about.py` | Company profile and sales splits |
| `app/market.py` | Prices, P/E and other valuation ratios |
| `app/notes.py` | Management notes, announcements, outlook |
| `app/ai.py` | Optional summaries, with quote checking |
| `tools/build_baskets.py` | Builds the baskets |
| `app/textdiff.py` | Risk Factors and MD&A comparison |
| `static/` | The page |
