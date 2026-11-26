"""
SQLAlchemy ORM models for Personal Finance Manager.

Tables:
- assets: Real assets (properties, equity, stock portfolios)
- accounts: Bank accounts, credit cards, home loans
- categories: Transaction categories (Groceries, Salary, etc.)
- transactions: Bank transactions linked to accounts and categories
- rules: Auto-categorisation rules (pattern → category)

All models inherit from database.Base (DeclarativeBase).
"""

import hashlib
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Asset(Base):
    """
    A real-world asset that accounts (loans) can be linked to.

    asset_type values:
      - "property"        — real estate (captures address, purchase price, rental)
      - "equity"          — equity loan / line of credit (no property fields)
      - "stock_portfolio" — stock/investment portfolio (model-ready, no UI yet)
    """

    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_name: Mapped[str] = mapped_column(String(200), nullable=False)
    asset_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="property"
    )  # "property", "equity", "stock_portfolio"

    # Property fields — only relevant when asset_type = "property"
    address_street: Mapped[str | None] = mapped_column(String(200), nullable=True)
    address_suburb: Mapped[str | None] = mapped_column(String(100), nullable=True)
    address_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address_postcode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    purchase_price: Mapped[float | None] = mapped_column(Float(precision=2), nullable=True)
    purchase_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    current_value: Mapped[float | None] = mapped_column(Float(precision=2), nullable=True)
    current_value_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_rental: Mapped[bool] = mapped_column(Boolean, default=False)
    rental_income_monthly: Mapped[float | None] = mapped_column(Float(precision=2), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    # Relationships
    accounts: Mapped[list["Account"]] = relationship(
        "Account",
        back_populates="asset",
        foreign_keys="Account.asset_id",
    )

    def __repr__(self) -> str:
        return f"<Asset {self.asset_name} ({self.asset_type})>"


class Account(Base):
    """
    Bank account, credit card, or home loan.

    account_type values:
      - "bank"          — transaction/savings account
      - "credit_card"   — credit card (last 4 digits as account_number)
      - "home_loan"     — mortgage / home loan
      - "personal_loan" — personal loan the user is paying back
      - "investment"    — investment / brokerage account (e.g. Spaceship, CommSec)

    linked_account_id: optional FK to the bank account that pays this account.
    asset_id: optional FK to an Asset this loan is secured against.
    loan_repayment_type: "principal_and_interest" or "interest_only"
    offset_account_id: future — linked offset account (reduces interest).
    """

    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_number: Mapped[str] = mapped_column(String(256), unique=True, nullable=False)
    account_name: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    bank_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    bsb: Mapped[str | None] = mapped_column(String(10), nullable=True)
    account_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="bank"
    )  # "bank", "credit_card", "home_loan", "investment"
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    linked_account_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("accounts.id"), nullable=True
    )
    # Investment accounts: manually-entered current portfolio value + contributed
    current_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_value_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    contributed: Mapped[float | None] = mapped_column(Float, nullable=True)  # manual override for accounts with no stock trades

    # Loan fields — only relevant when account_type = "home_loan"
    asset_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("assets.id", ondelete="SET NULL"), nullable=True
    )
    loan_original_amount: Mapped[float | None] = mapped_column(Float(precision=2), nullable=True)
    loan_interest_rate: Mapped[float | None] = mapped_column(Float, nullable=True)  # % p.a.
    loan_start_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    loan_term_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    loan_repayment_type: Mapped[str | None] = mapped_column(
        String(30), nullable=True
    )  # "principal_and_interest" or "interest_only"
    offset_account_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("accounts.id"), nullable=True
    )  # Future: linked offset account

    # Personal loan fields — only relevant when account_type = "personal_loan"
    lender_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    loan_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    payment_frequency: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )  # "weekly", "fortnightly", "monthly"

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    # Relationships
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
        foreign_keys="Transaction.account_id",
    )
    linked_account: Mapped["Account | None"] = relationship(
        "Account", remote_side="Account.id", foreign_keys=[linked_account_id]
    )
    asset: Mapped["Asset | None"] = relationship(
        "Asset", back_populates="accounts", foreign_keys=[asset_id]
    )

    def __repr__(self) -> str:
        return f"<Account {self.account_number} ({self.bank_name} {self.account_type})>"


