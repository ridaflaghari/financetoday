"""Maps each line item to the XBRL tags companies use for it.

Companies tag the same item differently, and one company can switch tags
between years. Tags are tried in order, year by year.
"""

FLOW = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "RevenuesNetOfInterestExpense",
        "RegulatedAndUnregulatedOperatingRevenue",
        "Revenue",  # IFRS
        "RevenueFromContractsWithCustomers",  # IFRS
    ],
    "cogs": [
        "CostOfRevenue",
        "CostOfGoodsAndServicesSold",
        "CostOfGoodsSold",
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
        "CostOfGoodsSoldIncludingBuyingAndOccupancyCosts",
        "CostOfSales",  # IFRS
    ],
    "gross_profit": ["GrossProfit"],
    "sga": ["SellingGeneralAndAdministrativeExpense"],
    "operating_income": ["OperatingIncomeLoss", "ProfitLossFromOperatingActivities"],
    "net_income": ["NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent", "ProfitLoss"],
    "cfo": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        "CashFlowsFromUsedInOperatingActivities",  # IFRS
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements",
        "PaymentsToAcquireMachineryAndEquipment",
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",  # IFRS
    ],
    # banks
    "net_interest_income": ["InterestIncomeExpenseNet"],
    "noninterest_income": ["NoninterestIncome"],
    "noninterest_expense": ["NoninterestExpense"],
    "provision": [
        "ProvisionForLoanLeaseAndOtherLosses",
        "ProvisionForLoanAndLeaseLosses",
        "ProvisionForLoanLossesExpensed",
        "FinancingReceivableExcludingAccruedInterestCreditLossExpenseReversal",
        "FinancingReceivableCreditLossExpenseReversal",
    ],
}

BALANCE = {
    "inventory": ["InventoryNet", "RetailRelatedInventoryMerchandise", "InventoryFinishedGoodsNetOfReserves", "Inventories"],
    "assets": ["Assets"],
    "current_assets": ["AssetsCurrent", "CurrentAssets"],
    "current_liabilities": ["LiabilitiesCurrent", "CurrentLiabilities"],
    "equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "EquityAttributableToOwnersOfParent",  # IFRS
        "Equity",  # IFRS
    ],
    "deposits": ["Deposits"],
    "loans": [
        "FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss",
        "LoansAndLeasesReceivableNetReportedAmount",
        "FinancingReceivableExcludingAccruedInterestBeforeAllowanceForCreditLoss",
        "LoansAndLeasesReceivableNetOfDeferredIncome",
    ],
}

LABELS = {
    "revenue": "Revenue", "cogs": "Cost of goods sold", "gross_profit": "Gross profit",
    "sga": "SG&A", "operating_income": "Operating income", "net_income": "Net income",
    "cfo": "Operating cash flow", "capex": "Capital expenditure", "inventory": "Inventory",
    "assets": "Total assets", "current_assets": "Current assets",
    "current_liabilities": "Current liabilities", "equity": "Shareholders' equity",
    "net_interest_income": "Net interest income", "noninterest_income": "Fee and other income",
    "noninterest_expense": "Operating costs", "provision": "Provision for loan losses",
    "deposits": "Deposits", "loans": "Loans",
}

# Used when a line item is reported in two pieces. Every part must be present:
# half of SG&A would make a company look far leaner than it is.
SUMS = {"sga": ["SellingExpense", "GeneralAndAdministrativeExpense"]}

# Added when the first tag is the one in use. VF reports software apart from
# other capital spending, while most companies include it.
EXTRAS = {"PaymentsForCapitalImprovements": "PaymentsToAcquireSoftware"}

# ---------- valuation ----------
EPS = ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"]
SHARES = ["WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
          "WeightedAverageNumberOfSharesOutstandingBasic"]
DA = ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet",
      "DepreciationAmortizationAndOther"]
CASH = ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"]
SHORT_INVESTMENTS = ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"]
LONG_DEBT = ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"]
CURRENT_DEBT = ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "DebtCurrent"]
SHORT_DEBT = ["ShortTermBorrowings", "CommercialPaper"]
VALUE_TAGS = {*EPS, *SHARES, *DA, *CASH, *SHORT_INVESTMENTS, *LONG_DEBT, *CURRENT_DEBT, *SHORT_DEBT, "LongTermDebt"}

ALL_TAGS = (VALUE_TAGS | {t for group in (FLOW, BALANCE) for tags in group.values() for t in tags}
            | {t for tags in SUMS.values() for t in tags} | set(EXTRAS.values()))
