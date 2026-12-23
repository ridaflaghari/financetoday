# financetoday

[![tests](https://github.com/ridaflaghari/financetoday/actions/workflows/tests.yml/badge.svg)](https://github.com/ridaflaghari/financetoday/actions/workflows/tests.yml)

**Type a company name and see what changed in its annual report, how it compares with its industry, and what management says about it.**

![Start page](docs/home.png)

A 10-K can run past 100 pages, and most of it repeats last year's. financetoday reads the filing from the SEC and pulls out what an analyst would look for first. It covers more than 7,000 companies in 78 industries.

## An example: lululemon, fiscal 2025

- Inventory grew 17.9% while sales grew 4.9%, so unsold goods are building up.
- Gross margin fell from 59.2% to 56.6%, worth about $291M on this year's sales.
- The year before had an extra week. Per day of trading, sales grew about 6.9%, not 4.9%.
- Operating cash flow fell 29.5%, against a 13.0% fall in net income.

![What changed from last year, and ratios against the industry](docs/screenshot.png)

*Picture from demo mode: lululemon's figures are real, the industry companies are invented.*

## What you get for each company

| Tab | What it answers |
|---|---|
| **Overview** | What changed from last year, and how does each ratio compare with the industry? |
| **Company** | What does it do, where does it operate, and where do sales come from? |
| **Stock and P/E** | Is it expensive against its own history and its industry? |
| **5 years** | Is this year better or worse than the five before it? |
| **Management** | Why did the numbers move, and who joined or left? |
| **Wording changes** | Which risks are new, dropped or reworded? |
| **Future outlook** | What does the company expect, and what if next year looks different? |

![This year compared with the previous five](docs/years.png)

## The finance decisions behind it

These took more thought than the code.

- **P/E uses the last four quarters.** lululemon earned $13.26 a share in its last annual report, but $12.15 over the four quarters to August 2026. The older figure makes a stock look cheaper than it is.
- **Half a number is worse than none.** Abercrombie reports selling costs and G&A separately. Using G&A alone would have shown less than half of its real SG&A, so the app adds the two or leaves the ratio blank.
- **Sales by region must add up.** Filings mix levels, such as Americas and United States. The app looks for the set that adds up to total sales, and shows nothing if there isn't one.
- **Industries are compared by median,** so one loss-making company can't distort the picture.
- **Banks get their own ratios.** Inventory days mean nothing for a bank.
- **No hindsight in the P/E history.** Each day uses only the earnings investors knew by then.

## How it works

```mermaid
flowchart LR
  A[SEC filings and data] --> B[Clean fiscal years]
  B --> C[Ratios and findings]
  A --> D[Text: risks, management, outlook]
  E[Industry baskets] --> C
  C --> F[Web page]
  D --> F
```

Python and FastAPI on the server, plain JavaScript on the page. Code does all the math. AI is optional and only writes short summaries, and every point needs an exact quote from the filing or it is dropped.

## Run it

You need [Python](https://www.python.org/downloads/) 3.10 or newer. Download this repository (**Code**, then **Download ZIP**), extract it, then:

- **Windows:** double-click `start.bat`
- **Mac or Linux:** run `python3 start.py`

The first run asks for your name and email, because the SEC asks every tool to identify itself. They stay on your computer.

To try it without a connection, run `python start.py demo`.

<details>
<summary>Stock prices, AI summaries and data checks</summary>

- **Stock prices** need a free [Tiingo](https://www.tiingo.com/) token, which the app asks for on the page. The free plan is for personal use only, so don't host a public site that shows its prices.
- **AI summaries** need a key from the [Claude Console](https://platform.claude.com). Add `ANTHROPIC_API_KEY=your-key` to `.10k-lens/settings.env` in your user folder. Each summary costs a small amount.
- **Data check:** `python -m app.check KO PEP` lists any line items missing for those companies.
- **Tests:** `python -m pytest`

</details>

## Limits

- Companies label figures in different ways, so some will have gaps.
- Foreign companies get ratios, but not the tabs that read the filing's text.
- Passages are found by rules, which can miss or mislabel some. Each one links to the filing so you can check it.
- This is analysis for learning, not investment advice.

## About

Built by [Rida Fatima](https://www.linkedin.com/in/ridaflaghari/), a Master of Business Analytics student at UBC Sauder with a background in finance. I wrote the code with Claude, an AI assistant. The idea, the direction and the review are mine.

See also [cashgap](https://github.com/ridaflaghari/cashgap), which finds companies that report a profit while running short of cash.

Industry labels and company descriptions come from [FinanceDatabase](https://github.com/JerBouma/FinanceDatabase) (MIT licence).