class Category(Base):
    """Transaction category — Income or Expense type."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    category_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="Expense"
    )  # "Income" or "Expense"
    icon: Mapped[str | None] = mapped_column(String(50), nullable=True)
    colour: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    # Relationships
    parent: Mapped["Category | None"] = relationship(
        "Category",
        remote_side="Category.id",
        foreign_keys="Category.parent_id",
        back_populates="children",
    )
    children: Mapped[list["Category"]] = relationship(
        "Category",
        foreign_keys="Category.parent_id",
        back_populates="parent",
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="category"
    )
    rules: Mapped[list["Rule"]] = relationship(
        back_populates="category"
    )

    def __repr__(self) -> str:
        return f"<Category {self.name} ({self.category_type})>"


class Transaction(Base):
    """A single bank transaction — linked to account and optionally to category."""

    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("accounts.id"), nullable=False
    )
    category_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("categories.id"), nullable=True
    )
    tx_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    tx_desc: Mapped[str] = mapped_column(Text, nullable=False)
    tx_amount: Mapped[float] = mapped_column(Float(precision=2), nullable=False)
    tx_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="Expense"
    )  # "Income" or "Expense"
    tx_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False
    )  # SHA256 dedup hash
    balance: Mapped[float | None] = mapped_column(
        Float(precision=2), nullable=True
    )  # Balance after this transaction
    original_category: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )  # Category from bank CSV (e.g. "PAYMENT", "DEP", "OTHER")
    is_categorised: Mapped[bool] = mapped_column(Boolean, default=False)
    transfer_account_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True
    )  # For Transfer In/Out: the other account involved
    lending_loan_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("lending_loans.id", ondelete="SET NULL"), nullable=True
    )
    lending_tx_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # "disbursement" | "repayment"
    is_split_parent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="0")
    parent_transaction_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("transactions.id", ondelete="CASCADE"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    # Relationships
    account: Mapped["Account"] = relationship(
        back_populates="transactions", foreign_keys="Transaction.account_id"
    )
    category: Mapped["Category | None"] = relationship(back_populates="transactions")
    transfer_account: Mapped["Account | None"] = relationship(
        "Account", foreign_keys="Transaction.transfer_account_id"
    )
    lending_loan: Mapped["LendingLoan | None"] = relationship(
        "LendingLoan", foreign_keys="Transaction.lending_loan_id", back_populates="transactions"
    )
    splits: Mapped[list["Transaction"]] = relationship(
        "Transaction",
        foreign_keys="Transaction.parent_transaction_id",
        back_populates="parent_tx",
        cascade="all, delete-orphan",
        lazy="noload",  # Must use selectinload(Transaction.splits) when fetching parent rows
    )
    parent_tx: Mapped["Transaction | None"] = relationship(
        "Transaction",
        foreign_keys="Transaction.parent_transaction_id",
        back_populates="splits",
        remote_side="Transaction.id",
        lazy="noload",
    )

    @staticmethod
    def compute_hash(account_id: int, tx_date: str, tx_desc: str, tx_amount: float) -> str:
        """SHA256 hash for dedup: (account_id + tx_date + tx_desc + tx_amount)."""
        raw = f"{account_id}|{tx_date}|{tx_desc}|{tx_amount}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def __repr__(self) -> str:
        return f"<Transaction {self.tx_date} {self.tx_amount} {self.tx_desc[:30]}>"


class Rule(Base):
    """Auto-categorisation rule — matches a pattern in transaction description."""

    __tablename__ = "rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pattern: Mapped[str] = mapped_column(String(500), nullable=False)
    category_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("categories.id"), nullable=False
    )
    transfer_account_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("accounts.id"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    # Relationships
    category: Mapped["Category"] = relationship(back_populates="rules")
    transfer_account: Mapped["Account | None"] = relationship(
        "Account", foreign_keys=[transfer_account_id]
    )

    def __repr__(self) -> str:
        return f"<Rule '{self.pattern}' → category_id={self.category_id}>"


class StockTrade(Base):
    """
    A single stock trade ingested from a brokerage CSV (e.g. Superhero).

    trade_type values:
      - "Buy"               — purchase of securities
      - "Sell"              — sale of securities
      - "Dividend Received" — dividend payment (quantity/avg_price may be null)

    net_amount: negative for outflows (Buy), positive for inflows (Dividend/Sell).
    trade_hash: SHA256 dedup key = (account_id|trade_date|security_code|trade_type|net_amount).
    """

    __tablename__ = "stock_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(Integer, ForeignKey("accounts.id"), nullable=False)
    trade_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    settlement_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    security_name: Mapped[str] = mapped_column(String(200), nullable=False)
    security_code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    trade_type: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_amount: Mapped[float] = mapped_column(Float(precision=2), nullable=False)
    brokerage: Mapped[float] = mapped_column(Float(precision=2), default=0.0, nullable=False)
    gst: Mapped[float] = mapped_column(Float(precision=2), default=0.0, nullable=False)
    tax: Mapped[float] = mapped_column(Float(precision=2), default=0.0, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AUD")
    trade_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    account: Mapped["Account"] = relationship("Account")

    @staticmethod
    def compute_hash(account_id: int, trade_date: str, security_code: str, trade_type: str, net_amount: float) -> str:
        """SHA256 hash for dedup."""
        raw = f"{account_id}|{trade_date}|{security_code}|{trade_type}|{net_amount}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def __repr__(self) -> str:
        return f"<StockTrade {self.trade_date} {self.security_code} {self.trade_type} {self.net_amount}>"


class StockValuation(Base):
    """
    User-entered current price snapshot for a security in a brokerage account.

    Used to compute current_value = price × quantity_held for the holdings table.
    The most recent valuation per (account_id, security_code) is the live price.
    """

    __tablename__ = "stock_valuations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(Integer, ForeignKey("accounts.id"), nullable=False)
    security_code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    price: Mapped[float] = mapped_column(Float(precision=4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AUD")
    valuation_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    account: Mapped["Account"] = relationship("Account")

    def __repr__(self) -> str:
        return f"<StockValuation {self.security_code} @ {self.price} ({self.currency}) on {self.valuation_date}>"


class SuggestedRule(Base):
    """
    A rule suggestion generated by observing manual categorisation behaviour.

    Lifecycle:
      pending       — newly suggested; shown in the review queue (Option C)
      accepted      — user manually accepted → promoted to rules table
      dismissed     — user dismissed; never shown again
      auto_promoted — hit_count reached threshold → auto-promoted (Option B)

    hit_count tracks how many separate manual categorisations matched this
    pattern+category pair.  source_tx_ids is a JSON list of those tx IDs.
    """

    __tablename__ = "suggested_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pattern: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    category_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("categories.id"), nullable=False
    )
    transfer_account_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("accounts.id"), nullable=True
    )
    hit_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False
    )  # "pending" | "accepted" | "dismissed" | "auto_promoted"
    source_tx_ids: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )  # JSON list of tx IDs that triggered this suggestion
    promoted_rule_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("rules.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # Relationships
    category: Mapped["Category"] = relationship("Category")
    promoted_rule: Mapped["Rule | None"] = relationship("Rule")

    def __repr__(self) -> str:
        return f"<SuggestedRule '{self.pattern}' → category_id={self.category_id} hits={self.hit_count}>"


class LendingLoan(Base):
    """A loan the user has given out — they are the lender."""

    __tablename__ = "lending_loans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    loan_name: Mapped[str] = mapped_column(String(200), nullable=False)
    loan_type: Mapped[str] = mapped_column(String(30), nullable=False, default="personal")
    # "personal" | "business" | "property_share"
    borrower_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    principal: Mapped[float] = mapped_column(Float(precision=2), nullable=False)
    interest_rate: Mapped[float] = mapped_column(Float, nullable=False)  # % p.a.
    start_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    term_months: Mapped[int | None] = mapped_column(Integer, nullable=True)  # NULL = open-ended
    repayment_type: Mapped[str] = mapped_column(String(30), nullable=False, default="principal_and_interest")
    # "principal_and_interest" | "interest_only"
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    # "active" | "paid_off" | "defaulted"
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Property-share fields
    asset_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("assets.id", ondelete="SET NULL"), nullable=True)
    ownership_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    first_payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    manual_disbursement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    manual_disbursement_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    asset: Mapped["Asset | None"] = relationship("Asset", foreign_keys=[asset_id])
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction",
        foreign_keys="Transaction.lending_loan_id",
        back_populates="lending_loan",
    )

    def __repr__(self) -> str:
        return f"<LendingLoan {self.loan_name} ({self.status})>"


# ── World Rules (10 Rules of Successful Nations) ─────────────────────────────

class RuleCountryExposure(Base):
    """
    Revenue-weighted country exposure for one security (Chunk 14B).

    One row per (security_code, country_code). A security's weights should sum
    to ~1.0 (validated by the API). country_code is ISO 3166-1 alpha-2;
    "XX" means rest of world / unallocated.
    """

    __tablename__ = "rule_country_exposure"
    __table_args__ = (
        UniqueConstraint("security_code", "country_code", name="uq_exposure_security_country"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    security_code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str | None] = mapped_column(String(300), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<RuleCountryExposure {self.security_code} {self.country_code}={self.weight}>"


class CountryProfile(Base):
    """Country metadata from the World Bank (Chunk 14C). income_level: HIC, UMC, LMC, LIC."""

    __tablename__ = "country_profiles"

    country_code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    income_level: Mapped[str | None] = mapped_column(String(4), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class CountryIndicator(Base):
    """
    One macro data point for one country and year (Chunk 14C).

    indicator_key is one of app.services.macro_fetcher.INDICATORS (e.g. 'trade_pct_gdp').
    """

    __tablename__ = "country_indicators"
    __table_args__ = (
        UniqueConstraint("country_code", "indicator_key", "year", name="uq_indicator_country_key_year"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False, index=True)
    indicator_key: Mapped[str] = mapped_column(String(40), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="worldbank")
    fetched_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class SwsSnapshot(Base):
    """
    Simply Wall St snapshot for one security on one date (Chunk 14B).

    Written by the weekly SWS import (Cowork on the Mac, pushed to the Pi).
    sws_valuation_score is 0-6 (None for ETFs / no estimate);
    fair_value_gap_pct is positive when undervalued, negative when overvalued.
    """

    __tablename__ = "sws_snapshots"
    __table_args__ = (
        UniqueConstraint("security_code", "snapshot_date", name="uq_sws_security_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    security_code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    listing_country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sws_valuation_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fair_value_gap_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<SwsSnapshot {self.security_code} {self.snapshot_date}>"
